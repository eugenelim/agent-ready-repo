#!/usr/bin/env python3
"""Read-only Git context for review: changed files, exact hunks, a file at a revision.

Usage:
    git-context.py overview [SELECTOR] [PATH...] [--expect FP] [--skip K]
    git-context.py patch [SELECTOR] [PATH...] [--context N] [--expect FP] [--skip K]
    git-context.py show REV PATH[:N-M]
    (every verb also takes --root R and --max-bytes B)

SELECTOR is one of ``--staged`` (index against HEAD), ``--unstaged`` (work tree
against index), ``--worktree REV`` (work tree against REV; the default, with
HEAD) or ``--range A..B`` / ``--range A...B`` (B against A, or against the
merge base of A and B).

Every answer starts with ``@ compare base=... head=... live=yes|no
fingerprint=<hex>``: full commit ids, ``index`` or ``worktree``. A live view
(one that reads the index or work tree) can change between calls; its
``# next:`` line carries ``--expect <fingerprint>``, and an answer whose
comparison no longer matches ends ``status=stale`` with no rows or hunks.

- ``overview`` rows: ``<status> +A -D <path>``, ``R<score> +A -D <old> -> <new>``,
  ``bin`` for binary counts, and ``?`` for untracked non-ignored files.
- ``patch`` prints ``@ <path> <status>`` per file, then each hunk exactly as
  Git prints it; a hunk line holding a control or bidirectional character is
  prefixed ``~`` and writes that character as ``\\xNN`` or ``\\uNNNN``.
- ``show`` prints numbered lines like ``inspect-repo.py read``.

The whole answer is at most --max-bytes (2048-200000, default 12000).
Exit codes: 0 complete, 1 no-match, 3 incomplete, 4 unavailable, 5 stale,
2 usage error. Git runs with system and global config switched off, no hooks,
fsmonitor, external diff, textconv, filter or colour, and never fetches; a
repository whose own config names such a program is refused (``git-config``).
Use native Git for history, object inspection and every write.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

_SCRIPTS = Path(__file__).resolve().parent


def _load(alias: str, filename: str) -> ModuleType:
    """Load a co-located module once under a pack- and skill-qualified name."""
    name = f"packs_core_repository_grounding_{alias}"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


bo = _load("bounded_output", "_bounded_output.py")
fs = _load("file_safety", "file_safety.py")
ir = _load("inspect_repo", "inspect-repo.py")

INDEX_CAP = 256 * 1024 * 1024
# Each untracked file is read for the fingerprint; past this many the view refuses.
MAX_UNTRACKED = 20_000
CONTEXT_DEFAULT = 3
CONTEXT_MAX = 20
REV_CAP = 256
_REFUSED_CONFIG = re.compile(
    r"^(?:filter\..+\.(?:clean|smudge|process)|diff\..+\.(?:command|textconv)"
    r"|diff\.external|include\.path|includeif\..+)$"
)
_PARTIAL_CLONE = re.compile(r"^(?:extensions\.partialclone|remote\..+\.promisor)$")
_FILTER_ATTR = re.compile(r"(?:^|\s)filter=")


# ── labels and revisions ─────────────────────────────────────────────────────


def label_of(raw: bytes) -> str:
    """A Git path as printed: plain, or ``json:`` when unsafe or undecodable."""
    try:
        return bo.show_path(raw.decode("utf-8"))
    except UnicodeDecodeError:
        return "json:" + json.dumps(os.fsdecode(raw), ensure_ascii=True)


def check_rev(rev: str) -> str:
    """Refuse a revision Git could read as an option or that holds odd characters."""
    if (not rev or rev.startswith("-") or len(rev) > REV_CAP
            or any(c.isspace() for c in rev) or bo.has_escaped(rev)):
        raise bo.UsageError(f"invalid revision: {rev!r}")
    return rev


def resolve_commit(root: Path, rev: str) -> str:
    """The full commit id *rev* names, or ``unavailable missing-revision``."""
    done = bo.run_git(root, ["rev-parse", "--verify", "--quiet", "--end-of-options",
                             f"{rev}^{{commit}}"], check=False)
    if done.returncode != 0:
        raise bo.GitUnavailable("missing-revision")
    return done.stdout.decode("ascii").strip()


# ── preflight ────────────────────────────────────────────────────────────────


def _read_file(base: Path, path: Path, cap: int) -> bytes:
    """The confined reader the shared config pre-read uses."""
    return bytes(fs.read_confined_regular_file(base, path, max_bytes=cap))


def rebase_to_top(root: Path, ns: argparse.Namespace) -> Path:
    """Work from the repository top so Git's paths and the caller's share one base.

    Caller paths given relative to a subdirectory root are rewritten from the
    top, and ``next`` repeats the top as ``--root``. The top must be the folder
    holding the ``.git`` that preflight checked: a ``core.worktree`` naming any
    other folder could move reads into a repository nobody checked.
    """
    top = Path(os.fsdecode(bo.run_git(root, ["rev-parse", "--show-toplevel"]).stdout
                          .rstrip(b"\n")))
    found = bo.find_git(root, _read_file)
    if found is None or os.path.realpath(top) != os.path.realpath(found[0]):
        raise bo.GitUnavailable("git-config", "the work tree is not the folder holding .git")
    prefix = os.fsdecode(bo.run_git(root, ["rev-parse", "--show-prefix"]).stdout
                         .rstrip(b"\n"))
    if not prefix:
        return root

    def rebased(path: str) -> str:
        return prefix.rstrip("/") if path == "." else prefix + path

    if ns.verb == "show":
        wanted = ir.parse_range(ns.target)
        ns.target = ns.target.replace(wanted.path, rebased(wanted.path), 1)
    else:
        ns.paths = [rebased(p) for p in ns.paths]
    ns.root_arg = str(top)
    return top


def preflight(root: Path) -> None:
    """Refuse config naming a program, old Git, and anything but the checked work tree."""
    git_dir, keys = bo.repository_config_keys(root, _read_file)
    if any(_REFUSED_CONFIG.match(key) for key in keys):
        raise bo.GitUnavailable("git-config")
    version = bo.require_git_floor(root)
    if any(_PARTIAL_CLONE.match(key) for key in keys) and version < bo.GIT_LAZY_FETCH_FLOOR:
        raise bo.GitUnavailable("git-version")
    try:
        bo.require_work_tree(root)
    except bo.NoGit as exc:
        raise bo.GitUnavailable("git-failed", str(exc)) from exc
    bo.require_same_git_dir(root, git_dir)


def _git_path(root: Path, name: str) -> Path:
    done = bo.run_git(root, ["rev-parse", "--git-path", name])
    return root / os.fsdecode(done.stdout.rstrip(b"\n"))


def copy_index(root: Path, into: Path) -> Path:
    """Copy the real index so no call can rewrite it; refuse one over 256 MiB."""
    real = _git_path(root, "index")
    copy = into / "index"
    if not os.path.lexists(real):
        return copy  # an unborn repository: Git reads a missing index as empty
    try:
        data = fs.read_confined_regular_file(real.parent, real, max_bytes=INDEX_CAP)
        info = real.stat()
    except fs.BoundExceeded as exc:
        raise bo.GitUnavailable("index-too-large") from exc
    except (fs.UnsafeContentError, OSError) as exc:
        raise bo.GitUnavailable("git-failed", "index unreadable") from exc
    copy.write_bytes(data)
    # Git treats an entry as possibly changed ("racily clean") by comparing its
    # time with the index file's own; the copy keeps the real index's times.
    os.utime(copy, ns=(info.st_atime_ns, info.st_mtime_ns))
    return copy


def refuse_filter_attributes(root: Path, index_file: Path) -> None:
    """A live view refuses any attributes file that names a filter."""
    done = bo.run_git(root, ["ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                      index_file=index_file)
    candidates = [root / os.fsdecode(p) for p in done.stdout.split(b"\0")
                  if p == b".gitattributes" or p.endswith(b"/.gitattributes")]
    candidates.append(_git_path(root, "info/attributes"))
    for path in candidates:
        if not os.path.lexists(path):
            continue
        try:
            data = fs.read_confined_regular_file(path.parent, path, max_bytes=bo.MAX_READ_BYTES)
        except (fs.UnsafeContentError, OSError) as exc:
            raise bo.GitUnavailable("git-filter") from exc
        for line in data.decode("utf-8", "replace").splitlines():
            if not line.lstrip().startswith("#") and _FILTER_ATTR.search(line):
                raise bo.GitUnavailable("git-filter")


# ── the comparison ───────────────────────────────────────────────────────────


@dataclass
class Comparison:
    """What is compared, how to ask Git for it, and how ``next`` repeats it."""

    selector: list[str]
    base: str
    head: str
    live: bool
    diff_args: list[str]
    index_file: Path | None = None
    fingerprint: str = ""


def _empty_tree(root: Path) -> str:
    return bo.run_git(root, ["hash-object", "-t", "tree", "--stdin"]).stdout.decode().strip()


def build_comparison(root: Path, ns: argparse.Namespace, tmp: Path) -> Comparison:
    """Resolve the selector to full ids and, for a live view, a private index copy."""
    if ns.range is not None:
        text = ns.range
        sep = "..." if "..." in text else ".."
        left, _, right = text.partition(sep)
        if not left or not right:
            raise bo.UsageError("--range must be A..B or A...B")
        a, b = resolve_commit(root, check_rev(left)), resolve_commit(root, check_rev(right))
        if sep == "...":
            done = bo.run_git(root, ["merge-base", a, b], check=False)
            if done.returncode != 0:
                raise bo.GitUnavailable("no-merge-base")
            a = done.stdout.decode("ascii").strip()
        return Comparison(["--range", f"{a}..{b}"], a, b, False, [a, b])
    index_file = copy_index(root, tmp)
    refuse_filter_attributes(root, index_file)
    if ns.staged:
        head = bo.run_git(root, ["rev-parse", "--verify", "--quiet", "HEAD^{commit}"],
                          check=False, index_file=index_file)
        base = head.stdout.decode().strip() if head.returncode == 0 else _empty_tree(root)
        return Comparison(["--staged"], base, "index", True, ["--cached", base], index_file)
    if ns.unstaged:
        return Comparison(["--unstaged"], "index", "worktree", True, [], index_file)
    rev = check_rev(ns.worktree or "HEAD")
    base = resolve_commit(root, rev)
    return Comparison(["--worktree", rev], base, "worktree", True, [base], index_file)


def header_line(cmp: Comparison) -> str:
    live = "yes" if cmp.live else "no"
    return (f"@ compare base={cmp.base} head={cmp.head} live={live} "
            f"fingerprint={cmp.fingerprint}")


# ── untracked files ──────────────────────────────────────────────────────────


@dataclass
class Untracked:
    """One untracked non-ignored file: its row kind, lines, and fingerprint token."""

    raw: bytes
    kind: str  # text | bin | unavailable
    reason: str = ""
    lines: list[str] = field(default_factory=list)  # kept only when patch asks
    line_count: int = 0
    token: bytes = b""


def _lstat_token(info: os.stat_result | None) -> bytes:
    if info is None:
        return b"gone"
    return (f"{stat.S_IFMT(info.st_mode)}:{stat.S_IMODE(info.st_mode)}:"
            f"{info.st_size}:{info.st_mtime_ns}").encode()


def read_untracked(root: Path, raw: bytes, *, keep_lines: bool = False) -> Untracked:
    """Read one untracked file through the confined reader; keep its lines only on request."""
    if raw.endswith(b"/"):  # a nested repository Git will not descend into
        return Untracked(raw, "unavailable", "nested-repository", token=b"dir")
    path = root / os.fsdecode(raw)
    try:
        info: os.stat_result | None = os.lstat(path)
    except OSError:
        info = None
    if info is None or not stat.S_ISREG(info.st_mode):
        return Untracked(raw, "unavailable", "unsafe-file", token=_lstat_token(info))
    try:
        data = fs.read_confined_regular_file(root, path, max_bytes=bo.MAX_READ_BYTES)
    except fs.BoundExceeded:
        return Untracked(raw, "unavailable", "oversize", token=_lstat_token(info))
    except (fs.UnsafeContentError, OSError):
        return Untracked(raw, "unavailable", "unsafe-file", token=_lstat_token(info))
    token = hashlib.sha256(data).digest()
    if b"\0" in data:
        return Untracked(raw, "bin", token=token)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return Untracked(raw, "unavailable", "not-utf8", token=token)
    lines = text.split("\n")
    count = len(lines) - (1 if lines[-1] == "" else 0)
    return Untracked(raw, "text", lines=lines if keep_lines else [], line_count=count,
                     token=token)


def list_untracked(root: Path, cmp: Comparison) -> list[Untracked]:
    """Every untracked non-ignored file of a view that reads the work tree."""
    if cmp.head != "worktree":
        return []
    done = bo.run_git(root, ["ls-files", "-z", "--others", "--exclude-standard"],
                      index_file=cmp.index_file)
    names = sorted(p for p in done.stdout.split(b"\0") if p)
    if len(names) > MAX_UNTRACKED:
        raise bo.GitUnavailable("untracked-limit", f"{len(names)} untracked files")
    return [read_untracked(root, p) for p in names]


def compute_fingerprint(root: Path, cmp: Comparison, untracked: list[Untracked]) -> str:
    """SHA-256 of the identities, the full binary diff and each untracked file's token."""
    digest = hashlib.sha256(f"{cmp.base}\0{cmp.head}\0".encode())
    bo.hash_git_output(root, ["diff", *bo.DIFF_FLAGS, "--binary", "--full-index", "-U0",
                              *cmp.diff_args, "--"], digest, index_file=cmp.index_file)
    for item in untracked:
        digest.update(b"\0?" + item.raw + b"\0" + item.token)
    return digest.hexdigest()[:16]


