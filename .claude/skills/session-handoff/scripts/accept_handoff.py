#!/usr/bin/env python3
"""Check a child session's handoff with one command, independently.

The handoff file is written by the child, so it is untrusted data: it names
commits, paths and digests, but no command, and nothing read from it is printed
except a gate name that passed validation. The coordinator re-runs only the
gate commands it passes on its own command line.

The child's repository is untrusted too. Every Git check runs in a fresh
repository this script owns, holding only the named commits' objects copied
from the child, so the child's refs, replace refs, grafts, config,
sparse-checkout and hooks cannot change a verdict.

Exit codes: 0 every check passed, 1 a check failed, 2 refused.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess  # nosec B404  # list argv, no shell
import sys
import tempfile
import time
from collections.abc import Generator
from pathlib import Path
from types import ModuleType
from typing import Any, BinaryIO, NoReturn

SCHEMA_ID = "session-handoff/v1"
MAX_HANDOFF_BYTES = 256 * 1024
MAX_CHANGED_PATHS = 5000
MAX_ARTIFACTS = 1000
MAX_CLAIMED_GATES = 100
MAX_CLI_GATES = 10
MAX_PATH_CHARS = 4096
MAX_WIDTH = 300
GIT_TIMEOUT = 120
MIN_GIT_VERSION = (2, 45, 1)
MAX_GATE_TIMEOUT = 86400
LISTED_FAILURES = 5
MAX_ARTIFACT_BYTES = 256 * 1024 * 1024
MAX_TOTAL_ARTIFACT_BYTES = 1024 * 1024 * 1024

COMMIT_RE = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
GATE_NAME_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
DRIVE_RE = re.compile(r"[A-Za-z]:")


class Refusal(Exception):
    """Input or environment the script will not check; exit 2."""


class Interrupted(BaseException):
    """SIGINT or SIGTERM arrived; unwind so the gate group is killed and files removed.

    ``left`` names the temporary directory when it could not be removed.
    """

    def __init__(self, left: str | None = None) -> None:
        super().__init__(left)
        self.left = left


_SIGNALS = {"deferred": False, "pending": False}


def _ignore_signals() -> None:
    """Stop SIGINT and SIGTERM from interrupting the unwinding that follows."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)


def _raise_interrupted(signum: int, frame: object) -> None:
    """Unwind so ``finally`` blocks run to the end, or defer inside a critical step."""
    if _SIGNALS["deferred"]:
        _SIGNALS["pending"] = True
        return
    _ignore_signals()
    raise Interrupted


@contextlib.contextmanager
def _deferred_signals() -> Generator[None, None, None]:
    """Hold SIGINT and SIGTERM as pending while a step must not be cut short."""
    before = _SIGNALS["deferred"]
    _SIGNALS["deferred"] = True
    try:
        yield
    finally:
        _SIGNALS["deferred"] = before


def _take_pending() -> bool:
    """Clear a deferred signal; return whether one was pending.

    When one was, further signals are ignored so the unwinding that follows
    runs to the end.
    """
    if not _SIGNALS["pending"]:
        return False
    _SIGNALS["pending"] = False
    _ignore_signals()
    return True


def _raise_if_pending() -> None:
    """Raise the interrupt a deferred signal left pending."""
    if _take_pending():
        raise Interrupted


class _Parser(argparse.ArgumentParser):
    """An argument parser whose errors are one line instead of usage text."""

    def error(self, message: str) -> NoReturn:
        raise Refusal(message)


def clip(line: str) -> str:
    """Return ``line`` cut to the output width."""
    return line if len(line) <= MAX_WIDTH else line[: MAX_WIDTH - 1] + "…"


# ── Handoff validation (mirrors contracts/jsonschema/session-handoff.v1) ──────


