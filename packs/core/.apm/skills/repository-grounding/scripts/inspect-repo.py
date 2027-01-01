#!/usr/bin/env python3
"""Read exact line ranges, search text and list files under one output budget.

Usage:
    inspect-repo.py read RANGE... [--root R] [--max-bytes B]
    inspect-repo.py search (PATTERN | -e PATTERN) [SCOPE...] [--regex] [-i]
                    [--path GLOB]... [--context N] [--view matches|paths|counts]
                    [--skip K] [--max-files F] [--root R] [--max-bytes B]
    inspect-repo.py list [SCOPE...] [--path GLOB]... [--skip K] [--root R] [--max-bytes B]

A RANGE is PATH, PATH:N, PATH:N-M or PATH:N-; write PATH:1- for a file whose own
name ends in a colon and digits. Paths are repository-relative POSIX paths.

Every answer ends with ``# status=<status>``; when more exists, a preceding
``# next: <arguments>`` line, pasted after this script's path, returns the next
part. The whole answer, metadata included, is at most --max-bytes
(2048-200000, default 12000). Source lines print as ``<n>:<text>`` (context
``<n>-<text>``); ``~``/``=`` mark a line whose control or bidirectional
characters were escaped.

Exit codes: 0 complete, 1 no-match, 3 incomplete, 4 unavailable, 2 usage error.
Search and list read tracked and untracked non-ignored files through Git (with
system and global config switched off and no configured program able to run);
without Git, outside a work tree, or when the repository's own config includes
another file, they walk the tree and say ``basis=walk``.
Symbolic links are not followed and are reported as ``links=<n>``.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import stat
import sys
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

MAX_FILES_DEFAULT = 20_000
LIST_MAX_FILES = 200_000
CONTEXT_MAX = 20
_RANGE = re.compile(r"^(?P<path>.+?):(?P<first>\d+)(?:-(?P<last>\d*))?$")


# ── reading one file ─────────────────────────────────────────────────────────


def load_text(root: Path, rel: str) -> tuple[str | None, str | None]:
    """Return ``(text, None)`` or ``(None, reason)`` for one repository file."""
    if bo.unsafe_path_argument(rel):
        return None, "outside-root"
    target = root / rel
    try:
        info = os.lstat(target)
    except FileNotFoundError:
        return None, "missing"
    except OSError:
        return None, "unsafe-file"
    if not stat.S_ISREG(info.st_mode):
        return None, "unsafe-file"
    try:
        data = fs.read_confined_regular_file(root, target, max_bytes=bo.MAX_READ_BYTES)
    except fs.BoundExceeded:
        return None, "oversize"
    except (fs.UnsafeContentError, OSError):
        return None, "unsafe-file"
    if b"\0" in data:
        return None, "binary"
    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "not-utf8"


# ── read ─────────────────────────────────────────────────────────────────────


@dataclass
class Range:
    """One requested range; ``last`` None means to the end of the file."""

    path: str
    first: int
    last: int | None

    def spelled(self, first: int | None = None) -> str:
        """The range as an argument, optionally restarting at *first*."""
        start = self.first if first is None else first
        if first is None and self.first == 1 and self.last is None:
            return self.path if not _RANGE.match(self.path) else f"{self.path}:1-"
        tail = "" if self.last is None else str(self.last)
        return f"{self.path}:{start}-{tail}"


def parse_range(text: str) -> Range:
    """Parse PATH, PATH:N, PATH:N-M or PATH:N-."""
    match = _RANGE.match(text)
    if match is None:
        return Range(text, 1, None)
    first = int(match["first"])
    if match["last"] is None:
        last: int | None = first
    else:
        last = int(match["last"]) if match["last"] else None
    if first < 1 or (last is not None and last < first):
        raise bo.UsageError(f"invalid line range: {text}")
    return Range(match["path"], first, last)


def _common_options(ns: argparse.Namespace) -> list[str]:
    """Options every ``next`` repeats as the caller gave them."""
    return ["--root", ns.root_arg] if ns.root_arg is not None else []


def run_read(ns: argparse.Namespace, root: Path) -> tuple[str, int]:
    """Print each range's lines under one shared budget."""
    ranges = [parse_range(text) for text in ns.ranges]
    # Measured in the spelled form ``next`` repeats (PATH:N becomes PATH:N-N), so
    # the reserve always holds the continuation the script builds.
    repeated = ["read", *(r.spelled() for r in ranges), *_common_options(ns)]
    bo.check_args_cap(repeated)
    answer = bo.Answer.for_args(ns.max_bytes, repeated)
    unavailable = 0
    for index, wanted in enumerate(ranges):
        rest = [r.spelled() for r in ranges[index + 1:]]
        text, reason = load_text(root, wanted.path)
        label = bo.show_path(wanted.path)
        if text is not None:
            lines, crlf = bo.split_lines(text)
            total = len(lines)
            if total == 0 and wanted.first == 1:
                text, reason = None, None
                if not answer.add([f"@ {label} empty 0/0"]):
                    return _stop_read(ns, answer, [wanted.spelled(), *rest])
                continue
            if wanted.first > total:
                text, reason = None, "past-end"
        if text is None:
            unavailable += 1
            if not answer.add([f"@ {label} unavailable {reason}"]):
                return _stop_read(ns, answer, [wanted.spelled(), *rest])
            continue
        last = total if wanted.last is None else min(wanted.last, total)
        header = f"@ {label} {wanted.first}-{last}/{total}" + (f" crlf={crlf}" if crlf else "")
        result = bo.add_source_range(answer, header, label, lines, wanted.first, last)
        if result.next_line is None:
            continue
        if result.oversize is not None:
            line, size = result.oversize
            needed = bo.raised_budget(answer, size + len(header.encode()) + 1)
            if needed is not None:
                return _stop_read(ns, answer, [wanted.spelled(line), *rest],
                                  max_bytes=needed, reason="budget")
            after = [wanted.spelled(line + 1)] if line < last else []
            return _stop_read(ns, answer, [*after, *rest], reason="oversize")
        return _stop_read(ns, answer, [wanted.spelled(result.next_line), *rest])
    fields = {"shown": len(ranges) - unavailable, "total": len(ranges)}
    if unavailable == len(ranges):
        return answer.finish("unavailable", fields=fields)
    if unavailable:
        return answer.finish("incomplete", fields={"reason": "unavailable-range", **fields})
    return answer.finish("complete", fields=fields)