# ── changed files ────────────────────────────────────────────────────────────


@dataclass
class Row:
    """One changed file as overview prints it and patch selects it."""

    key: bytes
    status: str
    paths: list[bytes]
    added: int | None = 0
    deleted: int | None = 0
    untracked: Untracked | None = None

    def text(self) -> str:
        if self.untracked is not None and self.untracked.kind == "unavailable":
            return f"? unavailable {self.untracked.reason} {label_of(self.key)}"
        counts = "bin" if self.added is None else f"+{self.added} -{self.deleted}"
        names = " -> ".join(label_of(p) for p in self.paths)
        return f"{self.status} {counts} {names}"


def _in_paths(raw: bytes, paths: list[str]) -> bool:
    if not paths or "." in paths:
        return True
    return any(raw == p.encode() or raw.startswith(p.rstrip("/").encode() + b"/")
               for p in paths)


def changed_rows(root: Path, cmp: Comparison, paths: list[str],
                 untracked: list[Untracked]) -> list[Row]:
    """Tracked rows from one ``--raw --numstat`` call plus the untracked rows, by path."""
    done = bo.run_git(root, ["diff", *bo.DIFF_FLAGS, "--raw", "--numstat", "-z", "-M",
                             "--no-abbrev", *cmp.diff_args, "--", *paths],
                      index_file=cmp.index_file)
    tokens = done.stdout.split(b"\0")
    rows: dict[bytes, Row] = {}
    i = 0
    while i < len(tokens):
        token = tokens[i]
        i += 1
        if not token:
            continue
        if token.startswith(b":"):
            status = token.split(b" ")[4].decode("ascii")
            if status[:1] in ("R", "C"):
                pair = [tokens[i], tokens[i + 1]]
                i += 2
            else:
                pair = [tokens[i]]
                i += 1
            rows[pair[-1]] = Row(pair[-1], status, pair)
            continue
        added, deleted, rest = token.split(b"\t", 2)
        if rest:
            key = rest
        else:
            key = tokens[i + 1]
            i += 2
        row = rows.get(key)
        if row is not None:
            row.added = None if added == b"-" else int(added)
            row.deleted = None if deleted == b"-" else int(deleted)
    for item in untracked:
        if not _in_paths(item.raw, paths):
            continue
        row = Row(item.raw, "?", [item.raw], untracked=item)
        if item.kind == "bin":
            row.added = None
        elif item.kind == "text":
            row.added = item.line_count
        rows[item.raw] = row
    return [rows[k] for k in sorted(rows)]