def _is_relative_path(value: object) -> bool:
    """Return whether ``value`` is a confined relative POSIX path string."""
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_PATH_CHARS:
        return False
    if value.startswith("/") or "\\" in value or DRIVE_RE.match(value):
        return False
    if any(ord(char) < 0x20 for char in value):
        return False
    return all(part not in ("", ".", "..") for part in value.split("/"))


def _exact_keys(value: object, required: set[str], optional: set[str] = frozenset()) -> bool:
    """Return whether ``value`` is an object with exactly the allowed keys."""
    if not isinstance(value, dict):
        return False
    keys = set(value)
    return required <= keys <= required | optional


def validate_handoff(data: object) -> dict[str, Any]:
    """Return ``data`` when it satisfies the v1 format; raise Refusal otherwise.

    Messages name the rule, never the offending value.
    """
    top = {"schema", "base", "head", "changed_paths", "artifacts", "gates"}
    if not _exact_keys(data, top):
        raise Refusal("handoff must be an object with exactly the v1 fields")
    assert isinstance(data, dict)
    if data["schema"] != SCHEMA_ID:
        raise Refusal(f"handoff schema must be {SCHEMA_ID}")
    for field in ("base", "head"):
        if not isinstance(data[field], str) or not COMMIT_RE.fullmatch(data[field]):
            raise Refusal(f"handoff {field} must be a full lowercase commit id")
    paths = data["changed_paths"]
    if not isinstance(paths, list) or len(paths) > MAX_CHANGED_PATHS:
        raise Refusal(f"changed_paths must be a list of at most {MAX_CHANGED_PATHS}")
    if not all(_is_relative_path(p) for p in paths) or len(set(paths)) != len(paths):
        raise Refusal("changed_paths must be unique confined relative paths")
    artifacts = data["artifacts"]
    if not isinstance(artifacts, list) or len(artifacts) > MAX_ARTIFACTS:
        raise Refusal(f"artifacts must be a list of at most {MAX_ARTIFACTS}")
    for item in artifacts:
        if not _exact_keys(item, {"path", "sha256"}):
            raise Refusal("each artifact must have exactly path and sha256")
        if not _is_relative_path(item["path"]):
            raise Refusal("artifact path must be a confined relative path")
        if not isinstance(item["sha256"], str) or not SHA256_RE.fullmatch(item["sha256"]):
            raise Refusal("artifact sha256 must be 64 lowercase hex characters")
    gates = data["gates"]
    if not isinstance(gates, dict) or len(gates) > MAX_CLAIMED_GATES:
        raise Refusal(f"gates must be an object of at most {MAX_CLAIMED_GATES}")
    for name, claim in gates.items():
        if not GATE_NAME_RE.fullmatch(name):
            raise Refusal("gate names must match ^[a-z0-9][a-z0-9._-]{0,63}$")
        if not _exact_keys(claim, {"exit_code"}, {"log"}):
            raise Refusal("each gate must have exit_code and optionally log")
        code = claim["exit_code"]
        if isinstance(code, float) and code.is_integer():
            code = claim["exit_code"] = int(code)
        if not isinstance(code, int) or isinstance(code, bool) or not 0 <= code <= 255:
            raise Refusal("gate exit_code must be an integer from 0 to 255")
        if "log" in claim and not _is_relative_path(claim["log"]):
            raise Refusal("gate log must be a confined relative path")
    return data


def load_handoff(path: Path) -> dict[str, Any]:
    """Read, size-check, parse and validate the handoff file."""
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_HANDOFF_BYTES + 1)
    except OSError as exc:
        raise Refusal(f"cannot read the handoff file: {exc.strerror}") from exc
    if len(raw) > MAX_HANDOFF_BYTES:
        raise Refusal("handoff file is over 256 KiB")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise Refusal("handoff file is not valid UTF-8 JSON") from exc
    except RecursionError as exc:
        raise Refusal("handoff file is nested too deeply") from exc
    return validate_handoff(data)


# ── Command line ──────────────────────────────────────────────────────────────


