#!/usr/bin/env python3
"""work-supervisor — derive, admit, and record an approved spec's execution.

Usage, from the repository root:

    work-supervisor.py start <spec-dir> --intent code|spec-plan \\
        --code-trust trusted|untrusted --authority-ref owner[:<hex>] \\
        --review-authority-ref plan-reviewer[:<hex>]
    work-supervisor.py start ... [--launcher-sha256 <hex> --launcher <path>]
    work-supervisor.py execute-gates <spec-dir> --request <id> [--report <result.json>]
    work-supervisor.py gate-output <spec-dir> --execution <id> --command <n> \\
        --stream stdout|stderr [--lines N-M | --tail N] [--max-bytes B]
    work-supervisor.py commit-record <spec-dir> --manifest <file>
    work-supervisor.py correct-task <spec-dir> --task <task> --reason <text>
    work-supervisor.py run-concurrent <spec-dir> --request <id>
    work-supervisor.py park <spec-dir> --gate spec-approved|plan-approved \\
        --intent code|spec-plan --code-trust trusted|untrusted
    work-supervisor.py gates
    work-supervisor.py next <spec-dir>
    work-supervisor.py report <spec-dir> <result.json> [--next]
    work-supervisor.py status <spec-dir> [--check]
    work-supervisor.py resolve-effect <spec-dir> --operation <key> \\
        --decision effect-confirmed|do-not-retry|retry-authorized \\
        --authority-ref effect-authority[:<hex>]

Every verb also accepts ``--json`` after the verb; it changes nothing.

Every verb prints one JSON object. A refusal, including a Git or run-lock
failure, prints ``{"refusal": {"code", "owner", "detail"}}``. Exit codes: 0
success, 1 refusal, 2 usage error; ``status --check`` exits 3 when the
implementation retry cap is reached on a non-terminal run, which takes
precedence over 1.

Before it loads any sibling script, every verb hashes the installed supervisor
files, compares them with the digests the first admitted ``start`` pinned in the
supervisor store under the Git directory, and refuses ``supervisor-changed`` on
a difference. The one exception is ``status`` on a run with no store directory in
the checkout, which has no pins to compare: it proceeds on the committed records and
reports ``verification: committed-records-only``. It also refuses when the installed
files differ from the pins of any run in the worktree whose store holds an open
attempt or an uncleared refusal, and when <spec-dir> names a directory by other than
its on-disk case. It also keeps bytecode files from loading or being written.

Standard library only; it loads only its sibling scripts. Python 3.11+.
"""

# ruff: noqa: E402
import sys

# Run as a script, this file's own directory is sys.path[0], and a module planted
# there would load in place of the standard library at the imports below, before
# any check, so this file imports nothing, not even ``__future__``, ahead of that
# deletion. Nothing in the scripts directory is importable by name from here on;
# the sibling scripts load by path.
if __name__ == "__main__" and not sys.flags.safe_path and sys.path:
    del sys.path[0]

import argparse
import hashlib
import importlib.util
import json
import os
import re
import secrets
import shutil
import stat
import tempfile
import traceback
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

_SCRIPTS_DIR = Path(__file__).resolve().parent
_MAX_RESULT_BYTES = 16 * 1024 * 1024
EXIT_OK, EXIT_REFUSED, EXIT_USAGE, EXIT_CAP = 0, 1, 2, 3

_STORE_ROOT = "agentbundle-supervisor"
SCHEMA_VERSION = 1  # of the store records and security-event lines this script reads or writes
_RUN_ID_RE = re.compile(r"run-[0-9a-f]{16}")
_HEX_RE = re.compile(r"[0-9a-f]{64}")
_POLICY_FILES = ("supervisor-policy.json", "review-rules.json")
ORPHAN_FILE = "orphan"  # written by a ``start`` that found the run's approval never landed
_MAX_PIN_BYTES = 1024 * 1024
_MAX_SOURCE_BYTES = 16 * 1024 * 1024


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


class UsageError(Exception):
    """A malformed invocation."""


class _PinRefused(Exception):
    """The installed supervisor cannot be shown to match its pinned digests.

    *unverifiable* marks a check that could not be made (a record that is
    missing, malformed, or unreadable), as opposed to one that found a difference;
    only the former is written to the security-event log.
    """

    def __init__(self, detail: str, *, unverifiable: bool = False) -> None:
        super().__init__(detail)
        self.unverifiable = unverifiable


# ── the pin check: standard library only, before any sibling loads ───────────


def _isolate_bytecode() -> Callable[[], None]:
    """Keep bytecode files from loading or being written; return the undo.

    A bytecode file planted beside a pinned module would otherwise load in place of
    its source. The cache prefix points at an empty per-process directory, so no
    cache beside the source is ever read, and nothing is written.
    """
    previous = (sys.dont_write_bytecode, sys.pycache_prefix)
    scratch = tempfile.mkdtemp(prefix="work-supervisor-pyc-")
    sys.dont_write_bytecode = True
    sys.pycache_prefix = scratch

    def undo() -> None:
        sys.dont_write_bytecode, sys.pycache_prefix = previous
        shutil.rmtree(scratch, ignore_errors=True)

    return undo