# ── hunks ────────────────────────────────────────────────────────────────────


def _diff_line(raw: bytes) -> str:
    """One diff line, prefixed ``~`` when the escape rule changed it."""
    try:
        text, changed = bo.escape(raw.decode("utf-8"))
    except UnicodeDecodeError:
        text, changed = bo.escape(raw.decode("utf-8", "backslashreplace"))
        changed = True
    return f"~{text}" if changed else text


def file_units(root: Path, cmp: Comparison, row: Row, context: int) -> tuple[str, list[list[str]]]:
    """A file's ``@`` header and its hunks, each a list of printed lines."""
    label = label_of(row.key)
    if row.untracked is not None:
        item = read_untracked(root, row.untracked.raw, keep_lines=True)
        if item.kind != "text":
            extra = "bin" if item.kind == "bin" else f"unavailable {item.reason}"
            return f"@ {label} ? {extra}", []
        lines = item.lines[:-1] if item.lines[-1] == "" else item.lines
        if not lines:
            return f"@ {label} ? empty", []
        hunk = [f"@@ -0,0 +1,{len(lines)} @@"] + [_diff_line(b"+" + ln.encode()) for ln in lines]
        if item.lines[-1] != "":
            hunk.append("\\ No newline at end of file")
        return f"@ {label} ?", [hunk]
    done = bo.run_git(root, ["diff", *bo.DIFF_FLAGS, f"-U{context}", "-M", *cmp.diff_args,
                             "--", *(p.decode("utf-8", "surrogateescape") for p in row.paths)],
                      index_file=cmp.index_file)
    head = f"@ {label} {row.status}"
    if len(row.paths) == 2:
        head += f" from {label_of(row.paths[0])}"
    hunks: list[list[str]] = []
    old_mode = new_mode = ""
    output = done.stdout.split(b"\n")
    if output and output[-1] == b"":
        output.pop()  # the newline ending Git's output
    for raw in output:
        if raw.startswith(b"@@"):
            hunks.append([])
        if hunks:
            hunks[-1].append(_diff_line(raw))
            continue
        if raw.startswith(b"old mode "):
            old_mode = raw[9:].decode("ascii", "replace")
        elif raw.startswith(b"new mode "):
            new_mode = raw[9:].decode("ascii", "replace")
        elif raw.startswith(b"Binary files "):
            head += " bin"
    if old_mode and new_mode:
        head += f" mode={old_mode}->{new_mode}"
    return head, hunks


