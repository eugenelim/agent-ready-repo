"""_supervisor_attempt — the manifest, the open-attempt check, and residue.

Issuing a worker request (``implement-task``, ``write-stub``, ``review-role``, ``review-batch``,
or ``assess-finding``) records a manifest in the supervisor store, under the
pinned Git directory: the size and sha256 of every trusted file (the spec, the
plan, the records the spec cites, and the installed skill directory) and of
every Git control state file, except that a ``config`` or ``config.worktree`` entry
records the config fingerprint (the file with its canonical branch-tracking blocks
and ``gh-resolved`` lines removed) in place of the raw size and sha256. While that
issuance is open, every ``next``, ``report``, and ``start`` first compares the working
tree with the manifest and with ``HEAD``, before any derivation and before any write. A difference
refuses the attempt: the store keeps a refusal record, and ``next`` answers
``attempt-residue`` until the named paths are restored and ``next`` clears it.

An issuance is open until it is refused, superseded by a different request, or
reported. ``report`` records the report in the store once the result is
committed, so a rebase never reopens a reported attempt. A moved ``HEAD`` is
accepted only when every commit after the manifest's is in the store's list of
commits the supervisor made; a trailer alone never counts.

A ``run-gates`` or ``regenerate`` request is issued under a manifest too, and
supervisor-launched repository code (a red proof) runs under one, so a write to a
trusted file by launched code is refused before any commit. A ``regenerate``
request's manifest leaves out the installed skill.

A ``write-stub`` result refused as not red closes its attempt, and the store
records that a human's confirmation of the next trusted-file change is owed.
That record lives beside the issuance marks, so deleting the local journal,
``run.json``, or the security log neither reopens the closure nor clears the
confirmation.

The store also holds the pinned digests of the installed supervisor files. The
admitted ``start`` records them once; every other entry point compares against
them, and an open ``regenerate`` request also accepts the digests of the pack
source at ``HEAD``, which the supervisor re-pins when it admits the result.

The one exception is ``status`` on a run whose store directory is absent from the
checkout: it has no pins to compare, so it answers from the committed records and
reports ``verification`` ``committed-records-only``, writing nothing. A store
directory that exists without pins still refuses.

Standard library only. Python 3.11+.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
import threading
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
# The installed skill directory the supervisor runs from; a test points it at a copy.
SKILL_DIR = _SCRIPTS_DIR.parent


def _supervisor(filename: str) -> ModuleType:
    """Load a supervisor module once per process, shared by every supervisor module.

    Registered under a name unique to this scripts directory, so two installed
    copies of the skill never share an instance.
    """
    tag = hashlib.sha256(str(_SCRIPTS_DIR).encode("utf-8")).hexdigest()[:12]
    alias = f"_work_supervisor_{tag}_" + filename.removesuffix(".py").strip("_").replace("-", "_")
    module = sys.modules.get(alias)
    if module is not None:
        return module
    path = _SCRIPTS_DIR / filename
    if not stat.S_ISREG(os.lstat(path).st_mode):
        raise ImportError(f"{path.name} is not a regular file")
    spec = importlib.util.spec_from_file_location(alias, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.modules[alias] = module
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(alias, None)
        raise
    finally:
        sys.dont_write_bytecode = previous
    return module


_commit = _supervisor("_supervisor_commit.py")
sibling = _commit.sibling
ensure_directory = _commit.ensure_directory
SupervisorGitError = _commit.SupervisorGitError

__all__ = [
    "ATTEMPT_KINDS",
    "Attempts",
    "Issuance",
    "SOURCE_REL",
    "WORKER_KINDS",
    "differences",
    "regenerate_request_id",
]

WORKER_KINDS = frozenset(
    {"implement-task", "write-stub", "review-role", "review-batch", "assess-finding"}
)
# Requests whose result the controller reports after running repository code,
# regenerating the installed skill, or running a launcher's attempt; each is issued under a
# manifest.
ATTEMPT_KINDS = WORKER_KINDS | {"run-gates", "regenerate", "run-concurrent"}
SOURCE_REL = "packs/core/.apm/skills/work-loop"
PINS_FILE = "pins.json"
REGENERATE_FILE = "regenerate.json"
RECOVERY_FILE = "recovery.json"
ORPHAN_FILE = "orphan"
ADMITTED_FILE = "admitted-skill.json"
BASELINE_FILE = "working-baseline.json"
_POLICY_FILES = ("supervisor-policy.json", "review-rules.json")
_HEX_RE = re.compile(r"[0-9a-f]{64}")
_MAX_PIN_BYTES = 1024 * 1024
_SCHEMA_VERSION = 1
_RUN_ID_RE = re.compile(r"run-[0-9a-f]{16}")
_SHA_RE = re.compile(r"[0-9a-f]{40,64}")
_FILE_RE = re.compile(r"(\d{6})(\.json|\.refused\.json|\.cleared|\.superseded|\.reported|\.stale)")
_SYMREF_RE = re.compile(r"ref: (refs/[\x21-\x7e]+)\s*")
_MAX_ENTRIES = 50_000
_MAX_FILE_BYTES = 64 * 1024 * 1024
_MAX_RECORD_BYTES = 16 * 1024 * 1024
_MAX_SMALL_BYTES = 64 * 1024
# The ref reader's bound for ``packed-refs``; a held-ref scan must not read less than it does.
_MAX_PACKED_REFS_BYTES = _commit._MAX_DELIVERY_BYTES
_NAMED_PATHS = 20
_PRUNED = "__pycache__"
_HELD_LABELS = ("held:", "held-ref:")
_STORE_ROOT = "agentbundle-supervisor"


def _unverifiable(code: str, detail: str) -> SupervisorGitError:
    """A check that could not be made: it refuses, and the entry point logs a security event."""
    return SupervisorGitError(code, detail, unverifiable=True)


def _refusal(code: str, detail: str) -> Exception:
    """A ``Refusal``, loaded when needed because admission imports this module."""
    return _supervisor("_supervisor_admission.py").Refusal(code, "controller", detail)


_FILE_MODES = ("100644", "100755")

# Where the self-host command projects a skill, one directory per adapter: the ``skill``
# primitive's ``target-path`` values in ``contracts/adapter.toml`` (``.claude/skills/``,
# ``.agents/skills/``, ``.kiro/skills/``) and the Copilot ``.github/skills/`` allowed prefix.
# A copy is valid only at one of these homes, under the running skill's own directory name.
_SKILL_HOMES = (".claude/skills/", ".agents/skills/", ".kiro/skills/", ".github/skills/")


@dataclass(frozen=True)
class RegeneratePlan:
    """What a ``regenerate`` step stages: path to ``(mode, object id)``, ``None`` removing."""

    entries: dict[str, tuple[str, str] | None]
    digest: str
    head: dict[str, tuple[str, str]]

    def verify(self, git: Any, tree: str) -> None:
        """Refuse unless *tree* is ``HEAD``'s with exactly these entries changed."""
        expected = dict(self.head)
        for path, entry in self.entries.items():
            if entry is None:
                expected.pop(path, None)
            else:
                expected[path] = entry
        if git.tree_modes(tree) != expected:
            raise _refusal(
                "supervisor-changed", "the regenerate step's tree differs from the pack source"
            )


def _json(record: dict[str, Any]) -> bytes:
    return json.dumps(record, sort_keys=True, separators=(",", ":")).encode()


def regenerate_request_id(source: dict[str, str]) -> str:
    """The id of the ``regenerate`` request for a pack source with these digests."""
    return "regenerate:" + hashlib.sha256(_json(source)).hexdigest()[:24]


def _digest(data: bytes) -> str:
    return f"{len(data)}:{hashlib.sha256(data).hexdigest()}"


_CONFIG_VIEW = "config-view:"
_TRACKING_VALUE = rb'[^"\\;#\x00-\x1f\x7f]*'
_BRANCH_HEADER = re.compile(rb'\[branch "[^"\\\x00-\x1f\x7f]+"\]\n')
_REMOTE_HEADER = re.compile(rb'\[remote "[^"\\\x00-\x1f\x7f]+"\]\n')
_BRANCH_KEY = re.compile(
    rb"\t(?:remote|merge|pushremote|rebase|description) = " + _TRACKING_VALUE + rb"\n"
)
_GH_RESOLVED = re.compile(rb"\tgh-resolved = " + _TRACKING_VALUE + rb"\n")
_MEMBER_LINE = re.compile(rb"\t[a-z]")
_RAW_ENTRY = re.compile(r"\d+:[0-9a-f]{64}")
_DERIVED_GIT_ENTRIES = frozenset({"git:info/refs", "common:info/refs"})