def _read_plain(path: Path, limit: int) -> bytes | None:
    """The bytes of a plain file within *limit*; ``None`` when it is absent."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise _PinRefused(f"{path.name} cannot be read", unverifiable=True) from exc
    if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
        raise _PinRefused(f"{path.name} is not a plain file within its bound", unverifiable=True)
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as handle:
            return handle.read(limit + 1)
    except OSError as exc:
        raise _PinRefused(f"{path.name} cannot be read", unverifiable=True) from exc


def _scripts_digests(scripts: Path, prefix: str, found: dict[str, str]) -> None:
    """Add the sha256 of every file under *scripts*, in subdirectories too, to *found*.

    Every file counts, not only ``*.py``: a bytecode or extension module beside the
    scripts is importable, and so is a package directory. Only ``__pycache__`` is
    left out, whatever its kind, because the bytecode cache prefix keeps it from
    being read.
    """
    for path in sorted(scripts.iterdir()):
        if path.name == "__pycache__":
            continue
        if path.is_dir() and not path.is_symlink():
            _scripts_digests(path, f"{prefix}{path.name}/", found)
            continue
        data = _read_plain(path, _MAX_SOURCE_BYTES)
        if data is not None:
            found[f"{prefix}{path.name}"] = hashlib.sha256(data).hexdigest()


def _installed_digests(skill: Path) -> dict[str, str]:
    """sha256 of every file under the installed ``scripts/`` and of the policy and rules files."""
    found: dict[str, str] = {}
    try:
        _scripts_digests(skill / "scripts", "scripts/", found)
    except OSError as exc:
        raise _PinRefused("the installed scripts cannot be listed", unverifiable=True) from exc
    for name in _POLICY_FILES:
        data = _read_plain(skill / name, _MAX_SOURCE_BYTES)
        if data is not None:
            found[name] = hashlib.sha256(data).hexdigest()
    return found


def _find_dot_git(cwd: Path | None) -> tuple[Path, Path] | None:
    """The work tree root and its ``.git`` entry; ``None`` when there is no repository."""
    current = Path(cwd if cwd is not None else Path.cwd()).resolve()
    for directory in (current, *current.parents):
        dot_git = directory / ".git"
        try:
            os.lstat(dot_git)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise _PinRefused(".git cannot be read", unverifiable=True) from exc
        return directory, dot_git
    return None


def _git_dir(dot_git: Path) -> Path:
    """The Git directory a ``.git`` directory or gitfile names, by direct reads."""
    try:
        kind = os.lstat(dot_git).st_mode
    except OSError as exc:
        raise _PinRefused(".git cannot be read", unverifiable=True) from exc
    if stat.S_ISDIR(kind):
        return dot_git
    text = _read_plain(dot_git, 64 * 1024) if stat.S_ISREG(kind) else None
    match = re.fullmatch(r"gitdir: (.+?)\r?\n?", (text or b"").decode("utf-8", "replace"))
    if match is None:
        raise _PinRefused(".git is not a Git directory or a gitfile", unverifiable=True)
    target = dot_git.parent / match.group(1)
    try:
        named = os.lstat(target).st_mode
    except OSError as exc:
        raise _PinRefused(".gitfile target cannot be read", unverifiable=True) from exc
    if not stat.S_ISDIR(named):
        raise _PinRefused(".gitfile target is not a directory", unverifiable=True)
    return target


def _malformed(path: Path) -> _PinRefused:
    return _PinRefused(f"{path.name} is malformed", unverifiable=True)


def _read_record(path: Path, run_id: str) -> dict[str, Any] | None:
    """A store record of this run; ``None`` when absent, a refusal when it is not valid."""
    data = _read_plain(path, _MAX_PIN_BYTES)
    if data is None:
        return None
    try:
        record = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        record = None
    if (
        not isinstance(record, dict)
        or record.get("schema_version") != SCHEMA_VERSION
        or record.get("run_id") != run_id
    ):
        raise _malformed(path)
    return record


def _digest_map(record: dict[str, Any], key: str, path: Path) -> dict[str, str]:
    digests = record.get(key)
    if (
        not isinstance(digests, dict)
        or not digests
        or not all(isinstance(k, str) and _HEX_RE.fullmatch(str(v)) for k, v in digests.items())
    ):
        raise _malformed(path)
    return digests


def _pin(store: Path, run_id: str) -> tuple[str, dict[str, str]] | None:
    """The spec and digests a run pinned; ``None`` when it has no record."""
    path = store / "pins.json"
    record = _read_record(path, run_id)
    if record is None:
        return None
    if not isinstance(record.get("spec"), str):
        raise _malformed(path)
    return record["spec"], _digest_map(record, "digests", path)


def _latest_issuance(store: Path, *, standing: bool) -> dict[str, Any] | None:
    """The run's latest issuance record while it is open, with no mark of its own.

    With *standing*, an issuance refused and not yet cleared counts too: its residue
    stands until the run's own ``next`` clears it.
    """
    attempts = store / "attempts"
    try:
        names = {p.name for p in attempts.iterdir()}
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise _PinRefused("the attempt store cannot be listed", unverifiable=True) from exc
    recorded = sorted(n[:6] for n in names if re.fullmatch(r"\d{6}\.json", n))
    if not recorded:
        return None
    last = recorded[-1]
    if any(last + mark in names for mark in (".superseded", ".reported")):
        return None
    if last + ".refused.json" in names and not (standing and last + ".cleared" not in names):
        return None
    data = _read_plain(attempts / f"{recorded[-1]}.json", _MAX_SOURCE_BYTES)
    try:
        issued = json.loads((data or b"").decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        issued = None
    if not isinstance(issued, dict):
        raise _malformed(attempts / f"{recorded[-1]}.json")
    return issued


def _open_issuance(store: Path) -> dict[str, Any] | None:
    """The run's latest issuance record while it is open, with no mark of its own."""
    return _latest_issuance(store, standing=False)


def _regeneration_open(store: Path, request_id: str) -> bool:
    """Whether the run's latest issuance is that ``regenerate`` request, still open."""
    issued = _open_issuance(store)
    return (
        issued is not None
        and issued.get("kind") == "regenerate"
        and issued.get("request_id") == request_id
    )


def _open_regeneration(store: Path, run_id: str) -> dict[str, str] | None:
    """The pack source digests a ``regenerate`` request records, while it is open."""
    path = store / "regenerate.json"
    record = _read_record(path, run_id)
    if record is None:
        return None
    if not isinstance(record.get("request_id"), str):
        raise _malformed(path)
    source = _digest_map(record, "source", path)
    return source if _regeneration_open(store, record["request_id"]) else None