def _stop_read(
    ns: argparse.Namespace, answer: Any, remaining: list[str],
    *, max_bytes: int | None = None, reason: str = "budget",
) -> tuple[str, int]:
    """End a read early with a ``next`` naming every unshown range."""
    if not remaining:
        return answer.finish("incomplete", fields={"reason": reason})
    budget = ["--max-bytes", str(max_bytes or ns.max_bytes)]
    return answer.finish(
        "incomplete",
        next_args=["read", *remaining, *_common_options(ns), *budget],
        fields={"reason": reason},
    )


# ── candidates for search and list ───────────────────────────────────────────


class ScopeUnavailable(Exception):
    """A scope path the caller named cannot be used."""

    def __init__(self, path: str, reason: str) -> None:
        super().__init__(path)
        self.path = path
        self.reason = reason


@dataclass
class Candidates:
    """The files a search or list considers, and what was set aside."""

    paths: list[str]
    basis: str
    skipped: dict[str, int] = field(default_factory=dict)
    links: int = 0
    file_limit: bool = False


def glob_regex(pattern: str) -> re.Pattern[str]:
    """Translate a path glob: ``**`` crosses ``/``, ``*`` and ``?`` do not."""
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def _glob_match(globs: list[re.Pattern[str]], raw: list[str], rel: str) -> bool:
    """A glob without ``/`` matches the file name; one with ``/`` the whole path."""
    if not globs:
        return True
    name = rel.rsplit("/", 1)[-1]
    return any(g.match(rel if "/" in text else name) for g, text in zip(globs, raw, strict=True))


def _check_scopes(root: Path, scopes: list[str]) -> None:
    for scope in scopes:
        if scope == ".":
            continue
        if bo.unsafe_path_argument(scope):
            raise ScopeUnavailable(scope, "outside-root")
        try:
            info = os.lstat(root / scope)
        except FileNotFoundError as exc:
            raise ScopeUnavailable(scope, "missing") from exc
        except OSError as exc:
            raise ScopeUnavailable(scope, "unsafe-file") from exc
        if stat.S_ISLNK(info.st_mode):
            raise ScopeUnavailable(scope, "unsafe-file")
        if stat.S_ISDIR(info.st_mode):
            try:
                fs.validate_confined_directory(root, root / scope)
            except fs.UnsafeContentError as exc:
                raise ScopeUnavailable(scope, "unsafe-file") from exc