def _strip_tracking_blocks(data: bytes) -> bytes:
    """*data* with each canonical branch-tracking block and ``gh-resolved`` line removed.

    Only exact Git-written shapes in a strippable file go; every other byte stays,
    so a shape Git reads differently from this line pattern keeps its effect on the
    digest. A strippable file ends in a newline, holds no ``\\r``, and has no line
    ending in a backslash, because Git joins such lines and a canonical-looking line
    after one is part of a value. Pure: no I/O.
    """
    if not data.endswith(b"\n") or b"\r" in data or b"\\\n" in data:
        return data
    lines = data.splitlines(keepends=True)
    drop: set[int] = set()
    # True while the lines since the last non-member line (one not starting with a
    # tab and a lower-case letter) follow a ``[remote "<name>"]`` header: one forward
    # pass, so a long run of members is not walked again for each line in it.
    in_remote = False
    i = 0
    while i < len(lines):
        line = lines[i]
        if _BRANCH_HEADER.fullmatch(line):
            end = i + 1
            while end < len(lines) and _BRANCH_KEY.fullmatch(lines[end]):
                end += 1
            if end > i + 1 and (end == len(lines) or lines[end].startswith(b"[")):
                drop.update(range(i, end))
                i = end
                continue
        if _MEMBER_LINE.match(line):
            if in_remote and _GH_RESOLVED.fullmatch(line):
                drop.add(i)
        else:
            in_remote = bool(_REMOTE_HEADER.fullmatch(line))
        i += 1
    return b"".join(line for n, line in enumerate(lines) if n not in drop)


def differences(old: dict[str, str], new: dict[str, str]) -> list[str]:
    """Labels whose entry was added, removed, or changed, sorted."""
    return sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))


def _named(paths: Iterable[str]) -> str:
    """Printable, bounded path names for a refusal message."""
    clean = sorted({re.sub(r"[^\x20-\x7e]", "?", p)[:200] for p in paths})
    shown = ", ".join(clean[:_NAMED_PATHS])
    return shown + (f", and {len(clean) - _NAMED_PATHS} more" if len(clean) > _NAMED_PATHS else "")


@dataclass(frozen=True)
class Issuance:
    """One recorded issuance of a worker request and its manifest."""

    seq: int
    run_id: str
    request_id: str
    kind: str
    head: str
    head_ref: str | None
    trusted: dict[str, str]
    git: dict[str, str]
    marks: frozenset[str]
    store: Path

    @property
    def refused(self) -> bool:
        return ".refused.json" in self.marks

    @property
    def cleared(self) -> bool:
        return ".cleared" in self.marks

    @property
    def superseded(self) -> bool:
        return ".superseded" in self.marks

    @property
    def reported(self) -> bool:
        return ".reported" in self.marks

    @property
    def stale(self) -> bool:
        """A supervisor step landed after the issuance: its source commit is old."""
        return ".stale" in self.marks