def _clean_spec(spec_dir: str) -> str | None:
    """*spec_dir* as a repository-relative POSIX path, or ``None`` when it is not one."""
    parts = [p for p in spec_dir.split("/") if p]
    if (
        not parts
        or spec_dir.startswith("/")
        or "\\" in spec_dir
        or ":" in spec_dir
        or any(p in (".", "..") for p in parts)
    ):
        return None
    return "/".join(parts)


def _working_run_id(root: Path, spec: str) -> str | None:
    """The run id on the first line of the spec's working ``approvals.jsonl``, if readable."""
    try:
        data = _read_plain(root.joinpath(*spec.split("/"), "delivery", "approvals.jsonl"),
                           _MAX_SOURCE_BYTES)
        first = json.loads(data.split(b"\n", 1)[0].decode("utf-8")) if data else None
    except (_PinRefused, UnicodeDecodeError, ValueError):
        return None
    run_id = first.get("run_id") if isinstance(first, dict) else None
    return run_id if isinstance(run_id, str) and _RUN_ID_RE.fullmatch(run_id) else None


def _recorded_spec(store: Path) -> str | None:
    """The spec a run's store directory recorded when it was created; ``None`` when unreadable."""
    data = _read_plain(store / "spec", 4096)
    return _clean_spec(data.decode("utf-8", "replace")) if data else None


def _case_exact(root: Path, spec: str) -> None:
    """Refuse a *spec* path that names a directory by other than its on-disk case.

    A case-insensitive filesystem resolves such a path to the tracked directory, but
    the pin records name the spec by its exact path, so the variant would match none.
    """
    current = root
    for part in spec.split("/"):
        try:
            names = [p.name for p in current.iterdir()]
        except OSError:
            return  # absent or unreadable: the later path check names it
        if part in names:
            current = current / part
            continue
        folded = unicodedata.normalize("NFC", part).casefold()
        if any(unicodedata.normalize("NFC", n).casefold() == folded for n in names):
            raise UsageError("<spec-dir> must match the case of the tracked path")
        return


def _store_absent(store: Path) -> bool:
    """Whether looking up *store* reports that nothing exists there; any other error refuses."""
    try:
        os.lstat(store)
    except FileNotFoundError:
        return True
    except OSError as exc:
        raise _PinRefused("the supervisor store cannot be inspected", unverifiable=True) from exc
    return False


# Only ``start`` can name the exit of a first admission nothing recorded: the check that
# finds it reads Git, which the entry point may not load before the pin check passes. Added
# only where a store directory exists, which a clone of a finished run does not have.
_START_NAMES_EXIT = (
    ". If HEAD holds the approval of a first admission this run never recorded, run start: "
    "it names the exit that undoes it"
)


def _preflight(
    verb: str, spec_dir: str, cwd: Path | None, installed: dict[str, str]
) -> set[str]:
    """Refuse unless the installed files match the pins, before any sibling loads.

    The runs come from the supervisor store, whose pin records name their spec, so a
    deleted or damaged working copy of the approvals hides nothing. The installed
    files must match the pins of the spec's own runs and of every run in the
    worktree whose store holds an open attempt or a refusal not yet cleared, so an
    edit made during one spec's attempt cannot run, or be pinned, under another.
    A run with no valid pin record refuses every verb but ``start``, the one that may
    record it, on the spec its store records, unless that spec's ``start`` marked it an
    orphan; a directory that records no spec refuses on every spec, and a damaged
    record refuses them all.
    The first admission has no run yet and pins the files itself. ``status`` alone
    passes a working run with no store directory (the lookup reports nothing there;
    any other error refuses), since a checkout that never ran the supervisor has no
    pins to compare; every other refusal here still applies to it.
    Returns the run ids whose pins, or open ``regenerate`` source digests, matched
    the installed files.
    """
    spec = _clean_spec(spec_dir)
    if spec is None:
        raise UsageError("<spec-dir> must be a repository-relative POSIX path")
    found = _find_dot_git(cwd)
    if found is None:
        return set()
    root, dot_git = found
    _case_exact(root, spec)
    git_dir = _git_dir(dot_git)
    base = git_dir / _STORE_ROOT
    try:
        names = sorted(p.name for p in base.iterdir() if _RUN_ID_RE.fullmatch(p.name))
    except FileNotFoundError:
        names = []
    except OSError as exc:
        raise _PinRefused("the supervisor store cannot be listed", unverifiable=True) from exc
    known: set[str] = set()
    guarded: list[tuple[Path, str, dict[str, str]]] = []
    for name in names:
        store = base / name
        pinned = _pin(store, name)
        recorded = _recorded_spec(store)
        if recorded is None:
            # A store directory is built whole, spec record included, so one without
            # it was tampered with; it refuses every spec until it is removed.
            raise _PinRefused(f"run {name} records no spec", unverifiable=True)
        if pinned is None:
            if (
                verb != "start"
                and recorded == spec
                and _read_plain(store / ORPHAN_FILE, 16) is None
            ):
                raise _PinRefused(
                    f"run {name} has no pin record{_START_NAMES_EXIT}", unverifiable=True
                )
            continue
        known.add(name)
        if pinned[0] == spec or _latest_issuance(store, standing=True) is not None:
            guarded.append((store, name, pinned[1]))
    working = _working_run_id(root, spec)
    if (
        working is not None
        and working not in known
        and verb != "start"
        and (verb != "status" or not _store_absent(base / working))
    ):
        # Plain text: a clone with committed records and no store looks the same here.
        raise _PinRefused("the supervisor's pin record is missing", unverifiable=True)
    matched: set[str] = set()
    for store, name, digests in guarded:
        if installed != digests and installed != _open_regeneration(store, name):
            raise _PinRefused("the installed supervisor differs from its pinned digests")
        matched.add(name)
    return matched