def parse_gate(value: str) -> tuple[str, list[str]]:
    """Split a ``NAME=COMMAND`` value into a validated name and argv."""
    name, sep, command = value.partition("=")
    if not sep:
        raise Refusal("--gate must be NAME=COMMAND")
    if not GATE_NAME_RE.fullmatch(name):
        raise Refusal("--gate name must match ^[a-z0-9][a-z0-9._-]{0,63}$")
    try:
        argv = shlex.split(command)
    except ValueError as exc:
        raise Refusal("--gate command cannot be split into arguments") from exc
    if not argv:
        raise Refusal("--gate command is empty")
    return name, argv


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse and range-check the command line."""
    parser = _Parser(prog="accept_handoff.py")
    parser.add_argument("handoff", type=Path)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--target")
    parser.add_argument("--gate", action="append", default=[])
    parser.add_argument("--gate-timeout", type=int, default=1800)
    parser.add_argument("--fetch-timeout", type=int, default=600)
    args = parser.parse_args(argv)
    if len(args.gate) > MAX_CLI_GATES:
        raise Refusal(f"at most {MAX_CLI_GATES} --gate values")
    if not 1 <= args.gate_timeout <= MAX_GATE_TIMEOUT:
        raise Refusal(f"--gate-timeout must be 1 to {MAX_GATE_TIMEOUT} seconds")
    if not 1 <= args.fetch_timeout <= MAX_GATE_TIMEOUT:
        raise Refusal(f"--fetch-timeout must be 1 to {MAX_GATE_TIMEOUT} seconds")
    gates = [parse_gate(value) for value in args.gate]
    if len({name for name, _ in gates}) != len(gates):
        raise Refusal("--gate names must be unique")
    args.gates = gates
    if args.target is not None and not COMMIT_RE.fullmatch(args.target):
        raise Refusal("--target must be a full lowercase commit id")
    return args


# ── Git ───────────────────────────────────────────────────────────────────────


def _git_env() -> dict[str, str]:
    """Return the environment with every Git relocation or config variable removed.

    Replace objects are off and Git LFS smudging is skipped, so no commit is
    rewritten and no transfer program runs during a checkout.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    env["GIT_LFS_SKIP_SMUDGE"] = "1"
    return env


def git(
    cwd: Path, *args: str, stdin: str | None = None, timeout: float = GIT_TIMEOUT
) -> subprocess.CompletedProcess[str]:
    """Run one hardened Git command in ``cwd`` and return its result."""
    return subprocess.run(  # nosec B603 B607  # list argv, no shell; git from PATH
        [
            "git", "-C", str(cwd),
            "-c", "core.fsmonitor=false",
            "-c", f"core.hooksPath={os.devnull}",
            "-c", "core.useReplaceRefs=false",
            "-c", "submodule.recurse=false",
            *args,
        ],
        input=stdin,
        stdin=None if stdin is not None else subprocess.DEVNULL,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        env=_git_env(),
        check=False,
    )