class Attempts:
    """The attempt checks for one workspace; ``Workspace`` builds one and wires its Git helper."""

    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.open: Issuance | None = None
        self._manifest: Issuance | None = None
        # Set on the thread running ``guard``: its own Git calls refresh the manifest and are
        # not held to the one being replaced. Every other thread stays checked throughout.
        self._guarding = threading.local()
        # The digests of the installed supervisor files, hashed before any sibling
        # loaded; ``None`` when a caller drives the modules without the entry point.
        self.installed: dict[str, str] | None = None
        # The run ids whose pins the entry point matched before any sibling loaded, and
        # what ``status`` reports: ``pinned`` only when the committed run is among them.
        self.pre_import_matched: set[str] = set()
        self.verification: str = "committed-records-only"
        ws.git.hardened.control_check = self._control_check

    # ── reading files ───────────────────────────────────────────────────────

    @staticmethod
    def _entry(base: Path, path: Path, *, config: bool = False) -> str | None:
        """The digest of one file under *base*, ``None`` when it is absent.

        A regular *config* file read in full gives its config fingerprint, from the
        bytes of that one read; a link, special, or oversized file keeps its value.
        """
        fs = sibling("_file_safety.py")
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise _unverifiable(
                "denied-attempt-unreadable", f"{path.name} cannot be read"
            ) from exc
        if stat.S_ISLNK(info.st_mode):
            return "link:" + hashlib.sha256(os.fsencode(path.readlink())).hexdigest()
        if not stat.S_ISREG(info.st_mode):
            return "special"
        try:
            data = bytes(fs.read_confined_regular_file(base, path, max_bytes=_MAX_FILE_BYTES))
            if config:
                return _CONFIG_VIEW + _digest(_strip_tracking_blocks(data))
            return _digest(data)
        except FileNotFoundError:
            return None
        except fs.UnsafeContentError:
            return "unsafe"
        except OSError as exc:
            raise _unverifiable(
                "denied-attempt-unreadable", f"{path.name} cannot be read"
            ) from exc

    def _walk(self, base: Path, prefix: str) -> dict[str, str]:
        """Every entry under *base*, labelled ``prefix + path``; ``__pycache__`` is skipped."""
        found: dict[str, str] = {}
        pending = [base]
        while pending:
            current = pending.pop()
            try:
                entries = sorted(os.scandir(current), key=lambda e: e.name)
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise _unverifiable(
                    "denied-attempt-unreadable", f"{current.name} cannot be listed"
                ) from exc
            for entry in entries:
                path = Path(entry.path)
                if entry.name == _PRUNED and entry.is_dir(follow_symlinks=False):
                    continue
                if entry.is_dir(follow_symlinks=False):
                    pending.append(path)
                    continue
                digest = self._entry(base, path)
                if digest is not None:
                    found[prefix + path.relative_to(base).as_posix()] = digest
                if len(found) > _MAX_ENTRIES:
                    raise _unverifiable(
                        "denied-attempt-too-large", f"{base.name} holds too many files"
                    )
        return found

    def _text(self, directory: Path, rel: str) -> str | None:
        """A short Git control file's text, ``None`` when it is absent or not a plain file."""
        fs = sibling("_file_safety.py")
        path = directory / rel
        try:
            if not stat.S_ISREG(os.lstat(path).st_mode):
                return None
            data = fs.read_confined_regular_file(directory, path, max_bytes=_MAX_SMALL_BYTES)
        except (FileNotFoundError, fs.UnsafeContentError):
            return None
        except OSError as exc:
            raise _unverifiable("denied-attempt-unreadable", f"{rel} cannot be read") from exc
        return bytes(data).decode("utf-8", "replace")

    # ── the state the manifest records ──────────────────────────────────────

    def _directories(self) -> list[tuple[str, Path]]:
        pins = self.ws.git.hardened.pins
        dirs = [("git", pins.git_dir)]
        if pins.common_dir != pins.git_dir:
            dirs.append(("common", pins.common_dir))
        return dirs

    def git_state(self, recorded: dict[str, str] | None = None) -> dict[str, str]:
        """Git control state by direct file reads; the refs ``HEAD`` names are not part of it.

        A config entry is computed in the form *recorded* holds for it: a raw-file
        fingerprint (``<size>:<sha256hex>``, as a release without the config
        fingerprint wrote) is compared against the raw file, anything else against
        the config fingerprint. Link, special, and unsafe values come out the same
        in either form. With no *recorded* manifest every config entry is a config
        fingerprint. Derived ``info/refs`` advertisements in either Git directory
        are excluded; all other ``info/`` entries remain pinned.
        """
        pins = self.ws.git.hardened.pins
        state: dict[str, str] = {}
        dot_git = pins.root / ".git"
        if not Path(dot_git).is_dir() or Path(dot_git).is_symlink():
            digest = self._entry(pins.root, dot_git)
            if digest is not None:
                state[".git"] = digest
        for label, directory in self._directories():
            for rel in ("config", "config.worktree", "commondir", "objects/info/alternates"):
                is_config = rel in ("config", "config.worktree")
                if is_config and recorded is not None:
                    is_config = not _RAW_ENTRY.fullmatch(recorded.get(f"{label}:{rel}", ""))
                digest = self._entry(directory, directory / rel, config=is_config)
                if digest is not None:
                    state[f"{label}:{rel}"] = digest
            for rel in ("info", "hooks", "refs/replace"):
                state.update(self._walk(directory / rel, f"{label}:{rel}/"))
            packed = self._text(directory, "packed-refs")
            if packed is not None:
                lines = [ln for ln in packed.splitlines() if " refs/replace/" in ln]
                if lines:
                    state[f"{label}:packed-refs/replace"] = _digest("\n".join(lines).encode())
            else:
                # ``_text`` also answers ``None`` for a link, special, or oversized file,
                # which would hide a replace ref; record what is there so a change shows.
                unreadable = self._entry(directory, directory / "packed-refs")
                if unreadable is not None:
                    state[f"{label}:packed-refs"] = unreadable
        return {key: value for key, value in state.items() if key not in _DERIVED_GIT_ENTRIES}

    def product_ref_problems(self, run_id: str) -> list[str]:
        """Labels naming this run's product ref when it is not at its recorded value.

        Direct file reads, no Git call. A run with no recorded product ref has none to
        check. The supervisor's own move is accepted: the thread that makes it records the
        new value before its next Git call, and every other thread reads the ref and its
        record under the lock that move holds until the record is written.
        """
        git = self.ws.git
        with git.landing:
            record = git.product_record(run_id)
            if record is None:
                return []
            kind, value, trusted = git.product_ref_view(record)
        if trusted:
            return []
        shown = f"commit {value}" if kind == "commit" else kind
        restore = git.restore_command(record.name, kind, record.recorded)
        return [f"{record.name} is {shown}; restore it with: {restore}"]

    def mark_stale_if_landed(self) -> None:
        """Mark the open attempt stale after a conflict that a supervisor step caused.

        When the product ref still sits at a value the run recorded, the attempt's
        source commit is merely old. The issuance stays open, so the guard keeps
        comparing the worker's files with its manifest, but no result is admitted
        against it: ``next`` re-issues the request from a new source commit once the
        guard passes. A ref the worker moved is left to the guard as residue.
        """
        issuance = self.open
        if issuance is not None and not self.product_ref_problems(issuance.run_id):
            self._mark(issuance, ".stale")

    def require_open_issuance(self, request: dict[str, Any]) -> None:
        """Refuse a result for an attempt kind unless its issuance is open, current, and passed.

        The guard has already compared the open issuance with the working tree, so a
        result is admitted only against a manifest that was just checked.
        """
        issuance = self.open
        if (
            issuance is None
            or issuance.request_id != request["request_id"]
            or issuance.kind != request["kind"]
        ):
            raise _refusal(
                "not-current-attempt",
                "no issuance is open for this request; run next to issue it, then report",
            )
        if issuance.stale:
            raise _refusal(
                "not-current-attempt",
                "a step landed since this request was issued; run next to issue it again",
            )

    def has_open_issuance(self) -> bool:
        """Whether any issuance of this spec is open, read without comparing or writing."""
        return any(
            not (i.superseded or i.reported or (i.refused and i.cleared)) for i in self._latest()
        )

    def source_commit(self, request_id: str) -> str | None:
        """The commit the open attempt for *request_id* was issued against, if one is open."""
        issuance = self.open
        if issuance is not None and issuance.request_id == request_id:
            return issuance.head
        return None

    def head_state(self) -> tuple[str | None, str]:
        """``HEAD``'s symbolic ref (``None`` when detached) and the commit it resolves to."""
        pins = self.ws.git.hardened.pins
        text = self._text(pins.git_dir, "HEAD")
        if text is None:
            raise _unverifiable("denied-git-control-state", "HEAD cannot be read")
        match = _SYMREF_RE.fullmatch(text)
        if match is None:
            sha = text.strip()
            if not _SHA_RE.fullmatch(sha):
                raise _unverifiable("denied-git-control-state", "HEAD is not a ref or a commit id")
            return None, sha
        ref = match.group(1)
        if ".." in ref.split("/"):
            raise _unverifiable("denied-git-control-state", "HEAD names a malformed ref")
        directories = [pins.git_dir, *({pins.common_dir} - {pins.git_dir})]
        for directory in directories:
            loose = self._text(directory, ref)
            if loose is not None and _SHA_RE.fullmatch(loose.strip()):
                return ref, loose.strip()
        for directory in reversed(directories):
            for line in (self._text(directory, "packed-refs") or "").splitlines():
                sha, _, name = line.partition(" ")
                if name == ref and _SHA_RE.fullmatch(sha):
                    return ref, sha
        raise _unverifiable("denied-git-control-state", "the branch HEAD names cannot be read")

    def trusted_paths(self, state: Any) -> list[str]:
        """The spec, the plan, and every cited record, repository-relative."""
        rel = self.ws.spec_rel
        return [f"{rel}/spec.md", f"{rel}/plan.md", *state.cited_paths]

    def _trusted_state(self, paths: Iterable[str], *, skill: bool = True) -> dict[str, str]:
        found: dict[str, str] = {}
        for rel in paths:
            try:
                content = self.ws.git.read_working(rel)
            except SupervisorGitError as exc:
                if exc.code != "denied-unsafe-path":
                    raise
                found[rel] = "unsafe"
                continue
            if content is not None:
                found[rel] = _digest(content)
        if skill:
            found.update(self._walk(Path(SKILL_DIR), "skill:"))
        return found

    # ── the supervisor store ────────────────────────────────────────────────

    def _store_dir(self, run_id: str) -> Path:
        return self.ws.git.hardened.pins.git_dir / self.ws.git._store_rel(run_id)

    def _write(self, run_id: str, name: str, data: bytes) -> None:
        """Create *name* under the run's ``attempts/`` directory; an existing one stays."""
        cm = sibling("_confined_mutation.py")
        git_dir = self.ws.git.hardened.pins.git_dir
        rel = self.ws.git._store_rel(run_id)
        self.ws.git.ensure_store(run_id)
        ensure_directory(git_dir, f"{rel}/attempts")
        store = git_dir / rel
        try:
            cm.confined_create(store, store / "attempts" / name, data)
        except cm.MutationDenied as exc:
            if exc.denial_code != "denied-already-exists":
                raise _unverifiable(
                    "denied-attempt-store", "the attempt record cannot be written"
                ) from exc

    def _put(self, run_id: str, name: str, data: bytes, *, replace: bool = False) -> None:
        """Write *name* in the run's store; an existing file stays unless *replace*."""
        cm = sibling("_confined_mutation.py")
        store = self.ws.git.ensure_store(run_id)
        try:
            if replace:
                cm.confined_atomic_replace(store, store / name, data)
            else:
                cm.confined_create(store, store / name, data)
        except cm.MutationDenied as exc:
            if replace or exc.denial_code != "denied-already-exists":
                raise _unverifiable(
                    "denied-attempt-store", f"{name} cannot be written to the store"
                ) from exc

    def _load(self, run_id: str, store: Path) -> Issuance | None:
        """The run's latest issuance for this spec, with its marks."""
        fs = sibling("_file_safety.py")
        attempts = store / "attempts"
        if not os.path.lexists(attempts):
            return None
        try:
            files = fs.list_confined_regular_files(store, attempts, max_files=_MAX_ENTRIES)
        except (fs.UnsafeContentError, OSError) as exc:
            raise _unverifiable(
                "denied-attempt-record", "the attempt store cannot be listed"
            ) from exc
        marks: dict[int, set[str]] = {}
        for path in files:
            match = _FILE_RE.fullmatch(path.name)
            if match:
                marks.setdefault(int(match.group(1)), set()).add(match.group(2))
        recorded = sorted(seq for seq, kinds in marks.items() if ".json" in kinds)
        if not recorded:
            return None
        seq = recorded[-1]
        path = attempts / f"{seq:06d}.json"
        try:
            record = json.loads(
                bytes(fs.read_confined_regular_file(store, path, max_bytes=_MAX_RECORD_BYTES))
            )
        except (ValueError, fs.UnsafeContentError, OSError) as exc:
            raise _unverifiable(
                "denied-attempt-record", "the attempt record is unreadable"
            ) from exc
        if not self._valid(record, run_id):
            raise _unverifiable("denied-attempt-record", "the attempt record is malformed")
        if record["spec"] != self.ws.spec_rel:
            return None
        return Issuance(
            seq=seq,
            run_id=run_id,
            request_id=record["request_id"],
            kind=record["kind"],
            head=record["head"],
            head_ref=record["head_ref"],
            trusted=record["trusted"],
            git={
                key: value
                for key, value in record["git"].items()
                if key not in _DERIVED_GIT_ENTRIES
            },
            marks=frozenset(marks[seq]),
            store=store,
        )

    @staticmethod
    def _valid(record: object, run_id: str) -> bool:
        def entries(value: object) -> bool:
            return isinstance(value, dict) and all(
                isinstance(k, str) and isinstance(v, str) for k, v in value.items()
            )

        return (
            isinstance(record, dict)
            and record.get("schema_version") == _SCHEMA_VERSION
            and record.get("run_id") == run_id
            and all(isinstance(record.get(k), str) for k in ("spec", "request_id", "kind"))
            and isinstance(record.get("head"), str)
            and bool(_SHA_RE.fullmatch(record["head"]))
            and (record.get("head_ref") is None or isinstance(record["head_ref"], str))
            and entries(record.get("trusted"))
            and entries(record.get("git"))
        )

    def _latest(self) -> list[Issuance]:
        """The latest issuance of every run that has one for this spec."""
        fs = sibling("_file_safety.py")
        git_dir = self.ws.git.hardened.pins.git_dir
        base = git_dir / _STORE_ROOT
        if not os.path.lexists(base):
            return []
        try:
            runs = fs.list_confined_directories(git_dir, base)
        except (fs.UnsafeContentError, OSError) as exc:
            raise _unverifiable(
                "denied-attempt-record", "the supervisor store cannot be listed"
            ) from exc
        latest = (self._load(d.name, d) for d in runs if _RUN_ID_RE.fullmatch(d.name))
        return [issuance for issuance in latest if issuance is not None]

    def _mark(self, issuance: Issuance, suffix: str, data: bytes = b"") -> None:
        self._write(issuance.run_id, f"{issuance.seq:06d}{suffix}", data)

    # ── comparing the working tree with a manifest ──────────────────────────

    def _history(self, issuance: Issuance, current: str) -> bool:
        """Whether ``HEAD`` left the manifest's by a commit the supervisor did not make.

        The manifest's ``HEAD`` must be an ancestor of the current one and every
        commit after it must be in the store's list of commits the supervisor made.
        Trailers alone never count.
        """
        made = self.ws.git.made_commits(issuance.run_id)
        out = self.ws.git.run(
            "log", "--left-right", "--format=%m%x1f%H", f"{issuance.head}...{current}"
        )
        for line in out.decode("utf-8", "replace").splitlines():
            side, _, sha = line.partition("\x1f")
            if side != ">" or sha not in made:
                return True
        return False

    def _delivery(self) -> list[str]:
        try:
            _lagging, foreign = self.ws.git.delivery_lag()
        except SupervisorGitError as exc:
            if exc.code != "denied-unsafe-path":
                raise
            return [f"{self.ws.git.delivery_rel}/"]
        return foreign

    def _differences(
        self, issuance: Issuance, current: str, symref: str | None, bad: bool
    ) -> list[str]:
        paths = differences(issuance.git, self.git_state(issuance.git))
        paths += differences(issuance.trusted, self._files(issuance))
        if bad or symref != issuance.head_ref:
            paths.append("HEAD")
        paths += self._delivery()
        return sorted(set(paths))

    def _files(self, issuance: Issuance) -> dict[str, str]:
        """The trusted files as they stand now, for comparison with *issuance*'s manifest.

        A floor manifest holds every held result's record and ref, so one a worker adds, changes,
        or removes differs. A ``run-concurrent`` manifest holds none: the supervisor's own verb
        records them.
        """
        trusted = [k for k in issuance.trusted if not k.startswith(_HELD_LABELS)]
        found = self._trusted_state(
            [k for k in trusted if not k.startswith("skill:")], skill=issuance.kind != "regenerate"
        )
        if issuance.kind != "run-concurrent":
            found.update(self.held_state(issuance.run_id))
        return found

    def held_state(self, run_id: str) -> dict[str, str]:
        """A digest of every held-result record, and the tree each held ref names.

        Labelled ``held:<attempt>`` and ``held-ref:<attempt>``. The ref namespace is listed on
        its own, so a held ref with no record is recorded too. Direct file reads, no Git call.
        """
        store = self._store_dir(run_id)
        directory = store / "held"
        fs = sibling("_file_safety.py")
        files: list[Path] = []
        if os.path.lexists(directory):
            try:
                files = list(
                    fs.list_confined_regular_files(store, directory, max_files=_MAX_ENTRIES)
                )
            except (fs.UnsafeContentError, OSError) as exc:
                raise _unverifiable(
                    "denied-attempt-record", "the held results cannot be listed"
                ) from exc
        found: dict[str, str] = {}
        stems = set()
        for path in sorted(files):
            stem = path.name.removesuffix(".json")
            stems.add(stem)
            try:
                data = bytes(
                    fs.read_confined_regular_file(store, path, max_bytes=_MAX_SMALL_BYTES)
                )
            except (fs.UnsafeContentError, OSError):
                found[f"held:{stem}"] = "unsafe"
                continue
            found[f"held:{stem}"] = _digest(data)
        product = self.ws.git.product_record(run_id)
        if product is not None:
            prefix = product.name.rsplit("/", 1)[0] + "/held/"
            for stem in sorted(stems | self._held_ref_names(prefix)):
                try:
                    kind, value = self.ws.git.read_ref(prefix + stem)
                except SupervisorGitError:
                    kind, value = "malformed", ""
                found[f"held-ref:{stem}"] = f"{kind}:{value}"
        return found

    def _held_ref_names(self, prefix: str) -> set[str]:
        """Every name under the run's held-ref namespace, loose or packed, by direct reads."""
        common = self.ws.git.hardened.pins.common_dir
        names: set[str] = set()
        loose = common.joinpath(*prefix.rstrip("/").split("/"))
        try:
            if loose.is_dir() and not loose.is_symlink():
                names.update(entry.name for entry in os.scandir(loose))
        except OSError:
            names.add("unreadable")
        packed = common / "packed-refs"
        fs = sibling("_file_safety.py")
        data = b""
        if os.path.lexists(packed):
            try:
                data = bytes(
                    fs.read_confined_regular_file(common, packed, max_bytes=_MAX_PACKED_REFS_BYTES)
                )
            except (fs.UnsafeContentError, OSError) as exc:
                raise SupervisorGitError(
                    "denied-git-control-state", "packed-refs cannot be read", unverifiable=True
                ) from exc
        for line in data.decode("utf-8", "replace").split("\n"):
            _sha, _, ref = line.partition(" ")
            if ref.startswith(prefix):
                names.add(ref[len(prefix) :])
        return names

    def _control_check(self, hardened: Any) -> None:
        """The helper's pre-check: Git control state must match the open attempt's manifest."""
        manifest = self._manifest  # one read: the guard may rebind it from another thread
        if manifest is None or getattr(self._guarding, "active", False):
            return
        changed = differences(manifest.git, self.git_state(manifest.git))
        changed += self.product_ref_problems(manifest.run_id)
        if changed:
            raise SupervisorGitError(
                "denied-git-control-state",
                "Git control state differs from the open attempt's manifest: "
                + _named(self._recorded_forms(manifest.git, changed)),
            )

    # ── the check ───────────────────────────────────────────────────────────

    def guard(self, verb: str) -> Issuance | None:
        """Refuse when an open attempt differs from its manifest or a refusal stands.

        Runs before any derivation and any write. Returns the open attempt that
        passed, or ``None``; only ``next`` clears a refusal whose paths are restored.
        """
        # A sibling attempt's Git call reads ``_manifest`` from another thread, so it is
        # rebound once at the end, never cleared first; only this thread's calls skip the check.
        self._guarding.active = True
        try:
            return self._guard(verb)
        finally:
            self._guarding.active = False

    def _guard(self, verb: str) -> Issuance | None:
        self.open = None
        manifest: Issuance | None = None
        for issuance in self._latest():
            if issuance.superseded or issuance.reported or (issuance.refused and issuance.cleared):
                continue
            if issuance.kind == "run-concurrent" and not issuance.refused:
                self._settle_own_landing(issuance)
            paths = self._paths(issuance)
            if issuance.refused:
                if paths:
                    raise _refusal(
                        "attempt-residue",
                        self._detail(
                            self._recorded_forms(issuance.git, paths),
                            standing=True,
                            head=issuance.head,
                        ),
                    )
                if verb == "next":
                    self._mark(issuance, ".cleared")
                    continue
                if verb == "report":
                    raise _refusal(
                        "attempt-residue",
                        "the attempt was refused and its paths are restored; run next to clear "
                        "the refusal and re-issue the request",
                    )
                continue
            if paths:
                self._refuse(issuance, paths, verb)
            self.open = manifest = issuance
        self._manifest = manifest
        return self.open

    def _settle_own_landing(self, issuance: Issuance) -> None:
        """Record a step the supervisor's own ``run-concurrent`` verb moved the refs to and died.

        That verb moves ``HEAD`` and the product ref and then records the step; a kill between
        the two leaves refs the manifest comparison would call residue. The step is recorded
        only when Git control state still matches the manifest and the commit carries a held
        attempt's trailer, the one thing a worker cannot know.
        """
        if differences(issuance.git, self.git_state(issuance.git)):
            return
        _supervisor("_supervisor_concurrent.py").repair_unrecorded(self.ws)

    def _paths(self, issuance: Issuance) -> list[str]:
        """What differs now from *issuance*'s manifest; reads only, writes nothing."""
        # Git control state first, by direct file reads: no supervisor git call may
        # read state a worker changed, and a refusal here is still recorded.
        git_paths = differences(issuance.git, self.git_state(issuance.git))
        product = self.product_ref_problems(issuance.run_id)
        if git_paths:
            paths = sorted({*git_paths, *differences(issuance.trusted, self._files(issuance))})
        else:
            current_ref, current = self.head_state()
            bad = current != issuance.head and self._history(issuance, current)
            paths = self._differences(issuance, current, current_ref, bad)
        return sorted({*paths, *product})

    def standing_refusal(self) -> Exception | None:
        """The refusal ``next`` would answer for an open or refused attempt; nothing is written.

        For ``status``, which never marks, clears, or logs anything.
        """
        for issuance in self._latest():
            if issuance.superseded or issuance.reported or (issuance.refused and issuance.cleared):
                continue
            paths = self._paths(issuance)
            if paths:
                return _refusal(
                    "attempt-residue",
                    self._detail(
                        self._recorded_forms(issuance.git, paths),
                        standing=issuance.refused,
                        head=issuance.head,
                    ),
                )
        return None

    @staticmethod
    def _recorded_forms(recorded: dict[str, str], paths: list[str]) -> list[str]:
        """*paths* with each config entry's recorded form added, so an operator can tell
        a raw-form manifest refusing a tracking write from a real config change."""
        shown = []
        for path in paths:
            value = recorded.get(path, "")
            if path.rpartition(":")[2] in ("config", "config.worktree") and value:
                if value.startswith(_CONFIG_VIEW):
                    path += " (recorded as config-view)"
                elif _RAW_ENTRY.fullmatch(value):
                    path += " (recorded as raw)"
            shown.append(path)
        return shown

    @staticmethod
    def _detail(paths: list[str], *, standing: bool, head: str = "") -> str:
        """Explain restoration without granting authority over unrelated shared refs."""
        lead = (
            "a refused attempt still differs from its manifest"
            if standing
            else ("the attempt differs from its manifest")
        )
        exit_ = (
            f"; to restore HEAD, move it back to {head}, the commit the attempt was issued at"
            if head and "HEAD" in paths
            else ""
        )
        guard = (
            "; restoring a derived Git file never authorizes deleting branches or refs "
            "the run did not create; if exact restoration cannot be shown safe, "
            "stop and surface the blocker"
            if any(path.startswith(("git:", "common:")) for path in paths)
            else ""
        )
        return f"{lead}: {_named(paths)}; restore these paths{exit_}{guard}"

    def _refuse(self, issuance: Issuance, paths: list[str], verb: str) -> None:
        """Record the refusal in the store, log it, and refuse."""
        record = {"schema_version": _SCHEMA_VERSION, "verb": verb, "paths": paths[:1000]}
        self._mark(issuance, ".refused.json", json.dumps(record, sort_keys=True).encode())
        code = "attempt-refused" if verb == "report" else "attempt-residue"
        self.log_denial(code)
        raise _refusal(
            code,
            self._detail(
                self._recorded_forms(issuance.git, paths), standing=False, head=issuance.head
            ),
        )

    def log_denial(self, reason: str, event_type: str = "supervisor-attempt-check") -> None:
        """Write one ``security-event.v1`` denial; the refusal stands even if it is not stored."""
        events = sibling("_security_events.py")
        events.emit_denial_best_effort(
            self.ws.local.security_sink(),
            events.SecurityEvent(
                schema_version=1,
                operation_id=events.make_operation_id(),
                correlation_id=self.ws.spec_rel,
                event_type=event_type,
                outcome="denied",
                reason_code=reason,
                timestamp=self.ws.clock(),
            ),
        )

    def close(self, result: dict[str, Any]) -> None:
        """Record in the store that the open attempt's request has been reported."""
        open_attempt = self.open
        if (
            open_attempt is not None
            and open_attempt.request_id == result.get("request_id")
            and open_attempt.kind == result.get("kind")
        ):
            self._mark(open_attempt, ".reported")
            self.open = self._manifest = None

    # ── issuing ─────────────────────────────────────────────────────────────

    def issue(self, state: Any, action: Any) -> None:
        """Record a manifest when ``next`` issues or re-issues a worker request.

        An open attempt for the same request keeps its manifest. A different
        request or a terminal step supersedes it.
        """
        request = action.request if action.kind == "request" else None
        open_attempt = self.open
        if request is not None and request["kind"] in ATTEMPT_KINDS:
            if open_attempt is not None and open_attempt.request_id == request["request_id"]:
                if open_attempt.stale:
                    self._reissue(open_attempt)
                return
            regenerating = request["kind"] == "regenerate"
            if regenerating:
                # A new regeneration replaces an admitted one that never landed.
                (self._store_dir(state.run_id) / ADMITTED_FILE).unlink(missing_ok=True)
            else:
                self._confirm_admitted_skill(state.run_id)
            if open_attempt is not None:
                self._supersede(open_attempt)
            self._record(state, request, skill=not regenerating)
            if regenerating:
                self._put(
                    state.run_id,
                    REGENERATE_FILE,
                    _json({
                        "schema_version": _SCHEMA_VERSION,
                        "run_id": state.run_id,
                        "request_id": request["request_id"],
                        "source": action.detail["source_digests"],
                    }),
                    replace=True,
                )
        elif open_attempt is not None and (request is not None or action.kind == "terminal"):
            self._supersede(open_attempt)
            self.open = self._manifest = None

    def _reissue(self, stale: Issuance) -> None:
        """Issue a stale attempt's request again from the current commit.

        The guard compared the working tree with the stale issuance's manifest in this
        same verb, so the new issuance keeps that manifest and takes only a new source.
        """
        symref, head = self.head_state()
        record = {
            "schema_version": _SCHEMA_VERSION,
            "spec": self.ws.spec_rel,
            "run_id": stale.run_id,
            "request_id": stale.request_id,
            "kind": stale.kind,
            "head": head,
            "head_ref": symref,
            "trusted": stale.trusted,
            "git": stale.git,
        }
        self._write(stale.run_id, f"{stale.seq + 1:06d}.json", _json(record))
        self._supersede(stale)
        self.open = self._manifest = self._load(stale.run_id, stale.store)

    def _supersede(self, issuance: Issuance) -> None:
        """Mark *issuance* superseded; a ``regenerate`` request's recorded source goes with it."""
        self._mark(issuance, ".superseded")
        if issuance.kind == "regenerate":
            (issuance.store / REGENERATE_FILE).unlink(missing_ok=True)

    def _record(self, state: Any, request: dict[str, Any], *, skill: bool = True) -> None:
        run_id = state.run_id
        store = self._store_dir(run_id)
        previous = self._load(run_id, store)
        seq = (previous.seq if previous is not None else 0) + 1
        if request["kind"] in ("write-stub", "implement-task", "red-proof", "run-concurrent"):
            task = next((t for t in state.tasks
                         if t["task_id"] == request.get("task", {}).get("task_id")), {})
            # A legacy run may establish ownership through its approved Writes.
            # Never reconstruct an unknown legacy baseline from a retry's task edits.
            if (previous is None or task.get("writes")) and self.working_baseline(run_id) is None:
                baseline = _json({
                    "schema_version": _SCHEMA_VERSION, "run_id": run_id,
                    "entries": self.ws.git.working_changes(),
                })
                if len(baseline) > _MAX_RECORD_BYTES:
                    raise _unverifiable("denied-attempt-record", "working baseline is too large")
                self._put(run_id, BASELINE_FILE, baseline)
        symref, head = self.head_state()
        record = {
            "schema_version": _SCHEMA_VERSION,
            "spec": self.ws.spec_rel,
            "run_id": run_id,
            "request_id": request["request_id"],
            "kind": request["kind"],
            "head": head,
            "head_ref": symref,
            "trusted": {
                **self._trusted_state(self.trusted_paths(state), skill=skill),
                # The supervisor's own blocking verb moves held results itself, so its
                # manifest leaves them out; every worker's manifest holds them.
                **({} if request["kind"] == "run-concurrent" else self.held_state(run_id)),
            },
            "git": self.git_state(),
        }
        body = _json(record)
        self._write(run_id, f"{seq:06d}.json", body)
        self.open = self._manifest = self._load(run_id, store)

    # ── closing an attempt whose stub was not red ───────────────────────────

    def recovery(self, run_id: str) -> dict[str, Any]:
        """The run's recovery record.

        ``owed``: a confirmation is owed for the next trusted-file change;
        ``declined``: the digest a human declined, or ``""``; ``confirming``: the
        step a confirmation is about to commit, written first so a crash is
        recoverable; ``decisions``: every decision recorded; ``leftovers``: paths a
        discard left behind, each with the fingerprint it had then.
        """
        record = self._store_record(run_id, RECOVERY_FILE) or {}
        owed, declined = record.get("owed", False), record.get("declined", "")
        confirming, decisions = record.get("confirming"), record.get("decisions", [])
        leftovers = record.get("leftovers", {})
        if (
            not isinstance(owed, bool)
            or not isinstance(declined, str)
            or not (confirming is None or isinstance(confirming, dict))
            or not isinstance(decisions, list)
            or not isinstance(leftovers, dict)
            or not all(isinstance(k, str) and isinstance(v, str) for k, v in leftovers.items())
        ):
            raise _unverifiable("supervisor-changed", f"{RECOVERY_FILE} is malformed")
        return {
            "owed": owed,
            "declined": declined,
            "confirming": confirming,
            "decisions": decisions,
            "leftovers": leftovers,
        }

    def update_recovery(self, run_id: str, **changes: Any) -> None:
        """Merge *changes* into the owed-confirmation record, replacing the file atomically."""
        merged = {**self.recovery(run_id), **changes}
        self._put(
            run_id,
            RECOVERY_FILE,
            _json({"schema_version": _SCHEMA_VERSION, "run_id": run_id, **merged}),
            replace=True,
        )

    def close_not_red(
        self, state: Any, request_id: str, discard: Callable[[], dict[str, str]]
    ) -> dict[str, str]:
        """Close the open ``write-stub`` attempt after a ``stub-not-red`` refusal.

        The owed confirmation is recorded first, then *discard* removes the files the
        attempt left, then the attempt is marked closed. A crash in between leaves the
        attempt open, and a retry repeats the steps.
        """
        issuance = self.open
        if issuance is None or issuance.request_id != request_id or issuance.refused:
            return {}
        self.update_recovery(state.run_id, owed=True, confirming=None)
        leftovers = discard()
        self.update_recovery(state.run_id, leftovers=leftovers)
        self._mark(issuance, ".reported")
        self.open = self._manifest = None
        return leftovers

    # ── launched code ───────────────────────────────────────────────────────

    @contextmanager
    def launched(self, state: Any, label: str) -> Generator[None]:
        """Run repository code the supervisor launches, then check what it left behind.

        With an attempt open, the attempt's manifest is the baseline; otherwise the
        launch is issued under its own manifest. A difference afterwards refuses the
        result the same way a refused attempt does, and leaves residue.
        """
        own = self.open is None
        if own:
            self._record(state, {"request_id": f"launch:{label}", "kind": "red-proof"})
        issuance = self.open
        assert issuance is not None
        try:
            yield
        finally:
            current_ref, current = self.head_state()
            bad = current != issuance.head and self._history(issuance, current)
            paths = self._differences(issuance, current, current_ref, bad)
            if paths:
                self._refuse(issuance, paths, "report")
            if own:
                self._mark(issuance, ".reported")
                self.open = self._manifest = None

    # ── pinned digests ──────────────────────────────────────────────────────

    def _store_record(
        self, run_id: str, name: str, *, max_bytes: int = _MAX_PIN_BYTES,
    ) -> dict[str, Any] | None:
        """A store record of this run; ``None`` when absent, a refusal when it is not valid."""
        store = self._store_dir(run_id)
        path = store / name
        if not os.path.lexists(path):
            return None
        fs = sibling("_file_safety.py")
        try:
            record = json.loads(
                bytes(fs.read_confined_regular_file(store, path, max_bytes=max_bytes))
            )
        except (ValueError, fs.UnsafeContentError, OSError) as exc:
            raise _unverifiable("supervisor-changed", f"{name} cannot be read") from exc
        if (
            not isinstance(record, dict)
            or record.get("schema_version") != _SCHEMA_VERSION
            or record.get("run_id") != run_id
        ):
            raise _unverifiable("supervisor-changed", f"{name} is malformed")
        return record

    @staticmethod
    def _digest_map(record: dict[str, Any], key: str, name: str) -> dict[str, str]:
        digests = record.get(key)
        if (
            not isinstance(digests, dict)
            or not digests
            or not all(
                isinstance(k, str) and _HEX_RE.fullmatch(str(v)) for k, v in digests.items()
            )
        ):
            raise _unverifiable("supervisor-changed", f"{name} is malformed")
        return digests  # type: ignore[no-any-return]

    def _pin_record(self, run_id: str) -> dict[str, str] | None:
        """The digests a run pinned; ``None`` when it has no record."""
        record = self._store_record(run_id, PINS_FILE)
        if record is None:
            return None
        if record.get("spec") != self.ws.spec_rel:
            raise _unverifiable("supervisor-changed", f"{PINS_FILE} names another spec")
        return self._digest_map(record, "digests", PINS_FILE)

    def _open_regeneration(self, run_id: str) -> dict[str, str] | None:
        """The pack source digests a ``regenerate`` request recorded, while it is open."""
        record = self._store_record(run_id, REGENERATE_FILE)
        if record is None:
            return None
        source = self._digest_map(record, "source", REGENERATE_FILE)
        issuance = self._load(run_id, self._store_dir(run_id))
        if (
            issuance is None
            or issuance.kind != "regenerate"
            or issuance.request_id != record.get("request_id")
            or issuance.superseded
            or issuance.reported
            or issuance.refused
        ):
            return None
        return source

    def _pin_body(self, run_id: str, digests: dict[str, str]) -> bytes:
        """Pin the installed files and the gate-proof protocol for this run."""
        body: dict[str, Any] = {
            "schema_version": _SCHEMA_VERSION,
            "run_id": run_id,
            "spec": self.ws.spec_rel,
            "digests": digests,
        }
        if os.name == "posix":
            # Observed gates need process groups and start times, which only a POSIX host
            # gives; elsewhere a run keeps the boolean report protocol.
            body["gate_execution_protocol"] = 1
        return _json(body)

    def check_pins(self, verb: str = "") -> None:
        """Refuse unless the installed files match the admitted run's pins.

        The entry point compared them before any sibling loaded; this reads the
        committed approvals, so a damaged working copy hides nothing. An open
        ``regenerate`` request also accepts the digests of the pack source it recorded.
        An admission that crashed before its pin was written has only its own approval
        and terminal steps, every one in the store's made-commit record; a ``start``
        records it then, and nothing else may. A run with no such record, as one
        admitted before pinning shipped, is never pinned.
        """
        installed = self.installed
        if installed is not None and verb == "start":
            self.retire_orphans()
        approvals = self.ws.approvals() if installed is not None else []
        if installed is None or not approvals:
            return
        run_id = approvals[0]["run_id"]
        pinned = self._pin_record(run_id)
        if pinned is None and verb == "status" and self._store_absent(run_id):
            return  # no store, so no pins to compare: committed records only
        if pinned is None:
            commits = self.ws.git.supervisor_commits(run_id)
            made = self.ws.git.made_commits(run_id)
            if (
                verb == "start"
                and len(approvals) == 1
                and made
                and all(c.sha in made and c.operation in ("approval", "terminal") for c in commits)
            ):
                self.pin(run_id)
                return
            if not made and len(approvals) == 1 and self.ws.git.approval_only(run_id):
                command = self.ws.git.first_admission_exit(approvals[0]["base"])
                exit_text = (
                    f"restore with {command}, then run start again" if command
                    else "no command is named: the approval's base is not the parent of the "
                    "commit at HEAD, so HEAD may no longer be the cut-off approval. Find that "
                    "approval commit, keep any commits made on top of it that you need, return "
                    "HEAD to the approval's parent yourself, keeping your uncommitted changes, "
                    "then run start again"
                )
                raise _unverifiable(
                    "supervisor-changed",
                    "the supervisor's pin record is missing. If HEAD holds the approval of a "
                    "first admission this run never recorded (cut off after its refs moved, "
                    f"or committed outside the supervisor), nothing counts it: {exit_text}",
                )
            raise _unverifiable("supervisor-changed", "the supervisor's pin record is missing")
        if installed != pinned and installed != self._open_regeneration(run_id):
            raise _refusal(
                "supervisor-changed", "the installed supervisor differs from its pinned digests"
            )
        if run_id in self.pre_import_matched:
            self.verification = "pinned"

    def _store_absent(self, run_id: str) -> bool:
        """Whether looking up the run's store directory reports nothing there; else refuse."""
        try:
            os.lstat(self._store_dir(run_id))
        except FileNotFoundError:
            return True
        except OSError as exc:
            raise _unverifiable(
                "supervisor-changed", "the supervisor's store cannot be inspected"
            ) from exc
        return False

    def retire_orphans(self) -> None:
        """Mark this spec's unpinned run directories whose approval never reached ``HEAD``.

        A directory is an orphan when none of its made-commit ids is reachable from
        ``HEAD``, judged through the hardened helper. The mark lets the entry point's
        pre-import check pass it; the directory is kept.
        """
        fs = sibling("_file_safety.py")
        git_dir = self.ws.git.hardened.pins.git_dir
        base = git_dir / _STORE_ROOT
        if not os.path.lexists(base):
            return
        try:
            runs = fs.list_confined_directories(git_dir, base)
        except (fs.UnsafeContentError, OSError) as exc:
            raise _unverifiable(
                "denied-attempt-record", "the supervisor store cannot be listed"
            ) from exc
        for directory in runs:
            if not _RUN_ID_RE.fullmatch(directory.name) or any(
                os.path.lexists(directory / name) for name in (PINS_FILE, ORPHAN_FILE)
            ):
                continue
            try:
                recorded = bytes(
                    fs.read_confined_regular_file(
                        directory, directory / "spec", max_bytes=_MAX_SMALL_BYTES
                    )
                ).decode("utf-8", "replace")
            except (fs.UnsafeContentError, OSError):
                continue  # unreadable: the entry point already refused it
            if recorded != self.ws.spec_rel:
                continue
            made = self.ws.git.made_commits(directory.name)
            landed = {c.sha for c in self.ws.git.supervisor_commits(directory.name)} & made
            if not landed:
                self._put(directory.name, ORPHAN_FILE, b"")

    def pin(self, run_id: str) -> None:
        """Record the installed digests once the run's first approval has landed.

        A record that already exists is never overwritten, and a different one refuses.
        """
        installed = self.installed
        if installed is None:
            return
        recorded = self._pin_record(run_id)
        if recorded is None:
            self._put(run_id, PINS_FILE, self._pin_body(run_id, installed))
        elif recorded != installed:
            raise _refusal(
                "supervisor-changed", "the installed supervisor differs from its pinned digests"
            )

    # ── regeneration ────────────────────────────────────────────────────────

    @staticmethod
    def _pinned_name(rel: str) -> bool:
        """Whether *rel*, relative to a skill directory, is a pinned file."""
        if rel in _POLICY_FILES:
            return True
        parts = rel.split("/")
        nested = parts[0] == "scripts" and _PRUNED not in parts
        return nested and len(parts) > 1 and bool(parts[-1])

    def _blobs_at_head(self, prefix: str, *, pinned_only: bool) -> dict[str, bytes] | None:
        """The bytes of each file under *prefix* at ``HEAD``; ``None`` when there are none."""
        entries = {
            p[len(prefix) :]: oid for p, oid in self.ws.git.tree_entries() if p.startswith(prefix)
        }
        if not entries:
            return None
        wanted = {
            rel: oid for rel, oid in entries.items() if not pinned_only or self._pinned_name(rel)
        }
        oids = sorted(set(wanted.values()))
        out = self.ws.git.run("cat-file", "--batch", stdin=("\n".join(oids) + "\n").encode())
        blobs: dict[str, bytes] = {}
        position = 0
        for oid in oids:
            end = out.index(b"\n", position)
            fields = out[position:end].split()
            if len(fields) != 3 or fields[0].decode() != oid or fields[1] != b"blob":
                raise _unverifiable("denied-attempt-record", "the pack source cannot be read")
            size = int(fields[2])
            blobs[oid] = out[end + 1 : end + 1 + size]
            position = end + 1 + size + 1
        return {rel: blobs[oid] for rel, oid in sorted(wanted.items())}

    def source_digests(self) -> dict[str, str] | None:
        """Digests of the pack source's pinned files at ``HEAD``; ``None`` without that source."""
        blobs = self._blobs_at_head(SOURCE_REL + "/", pinned_only=True)
        if blobs is None:
            return None
        return {rel: hashlib.sha256(data).hexdigest() for rel, data in blobs.items()}

    def _whole_skill_at_head(self, prefix: str) -> dict[str, str] | None:
        """Every file under *prefix* at ``HEAD``, labelled like ``_walk`` labels the install."""
        blobs = self._blobs_at_head(prefix, pinned_only=False)
        if blobs is None:
            return None
        return {rel: _digest(data) for rel, data in blobs.items()}

    def _tracked_skill_prefix(self) -> str | None:
        """The installed skill's path in the work tree, ``/``-ended; ``None`` outside it."""
        try:
            rel = Path(os.path.realpath(SKILL_DIR)).relative_to(os.path.realpath(self.ws.root))
        except ValueError:
            return None
        return rel.as_posix() + "/"

    def pending_regeneration(self) -> dict[str, str] | None:
        """The pack source's digests while a ``regenerate`` request is due or still open.

        It is due when ``HEAD`` holds the source and the installed skill differs. Once the
        controller has regenerated, the request stays current until it is reported.
        """
        if self.installed is None:
            return None
        source = self.source_digests()
        if source is None:
            return None
        if source != self.installed:
            return source
        open_attempt = self.open
        if (
            open_attempt is not None
            and open_attempt.kind == "regenerate"
            and open_attempt.request_id == regenerate_request_id(source)
        ):
            return source
        return None

    def admit_regeneration(self, result: dict[str, Any]) -> None:
        """Admit a ``regenerate`` result: the installed files must equal the source at ``HEAD``.

        Re-pins the installed digests, preserving the run's gate-proof protocol,
        and closes the request's acceptance of source digests.
        """
        issuance = self.open
        if (
            issuance is None
            or issuance.kind != "regenerate"
            or issuance.request_id != result.get("request_id")
        ):
            raise _refusal("not-current-attempt", "the result is not for the current request")
        pins = self._store_record(issuance.run_id, PINS_FILE)
        if pins is None:
            raise _unverifiable("supervisor-changed", f"{PINS_FILE} is missing")
        if pins.get("spec") != self.ws.spec_rel:
            raise _unverifiable("supervisor-changed", f"{PINS_FILE} names another spec")
        self._digest_map(pins, "digests", PINS_FILE)
        source = self.source_digests()
        whole = self._whole_skill_at_head(SOURCE_REL + "/")
        installed_tree = self._walk(SKILL_DIR, "")
        if (
            self.installed is None
            or source is None
            or source != self.installed
            or whole != installed_tree
        ):
            raise _refusal(
                "supervisor-changed",
                "the installed skill does not match the pack source at HEAD",
            )
        # A crash inside this admission leaves the regenerate attempt open, so reporting the same
        # result again admits it whichever write came first (``next`` only issues the request
        # again). The record goes first so a half-written admission never holds new pins
        # without it.
        prefix = self._tracked_skill_prefix()
        if prefix is not None and self._whole_skill_at_head(prefix) is not None:
            self._put(
                issuance.run_id,
                ADMITTED_FILE,
                _json({
                    "schema_version": _SCHEMA_VERSION,
                    "run_id": issuance.run_id,
                    "tree": installed_tree,
                }),
                replace=True,
            )
        pins["digests"] = source
        self._put(issuance.run_id, PINS_FILE, _json(pins), replace=True)
        (issuance.store / REGENERATE_FILE).unlink(missing_ok=True)
        # A tracked install is committed by the supervisor as a ``regenerate`` step on the next
        # verb (``regenerate_plan``); until then, and before anything else commits on top of
        # it, ``confirm_admitted`` checks that what ``HEAD`` holds is what was admitted.

    def regenerate_plan(self, run_id: str) -> RegeneratePlan | None:
        """The ``regenerate`` step the supervisor may commit now, or ``None``.

        A plan exists only when a regeneration was admitted and its install is not yet
        committed, no attempt is open, and the working tree's every change lies under a
        copy of the installed skill at a known home (``<adapter>/skills/<skill name>/``, see
        ``_SKILL_HOMES``). A copy counts only when ``HEAD`` already holds it with the same
        entries as the running install's copy, so a new home, or a directory the product owns
        at a home, never does, whatever it holds. Every counted copy ends equal to the pack
        source at ``HEAD`` in every entry, object and mode, or there is no plan: a rebuilt
        copy is staged, an untouched one must already match, and the running install's copy
        must be rebuilt. The plan stages the pack source's own entries, so no byte of the
        working tree is committed.
        """
        if self.open is not None:
            return None
        record = self._store_record(run_id, ADMITTED_FILE)
        prefix = self._tracked_skill_prefix()
        if record is None or prefix is None:
            return None
        tree = self._digest_map_any(record, "tree")
        source = self.source_digests()
        if (
            self.installed is None
            or source != self.installed
            or self._whole_skill_at_head(SOURCE_REL + "/") != tree
        ):
            return None
        git = self.ws.git
        head = git.tree_modes()
        origin = SOURCE_REL + "/"
        pack = {p[len(origin) :]: e for p, e in head.items() if p.startswith(origin)}
        if not pack or any(mode not in _FILE_MODES for mode, _ in pack.values()):
            return None
        name = Path(os.path.realpath(SKILL_DIR)).name
        homes = [home + name + "/" for home in _SKILL_HOMES]
        if prefix not in homes:
            return None

        def held_at(root: str) -> dict[str, tuple[str, str]]:
            return {p[len(root) :]: e for p, e in head.items() if p.startswith(root)}

        running = held_at(prefix)
        # A copy of the same release: ``HEAD`` holds exactly what it holds for the running one.
        roots = [r for r in homes if r == prefix or (running and held_at(r) == running)]
        changes = git.working_changes()
        touched = {r for r in roots if any(c.startswith(r) for c in changes)}
        covered = all(any(c.startswith(r) for r in touched) for c in changes)
        if prefix not in touched or not covered:
            return None
        for root in roots:  # a copy at HEAD that was not rebuilt must already be the source
            if root not in touched and held_at(root) != pack:
                return None
        staged: dict[str, tuple[str, str] | None] = {}
        for root in sorted(touched):
            held = held_at(root)
            for rel in sorted(set(held) | set(pack)):
                path = root + rel
                now = changes[path] if path in changes else held.get(rel)
                if now != pack.get(rel):
                    return None
                if held.get(rel) != pack.get(rel):
                    staged[path] = pack.get(rel)
        if set(staged) != set(changes):
            return None
        # The step resets these paths in the real index afterwards, so a version someone staged
        # that is neither HEAD's nor the pack source's would be lost: leave it to its owner.
        indexed = git.index_entries()
        if any(indexed.get(p) not in (head.get(p), e) for p, e in staged.items()):
            return None
        digest = hashlib.sha256(_json({"tree": tree, "roots": sorted(touched)})).hexdigest()
        return RegeneratePlan(staged, digest, head)

    def confirm_admitted(self, run_id: str) -> None:
        """Refuse when a regeneration was admitted and what ``HEAD`` holds differs from it.

        Run before the supervisor commits anything on top of a regenerate step.
        """
        self._confirm_admitted_skill(run_id)

    def _confirm_admitted_skill(self, run_id: str) -> None:
        """Check the committed install against what the regeneration admitted.

        Once the supervisor's ``regenerate`` step has landed (or a controller's own commit of
        the install has been adopted), what ``HEAD`` holds must equal what the regeneration
        admitted, or nothing more is issued or committed.
        """
        record = self._store_record(run_id, ADMITTED_FILE)
        if record is None:
            return
        tree = self._digest_map_any(record, "tree")
        prefix = self._tracked_skill_prefix()
        committed = self._whole_skill_at_head(prefix) if prefix is not None else None
        if committed != tree:
            raise _refusal(
                "supervisor-changed",
                "the committed installed skill differs from the one the regeneration admitted",
            )
        (self._store_dir(run_id) / ADMITTED_FILE).unlink(missing_ok=True)

    @staticmethod
    def _digest_map_any(record: dict[str, Any], key: str) -> dict[str, str]:
        tree = record.get(key)
        if not isinstance(tree, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in tree.items()
        ):
            raise _unverifiable("supervisor-changed", f"{ADMITTED_FILE} is malformed")
        return tree

    # ── the change set ──────────────────────────────────────────────────────

    def working_baseline(self, run_id: str) -> dict[str, tuple[str, str] | None] | None:
        """The unchanged user work preserved across tasks and failed attempts."""
        record = self._store_record(run_id, BASELINE_FILE, max_bytes=_MAX_RECORD_BYTES)
        if record is None:
            return None
        entries = record.get("entries")
        if (set(record) != {"schema_version", "run_id", "entries"}
                or not isinstance(entries, dict)
                or not all(isinstance(path, str) and (
                    entry is None or isinstance(entry, list) and len(entry) == 2
                    and entry[0] in ("100644", "100755", "120000")
                    and isinstance(entry[1], str) and _SHA_RE.fullmatch(entry[1])
                ) for path, entry in entries.items())):
            raise _unverifiable("denied-attempt-record", "working baseline is malformed")
        return {path: tuple(entry) if entry is not None else None
                for path, entry in entries.items()}

    def task_changes(
        self, state: Any, task: dict[str, Any], *, stub: bool = False,
    ) -> dict[str, tuple[str, str] | None]:
        """Select approved task paths, or new changes outside the preserved baseline."""
        changes = self.ws.git.working_changes()
        writes = task.get("writes", [])
        if writes:
            reason = _supervisor("_supervisor_projector.py")._floor_reason(
                writes, writes=True, spec_dir=self.ws.spec_rel,
            )
            if reason:
                raise _refusal("unexpected-change", "invalid task Writes: " + reason)
            if not stub:
                return {path: entry for path, entry in changes.items()
                        if self._owned(path, writes)}
        baseline = self.working_baseline(state.run_id)
        if baseline is None:
            if writes:
                return {path: entry for path, entry in changes.items()
                        if self._owned(path, writes)}
            raise _refusal(
                "unexpected-change", "the legacy attempt has no working baseline; close the "
                "attempt without success and declare exact task Writes before retrying",
            )
        overlap = [path for path in baseline.keys() & changes.keys()
                   if baseline[path] != changes[path] and not self._owned(path, writes)]
        # A reverted baseline path is no longer a change and cannot enter a commit.
        if overlap:
            raise _refusal(
                "unexpected-change", "task overlaps pre-existing work: " + _named(overlap),
            )
        return {path: entry for path, entry in changes.items()
                if path not in baseline or self._owned(path, writes)}

    @staticmethod
    def _owned(path: str, writes: list[str]) -> bool:
        """Match the existing exact-file or subtree Writes grammar, never arbitrary globs."""
        return any(path.startswith(entry[:-2]) if entry.endswith("/**") else path == entry
                   for entry in writes)

    def unadmitted_changes(self, state: Any) -> list[str]:
        """Keep new residue blocking completion while preserving unchanged ambient work."""
        changes = self.ws.git.working_changes(rehash=state.cited_paths)
        baseline = self.working_baseline(state.run_id) or {}
        writes = [entry for task in state.tasks for entry in task.get("writes", [])]
        return [path for path, entry in changes.items()
                if path not in baseline or entry != baseline[path] or self._owned(path, writes)]

    def check_change_set(self, state: Any, changed: list[str]) -> None:
        """Refuse a link that leaves the root or points at a trusted file or Git."""
        root = Path(os.path.realpath(self.ws.root))
        git_dirs = [Path(os.path.realpath(d)) for _, d in self._directories()]
        trusted = {Path(os.path.realpath(self.ws.root / p)) for p in self.trusted_paths(state)}
        skill = Path(os.path.realpath(SKILL_DIR))
        for rel in changed:
            path = self.ws.root / rel
            if not path.is_symlink():
                continue
            target = Path(os.path.realpath(path))
            if any(target == d or d in target.parents for d in git_dirs):
                where = "the Git directory"
            elif target in trusted or target == skill or skill in target.parents:
                where = "a trusted file"
            elif target != root and root not in target.parents:
                where = "a place outside the execution root"
            else:
                continue
            self.log_denial("unsafe-link")
            raise _refusal("unsafe-link", f"{_named([rel])} is a link into {where}")