def _in_scope(rel: str, scopes: list[str]) -> bool:
    if not scopes or "." in scopes:
        return True
    return any(rel == s or rel.startswith(s.rstrip("/") + "/") for s in scopes)


def _read_file(base: Path, path: Path, cap: int) -> bytes:
    """The confined reader the shared config pre-read uses."""
    return bytes(fs.read_confined_regular_file(base, path, max_bytes=cap))


def _git_paths(root: Path, scopes: list[str]) -> list[bytes]:
    # Repository config is read from copies first: an include could block every
    # Git call in the root, so a repository that uses one is walked instead.
    git_dir, keys = bo.repository_config_keys(root, _read_file)
    if bo.has_include(keys):
        raise bo.NoGit("repository config includes another file")
    bo.require_git_floor(root)
    bo.require_work_tree(root)
    bo.require_same_git_dir(root, git_dir)
    done = bo.run_git(root, ["ls-files", "-z", "--cached", "--others", "--exclude-standard",
                             "--", *(scopes or ["."])])
    return [p for p in done.stdout.split(b"\0") if p]


def _walk_paths(root: Path) -> list[bytes]:
    out: list[bytes] = []
    for directory, dirnames, filenames in os.walk(root):
        base = Path(directory)
        dirnames[:] = sorted(d for d in dirnames
                             if d != ".git" and not (base / d).is_symlink())
        for name in sorted(filenames):
            out.append(os.fsencode((base / name).relative_to(root).as_posix()))
    return out


def collect(root: Path, scopes: list[str], globs: list[str], max_files: int) -> Candidates:
    """Tracked and untracked non-ignored files, or a walk without Git."""
    _check_scopes(root, scopes)
    try:
        raw, basis = _git_paths(root, scopes), "git"
    except bo.NoGit:
        raw, basis = _walk_paths(root), "walk"
    compiled = [glob_regex(g) for g in globs]
    found = Candidates([], basis)
    seen: set[bytes] = set()
    for item in raw:
        if item in seen:
            continue
        seen.add(item)
        try:
            rel = item.decode("utf-8")
        except UnicodeDecodeError:
            found.skipped["unsafe-name"] = found.skipped.get("unsafe-name", 0) + 1
            continue
        if not _in_scope(rel, scopes) or not _glob_match(compiled, globs, rel):
            continue
        if bo.has_escaped(rel):
            found.skipped["unsafe-name"] = found.skipped.get("unsafe-name", 0) + 1
            continue
        try:
            info = os.lstat(root / rel)
        except FileNotFoundError:
            continue  # tracked but deleted from the work tree: no content to read
        except OSError:
            found.skipped["unreadable"] = found.skipped.get("unreadable", 0) + 1
            continue
        if stat.S_ISLNK(info.st_mode):
            found.links += 1
            continue
        if stat.S_ISDIR(info.st_mode):
            continue  # a submodule or nested repository: not a file
        if len(found.paths) >= max_files:
            found.file_limit = True
            break
        found.paths.append(rel)
    found.paths.sort()
    return found


def _candidate_fields(found: Candidates) -> dict[str, object]:
    fields: dict[str, object] = {}
    if found.skipped:
        fields["skipped"] = ",".join(f"{k}:{v}" for k, v in sorted(found.skipped.items()))
    if found.links:
        fields["links"] = found.links
    if found.file_limit:
        fields["file-limit"] = "reached"
    if found.basis == "walk":
        fields["basis"] = "walk"
    return fields


def _incomplete_inputs(found: Candidates) -> str | None:
    if found.file_limit:
        return "file-limit"
    if found.skipped:
        return "skipped"
    return None


# ── search ───────────────────────────────────────────────────────────────────


@dataclass
class Group:
    """One file's merged run of matches and context lines."""

    path: str
    rows: list[str]
    first_line: int
    matches: int


def _groups(path: str, lines: list[str], hits: list[int], context: int) -> list[Group]:
    out: list[Group] = []
    start = end = -1
    matched: list[int] = []

    def close() -> None:
        wanted = set(matched)
        rows = [bo.source_line(n + 1, lines[n], context=n not in wanted)
                for n in range(start, end + 1)]
        out.append(Group(path, rows, start + 1, len(matched)))

    for hit in hits:
        low, high = max(0, hit - context), min(len(lines) - 1, hit + context)
        if matched and low <= end + 1:
            end = max(end, high)
            matched.append(hit)
            continue
        if matched:
            close()
        start, end, matched = low, high, [hit]
    if matched:
        close()
    return out