# ── verbs ────────────────────────────────────────────────────────────────────


def _repeated(ns: argparse.Namespace, cmp: Comparison) -> list[str]:
    out = [ns.verb, *cmp.selector, *ns.paths]
    if ns.verb == "patch" and ns.context != CONTEXT_DEFAULT:
        out += ["--context", str(ns.context)]
    if ns.root_arg is not None:
        out += ["--root", ns.root_arg]
    return out


def _next(ns: argparse.Namespace, cmp: Comparison, position: list[str],
          budget: int) -> list[str]:
    expect = ["--expect", cmp.fingerprint] if cmp.live else []
    return [*_repeated(ns, cmp), *expect, *position, "--max-bytes", str(budget)]


def _stop(ns: argparse.Namespace, cmp: Comparison, answer: Any, fields: dict[str, Any],
          block: list[str], label: str, here: list[str], after: list[str]) -> tuple[str, int]:
    """End a page at a block that did not fit: resume at it, raise the budget, or pass it.

    A block that fits an empty page resumes at *here*. One that does not is named
    with an oversize line; ``next`` then raises the budget when it can, or moves on
    to *after* (empty when it was the last unit), so following ``next`` always ends.
    """
    size = answer.block_size(block)
    if size <= answer.capacity():
        return answer.finish("incomplete", fields={"reason": "budget", **fields},
                             next_args=_next(ns, cmp, here, ns.max_bytes))
    marker = [f"@ {label} oversize bytes={size}"]
    named = answer.add(marker)
    raised = bo.raised_budget(answer, size)
    if raised is None and not named:
        # A unit is passed over only on a page that names it: resume at it on
        # an empty page, with room for the name when even that is too small.
        raised = (ns.max_bytes if answer.used > answer.base
                  else bo.raised_budget(answer, answer.block_size(marker)))
    if raised is not None:
        return answer.finish("incomplete", fields={"reason": "budget", **fields},
                             next_args=_next(ns, cmp, here, raised))
    if not named:
        return answer.finish("incomplete", fields={"reason": "oversize", **fields})
    return answer.finish("incomplete", fields={"reason": "oversize", **fields},
                         next_args=_next(ns, cmp, after, ns.max_bytes) if after else None)