def _git_ok(
    cwd: Path, *args: str, stdin: str | None = None, timeout: float = GIT_TIMEOUT
) -> subprocess.CompletedProcess[str] | None:
    """Run Git; return the result, or None when Git failed to start or timed out."""
    try:
        return git(cwd, *args, stdin=stdin, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _iso_git(
    iso: Path, *args: str, stdin: str | None = None, timeout: float = GIT_TIMEOUT
) -> subprocess.CompletedProcess[str] | None:
    """Run Git in the isolated bare repository, naming it explicitly.

    An explicit ``--git-dir`` keeps the script working under a user-level
    ``safe.bareRepository=explicit``.
    """
    return _git_ok(iso, f"--git-dir={iso}", *args, stdin=stdin, timeout=timeout)


def require_git_version() -> None:
    """Refuse when Git is missing or older than the isolation design relies on.

    Git 2.45.1 stops ``upload-pack`` in the child from lazily fetching from a
    promisor remote the child's config names.
    """
    result = _git_ok(Path.cwd(), "--version")
    if result is None or result.returncode != 0:
        raise Refusal("git is not available")
    found = re.match(r"git version (\d+)\.(\d+)(?:\.(\d+))?", result.stdout.strip())
    if found is None:
        raise Refusal("cannot read the Git version")
    version = tuple(int(part or 0) for part in found.groups())
    if version < MIN_GIT_VERSION:
        raise Refusal("Git 2.45.1 or later is required")


def resolve_child(repo: Path) -> Path:
    """Return the child repository directory exactly as the coordinator named it.

    Git discovery is not used, so the child's ``core.worktree`` or a parent
    directory cannot move the root.
    """
    try:
        root = repo.resolve(strict=True)
    except OSError as exc:
        raise Refusal("--repo does not exist") from exc
    if not root.is_dir() or not (root / ".git").exists():
        raise Refusal("--repo must be the top directory of a Git working tree")
    return root


def refuse_local_filters(root: Path) -> None:
    """Refuse when the child's repository-local config defines a filter driver.

    The isolated repository never reads the child's config; this refusal is
    defence in depth that the repository owner chose. User-level config stays
    trusted.
    """
    for scope in ("--local", "--worktree"):
        result = _git_ok(root, "config", scope, "--includes", "--get-regexp", r"^filter\.")
        if result is None:
            raise Refusal("cannot read the repository's Git config")
        if result.returncode == 0 and result.stdout.strip():
            raise Refusal(
                "repository-local Git config defines a filter driver;"
                " remove it to check this handoff"
            )
        if result.returncode not in (0, 1):
            if scope == "--worktree":
                continue
            raise Refusal("cannot read the repository's Git config")


def refuse_shallow_child(child: Path) -> None:
    """Refuse a shallow child before any fetch, so a commit hidden past its boundary
    reads as shallow rather than missing."""
    result = _git_ok(child, "rev-parse", "--is-shallow-repository")
    if result is None or result.returncode != 0:
        raise Refusal("cannot read --repo as a Git repository")
    if result.stdout.strip() != "false":
        raise Refusal("the child's history is shallow; fetch its full history first")


def object_format(child: Path) -> str:
    """Return the child's object format, so its commit IDs fetch into the copy."""
    result = _git_ok(child, "rev-parse", "--show-object-format")
    found = result.stdout.strip() if result is not None and result.returncode == 0 else ""
    if found not in ("sha1", "sha256"):
        raise Refusal("cannot read --repo's object format")
    return found


def isolate(
    holder: Path, child: Path, commits: dict[str, str], fetch_timeout: int
) -> tuple[Path, set[str]]:
    """Copy the named commits from the child into a fresh coordinator-owned repository.

    Only objects travel: the child's refs, replace refs, grafts, config,
    sparse-checkout and hooks stay behind. Returns the repository path and the
    labels whose commit could not be fetched. Refuses when the copied history
    is shallow.
    """
    iso = holder / "iso.git"
    created = _git_ok(
        holder, "init", "--bare", "--quiet", f"--object-format={object_format(child)}", str(iso)
    )
    if created is None or created.returncode != 0:
        raise Refusal("cannot create the isolated repository")
    missing: set[str] = set()
    deadline = time.monotonic() + fetch_timeout
    for label, commit in commits.items():
        remaining = deadline - time.monotonic()
        fetched = None
        if remaining > 0:
            fetched = _iso_git(
                iso, "-c", "protocol.file.allow=always", "fetch", "--quiet", "--no-tags",
                "--no-write-fetch-head", "--no-recurse-submodules", "--update-shallow",
                str(child), f"{commit}:refs/handoff/{label}",
                timeout=remaining,
            )
        ref = f"refs/handoff/{label}"
        stored = _iso_git(iso, "rev-parse", "--verify", "--quiet", ref)
        kind = _iso_git(iso, "cat-file", "-t", ref)
        if (
            fetched is None or fetched.returncode != 0
            or stored is None or stored.stdout.strip() != commit
            or kind is None or kind.stdout.strip() != "commit"
        ):
            missing.add(label)
    shallow = _iso_git(iso, "rev-parse", "--is-shallow-repository")
    if shallow is None or shallow.returncode != 0:
        raise Refusal("cannot read the isolated repository")
    if shallow.stdout.strip() != "false":
        raise Refusal("the child's history is shallow; fetch its full history first")
    return iso, missing


def is_ancestor(iso: Path, older: str, newer: str) -> bool | None:
    """Return whether ``older`` is an ancestor of ``newer``; None if Git failed."""
    result = _iso_git(iso, "merge-base", "--is-ancestor", older, newer)
    if result is None or result.returncode not in (0, 1):
        return None
    return result.returncode == 0


# ── Checks ────────────────────────────────────────────────────────────────────


def check_fetch(missing: set[str]) -> tuple[bool, str]:
    """Fail when base or head could not be copied from the child."""
    lost = sorted(missing & {"base", "head"})
    if lost:
        return False, f"fetch: FAIL ({' and '.join(lost)} not found in --repo)"
    return True, "fetch: PASS"


def check_ancestry(iso: Path, base: str, head: str) -> tuple[bool, str]:
    """Fail when base is not an ancestor of head."""
    verdict = is_ancestor(iso, base, head)
    if verdict is None:
        return False, "ancestry: FAIL (base or head is not a known commit)"
    if verdict:
        return True, "ancestry: PASS"
    return False, "ancestry: FAIL (base is not an ancestor of head)"


def check_changed_paths(iso: Path, base: str, head: str, claimed: list[str]) -> tuple[bool, str]:
    """Compare the claimed path set with Git's, counting a rename as two paths."""
    result = _iso_git(
        iso, "diff", "--name-only", "--no-renames", "--no-ext-diff", "--no-textconv", "-z",
        base, head, "--",
    )
    if result is None or result.returncode != 0:
        return False, "changed-paths: FAIL (cannot diff base and head)"
    actual = {p for p in result.stdout.split("\x00") if p}
    expected = set(claimed)
    missing, extra = len(actual - expected), len(expected - actual)
    if missing or extra:
        return False, f"changed-paths: FAIL ({missing} missing, {extra} extra)"
    return True, f"changed-paths: PASS ({len(actual)} paths)"


def _load_file_safety() -> ModuleType:
    """Load the co-located confinement helper under a private module name."""
    here = Path(__file__).resolve().parent / "file_safety.py"
    spec = importlib.util.spec_from_file_location("_session_handoff_file_safety", here)
    if spec is None or spec.loader is None:
        raise Refusal("the confinement helper is missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _hash_stream(stream: BinaryIO, limit: int) -> tuple[str, int] | None:
    """Hash at most ``limit`` bytes; return the digest and size, or None when over."""
    digest = hashlib.sha256()
    size = 0
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        size += len(chunk)
        if size > limit:
            return None
        digest.update(chunk)
    return digest.hexdigest(), size


def _tracked_blob(iso: Path, head: str, path: str) -> tuple[str, int] | None:
    """Return the blob id and size of ``path`` at head, or None when it is not a file."""
    result = _iso_git(iso, "cat-file", "--batch-check", stdin=f"{head}:{path}\n")
    if result is None or result.returncode != 0:
        return None
    fields = result.stdout.split()
    if len(fields) != 3 or fields[1] != "blob" or not fields[2].isdigit():
        return None
    return fields[0], int(fields[2])


def _hash_blob(iso: Path, blob: str, limit: int) -> tuple[str, int] | None:
    """Hash one blob from the isolated repository without loading it wholly."""
    with subprocess.Popen(  # nosec B603 B607  # list argv, no shell; git from PATH
        ["git", f"--git-dir={iso}", "cat-file", "blob", blob],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env=_git_env(),
    ) as process:
        assert process.stdout is not None
        hashed = _hash_stream(process.stdout, limit)
        if hashed is None:
            process.kill()
        returncode = process.wait(timeout=GIT_TIMEOUT)
    return hashed if returncode == 0 else None


def _hash_untracked(
    safety: ModuleType, child: Path, path: str, limit: int
) -> tuple[str, int] | None:
    """Hash one confined regular file in the child's directory, within ``limit``."""
    try:
        with safety._open_confined_regular_file(child, child / path, max_bytes=limit) as handle:
            return _hash_stream(handle, limit)
    except (OSError, ValueError):
        return None


def check_artifacts(
    iso: Path, child: Path, head: str, artifacts: list[dict[str, str]]
) -> tuple[bool, str]:
    """Rehash every artifact and compare digests.

    A path tracked at head is hashed from the isolated repository's blob; any
    other path is hashed from the child's directory. Each file is capped at
    MAX_ARTIFACT_BYTES and the run at MAX_TOTAL_ARTIFACT_BYTES.
    """
    safety = _load_file_safety()
    failures: list[str] = []
    budget = MAX_TOTAL_ARTIFACT_BYTES
    for index, item in enumerate(artifacts, start=1):
        limit = min(MAX_ARTIFACT_BYTES, budget)
        blob = _tracked_blob(iso, head, item["path"])
        if blob is not None and blob[1] > limit:
            hashed = None
        elif blob is not None:
            hashed = _hash_blob(iso, blob[0], limit)
        else:
            hashed = _hash_untracked(safety, child, item["path"], limit)
        if hashed is None:
            failures.append(f"#{index} unreadable or over the size cap")
            continue
        budget -= hashed[1]
        if hashed[0] != item["sha256"]:
            failures.append(f"#{index} digest mismatch")
    passed = len(artifacts) - len(failures)
    if not failures:
        return True, f"artifacts: PASS ({passed}/{len(artifacts)})"
    shown = ", ".join(failures[:LISTED_FAILURES])
    more = f", {len(failures) - LISTED_FAILURES} more" if len(failures) > LISTED_FAILURES else ""
    return False, clip(f"artifacts: FAIL ({shown}{more}; {passed}/{len(artifacts)} pass)")


def check_freshness(
    iso: Path, target: str | None, head: str, missing: set[str]
) -> tuple[bool, str]:
    """Fail when the target commit is not contained in head."""
    if target is None:
        return True, "freshness: not checked"
    if "target" in missing:
        return False, "freshness: FAIL (--target commit not found in --repo)"
    verdict = is_ancestor(iso, target, head)
    if verdict is None:
        return False, "freshness: FAIL (cannot compare --target with head)"
    if verdict:
        return True, "freshness: PASS"
    count = _iso_git(iso, "rev-list", "--count", target, f"^{head}")
    behind = count.stdout.strip() if count is not None and count.returncode == 0 else "some"
    return False, f"freshness: FAIL (target has {behind} commits not in head)"


# ── Gate processes and cleanup ────────────────────────────────────────────────


def _kill_group(process: subprocess.Popen[bytes]) -> None:
    """Kill a gate and every process it started in its own group."""
    if os.name == "posix":
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
    else:
        process.kill()


def _wait_unreaped(process: subprocess.Popen[bytes], timeout: float) -> bool:
    """Wait up to ``timeout`` for the gate to exit, leaving it unreaped on POSIX.

    An unreaped leader keeps its process-group ID reserved, so the group kill
    that follows cannot reach an unrelated process that reused the ID.
    """
    if os.name != "posix":
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return False
        return True
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        if state is not None:
            return True
        time.sleep(0.05)
    return False


def run_gate(
    cwd: Path, name: str, argv: list[str], timeout: int, claim: dict[str, Any] | None
) -> tuple[bool, str]:
    """Run one coordinator-supplied gate without a shell and report it.

    The gate runs in its own process group, which is killed when the gate
    exits or times out, so no process it started outlives it.
    """
    _raise_if_pending()  # a stop request held during the previous gate ends the run here
    claimed = "not claimed" if claim is None else f"claimed {claim['exit_code']}"
    log_path: Path | None = None
    try:
        with _deferred_signals():
            descriptor, log_name = tempfile.mkstemp(prefix=f"gate-{name}-", suffix=".log")
            log_path = Path(log_name)
        return _run_gate_logged(cwd, name, argv, timeout, claimed, descriptor, log_path)
    except Interrupted:
        # An interrupted run prints no gate line, so nothing would point at the log.
        if log_path is not None:
            log_path.unlink(missing_ok=True)
        raise


def _run_gate_logged(
    cwd: Path, name: str, argv: list[str], timeout: int, claimed: str,
    descriptor: int, log_path: Path,
) -> tuple[bool, str]:
    """Start, wait for and stop one gate whose output goes to ``log_path``."""
    with os.fdopen(descriptor, "wb") as log:
        # A signal while the gate starts is held, so the kill below always runs.
        with _deferred_signals():
            try:
                # nosec B603 below: argv comes only from the coordinator's own --gate value.
                process = subprocess.Popen(  # nosec B603
                    argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=os.name == "posix",
                )
            except OSError as exc:
                failed = f"cannot start: {exc.strerror}; log {log_path}"
                return False, clip(f"gate {name}: FAIL ({failed})")
        try:
            _raise_if_pending()
            exited = _wait_unreaped(process, timeout)
        finally:
            with _deferred_signals():
                _kill_group(process)
                code = process.wait()
        if not exited:
            return False, clip(f"gate {name}: FAIL (timed out after {timeout}s; log {log_path})")
    if code == 0:
        log_path.unlink()
        return True, f"gate {name}: PASS (exit 0; {claimed})"
    return False, clip(f"gate {name}: FAIL (exit {code}; {claimed}; log {log_path})")


def run_gates(
    iso: Path, holder: Path, head: str, args: argparse.Namespace, claims: dict[str, Any]
) -> list[tuple[bool, str]]:
    """Run the coordinator's gates in a full checkout of head from the isolated repository."""
    tree = holder / "tree"
    added = _iso_git(iso, "worktree", "add", "--detach", "--quiet", str(tree), head)
    if added is None or added.returncode != 0:
        return [(False, f"gate {name}: FAIL (cannot check out head)") for name, _ in args.gates]
    return [
        run_gate(tree, name, argv, args.gate_timeout, claims.get(name))
        for name, argv in args.gates
    ]


_NO_FOLLOW_DIR = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_DIRECTORY", 0)


def _chmod_entry(name: str, parent: int) -> None:
    """Give the owner full access to directory ``name`` in ``parent``, not following a link."""
    try:
        os.chmod(name, 0o700, dir_fd=parent, follow_symlinks=False)
    except (NotImplementedError, ValueError, OSError) as exc:
        # Hosts without a no-follow chmod raise NotImplementedError, ValueError
        # (older glibc with dir_fd) or ENOTSUP. A final-component swap between
        # this lstat and chmod needs a process already running as this user,
        # so it gains nothing.
        unsupported = (errno.ENOTSUP, errno.EOPNOTSUPP)
        if isinstance(exc, OSError) and exc.errno not in unsupported:
            raise
        if stat.S_ISDIR(os.stat(name, dir_fd=parent, follow_symlinks=False).st_mode):
            os.chmod(name, 0o700, dir_fd=parent)


def _restore_access(directory: int) -> None:
    """Restore owner access below an open directory, descending only by descriptor.

    Each step opens a child relative to its parent's descriptor with
    ``O_NOFOLLOW``, so a directory swapped for a link is never entered.
    """
    with os.scandir(directory) as entries:
        names = [entry.name for entry in entries if entry.is_dir(follow_symlinks=False)]
    for name in names:
        with contextlib.suppress(OSError):
            _chmod_entry(name, directory)
        try:
            child = os.open(name, os.O_RDONLY | _NO_FOLLOW_DIR, dir_fd=directory)
        except OSError:
            continue
        try:
            _restore_access(child)
        finally:
            os.close(child)


def remove_tree(holder: Path) -> bool:
    """Remove the working directory, restoring access a gate took away; return whether it is gone.

    Directories a gate left read-only or mode 000 are reopened to the owner
    first. No link is followed at any step.
    """
    if os.name == "posix":
        with contextlib.suppress(OSError, ValueError, RecursionError):
            holder.chmod(0o700)
            top = os.open(holder, os.O_RDONLY | _NO_FOLLOW_DIR)
            try:
                _restore_access(top)
            finally:
                os.close(top)
    shutil.rmtree(holder, ignore_errors=True)
    return not holder.exists()


def accept(args: argparse.Namespace) -> tuple[bool, list[str]]:
    """Run every check and return the overall result and the output lines."""
    handoff = load_handoff(args.handoff)
    child = resolve_child(args.repo)
    require_git_version()
    refuse_local_filters(child)
    refuse_shallow_child(child)
    base, head = handoff["base"], handoff["head"]
    commits = {"base": base, "head": head}
    if args.target is not None:
        commits["target"] = args.target
    with _deferred_signals():
        holder = Path(tempfile.mkdtemp(prefix="accept-handoff-"))
    interrupted = False
    try:
        _raise_if_pending()
        iso, missing = isolate(holder, child, commits, args.fetch_timeout)
        fetched = check_fetch(missing)
        results = [(True, "schema: PASS"), fetched]
        if fetched[0]:
            results += [
                check_ancestry(iso, base, head),
                check_changed_paths(iso, base, head, handoff["changed_paths"]),
                check_artifacts(iso, child, head, handoff["artifacts"]),
                check_freshness(iso, args.target, head, missing),
            ]
        claims: dict[str, Any] = handoff["gates"]
        if args.gates and fetched[0]:
            results.extend(run_gates(iso, holder, head, args, claims))
    except Interrupted:
        interrupted = True
    finally:
        with _deferred_signals():
            removed = remove_tree(holder)
    if _take_pending() or interrupted:
        raise Interrupted(None if removed else str(holder))
    if not removed:
        results.append((False, clip(f"cleanup: FAIL (temporary checkout left at {holder})")))
    rerun = {name for name, _ in args.gates} if fetched[0] else set()
    unrun = len(set(claims) - rerun)
    results.append((unrun == 0, f"gates claimed, not re-run: {unrun}"))
    ok = all(passed for passed, _ in results)
    lines = [line for _, line in results]
    lines.append(f"RESULT: {'PASS' if ok else 'FAIL'}")
    return ok, lines


def _emit(lines: list[str], stream: Any) -> None:
    """Print and flush ``lines`` with signals held, so output is never cut off."""
    with _deferred_signals():
        for line in lines:
            print(line, file=stream)
        stream.flush()
    _SIGNALS["pending"] = False


def main(argv: list[str] | None = None) -> int:
    """Run the command line; print the result lines and return the exit code."""
    previous = {
        signum: signal.signal(signum, _raise_interrupted)
        for signum in (signal.SIGINT, signal.SIGTERM)
    }
    try:
        try:
            args = parse_args(sys.argv[1:] if argv is None else argv)
            ok, lines = accept(args)
        except Refusal as exc:
            _emit([clip(f"refused: {exc}")], sys.stderr)
            return 2
        except Interrupted as exc:
            where = (
                "temporary files removed" if exc.left is None
                else f"temporary files left at {exc.left}"
            )
            _emit([clip(f"refused: interrupted; {where}")], sys.stderr)
            return 2
        _emit(lines, sys.stdout)
        return 0 if ok else 1
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


if __name__ == "__main__":
    sys.exit(main())