def _search_repeated(ns: argparse.Namespace) -> list[str]:
    args = ["search", "-e", ns.pattern, *ns.scopes]
    if ns.regex:
        args.append("--regex")
    if ns.ignore_case:
        args.append("-i")
    for glob in ns.path:
        args += ["--path", glob]
    if ns.context:
        args += ["--context", str(ns.context)]
    if ns.view != "matches":
        args += ["--view", ns.view]
    if ns.max_files != MAX_FILES_DEFAULT:
        args += ["--max-files", str(ns.max_files)]
    return args + _common_options(ns)


def run_search(ns: argparse.Namespace, root: Path) -> tuple[str, int]:
    """Search candidates and print one page of the chosen view."""
    if ns.pattern is None:
        raise bo.UsageError("search needs a PATTERN or -e PATTERN")
    if not 0 <= ns.context <= CONTEXT_MAX:
        raise bo.UsageError(f"--context must be between 0 and {CONTEXT_MAX}")
    repeated = _search_repeated(ns)
    bo.check_args_cap(repeated)
    if ns.regex:
        try:
            matcher = re.compile(ns.pattern, re.IGNORECASE if ns.ignore_case else 0)
        except re.error as exc:
            raise bo.UsageError(f"invalid regular expression: {exc}") from exc

        def hit(line: str) -> bool:
            return matcher.search(line) is not None
    else:
        needle = ns.pattern.casefold() if ns.ignore_case else ns.pattern

        def hit(line: str) -> bool:
            return needle in (line.casefold() if ns.ignore_case else line)

    answer = bo.Answer.for_args(ns.max_bytes, repeated)
    found = collect(root, ns.scopes, ns.path, ns.max_files)
    # Each unit: rows without the file header, path, match count, oversize anchor.
    units: list[tuple[list[str], str, int, str]] = []
    total_matches = 0
    matched_files = 0
    for rel in found.paths:
        text, reason = load_text(root, rel)
        if text is None:
            key = "unreadable" if reason in ("missing", "unsafe-file") else reason or "unreadable"
            found.skipped[key] = found.skipped.get(key, 0) + 1
            continue
        lines, _ = bo.split_lines(text)
        hits = [n for n, line in enumerate(lines) if hit(line)]
        if not hits:
            continue
        matched_files += 1
        total_matches += len(hits)
        label = bo.show_path(rel)
        if ns.view == "paths":
            units.append(([label], rel, len(hits), label))
        elif ns.view == "counts":
            units.append(([f"{len(hits)} {label}"], rel, len(hits), label))
        else:
            for group in _groups(rel, lines, hits, ns.context):
                units.append((group.rows, rel, group.matches, f"{label}:{group.first_line}"))
    fields = _candidate_fields(found)
    total = matched_files if ns.view == "paths" else total_matches
    return _page(ns, answer, units, total, fields, repeated, _incomplete_inputs(found),
                 empty_status="no-match", grouped=ns.view == "matches")


def _page(
    ns: argparse.Namespace, answer: Any,
    units: list[tuple[list[str], str, int, str]], total: int, fields: dict[str, object],
    repeated: list[str], input_gap: str | None, *, empty_status: str, grouped: bool,
) -> tuple[str, int]:
    """Print units from ``--skip`` onward, whole units only, then the trailer."""
    shown = 0
    last_path = None
    index = ns.skip
    while index < len(units):
        rows, path, count, anchor = units[index]
        lead = []
        if grouped:
            lead = ["--"] if path == last_path else [f"@ {bo.show_path(path)}"]
        block = lead + rows
        if answer.add(block):
            shown += count
            last_path = path
            index += 1
            continue
        stop = dict(fields, shown=shown, total=total)
        size = answer.block_size(block)
        if size > answer.capacity() or answer.used == answer.base:
            marker = [f"@ {anchor} oversize bytes={size}"]
            named = answer.add(marker)
            needed = bo.raised_budget(answer, size)
            if needed is None and not named:
                # A unit is passed over only on a page that names it: resume at
                # it on an empty page, with room for the name when needed.
                needed = (ns.max_bytes if answer.used > answer.base
                          else bo.raised_budget(answer, answer.block_size(marker)))
                if needed is None:
                    return answer.finish("incomplete", fields={"reason": "oversize", **stop})
            if needed is not None:
                return answer.finish("incomplete", fields={"reason": "budget", **stop},
                                     next_args=[*repeated, "--skip", str(index),
                                                "--max-bytes", str(needed)])
            index += 1
            if index >= len(units):
                return answer.finish("incomplete", fields={"reason": "oversize", **stop})
            return answer.finish("incomplete", fields={"reason": "oversize", **stop},
                                 next_args=[*repeated, "--skip", str(index),
                                            "--max-bytes", str(ns.max_bytes)])
        return answer.finish("incomplete", fields={"reason": "budget", **stop},
                             next_args=[*repeated, "--skip", str(index),
                                        "--max-bytes", str(ns.max_bytes)])
    done = dict(fields, shown=shown, total=total)
    if input_gap:
        return answer.finish("incomplete", fields={"reason": input_gap, **done})
    if not units:
        return answer.finish(empty_status, fields=done)
    return answer.finish("complete", fields=done)