def run_overview(ns: argparse.Namespace, root: Path, cmp: Comparison,
                 rows: list[Row], answer: Any) -> tuple[str, int]:
    fields = {"files": len(rows),
              "insertions": sum(r.added or 0 for r in rows),
              "deletions": sum(r.deleted or 0 for r in rows)}
    for index in range(ns.skip, len(rows)):
        block = [rows[index].text()]
        if not answer.add(block):
            after = ["--skip", str(index + 1)] if index + 1 < len(rows) else []
            return _stop(ns, cmp, answer, fields, block, f"row {index + 1}",
                         ["--skip", str(index)], after)
    return answer.finish("complete", fields=fields)


def run_patch(ns: argparse.Namespace, root: Path, cmp: Comparison,
              rows: list[Row], answer: Any) -> tuple[str, int]:
    """Print hunks from ``--from FILE:HUNK`` on; Git runs only for files this page reaches."""
    if not rows:
        return answer.finish("no-match", fields={"files": 0})
    fields = {"files": len(rows)}
    start_file, start_hunk = ns.start
    for file_index in range(start_file, len(rows)):
        row = rows[file_index]
        head, hunks = file_units(root, cmp, row, ns.context)
        units = hunks or [[]]  # a file without hunks prints its header alone
        first = start_hunk if file_index == start_file else 0
        head_shown = False
        for hunk_index in range(first, len(units)):
            block = units[hunk_index] if head_shown else [head, *units[hunk_index]]
            if answer.add(block):
                head_shown = True
                continue
            if hunk_index + 1 < len(units):
                after = ["--from", f"{file_index}:{hunk_index + 1}"]
            elif file_index + 1 < len(rows):
                after = ["--from", f"{file_index + 1}:0"]
            else:
                after = []
            return _stop(ns, cmp, answer, fields, block,
                         f"{label_of(row.key)} hunk={hunk_index + 1}",
                         ["--from", f"{file_index}:{hunk_index}"], after)
    return answer.finish("complete", fields=fields)