def _log_pin_event(spec_dir: str, cwd: Path | None) -> None:
    """Append one ``security-event.v1`` denial for an unverifiable pin check; best effort.

    Written only inside an existing, plain spec directory; the one directory it
    creates is ``.supervisor/``.
    """
    try:
        found = _find_dot_git(cwd)
    except _PinRefused:
        return
    spec = _clean_spec(spec_dir)
    if found is None or spec is None:
        return
    event = {
        "schema_version": SCHEMA_VERSION,
        "operation_id": "op-" + secrets.token_hex(16),
        "correlation_id": spec,
        "event_type": "supervisor-pin-check",
        "outcome": "denied",
        "reason_code": "supervisor-changed",
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    line = (json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    nonblock = getattr(os, "O_NONBLOCK", 0)  # a pipe planted there must not block the open
    try:
        current = found[0]
        for part in spec.split("/"):
            current = current / part
            if not stat.S_ISDIR(os.lstat(current).st_mode):
                return
        local = current / ".supervisor"
        try:
            info = os.lstat(local)
        except FileNotFoundError:
            local.mkdir(mode=0o700)
            info = os.lstat(local)
        if not stat.S_ISDIR(info.st_mode):
            return
        marker = local / ".gitignore"
        if not os.path.lexists(marker):
            fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(b"*\n")
        fd = os.open(
            local / "security-events.jsonl",
            os.O_WRONLY | os.O_APPEND | os.O_CREAT | nonblock | nofollow,
            0o600,
        )
        with os.fdopen(fd, "ab") as handle:
            if stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                handle.write(line)
    except OSError:
        return


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise UsageError(message)


def _hex_digest(value: str) -> str:
    """An argparse type: 64 lowercase hexadecimal characters, else a usage error."""
    if not _HEX_RE.fullmatch(value):
        raise argparse.ArgumentTypeError("must be 64 lowercase hexadecimal characters")
    return value


def _execution_id(value: str) -> str:
    """An argparse type: ``exec-`` and 32 lowercase hex digits, checked before any file opens."""
    if not re.fullmatch(r"exec-[0-9a-f]{32}", value):
        raise argparse.ArgumentTypeError("must be exec- and 32 lowercase hexadecimal digits")
    return value


def _line_range(value: str) -> tuple[int, int | None]:
    """An argparse type: ``N-M`` or ``N-`` with 1 <= N <= M."""
    match = re.fullmatch(r"(\d+)-(\d*)", value)
    if match is None or int(match[1]) < 1 or (match[2] and int(match[2]) < int(match[1])):
        raise argparse.ArgumentTypeError("must be N-M or N- with 1 <= N <= M")
    return int(match[1]), int(match[2]) if match[2] else None


def _bounded(low: int, high: int) -> Any:
    """An argparse type: an integer from *low* to *high*."""
    def parse(value: str) -> int:
        try:
            number = int(value)
        except ValueError as exc:
            raise argparse.ArgumentTypeError("must be an integer") from exc
        if not low <= number <= high:
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return number
    return parse


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="work-supervisor.py", description=__doc__.split("\n\n")[0])
    verbs = parser.add_subparsers(dest="verb", required=True, parser_class=_Parser)
    start = verbs.add_parser("start")
    start.add_argument("spec_dir")
    start.add_argument("--intent", required=True, choices=("code", "spec-plan"))
    start.add_argument("--code-trust", required=True, choices=("trusted", "untrusted"))
    start.add_argument("--authority-ref", required=True)
    start.add_argument("--review-authority-ref", required=True)
    start.add_argument("--review-run-id")
    start.add_argument("--allow-primary-checkout", action="store_true",
                       help="allow start in the primary checkout and record the override")
    start.add_argument("--approved-spec-digest", type=_hex_digest)
    start.add_argument("--approved-plan-digest", type=_hex_digest)
    start.add_argument("--launcher-sha256", type=_hex_digest)
    start.add_argument("--launcher")
    park = verbs.add_parser("park")
    park.add_argument("spec_dir")
    park.add_argument("--gate", required=True, choices=("spec-approved", "plan-approved"))
    park.add_argument("--intent", required=True, choices=("code", "spec-plan"))
    park.add_argument("--code-trust", required=True, choices=("trusted", "untrusted"))
    gates = verbs.add_parser("gates")
    execution = verbs.add_parser("execute-gates")
    execution.add_argument("spec_dir")
    execution.add_argument("--request", required=True)
    execution.add_argument("--report", metavar="RESULT", dest="report_result")
    output = verbs.add_parser("gate-output")
    output.add_argument("spec_dir")
    output.add_argument("--execution", required=True, type=_execution_id)
    output.add_argument("--command", required=True, type=_bounded(1, 10 ** 6),
                        dest="gate_command")
    output.add_argument("--stream", required=True, choices=("stdout", "stderr"))
    window = output.add_mutually_exclusive_group()
    window.add_argument("--lines", type=_line_range)
    window.add_argument("--tail", type=_bounded(1, 10 ** 9))
    output.add_argument("--max-bytes", type=_bounded(2048, 200000), default=12000)
    records = verbs.add_parser("commit-record")
    records.add_argument("spec_dir")
    records.add_argument("--manifest", required=True)
    correction = verbs.add_parser("correct-task")
    correction.add_argument("spec_dir")
    correction.add_argument("--task", required=True)
    correction.add_argument("--reason", required=True)
    concurrent = verbs.add_parser("run-concurrent")
    concurrent.add_argument("spec_dir")
    concurrent.add_argument("--request", required=True)
    nxt = verbs.add_parser("next")
    nxt.add_argument("spec_dir")
    report = verbs.add_parser("report")
    report.add_argument("spec_dir")
    report.add_argument("result")
    report.add_argument("--next", action="store_true", dest="then_next")
    status = verbs.add_parser("status")
    status.add_argument("spec_dir")
    status.add_argument("--json", action="store_true")
    status.add_argument("--check", action="store_true")
    resolve = verbs.add_parser("resolve-effect")
    resolve.add_argument("spec_dir")
    resolve.add_argument("--operation", required=True)
    resolve.add_argument("--decision", required=True)
    resolve.add_argument("--authority-ref", required=True)
    # Every verb already prints one JSON object, so the flag is read by nothing.
    for verb in (start, park, gates, execution, output, records, correction, concurrent, nxt,
                 report, resolve):
        verb.add_argument("--json", action="store_true")
    return parser


def _repo_root(cwd: Path | None) -> Path:
    """The repository root, found through the hardened Git helper."""
    git = _supervisor("_supervisor_git.py")
    try:
        return git.discover(cwd).root
    except git.SupervisorGitError as exc:
        if exc.code == "denied-git-unavailable":
            raise UsageError(f"cannot find the repository root: {exc}") from exc
        if exc.code == "unsupported-git-version":
            raise UsageError(f"{exc.code}: {exc}") from exc
        raise UsageError("run from inside a Git repository") from exc


def _spec_rel(root: Path, raw: str) -> str:
    """Confine <spec-dir> to the repository and return it repository-relative."""
    if not raw or "\\" in raw or raw.startswith("/") or ":" in raw:
        raise UsageError("<spec-dir> must be a repository-relative POSIX path")
    parts = [p for p in raw.strip("/").split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise UsageError("<spec-dir> must not contain . or .. segments")
    current = root
    for part in parts:
        current = current / part
        try:
            info = os.lstat(current)
        except FileNotFoundError as exc:
            raise UsageError(f"{raw} does not exist") from exc
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise UsageError(f"{raw} must be a plain directory inside the repository")
    return "/".join(parts)


def _read_result(path: str) -> Any:
    """Read the controller's result file as data: bounded, regular, JSON."""
    try:
        info = os.lstat(path)
    except OSError as exc:
        raise UsageError(f"cannot read {path}: {exc}") from exc
    if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_RESULT_BYTES:
        raise UsageError("the result must be a regular file of at most 16 MiB")
    with Path(path).open("rb") as handle:
        data = handle.read(_MAX_RESULT_BYTES + 1)
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UsageError("the result is not UTF-8 JSON") from exc


def _log_unverifiable(workspace: Any, code: str) -> None:
    """Write the security-event line an unverifiable Git check owes; best effort."""
    se = _supervisor("_security_events.py")
    event = se.SecurityEvent(
        schema_version=SCHEMA_VERSION,
        operation_id=se.make_operation_id(),
        correlation_id=workspace.spec_rel,
        event_type="supervisor-git-check",
        outcome="denied",
        reason_code=code,
        timestamp=workspace.clock(),
    )
    se.emit_denial_best_effort(workspace.local.security_sink(), event)


def _untrusted_unsafe_host_refusal(
    args: argparse.Namespace, workspace: Any
) -> dict[str, str] | None:
    """The refusal for untrusted or undetermined code on a host whose writes can race.

    Runs once the installed files are verified and before any verb or run lock,
    so a refusal writes nothing. ``start`` is judged by the trust it would
    record; every other verb by the latest approval pair committed at ``HEAD``.
    A host with race-free writes skips the check. ``gate-output`` writes nothing and
    skips it too. ``park`` is judged as trusted: its
    one write is a fixed-name file. A host that only path-checks its writes leaves a
    race window, accepted because the record's name and body are supervisor-derived
    with no controller free text; only a host that cannot confine writes refuses it.
    """
    if args.verb in ("park", "gates", "gate-output"):
        return None
    admission = _supervisor("_supervisor_admission.py")
    if admission.sibling("_confined_mutation.py").race_free_mutation():
        return None
    cause = ""
    if args.verb == "start":
        trust: str | None = args.code_trust
    else:
        # The cause travels only in the refusal: logging it would write the
        # security log through the very writes this refusal keeps untouched.
        trust, cause = admission.committed_code_trust(workspace)
    try:
        admission.refuse_untrusted_on_unsafe_host(trust, cause)
    except admission.Refusal as exc:
        return exc.as_dict()
    return None


def _next_payload(workspace: Any, admission: Any, loop: Any) -> dict[str, Any]:
    """What the ``next`` verb prints: the request, a refusal, or terminal.

    A terminal run releases its checkout claim, as a separate ``next`` call does.
    """
    payload: dict[str, Any] = loop.next_request(workspace)
    if payload.get("terminal"):
        admission.release_checkout(workspace, payload["run"]["run_id"])
    return payload


# The routing table is in references/session-resumption.md, step 3; a test pins these strings.
_ROUTE_STALE = (
    "Published completion is stale: bound content changed after it; nothing resumes this run."
)
_ROUTE_CAP = "Retry cap reached: stop and surface it; no replan or approval resets it."
_ROUTE_LEFTOVERS = "Remove or restore the paths the refusal detail names, then run next."
_ROUTE_REFUSED = "Refused ({code}, owner: {owner}): see supervisor.md, Refusals and their owners."
_ROUTE_PENDING_STEP = "Run next: it commits the pending regenerate step."
_ROUTE_TERMINAL = "Run status --check, then the Finish checklist and PR."
_ROUTE_HUMAN = (
    "Read this request's reason under Human decisions in supervisor.md: a named human "
    "answers some; for the rest fix the cause, then run next."
)
_ROUTE_STATUS_REQUEST = "Run next and answer the request it issues."
_ROUTE_NEXT_REQUEST = (
    "Do what supervisor.md, Request kinds says for this kind, then report the result with "
    "report <spec-dir> <result.json> --next."
)
_ROUTE_IDLE = "Run next."

# The running call: its verb and, once the workspace exists, the retry cap. ``_main``
# clears it on entry and exit, so an in-process caller never inherits another call's.
_ROUTING: dict[str, Any] = {}


def _route_for(verb: str, payload: dict[str, Any], cap: int | None) -> str:
    """The routing table's first matching row for a ``status`` or ``next`` answer, or ``""``.

    Rows are decided by value, not key presence: a status view always carries
    ``refusal: {}`` and ``request: None``.
    """
    refusal = payload.get("refusal")
    refusal = refusal if isinstance(refusal, dict) and refusal else None
    request = payload.get("request")
    request = request if isinstance(request, dict) else None
    human = request is not None and request.get("kind") == "human-decision"
    publication = payload.get("publication")
    if verb == "status":
        if isinstance(publication, dict) and publication.get("status") == "stale":
            return _ROUTE_STALE
        count = payload.get("retry_count")
        capped = (
            cap is not None
            and isinstance(count, int)
            and count >= cap
            and not payload.get("terminal")
            and publication is None
        )
    else:
        capped = human and request is not None and request.get("reason") == "retry-cap"
    if capped:
        return _ROUTE_CAP
    if refusal is not None:
        if refusal.get("code") == "recovery-leftovers":
            return _ROUTE_LEFTOVERS
        return _ROUTE_REFUSED.format(code=refusal.get("code"), owner=refusal.get("owner"))
    if verb == "status" and payload.get("pending_step"):
        return _ROUTE_PENDING_STEP
    if payload.get("terminal"):
        return _ROUTE_TERMINAL
    if human:
        return _ROUTE_HUMAN
    if request is not None:
        return _ROUTE_STATUS_REQUEST if verb == "status" else _ROUTE_NEXT_REQUEST
    return _ROUTE_IDLE if verb == "status" else ""


def _with_route(verb: str | None, payload: dict[str, Any]) -> dict[str, Any]:
    """*payload* plus ``route`` when it is a ``status`` or ``next`` run view or refusal."""
    if verb not in ("status", "next") or payload.get("error") == "usage":
        return payload
    refused = isinstance(payload.get("refusal"), dict) and bool(payload["refusal"])
    if not (refused or "run" in payload):
        return payload
    route = _route_for(verb, payload, _ROUTING.get("cap"))
    return {**payload, "route": route} if route else payload


def _emit(payload: dict[str, Any]) -> None:
    """Print one answer; a ``status`` or ``next`` answer also carries ``route``."""
    payload = _with_route(_ROUTING.get("verb"), payload)
    print(json.dumps(payload, indent=2, sort_keys=True))


def main(argv: list[str] | None = None, *, cwd: Path | None = None) -> int:
    """Run one verb from *cwd* (default: the process directory); the test seam."""
    undo = _isolate_bytecode()
    try:
        return _main(argv, cwd)
    finally:
        undo()


def _start_refuses_read_only(workspace: Any, admission: Any, args: argparse.Namespace) -> bool:
    """Whether one of ``start``'s own read-only refusals applies, in ``start``'s order.

    The digest check yields to it, so ``admission.start`` raises the original code.
    Nothing is written. The untrusted-unsafe-host refusal ran earlier in ``_main``.
    """
    roles = workspace.policy["authority_roles"]
    try:
        if workspace.attempts.standing_refusal() is not None:
            return True
        if not admission.check_authority_ref(
            args.authority_ref, roles["start_authority_ref"]
        ) or not admission.check_authority_ref(
            args.review_authority_ref, roles["start_review_authority_ref"]
        ):
            return True
        if args.intent not in admission.INTENTS or args.code_trust not in admission.CODE_TRUST:
            return True
        admission.check_git_config(workspace)
        spec_bytes = admission.artifact_bytes(workspace, "spec.md")
        plan_bytes = admission.artifact_bytes(workspace, "plan.md")
        if spec_bytes is None or plan_bytes is None:
            return False  # the digest check below declines it the same way
        admission._status_refusals(
            workspace, spec_bytes.decode("utf-8"), plan_bytes.decode("utf-8"), args.intent
        )
    except UnicodeDecodeError:
        return False  # not text: the digest check refuses it as unsafe content
    except (admission.Refusal, admission._git.SupervisorGitError):
        return True
    return False


def _precheck_start(workspace: Any, admission: Any, args: argparse.Namespace) -> Any:
    """``start``'s read-only digest check; it runs before any write.

    Decides from the committed approvals and the derived envelope whether ``start``
    would record a pair. When it would, reads both artifacts once and refuses in the
    documented order. Returns what it saw for ``admission.start``, or ``None`` when
    the state cannot be derived read-only, which leaves the locked decision to refuse.
    """
    gates = _supervisor("_supervisor_gates.py")
    if _start_refuses_read_only(workspace, admission, args):
        return None
    spec_bytes = admission.artifact_bytes(workspace, "spec.md")
    if spec_bytes is None:
        return None
    try:
        approvals = workspace.approvals("HEAD")
        refs, _cited = workspace.envelope(spec_bytes.decode("utf-8", "replace"))
    except (admission.Refusal, admission._git.SupervisorGitError):
        return None
    envelope = admission.sibling("_acceptance.py").derive_envelope(refs)
    fingerprint = envelope["envelope_fingerprint"]
    latest = approvals[-1] if approvals else None
    if (
        latest is not None
        and latest["envelope"]["envelope_fingerprint"] == fingerprint
        and latest["terminal_intent"] == args.intent
        and latest["code_trust"] == args.code_trust
    ):
        return admission.Prechecked(fingerprint, args.intent, args.code_trust)
    plan_bytes = admission.artifact_bytes(workspace, "plan.md")
    if plan_bytes is None:
        return None
    digests: dict[str, str] = {}
    refused: list[Any] = []
    for name, data in (("spec.md", spec_bytes), ("plan.md", plan_bytes)):
        try:
            digests[name] = gates.gate_digest(data, name=name)
        except gates.GateDigestRefused as exc:
            refused.append(exc)
    if refused:
        first = refused[0]
        detail = first.detail or "an artifact has no gate digest"
        raise admission.Refusal(first.code, "controller", detail)
    if args.approved_spec_digest is None or args.approved_plan_digest is None:
        raise admission.digest_refusal(
            "approval-digest-required",
            "start records an approval pair only with --approved-spec-digest and "
            "--approved-plan-digest",
        )
    if (
        args.approved_spec_digest != digests["spec.md"]
        or args.approved_plan_digest != digests["plan.md"]
    ):
        raise admission.digest_refusal(
            "approval-digest-mismatch",
            "an approved digest differs from the artifact's current gate digest",
        )
    return admission.Prechecked(fingerprint, args.intent, args.code_trust, spec_bytes, plan_bytes)


def _gates(cwd: Path | None) -> int:
    """List the parked gates; read-only, with no spec directory and no pin check."""
    try:
        root = _repo_root(cwd)
        admission = _supervisor("_supervisor_admission.py")
        gates = _supervisor("_supervisor_gates.py")
        listing = gates.list_gates(root, admission)
    except UsageError:
        raise
    except Exception as exc:  # noqa: BLE001 - every verb ends in one JSON object
        if hasattr(exc, "as_dict"):
            refusal = exc.as_dict()
        elif hasattr(exc, "code"):
            refusal = {"code": exc.code, "owner": "controller", "detail": str(exc)}
        else:
            frame = traceback.extract_tb(exc.__traceback__)[-1]
            refusal = {
                "code": "internal-error",
                "owner": "skill maintainer",
                "detail": f"{type(exc).__name__}: {exc} at "
                f"{Path(frame.filename).name}:{frame.lineno}",
            }
        _emit({"refusal": refusal})
        return EXIT_REFUSED
    _emit({"gates": listing})
    return EXIT_OK


def _refusal_payload(exc: Exception, workspace: Any) -> dict[str, Any]:
    """Map an exception a verb raised to the one refusal object it prints."""
    admission = _supervisor("_supervisor_admission.py")
    commit = _supervisor("_supervisor_commit.py")
    statelock = commit.sibling("_statelock.py")
    if isinstance(exc, admission.Refusal):
        return exc.as_dict()
    if isinstance(exc, commit.SupervisorGitError):
        if exc.unverifiable:
            _log_unverifiable(workspace, exc.code)
        return {"code": exc.code, "owner": "controller", "detail": str(exc)}
    if isinstance(exc, statelock.StateLockError):
        # Includes a lock held past its stale window and then lost mid-step.
        return {
            "code": "run-locked",
            "owner": "controller",
            "detail": f"{type(exc).__name__}: {exc}",
        }
    # A defect in this script, not in the records: name where it was raised.
    frame = traceback.extract_tb(exc.__traceback__)[-1]
    return {
        "code": "internal-error",
        "owner": "skill maintainer",
        "detail": f"{type(exc).__name__}: {exc} at {Path(frame.filename).name}:{frame.lineno}",
    }


def _main(argv: list[str] | None, cwd: Path | None) -> int:
    _ROUTING.clear()
    try:
        return _dispatch(argv, cwd)
    finally:
        _ROUTING.clear()


def _dispatch(argv: list[str] | None, cwd: Path | None) -> int:
    spec_dir = ""
    try:
        args = _parser().parse_args(argv)
        _ROUTING["verb"] = args.verb
        if args.verb == "gates":
            return _gates(cwd)
        spec_dir = args.spec_dir
        installed = _installed_digests(_SCRIPTS_DIR.parent)
        matched = _preflight(args.verb, args.spec_dir, cwd, installed)
        root = _repo_root(cwd)
        spec_rel = _spec_rel(root, args.spec_dir)
        result_path = (
            args.result if args.verb == "report"
            else args.report_result if args.verb == "execute-gates" else None
        )
        result_data = _read_result(result_path) if result_path is not None else None
    except UsageError as exc:
        _emit({"error": "usage", "detail": str(exc)})
        return EXIT_USAGE
    except _PinRefused as exc:
        if exc.unverifiable:
            _log_pin_event(spec_dir, cwd)
        refusal = {"code": "supervisor-changed", "owner": "controller", "detail": str(exc)}
        _emit({"refusal": refusal})
        return EXIT_REFUSED
    admission = _supervisor("_supervisor_admission.py")
    loop = _supervisor("_supervisor_loop.py")
    commit = _supervisor("_supervisor_commit.py")
    try:
        workspace = admission.Workspace(root, spec_rel)
    except admission.Refusal as exc:  # an invalid installed policy
        _emit({"refusal": exc.as_dict()})
        return EXIT_REFUSED
    try:
        # Converted as ``status --check`` converts it; the policy loader does not check it.
        _ROUTING["cap"] = int(workspace.policy["implementation_retry_cap"])
    except (LookupError, TypeError, ValueError, ArithmeticError):
        # An unreadable cap loses only row 2's route; every verb keeps its output.
        _ROUTING["cap"] = None
    workspace.attempts.installed = installed
    workspace.attempts.pre_import_matched = matched
    try:
        # Before any ref is read: the product ref needs Git's files ref storage.
        admission.refuse_unsupported_ref_storage(workspace)
    except admission.Refusal as exc:
        if args.verb == "status":
            _emit({"run": {}, "refusal": exc.as_dict(), "terminal": False})
            return EXIT_REFUSED if args.check else EXIT_OK
        _emit({"refusal": exc.as_dict()})
        return EXIT_REFUSED
    except commit.SupervisorGitError as exc:
        if exc.unverifiable:
            _log_unverifiable(workspace, exc.code)
        _emit({"refusal": {"code": exc.code, "owner": "controller", "detail": str(exc)}})
        return EXIT_REFUSED
    unsafe = _untrusted_unsafe_host_refusal(args, workspace)
    if unsafe is not None:
        _emit({"refusal": unsafe})
        return EXIT_REFUSED
    try:
        # Read-only, and before the first write (the pin check's orphan mark, the lock).
        prechecked = _precheck_start(workspace, admission, args) if args.verb == "start" else None
        if args.verb != "start":
            workspace.attempts.check_pins(args.verb)
        if args.verb == "park":
            gates = _supervisor("_supervisor_gates.py")
            _emit(
                gates.park(
                    workspace,
                    admission,
                    gate=args.gate,
                    intent=args.intent,
                    code_trust=args.code_trust,
                )
            )
            return EXIT_OK
        if args.verb == "start":
            with admission.checkout_admission(
                workspace, allow_primary_checkout=args.allow_primary_checkout,
            ), workspace.run_lock():
                budget = loop.prepare_review_budget(workspace, args.review_run_id)
                workspace.attempts.check_pins(args.verb)
                outcome = admission.start(
                    workspace,
                    intent=args.intent,
                    code_trust=args.code_trust,
                    authority_ref=args.authority_ref,
                    review_authority_ref=args.review_authority_ref,
                    review_budget=budget,
                    allow_primary_checkout=args.allow_primary_checkout,
                    prechecked=prechecked,
                    launcher_sha256=args.launcher_sha256,
                    launcher_path=args.launcher,
                )
                # A retried first admission may have recovered pins but no budget file.
                loop.save_review_budget(
                    workspace, loop.State(run_id=outcome["run_id"], review_budget=budget),
                )
                state = loop.derive(workspace)
                loop.save_review_budget(workspace, state)
                if state.refusal is None:
                    workspace.local.reconcile_events(state.run_id, state.commits)
                    action = loop.Action("terminal") if outcome["status"] == "terminal" else None
                    workspace.local.write_run(loop.run_status(workspace, state, action))
            if state.refusal is None and loop.is_terminal(workspace, state):
                admission.release_checkout(workspace, outcome["run_id"])
            _emit(outcome)
            return EXIT_OK
        if args.verb == "next":
            payload = _next_payload(workspace, admission, loop)
            _emit(payload)
            return EXIT_REFUSED if "refusal" in payload else EXIT_OK
        if args.verb == "report":
            outcome = loop.report(workspace, result_data)
            if not args.then_next:
                _emit(outcome)
                return EXIT_OK
            # Admitted: the report is committed, so any failure of the ``next`` part
            # prints under ``next`` and keeps ``admitted``.
            try:
                workspace.attempts.check_pins("next")
                payload = _next_payload(workspace, admission, loop)
            except Exception as exc:  # noqa: BLE001 - the report is already committed
                payload = {"refusal": _refusal_payload(exc, workspace)}
            _emit({"admitted": outcome["admitted"], "next": _with_route("next", payload)})
            return EXIT_REFUSED if "refusal" in payload else EXIT_OK
        if args.verb == "commit-record":
            _emit(loop.commit_record(workspace, args.manifest))
            return EXIT_OK
        if args.verb == "correct-task":
            _emit(loop.correct_task(workspace, args.task, args.reason))
            return EXIT_OK
        if args.verb == "gate-output":
            execution = _supervisor("_supervisor_execution.py")
            try:
                _emit(execution.gate_output(
                    workspace, args.execution, args.gate_command, args.stream,
                    lines=args.lines, tail=(args.tail or 50) if args.lines is None else None,
                    max_bytes=args.max_bytes))
            except execution.ExecutionRefused as exc:
                _emit({"refusal": {"code": "gate-output-refused", "owner": "controller",
                                   "detail": str(exc)}})
                return EXIT_REFUSED
            return EXIT_OK
        if args.verb == "execute-gates":
            executed = loop.execute_gates(workspace, args.request, result_data)
            if result_data is None or executed["execution"]["outcome"] != "passed":
                _emit(executed)
                return EXIT_OK
            # Passed: report the validated result, as a separate ``report`` call would.
            try:
                workspace.attempts.check_pins("report")
                admitted = loop.report(workspace, result_data)
            except Exception as exc:  # noqa: BLE001 - the gates already ran
                _emit({**executed, "refusal": _refusal_payload(exc, workspace)})
                return EXIT_REFUSED
            _emit({**executed, "admitted": admitted["admitted"]})
            return EXIT_OK
        if args.verb == "run-concurrent":
            _emit(_supervisor("_supervisor_concurrent.py").run_concurrent(workspace, args.request))
            return EXIT_OK
        if args.verb == "resolve-effect":
            effects = _supervisor("_supervisor_effects.py")
            _emit(
                effects.resolve_effect(
                    workspace,
                    operation=args.operation,
                    decision=args.decision,
                    authority_ref=args.authority_ref,
                )
            )
            return EXIT_OK
        view = loop.status(workspace)
        view["verification"] = workspace.attempts.verification
        run_id = view.get("run", {}).get("run_id")
        if run_id and not view["terminal"] and "publication" not in view:
            view["run_store"] = str(workspace.git._store_dir(run_id))
            view["worktree_removal_warning"] = "Removing the worktree discards the run store."

        _emit(view)
        if not args.check or view["terminal"] or "publication" in view:
            return EXIT_OK
        if view["retry_count"] >= int(workspace.policy["implementation_retry_cap"]):
            return EXIT_CAP
        return EXIT_REFUSED if view.get("refusal") else EXIT_OK
    except Exception as exc:  # noqa: BLE001 - every verb ends in one JSON object
        _emit({"refusal": _refusal_payload(exc, workspace)})
        return EXIT_REFUSED


if __name__ == "__main__":
    sys.exit(main())