# ── list ─────────────────────────────────────────────────────────────────────


def run_list(ns: argparse.Namespace, root: Path) -> tuple[str, int]:
    """Print candidate paths, one per line."""
    repeated = ["list", *ns.scopes]
    for glob in ns.path:
        repeated += ["--path", glob]
    repeated += _common_options(ns)
    bo.check_args_cap(repeated)
    answer = bo.Answer.for_args(ns.max_bytes, repeated)
    found = collect(root, ns.scopes, ns.path, LIST_MAX_FILES)
    units = [([bo.show_path(p)], p, 1, bo.show_path(p)) for p in found.paths]
    return _page(ns, answer, units, len(units), _candidate_fields(found), repeated,
                 _incomplete_inputs(found), empty_status="complete", grouped=False)


# ── entry point ──────────────────────────────────────────────────────────────


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="inspect-repo.py", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", dest="root_arg", default=None)
    common.add_argument("--max-bytes", type=int, default=bo.BUDGET_DEFAULT)
    verbs = parser.add_subparsers(dest="verb", required=True)
    read = verbs.add_parser("read", parents=[common])
    read.add_argument("ranges", nargs="+")
    search = verbs.add_parser("search", parents=[common])
    search.add_argument("positional", nargs="*")
    search.add_argument("-e", "--pattern", dest="pattern_option")
    search.add_argument("--regex", action="store_true")
    search.add_argument("-i", "--ignore-case", action="store_true")
    search.add_argument("--path", action="append", default=[])
    search.add_argument("--context", type=int, default=0)
    search.add_argument("--view", choices=("matches", "paths", "counts"), default="matches")
    search.add_argument("--skip", type=int, default=0)
    search.add_argument("--max-files", type=int, default=MAX_FILES_DEFAULT)
    listing = verbs.add_parser("list", parents=[common])
    listing.add_argument("scopes", nargs="*")
    listing.add_argument("--path", action="append", default=[])
    listing.add_argument("--skip", type=int, default=0)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one verb; print its answer on stdout, or a usage error on stderr."""
    bo.reconfigure_streams()
    ns = _parser().parse_args(argv)
    try:
        bo.check_budget(ns.max_bytes)
        if getattr(ns, "skip", 0) < 0:
            raise bo.UsageError("--skip must not be negative")
        if ns.verb == "search":
            if ns.pattern_option is not None:
                ns.pattern, ns.scopes = ns.pattern_option, list(ns.positional)
            elif ns.positional:
                ns.pattern, ns.scopes = ns.positional[0], list(ns.positional[1:])
            else:
                ns.pattern, ns.scopes = None, []
            if ns.max_files < 1:
                raise bo.UsageError("--max-files must be positive")
        root = Path(ns.root_arg or ".").resolve()
        if not root.is_dir():
            raise bo.UsageError("--root must be a directory")
        runner = {"read": run_read, "search": run_search, "list": run_list}[ns.verb]
        try:
            text, code = runner(ns, root)
        except ScopeUnavailable as exc:
            answer = bo.Answer(ns.max_bytes, bo.STATUS_RESERVE)
            answer.add([f"@ {bo.show_path(exc.path)} unavailable {exc.reason}"])
            text, code = answer.finish("unavailable", fields={"reason": exc.reason})
        except bo.GitUnavailable as exc:
            answer = bo.Answer(ns.max_bytes, bo.STATUS_RESERVE)
            text, code = answer.finish("unavailable", fields={"reason": exc.reason})
            bo.report_cause("inspect-repo", exc)
    except bo.UsageError as exc:
        print(f"inspect-repo: {exc}", file=sys.stderr)
        return bo.EXIT_USAGE
    sys.stdout.write(text)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