def run_show(ns: argparse.Namespace, root: Path) -> tuple[str, int]:
    """Print a file's lines as they are at a revision."""
    wanted = ir.parse_range(ns.target)
    if bo.unsafe_path_argument(wanted.path) or wanted.path == ".":
        raise bo.UsageError(f"invalid path: {wanted.path!r}")
    commit = resolve_commit(root, check_rev(ns.rev))
    repeated = ["show", commit, ns.target, *(["--root", ns.root_arg] if ns.root_arg else [])]
    bo.check_args_cap(repeated)
    answer = bo.Answer.for_args(ns.max_bytes, repeated)
    label = bo.show_path(wanted.path)
    spec = f"{commit}:{wanted.path}"
    kind = bo.run_git(root, ["cat-file", "-t", spec], check=False)
    blob = bo.run_git(root, ["rev-parse", "--verify", "--quiet", spec], check=False)
    cmp = Comparison([], commit, commit, False, [],
                     fingerprint=blob.stdout.decode().strip()[:16] or "none")
    answer.add([header_line(cmp)])
    answer.mark_base()

    def unavailable(reason: str) -> tuple[str, int]:
        answer.add([f"@ {label} unavailable {reason}"])
        return answer.finish("unavailable", fields={"reason": reason})

    if kind.returncode != 0:
        return unavailable("missing")
    if kind.stdout.strip() != b"blob":
        return unavailable("unsafe-file")
    size = int(bo.run_git(root, ["cat-file", "-s", spec]).stdout.strip())
    if size > bo.MAX_READ_BYTES:
        return unavailable("oversize")
    data = bo.run_git(root, ["cat-file", "blob", spec]).stdout
    if b"\0" in data:
        return unavailable("binary")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return unavailable("not-utf8")
    lines, crlf = bo.split_lines(text)
    total = len(lines)
    if total == 0:
        answer.add([f"@ {label} empty 0/0"])
        return answer.finish("complete")
    if wanted.first > total:
        return unavailable("past-end")
    last = total if wanted.last is None else min(wanted.last, total)
    header = f"@ {label} {wanted.first}-{last}/{total}" + (f" crlf={crlf}" if crlf else "")
    result = bo.add_source_range(answer, header, label, lines, wanted.first, last)
    if result.next_line is None:
        return answer.finish("complete")
    opts = ["--root", ns.root_arg] if ns.root_arg else []
    tail = "" if wanted.last is None else str(wanted.last)

    def again(first: int, budget: int, reason: str) -> tuple[str, int]:
        return answer.finish("incomplete", fields={"reason": reason}, next_args=[
            "show", commit, f"{wanted.path}:{first}-{tail}", *opts, "--max-bytes", str(budget)])

    if result.oversize is not None:
        line, size = result.oversize
        needed = bo.raised_budget(answer, size + len(header.encode()) + 1)
        if needed is not None:
            return again(line, needed, "budget")
        if line >= last:
            return answer.finish("incomplete", fields={"reason": "oversize"})
        return again(line + 1, ns.max_bytes, "oversize")
    return again(result.next_line, ns.max_bytes, "budget")


def run_diff_verb(ns: argparse.Namespace, root: Path) -> tuple[str, int]:
    """overview and patch: build the comparison, check freshness, render, re-check."""
    with tempfile.TemporaryDirectory(prefix="git-context-") as tmp:
        cmp = build_comparison(root, ns, Path(tmp))
        bo.check_args_cap(_repeated(ns, cmp))
        untracked = list_untracked(root, cmp)
        cmp.fingerprint = compute_fingerprint(root, cmp, untracked)
        answer = bo.Answer.for_args(ns.max_bytes, _repeated(ns, cmp))
        answer.add([header_line(cmp)])
        answer.mark_base()
        stale = bo.Answer(ns.max_bytes, bo.STATUS_RESERVE)
        stale.add([header_line(cmp)])
        if ns.expect is not None and ns.expect != cmp.fingerprint:
            return stale.finish("stale", fields={"reason": "changed", "expected": ns.expect})
        rows = changed_rows(root, cmp, ns.paths, untracked)
        runner = run_overview if ns.verb == "overview" else run_patch
        text, code = runner(ns, root, cmp, rows, answer)
        after = compute_fingerprint(root, cmp, list_untracked(root, cmp)) if cmp.live else ""
        if cmp.live and after != cmp.fingerprint:
            return stale.finish("stale", fields={"reason": "changed-during-call"})
        return text, code


# ── command line ─────────────────────────────────────────────────────────────


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="git-context.py", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", dest="root_arg", default=None)
    common.add_argument("--max-bytes", type=int, default=bo.BUDGET_DEFAULT)
    diff = argparse.ArgumentParser(add_help=False, parents=[common])
    selector = diff.add_mutually_exclusive_group()
    selector.add_argument("--staged", action="store_true")
    selector.add_argument("--unstaged", action="store_true")
    selector.add_argument("--worktree", metavar="REV")
    selector.add_argument("--range", metavar="A..B")
    diff.add_argument("paths", nargs="*")
    diff.add_argument("--expect", metavar="FP")
    verbs = parser.add_subparsers(dest="verb", required=True)
    overview = verbs.add_parser("overview", parents=[diff])
    overview.add_argument("--skip", type=int, default=0)
    patch = verbs.add_parser("patch", parents=[diff])
    patch.add_argument("--context", type=int, default=CONTEXT_DEFAULT)
    patch.add_argument("--from", dest="start_arg", default="0:0", metavar="FILE:HUNK")
    show = verbs.add_parser("show", parents=[common])
    show.add_argument("rev")
    show.add_argument("target")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one verb; print its answer on stdout, or a usage error on stderr."""
    bo.reconfigure_streams()
    ns = _parser().parse_args(argv)
    try:
        bo.check_budget(ns.max_bytes)
        if ns.verb != "show":
            if ns.verb == "overview" and ns.skip < 0:
                raise bo.UsageError("--skip must not be negative")
            if ns.verb == "patch":
                match = re.fullmatch(r"(\d+):(\d+)", ns.start_arg)
                if match is None:
                    raise bo.UsageError("--from must be FILE:HUNK, two counts from 0")
                ns.start = (int(match[1]), int(match[2]))
            if ns.verb == "patch" and not 0 <= ns.context <= CONTEXT_MAX:
                raise bo.UsageError(f"--context must be between 0 and {CONTEXT_MAX}")
            if ns.expect is not None and not re.fullmatch(r"[0-9a-f]{16}", ns.expect):
                raise bo.UsageError("--expect must be 16 lowercase hex digits")
            for path in ns.paths:
                if bo.unsafe_path_argument(path):
                    raise bo.UsageError(f"invalid path: {path!r}")
        root = Path(ns.root_arg or ".").resolve()
        if not root.is_dir():
            raise bo.UsageError("--root must be a directory")
        try:
            preflight(root)
            root = rebase_to_top(root, ns)
            text, code = run_show(ns, root) if ns.verb == "show" else run_diff_verb(ns, root)
        except bo.NoGit:
            text, code = bo.Answer(ns.max_bytes, bo.STATUS_RESERVE).finish(
                "unavailable", fields={"reason": "git-failed"})
        except bo.GitUnavailable as exc:
            text, code = bo.Answer(ns.max_bytes, bo.STATUS_RESERVE).finish(
                "unavailable", fields={"reason": exc.reason})
            bo.report_cause("git-context", exc)
    except bo.UsageError as exc:
        print(f"git-context: {exc}", file=sys.stderr)
        return bo.EXIT_USAGE
    sys.stdout.write(text)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
