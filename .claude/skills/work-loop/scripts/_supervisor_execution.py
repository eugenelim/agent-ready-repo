"""Closed gate-execution.v1 records and gate-command validation.

These pure codecs confer no execution authority: the supervisor must write and
bind records itself. Records have schema_version 1 and type gate-execution.v1;
unknown, missing and extra fields refuse, including per-command fields. Digests
are lowercase SHA-256. task_revision is null for a run-wide gate. outcome is
started, passed or failed; a started record has no command results, and only a
nonempty set of successful, non-timeout results can pass. A null exit_code means
no process exit was observed. stdout_digest and stderr_digest describe bounded
captured bytes, not an unbounded output stream. The supervisor runner stores
a started checkpoint and immutable completed records beside execution-bound candidate
manifests keyed by a digest that includes file modes. A completed pass is written
only after bounded command execution and scratch cleanup finish under the run
lock. Standard library only.
Python 3.11+.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import json
import os
import re
import secrets
import select
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from collections.abc import Callable, Generator
from pathlib import Path
from time import monotonic
from time import monotonic as lock_clock
from typing import Any

_COMMAND_FIELDS = {"argv", "cwd", "expected_exit"}
_RESULT_FIELDS = _COMMAND_FIELDS | {
    "exit_code", "timed_out", "stdout_digest", "stderr_digest",
}
_RECORD_FIELDS = {
    "schema_version", "type", "execution_id", "run_id", "request_id", "issuance_id",
    "task_revision", "candidate_tree_digest", "gate_declaration_digest", "commands", "outcome",
}
_DIGEST = re.compile(r"[0-9a-f]{64}")


class ExecutionRefused(ValueError):
    """An unreadable or invalid execution record cannot serve as proof."""

    code = "gate-execution-invalid"


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject duplicate JSON fields rather than choosing one interpretation."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ExecutionRefused(f"duplicate field: {key}")
        result[key] = value
    return result


def load_json(data: str | bytes) -> Any:
    """Decode strict JSON used by declarations and records; refuse unreadable data."""
    try:
        text = data.decode("utf-8") if isinstance(data, bytes) else data
        return json.loads(text, object_pairs_hook=_unique_fields)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ExecutionRefused("unreadable gate JSON") from exc


def _text(value: Any) -> bool:
    """Require nonempty text that can be passed to a process as UTF-8."""
    if not isinstance(value, str) or not value or "\0" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeError:
        return False
    return True


def _digest(value: Any) -> bool:
    """Recognize an exact lowercase SHA-256 digest."""
    return isinstance(value, str) and _DIGEST.fullmatch(value) is not None


def validate_command(command: Any, *, observed: bool = False) -> None:
    """Validate a literal argv, confined relative cwd and optional observed result."""
    fields = _RESULT_FIELDS if observed else _COMMAND_FIELDS
    if not isinstance(command, dict) or set(command) != fields:
        raise ExecutionRefused("gate command fields differ from schema")
    argv, cwd, expected = command["argv"], command["cwd"], command["expected_exit"]
    if (
        not isinstance(argv, list) or not argv or not _text(argv[0])
        or not all(arg == "" or _text(arg) for arg in argv)
    ):
        raise ExecutionRefused("argv must be a string array with a nonempty executable")
    if not _text(cwd) or (cwd != "." and (
        "\\" in cwd or ":" in cwd or any(part in ("", ".", "..") for part in cwd.split("/"))
    )):
        raise ExecutionRefused("cwd must be . or a repository-relative directory")
    if type(expected) is not int or expected != 0:
        raise ExecutionRefused("expected_exit must be the integer 0")
    if observed and (
        (command["exit_code"] is not None and type(command["exit_code"]) is not int)
        or type(command["timed_out"]) is not bool
        or not _digest(command["stdout_digest"])
        or not _digest(command["stderr_digest"])
    ):
        raise ExecutionRefused("invalid observed command result")


def validate_execution(record: Any) -> None:
    """Refuse any record outside the closed execution schema or claiming a false pass."""
    if not isinstance(record, dict) or set(record) not in (
        _RECORD_FIELDS, _RECORD_FIELDS | {"runtime"},
    ):
        raise ExecutionRefused("execution fields differ from schema")
    if type(record["schema_version"]) is not int or record["schema_version"] != 1:
        raise ExecutionRefused("unsupported execution schema version")
    if record["type"] != "gate-execution.v1":
        raise ExecutionRefused("unsupported execution record type")
    identities = ("execution_id", "run_id", "request_id", "issuance_id")
    if not all(_text(record[key]) for key in identities):
        raise ExecutionRefused("execution identities must be nonempty strings")
    if (
        not _digest(record["candidate_tree_digest"])
        or not _digest(record["gate_declaration_digest"])
        or (record["task_revision"] is not None and not _digest(record["task_revision"]))
    ):
        raise ExecutionRefused("execution binding digests must be SHA-256")
    if "runtime" in record:
        runtime = record["runtime"]
        if (not isinstance(runtime, dict)
                or set(runtime) != {"scratch", "supervisor_pid", "supervisor_start", "processes"}
                or not _text(runtime["scratch"])
                or type(runtime["supervisor_pid"]) is not int or runtime["supervisor_pid"] <= 0
                or not _text(runtime["supervisor_start"])
                or not isinstance(runtime["processes"], list)
                or any(not isinstance(group, dict) or set(group) != {"pgid", "start"}
                       or type(group["pgid"]) is not int or group["pgid"] <= 0
                       or not _text(group["start"]) for group in runtime["processes"])):
            raise ExecutionRefused("invalid execution runtime identity")
    commands, outcome = record["commands"], record["outcome"]
    if not isinstance(commands, list) or outcome not in ("started", "passed", "failed"):
        raise ExecutionRefused("invalid execution commands or outcome")
    for command in commands:
        validate_command(command, observed=True)
    if outcome == "started" and commands:
        raise ExecutionRefused("started execution cannot contain results")
    if outcome == "passed" and (not commands or any(
        command["timed_out"] or command["exit_code"] != 0
        for command in commands
    )):
        raise ExecutionRefused("passing execution requires successful command results")


def encode_execution(record: dict[str, Any]) -> bytes:
    """Validate and encode a record as deterministic UTF-8 JSON."""
    validate_execution(record)
    return json.dumps(record, sort_keys=True, separators=(",", ":")).encode("utf-8")


def decode_execution(data: bytes) -> dict[str, Any]:
    """Decode and validate a stored record, failing closed on unreadable bytes."""
    record = load_json(data)
    validate_execution(record)
    return record


# The gate budget leaves half the lock window for freezing, Git calls and cleanup.
GATE_BUDGET_SECONDS = 1200.0
OUTPUT_LIMIT = 1024 * 1024
CLEANUP_SECONDS = 30.0


@contextlib.contextmanager
def lock_budget(ws: Any) -> Generator[float, None, None]:
    """Stop starting Git calls before their bounded duration can outlive the lock."""
    started = lock_clock()
    deadline = started + float(ws.policy["run_lock_stale_seconds"]) - 300
    previous = ws.git.hardened.control_check

    def check(port: Any) -> None:
        """Keep the existing Git control checks and add the lock deadline."""
        if lock_clock() >= deadline:
            raise ExecutionRefused("gate execution exceeded the lock budget")
        if previous is not None:
            previous(port)

    ws.git.hardened.control_check = check
    try:
        yield started
    finally:
        ws.git.hardened.control_check = previous


def _launcher() -> Any:
    """Load the existing process-identity port in source and installed layouts."""
    path = Path(__file__).resolve().with_name("_supervisor_launcher.py")
    alias = "_gate_launcher_" + hashlib.sha256(os.fsencode(path)).hexdigest()[:12]
    if alias not in sys.modules:
        spec = importlib.util.spec_from_file_location(alias, path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[alias] = module
        previous = sys.dont_write_bytecode, sys.pycache_prefix
        try:
            sys.dont_write_bytecode = True
            # An uncreated, unpredictable cache root prevents reading planted bytecode too.
            sys.pycache_prefix = str(Path(tempfile.gettempdir()) / secrets.token_hex(24))
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(alias, None)
            raise
        finally:
            sys.dont_write_bytecode, sys.pycache_prefix = previous
    return sys.modules[alias]


def _end_matching(group: dict[str, Any]) -> None:
    """End the original group, including descendants after its leader has exited."""
    # The shared port checks the leader's start time before signalling. A reused
    # leader id belongs to another group; an absent leader can leave original children.
    if not _launcher().end_group(group["pgid"], group["pgid"], group["start"]):
        raise ExecutionRefused("gate process group termination could not be confirmed")


def _process_start(pid: int) -> str | None:
    """Read a live process's start time, retrying a transient failure of the process table.

    The reader shells out, and a heavily loaded host can time it out once; the gate's
    wrapper is blocked on its pipe, so a live process always has a start time to read.
    """
    for delay in (0.0, 0.05, 0.25):
        if delay:
            time.sleep(delay)
        try:
            start = _launcher().process_start(pid)
        except (OSError, subprocess.TimeoutExpired):
            start = None
        if start is not None:
            return start
    return None


def recover(ws: Any) -> None:
    """End orphan executions before lock acquisition, including from status."""
    git_error = _launcher()._supervisor("_supervisor_git.py").SupervisorGitError
    try:
        approvals = ws.approvals()
    except git_error:
        # Unreadable Git state is refused by the verb's own guard before any Git call;
        # recovery is best effort and must not pre-empt that refusal.
        return
    if not approvals:
        return
    run_id = approvals[0]["run_id"]
    store = ws.git._store_dir(run_id)
    if not os.path.lexists(store):
        return
    # Use the same confined reader as the run store's other records.
    fs = _launcher()._supervisor("_supervisor_admission.py").sibling("_file_safety.py")
    fs.validate_confined_directory(ws.git.hardened.pins.git_dir, store)
    paths = []
    with os.scandir(store) as entries:
        for count, entry in enumerate(entries, 1):
            if count > 50000:
                raise ExecutionRefused("execution store has too many entries")
            if entry.name.startswith("exec-") and entry.name.endswith(".started.json"):
                paths.append(store / entry.name)
    for path in sorted(paths):
        completed = path.with_name(path.name.replace(".started.json", ".completed.json"))
        recovered = path.with_name(path.name.replace(".started.json", ".recovered"))
        if os.path.lexists(completed) or os.path.lexists(recovered):
            continue
        record = decode_execution(
            fs.read_confined_regular_file(
                ws.git.hardened.pins.git_dir, path, max_bytes=1024 * 1024,
            ),
        )
        runtime = record.get("runtime")
        if runtime is None:
            continue  # Earlier executions did not capture an identity safe to signal.
        start = _process_start(runtime["supervisor_pid"])
        if start == runtime["supervisor_start"]:
            continue
        if start is None:
            try:
                os.kill(runtime["supervisor_pid"], 0)
            except ProcessLookupError:
                pass  # ESRCH confirms absence; a failed table read alone cannot.
            except OSError:
                continue
            else:
                continue
        for group in runtime["processes"]:
            _end_matching(group)
        directory = Path(runtime["scratch"])
        root = Path(tempfile.gettempdir()).resolve()
        if (directory.parent != root or not directory.name.startswith("work-supervisor-gates-")
                or directory.is_symlink()):
            raise ExecutionRefused("orphan scratch path is not confined")
        if os.path.lexists(directory):
            fs.validate_confined_directory(root, directory)
            if not _cleanup(directory, CLEANUP_SECONDS):
                raise ExecutionRefused("orphan scratch cleanup failed")
        ws.attempts._put(run_id, recovered.name, b"recovered\n")


def _watchdog(group: dict[str, Any], deadline: float) -> None:
    """Keep the deadline in another session even when the supervisor is killed."""
    remaining = max(0.0, deadline - time.monotonic())
    if select.select([sys.stdin.buffer], [], [], remaining)[0]:
        if sys.stdin.buffer.read(1) == b"x":
            return
        # EOF means the supervisor died; the deadline remains in force.
        time.sleep(max(0.0, deadline - time.monotonic()))
    _end_matching(group)


def _stop(process: subprocess.Popen[bytes]) -> None:
    """End the child and its process group before waiting on bounded cleanup."""
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        elif process.poll() is None:
            process.kill()
    except ProcessLookupError:
        pass
    except PermissionError:
        # Some hosts disallow group signalling even for the caller's own child.
        # Reap the leader; an undrained descendant pipe still prevents a pass.
        if process.poll() is None:
            process.kill()
    process.wait(timeout=5)


def _observe(
    command: dict[str, Any], directory: Path, budget: float,
    on_start: Callable[[dict[str, Any]], None] | None = None,
    detail: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], bool]:
    """Drain both pipes within one combined output cap and the remaining run budget.

    *detail*, when given, receives the seconds taken, the overflow and stream-error
    flags and the captured bytes, for display only; it never changes the result.
    """
    observed: dict[str, Any] = {**command, "exit_code": None, "timed_out": False,
                "stdout_digest": hashlib.sha256(b"").hexdigest(),
                "stderr_digest": hashlib.sha256(b"").hexdigest()}
    if detail is None:
        detail = {}
    detail.update({"seconds": 0.0, "overflow": False, "stream_error": False,
                   "stdout": b"", "stderr": b""})
    if budget <= 0:
        observed["timed_out"] = True
        return observed, False
    cwd = (directory / command["cwd"]).resolve()
    if not cwd.is_relative_to(directory) or not cwd.is_dir():
        return observed, False
    began = monotonic()
    deadline = began + budget
    try:
        process = subprocess.Popen(
            [sys.executable, "-I", str(Path(__file__).resolve()), "--gate", *command["argv"]],
            cwd=cwd, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=os.name == "posix",
        )
    except OSError:
        return observed, False
    watchdog = None
    try:
        start = _process_start(process.pid)
        if start is None:
            raise ExecutionRefused("gate process start time cannot be read")
        group = {"pgid": process.pid, "start": start}
        watchdog = subprocess.Popen(
            [sys.executable, "-I", str(Path(__file__).resolve()), "--watchdog",
             str(process.pid), start, str(time.monotonic() + budget)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        if on_start is not None:
            on_start(group)
        assert process.stdin is not None
        process.stdin.write(b"x")
        process.stdin.close()
    except BaseException:
        _stop(process)
        if watchdog is not None:
            _stop(watchdog)
        raise
    captured = {"stdout": bytearray(), "stderr": bytearray()}
    mutex = threading.Lock()
    overflow = threading.Event()
    read_error = threading.Event()

    def drain(name: str) -> None:
        """Retain at most OUTPUT_LIMIT bytes across both streams."""
        stream = getattr(process, name)
        try:
            while chunk := os.read(stream.fileno(), 65536):
                with mutex:
                    remaining = OUTPUT_LIMIT - sum(len(data) for data in captured.values())
                    captured[name].extend(chunk[:remaining])
                    if len(chunk) > remaining:
                        overflow.set()
                        return
        except (OSError, ValueError):
            read_error.set()
        finally:
            stream.close()

    readers = [threading.Thread(target=drain, args=(name,), daemon=True) for name in captured]
    try:
        for reader in readers:
            reader.start()
        while True:
            if monotonic() >= deadline:
                observed["timed_out"] = True
                break
            if overflow.is_set() or read_error.is_set():
                break
            if process.poll() is not None and not any(reader.is_alive() for reader in readers):
                break
            # A short poll also observes a child that closes both streams before exiting.
            overflow.wait(min(.01, max(0.0, deadline - monotonic())))
    finally:
        _stop(process)
        assert watchdog.stdin is not None
        with contextlib.suppress(BrokenPipeError):
            watchdog.stdin.write(b"x")
            watchdog.stdin.close()
        watchdog.wait(timeout=5)
        for reader in readers:
            reader.join(timeout=5)
    with mutex:
        for name, data in captured.items():
            observed[name + "_digest"] = hashlib.sha256(data).hexdigest()
            detail[name] = bytes(data)
    detail["seconds"] = round(monotonic() - began, 3)
    detail["overflow"] = overflow.is_set()
    detail["stream_error"] = read_error.is_set() or any(r.is_alive() for r in readers)
    observed["exit_code"] = process.returncode
    passed = (not observed["timed_out"] and not overflow.is_set() and not read_error.is_set()
              and not any(reader.is_alive() for reader in readers)
              and process.returncode == 0)
    return observed, passed


def mode_tree_digest(ws: Any, tree: str) -> str:
    """Hash every frozen path, mode and blob without changing the product digest."""
    digest = hashlib.sha256()
    for path, (mode, oid) in sorted(ws.git.tree_modes(tree).items()):
        digest.update(f"{path}\0{mode}\0{oid}\n".encode("utf-8", "surrogateescape"))
    return digest.hexdigest()


def candidate_manifest(
    ws: Any, run_id: str, name: str, expected: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read a confined manifest and verify retained bytes before reusing its key."""
    store = ws.git.ensure_store(run_id)
    fs = _launcher()._supervisor("_supervisor_admission.py").sibling("_file_safety.py")
    if expected is not None:
        ws.attempts._put(run_id, name, json.dumps(expected, sort_keys=True).encode())
    manifest = load_json(bytes(fs.read_confined_regular_file(
        store, store / name, max_bytes=4096,
    )))
    if not isinstance(manifest, dict) or (expected is not None and manifest != expected):
        raise ExecutionRefused("candidate manifest differs from execution")
    return manifest


def _freeze(ws: Any, state: Any, deadline: float, request: dict[str, Any]) -> tuple[str, str]:
    """Retain an exact candidate tree without touching the public index or refs."""
    changes = {}
    if request["kind"] == "implement-task":
        task = next(t for t in state.tasks if t["task_id"] == request["task"]["task_id"])
        changes = ws.attempts.task_changes(state, task)
    with ws.git._private_index(state.head) as env:
        for path, entry in changes.items():
            if lock_clock() >= deadline:
                raise ExecutionRefused("candidate freezing exceeded the lock budget")
            if entry is None:
                ws.git.run("update-index", "--force-remove", "--", path, env=env)
            else:
                mode, oid = entry
                ws.git.run("update-index", "--add", "--cacheinfo", f"{mode},{oid},{path}", env=env)
        tree = ws.git.text("write-tree", env=env).strip()
    digest = ws.git.product_tree(tree)
    # Retain the earlier diagnostic snapshot; admission uses the execution binding.
    ws.attempts._put(state.run_id, f"candidate-{digest}.json", json.dumps({
        "schema_version": 1, "tree": tree, "candidate_tree_digest": digest,
    }, sort_keys=True).encode())
    return tree, digest


# A gate candidate is the whole tracked tree, so one blob may exceed the review
# read limit; each batch's declared content stays under this bound.
MATERIALIZE_BLOB_LIMIT = 64 * 1024 * 1024


def _materialize(ws: Any, tree: str, directory: Path, deadline: float) -> None:
    """Copy raw blobs without traversing links, then validate the complete link graph."""
    # Archives apply export-ignore/subst, so materialize the recorded blobs directly.
    commit = _launcher()._supervisor("_supervisor_commit.py")
    max_depth = commit.sibling("_supervisor_confined_entries.py").DEFAULT_MAX_DEPTH

    def check_budget() -> None:
        """Share the existing lock deadline with transport and file consumption."""
        if lock_clock() >= deadline:
            raise ExecutionRefused("candidate materialization exceeded the lock budget")

    entries = ws.git.tree_modes(tree)
    spellings: dict[str, str] = {}
    for path, (mode, _) in entries.items():
        check_budget()
        parts = path.split("/")
        if (len(parts) - 1 > max_depth or mode not in ("100644", "100755", "120000")
                or any(part in ("", ".", "..") or part.casefold() == ".git"
                       or part != part.rstrip(" .") or any(c in part for c in "\\:\0")
                       for part in parts)):
            raise ExecutionRefused("candidate contains an unsafe path or unsupported Git entry")
        for end in range(1, len(parts) + 1):
            prefix = "/".join(parts[:end])
            key = unicodedata.normalize("NFD", prefix).casefold()
            if key in spellings and spellings[key] != prefix:
                raise ExecutionRefused("candidate paths alias on a supported filesystem")
            spellings[key] = prefix
            if end < len(parts) and prefix in entries:
                raise ExecutionRefused("candidate path is written through another entry")
    links: list[tuple[Path, str]] = []
    try:
        with contextlib.closing(ws.git.iter_blobs(
            (oid for _, oid in entries.values()), check_budget=check_budget,
            limit=MATERIALIZE_BLOB_LIMIT,
        )) as blobs:
            for path, (mode, _) in entries.items():
                check_budget()
                target = directory / path
                # lstat each parent, including the root; never use recursive mkdir
                # or resolution as permission to write through a link.
                if not stat.S_ISDIR(directory.lstat().st_mode):
                    raise ExecutionRefused("candidate root is not a plain directory")
                if target.parent != directory:
                    commit.ensure_directory(
                        directory, target.parent.relative_to(directory).as_posix()
                    )
                content = next(blobs)
                try:
                    if mode == "120000":
                        value = os.fsdecode(content)
                        if not value or "\0" in value or Path(value).is_absolute():
                            raise ExecutionRefused("candidate symlink target is not relative")
                        links.append((target, value))
                    else:
                        # Exclusive creation refuses links, hardlinks and special files,
                        # and copies blob bytes to a fresh inode rather than linking it.
                        with target.open("xb") as stream:
                            stream.write(content)
                            os.fchmod(stream.fileno(), 0o755 if mode == "100755" else 0o644)
                finally:
                    del content
            if next(blobs, None) is not None:
                raise ExecutionRefused("candidate blob count does not match its entries")
        for target, value in links:
            check_budget()
            target.symlink_to(value)
        # A later link can change how an earlier target's '..' is interpreted.
        # Strict real-path resolution also refuses dangling links and cycles.
        for target, _ in links:
            check_budget()
            if not target.resolve(strict=True).is_relative_to(directory):
                raise ExecutionRefused("candidate symlink escapes scratch")
    except (OSError, ValueError, RuntimeError, StopIteration, commit.SupervisorGitError) as exc:
        if isinstance(exc, ExecutionRefused):
            raise
        raise ExecutionRefused("candidate cannot be materialized safely") from exc


def _cleanup(directory: Path, budget: float) -> bool:
    """Bound deletion too: a gate may have created arbitrarily many scratch files."""
    if budget <= 0:
        return False
    process = subprocess.Popen(
        [sys.executable, "-I", "-c", "import shutil,sys; shutil.rmtree(sys.argv[1])",
         str(directory)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=os.name == "posix",
    )
    try:
        return process.wait(timeout=min(CLEANUP_SECONDS, budget)) == 0
    except subprocess.TimeoutExpired:
        return False
    finally:
        _stop(process)


def execute(
    ws: Any, state: Any, request: dict[str, Any], issuance: Any, loop: Any, lock_started: float,
    display_sink: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run only committed approved commands; leave started alone on interruption.

    With *display_sink*, a compact display is stored under ``"display"`` after the
    completed record is written; building it, or retaining output, can never
    change the record or the outcome.
    """
    if os.name != "posix":
        raise ExecutionRefused("gate execution is not supported on this platform")
    # Reserve a whole bounded Git call plus cleanup before the lock can become stale.
    deadline = lock_started + float(ws.policy["run_lock_stale_seconds"]) - 300
    approved = next((commit.sha for commit in reversed(state.commits)
                     if commit.operation == "approval"), None)
    if approved is None:
        raise ExecutionRefused("no committed approval revision")
    raw = ws.git.show(ws.spec_rel + "/spec.md", approved)
    if raw is None:
        raise ExecutionRefused("approved spec is unreadable")
    commands = loop._projector.gate_declaration(raw.decode("utf-8"))
    tree, digest = _freeze(ws, state, deadline, request)
    record: dict[str, Any] = {
        "schema_version": 1, "type": "gate-execution.v1",
        "execution_id": "exec-" + secrets.token_hex(16), "run_id": state.run_id,
        "request_id": request["request_id"],
        "issuance_id": f"{issuance.run_id}:{issuance.seq:06d}",
        "task_revision": request.get("task", {}).get("revision"),
        "candidate_tree_digest": digest,
        "gate_declaration_digest": hashlib.sha256(json.dumps(
            commands, sort_keys=True, separators=(",", ":"),
        ).encode()).hexdigest(), "commands": [], "outcome": "started",
    }
    manifest = {"schema_version": 1, "tree": tree, "candidate_tree_digest": digest,
                "mode_tree_digest": mode_tree_digest(ws, tree)}
    candidate_manifest(ws, state.run_id, "candidate-" + manifest["mode_tree_digest"] + ".json",
                       manifest)
    candidate_manifest(ws, state.run_id, "candidate-" + record["execution_id"] + ".json",
                       manifest)
    supervisor_start = _process_start(os.getpid())
    if supervisor_start is None:
        raise ExecutionRefused("supervisor process start time cannot be read")
    directory = Path(tempfile.mkdtemp(prefix="work-supervisor-gates-")).resolve()
    record["runtime"] = {"scratch": str(directory), "supervisor_pid": os.getpid(),
                         "supervisor_start": supervisor_start, "processes": []}
    ws.attempts._put(
        state.run_id, record["execution_id"] + ".started.json", encode_execution(record),
    )

    def on_start(group: dict[str, Any]) -> None:
        """Checkpoint the identity before releasing any approved gate code."""
        record["runtime"]["processes"].append(group)
        started = {**record, "commands": [], "outcome": "started"}
        ws.attempts._put(state.run_id, record["execution_id"] + ".started.json",
                         encode_execution(started), replace=True)
    passed = True
    remaining = GATE_BUDGET_SECONDS
    details: list[dict[str, Any]] = []
    try:
        _materialize(ws, tree, directory, deadline)
        for command in commands:
            before = monotonic()
            details.append({})
            observed, successful = _observe(
                command, directory, min(remaining, deadline - lock_clock()), on_start,
                details[-1],
            )
            remaining -= monotonic() - before
            record["commands"].append(observed)
            passed = passed and successful and observed["exit_code"] == 0 and remaining > 0
            if (remaining <= 0 or observed["timed_out"] or observed["exit_code"] is None
                    or observed["exit_code"] < 0
                    or (not successful and observed["exit_code"] == 0)):
                break
    finally:
        cleaned = _cleanup(directory, deadline - lock_clock())
    in_time = lock_clock() < deadline
    record["outcome"] = "passed" if passed and cleaned and in_time else "failed"
    ws.attempts._put(
        state.run_id, record["execution_id"] + ".completed.json", encode_execution(record),
    )
    if display_sink is not None:
        flags = {"cleanup_ok": cleaned, "gate_budget_exhausted": remaining <= 0,
                 "lock_deadline_passed": not in_time}
        try:
            display_sink["display"] = present(ws, record, commands, details, flags)
        except Exception as exc:  # noqa: BLE001 - a display never changes the result
            display_sink["display"] = {"available": False, "reason": type(exc).__name__,
                                       "detail": failure_detail(exc)}
    return record


# ── compact display and retained output ──────────────────────────────────────
# Everything below runs after the outcome is fixed and the completed record is on
# disk, over copies of the captured bytes; none of it feeds back into the record.

EXCERPT_FAILED_BYTES = 4096
EXCERPT_PASSED_BYTES = 512
EXCERPT_PASSED_LINES = 5
EXCERPT_TOTAL_BYTES = 8192
RETAIN_EXECUTION_BYTES = 512 * 1024
RETAIN_FILE_BYTES = 2 * 1024 * 1024
RETAIN_EXECUTIONS = 3
GATE_OUTPUT_FILE = "gate-output.json"
MASK = "[masked]"
_SECRET_NAME = re.compile(
    r"TOKEN|SECRET|PASSW|KEY|CREDENTIAL|AUTH|COOKIE|SESSION|PAT|PWD|PRIVATE", re.I)
_PEM = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?"
                  r"(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)", re.S)
_B64_LINE = r"[ \t]*[A-Za-z0-9+/]{40,}={0,2}[ \t]*"
_B64_RUN = re.compile(rf"(?m)^{_B64_LINE}(?:\r?\n{_B64_LINE})+$")
_TOKEN = re.compile(r"\b(?:gh[pousr]_|github_pat_|AKIA|xox[bpars]-|sk-|sk_live_|sk_test_"
                    r"|rk_live_|glpat-|npm_|pypi-)[A-Za-z0-9_\-]+")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*")
_URL_CREDENTIAL = re.compile(r"(\b[A-Za-z][A-Za-z0-9+.-]*://[^\s/:@]+:)[^\s@/]+(@)")
_BEARER = re.compile(r"(Bearer\s+)\S+")
_ASSIGNED = re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api_key|apikey)(\s*[=:]\s*)"
                       r"(?:\"[^\"\n]*\"|'[^'\n]*'|\S+)")
# A masked value may only end a stream early when capture stopped mid-value.
_PREFIX_MIN = 4


def mask_stream(data: bytes, env: dict[str, str]) -> str:
    """Mask credential-shaped text in one whole captured stream.

    Runs before any excerpt, cut, slice or retention so no window boundary can
    split a secret out of its pattern. Undecodable bytes are kept as escapes.
    """
    text = data.decode("utf-8", "backslashreplace")
    values = sorted({v for k, v in env.items() if _SECRET_NAME.search(k) and len(v) >= 8},
                    key=len, reverse=True)
    for value in values:
        text = text.replace(value, _same_lines(value))
    for value in values:
        # Capture can stop mid-value (the output cap); no prefix may survive it.
        for size in range(len(value) - 1, _PREFIX_MIN - 1, -1):
            if text.endswith(value[:size]):
                text = text[:-size] + MASK
                break
    text = _PEM.sub(lambda m: _same_lines(m.group(0)), text)
    text = _B64_RUN.sub(
        lambda m: _same_lines(m.group(0)) if re.search(r"[^0-9a-fA-F\s]", m.group(0))
        else m.group(0), text)
    text = _TOKEN.sub(MASK, text)
    text = _JWT.sub(MASK, text)
    text = _URL_CREDENTIAL.sub(lambda m: m.group(1) + MASK + m.group(2), text)
    text = _BEARER.sub(lambda m: m.group(1) + MASK, text)
    return _ASSIGNED.sub(lambda m: m.group(1) + m.group(2) + MASK, text)


def _same_lines(secret: str) -> str:
    """``[masked]`` once per line of *secret*, so line numbers match the raw stream."""
    return "\n".join(MASK for _ in secret.split("\n"))


def command_status(observed: dict[str, Any] | None, detail: dict[str, Any] | None) -> str:
    """The display status of one declared command."""
    if observed is None:
        return "not-run"
    detail = detail or {}
    if observed["timed_out"]:
        return "timed-out"
    if detail.get("overflow"):
        return "output-overflow"
    if detail.get("stream_error"):
        return "stream-error"
    if observed["exit_code"] is None:
        return "launch-failed"
    if observed["exit_code"] < 0:
        return "signalled"
    return "failed" if observed["exit_code"] != 0 else "passed"


def _cut(line: str, limit: int) -> str:
    """Keep the start of *line* within *limit* bytes and say how much was cut."""
    raw = line.encode("utf-8")
    for _ in range(3):
        marker = f" [cut: {len(raw)} bytes]"
        keep = max(0, limit - len(marker.encode()))
        head = raw[:keep].decode("utf-8", "ignore")
        marker = f" [cut: {len(raw) - len(head.encode())} bytes]"
        if len((head + marker).encode()) <= limit:
            return head + marker
    return ""


def tail_excerpt(text: str, limit: int, max_lines: int | None = None) -> tuple[str, int, int]:
    """The last whole lines of *text* within *limit* bytes: (excerpt, shown, total)."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    kept: list[str] = []
    used = 0
    for line in reversed(lines):
        size = len(line.encode("utf-8")) + 1
        if used + size > limit or (max_lines is not None and len(kept) >= max_lines):
            break
        kept.append(line)
        used += size
    if not kept and lines and limit > 0:
        cut = _cut(lines[-1], limit - 1)
        return (cut + "\n", 1, len(lines)) if cut else ("", 0, len(lines))
    kept.reverse()
    return ("\n".join(kept) + "\n" if kept else ""), len(kept), len(lines)


def _window(masked: str, limit: int) -> tuple[str, bool]:
    """The tail of *masked* within *limit* bytes, from a line start or after a cut marker."""
    raw = masked.encode("utf-8")
    if len(raw) <= limit:
        return masked, True
    window = raw[len(raw) - limit:] if limit > 0 else b""
    newline = window.find(b"\n")
    if newline >= 0:
        return window[newline + 1:].decode("utf-8", "replace"), False
    text = window.decode("utf-8", "ignore")
    return f"[cut: {len(raw) - len(text.encode())} bytes]" + text, False


def retained_entry(record: dict[str, Any], details: list[dict[str, Any]],
                   masked: list[dict[str, str]]) -> dict[str, Any]:
    """One execution's masked stream tails, shrunk until its JSON fits the limit."""
    streams = [(i, name) for i, m in enumerate(masked) for name in ("stdout", "stderr")
               if details[i].get(name)]
    share = RETAIN_EXECUTION_BYTES // max(1, len(streams))
    entry: dict[str, Any] = {}
    for _ in range(40):
        commands = []
        for i, observed in enumerate(record["commands"]):
            kept: dict[str, Any] = {}
            for name in ("stdout", "stderr"):
                raw = details[i].get(name) or b""
                if not raw:
                    continue
                text, whole = _window(masked[i][name], share)
                digest_ok = hashlib.sha256(raw).hexdigest() == observed[name + "_digest"]
                kept[name] = {
                    "text": text, "total_bytes": len(raw), "whole": whole,
                    "total_lines": masked[i][name].count("\n")
                    + (0 if masked[i][name].endswith("\n") or not masked[i][name] else 1),
                    "digest_check": ("match" if digest_ok else "mismatch") if whole
                    else "not-checkable",
                }
            commands.append({"index": i + 1, "streams": kept})
        entry = {"execution_id": record["execution_id"], "commands": commands}
        size = len(json.dumps(entry, separators=(",", ":")).encode())
        if size <= RETAIN_EXECUTION_BYTES:
            return entry
        share = int(share * RETAIN_EXECUTION_BYTES / size * 0.9)
    raise ValueError("retained output could not be bounded")


def retain(ws: Any, record: dict[str, Any], entry: dict[str, Any]) -> str:
    """Keep the latest executions' entries in the run store's gate-output.json.

    Returns ``kept``, or says that an unreadable current file was replaced.
    """
    fs = _launcher()._supervisor("_supervisor_admission.py").sibling("_file_safety.py")
    store = ws.git._store_dir(record["run_id"])
    path = store / GATE_OUTPUT_FILE
    others: list[dict[str, Any]] = []
    note = "kept"
    if os.path.lexists(path):
        try:
            current = json.loads(bytes(fs.read_confined_regular_file(
                store, path, max_bytes=RETAIN_FILE_BYTES)))
            found = current["executions"] if current.get("run_id") == record["run_id"] else []
            others = [e for e in found if isinstance(e, dict)
                      and isinstance(e.get("execution_id"), str)
                      and e["execution_id"] != record["execution_id"]]
        except Exception:  # noqa: BLE001 - an unreadable file is replaced, never trusted
            others, note = [], "kept; replaced an unreadable gate-output.json"
    kept = [*others[-(RETAIN_EXECUTIONS - 1):], entry] if RETAIN_EXECUTIONS > 1 else [entry]
    data = json.dumps({"schema_version": 1, "type": "gate-output.v1",
                       "run_id": record["run_id"], "executions": kept},
                      separators=(",", ":")).encode()
    if len(data) > RETAIN_FILE_BYTES:
        data = json.dumps({"schema_version": 1, "type": "gate-output.v1",
                           "run_id": record["run_id"], "executions": [entry]},
                          separators=(",", ":")).encode()
    ws.attempts._put(record["run_id"], GATE_OUTPUT_FILE, data, replace=True)
    return note


def _reason(record: dict[str, Any], statuses: list[str], flags: dict[str, bool]) -> str:
    if record["outcome"] == "passed":
        return "passed"
    for status in statuses:
        if status != "passed":
            return status
    if not flags["cleanup_ok"]:
        return "cleanup-failed"
    if flags["gate_budget_exhausted"]:
        return "gate-budget-exhausted"
    if flags["lock_deadline_passed"]:
        return "lock-deadline"
    return "failed"


def failure_detail(exc: BaseException) -> str:
    """An exception as a bounded, masked one-line note for the display."""
    text = f"{type(exc).__name__}: {exc}"[:200]
    try:
        return mask_stream(text.encode("utf-8"), dict(os.environ)).replace("\n", " ")
    except Exception:  # noqa: BLE001 - the class name alone carries no secret
        return type(exc).__name__


def present(ws: Any, record: dict[str, Any], declared: list[dict[str, Any]],
            details: list[dict[str, Any]], flags: dict[str, bool]) -> dict[str, Any]:
    """Mask each whole stream, retain it, then lay out the display."""
    ran = len(record["commands"])
    masked: list[dict[str, str]] | None
    mask_error = ""
    try:
        masked = [{name: mask_stream(d.get(name) or b"", dict(os.environ))
                   for name in ("stdout", "stderr")} for d in details[:ran]]
    except Exception as exc:  # noqa: BLE001 - no excerpt is safer than an unmasked one
        masked, mask_error = None, type(exc).__name__
    retained = False
    retention = "off"
    if masked is not None and RETAIN_EXECUTION_BYTES > 0:
        try:
            retention = retain(ws, record, retained_entry(record, details[:ran], masked))
            retained = True
        except Exception as exc:  # noqa: BLE001 - retention never changes the result
            retention = "failed: " + failure_detail(exc)
    elif masked is None:
        retention = "skipped: masking failed"
    return build_display(record, declared, details, masked, flags, spec_rel=ws.spec_rel,
                         retained=retained, retention=retention, mask_error=mask_error)


def build_display(
    record: dict[str, Any], declared: list[dict[str, Any]], details: list[dict[str, Any]],
    masked: list[dict[str, str]] | None, flags: dict[str, bool], *, spec_rel: str,
    retained: bool, retention: str, mask_error: str = "",
) -> dict[str, Any]:
    """Lay out the display from the record, the details and the masked text. Pure."""
    ran = len(record["commands"])
    statuses = [command_status(record["commands"][i] if i < ran else None,
                               details[i] if i < len(details) else None)
                for i in range(len(declared))]
    left = EXCERPT_TOTAL_BYTES
    rows = []
    for i, status in enumerate(statuses):
        row: dict[str, Any] = {"index": i + 1, "status": status}
        if i < ran:
            observed, detail = record["commands"][i], details[i]
            row.update({"exit_code": observed["exit_code"], "seconds": detail.get("seconds"),
                        "stdout_bytes": len(detail.get("stdout") or b""),
                        "stderr_bytes": len(detail.get("stderr") or b"")})
            names = [n for n in ("stdout", "stderr") if detail.get(n)]
            if names and masked is None:
                row["excerpt"] = "unavailable"
                row["excerpt_reason"] = "masking failed: " + mask_error
            elif names and masked is not None:
                limit = EXCERPT_PASSED_BYTES if status == "passed" else EXCERPT_FAILED_BYTES
                lines = EXCERPT_PASSED_LINES if status == "passed" else None
                share = max(0, min(limit, left)) // len(names)
                excerpt: dict[str, Any] = {}
                for name in names:
                    text, shown, total = tail_excerpt(masked[i][name], share, lines)
                    left -= len(text.encode())
                    part: dict[str, Any] = {"text": text}
                    if shown < total:
                        part["total_lines"] = total
                        if retained:
                            part["more"] = [
                                "gate-output", spec_rel, "--execution",
                                record["execution_id"], "--command", str(i + 1),
                                "--stream", name, "--lines", f"1-{total - shown}"]
                    excerpt[name] = part
                row["excerpt"] = excerpt
        rows.append(row)
    return {"available": True, "outcome": record["outcome"],
            "reason": _reason(record, statuses, flags), "retention": retention,
            "commands": rows}


# ── gate-output: slices of retained output ───────────────────────────────────

EXECUTION_ID = re.compile(r"exec-[0-9a-f]{32}")
SLICE_MIN_BYTES = 2048
SLICE_MAX_BYTES = 200_000


def _store_read(fs: Any, store: Path, name: str, cap: int) -> bytes | None:
    path = store / name
    if not os.path.lexists(path):
        return None
    return bytes(fs.read_confined_regular_file(store, path, max_bytes=cap))


def _cut_row(row: str, room: int) -> str:
    """Cut *row* so its printed JSON form, with a ``[cut: N bytes]`` note, fits *room*."""
    whole = len(row.encode("utf-8"))
    keep = row
    while True:
        cut = f"{keep} [cut: {whole - len(keep.encode('utf-8'))} bytes]"
        over = len(json.dumps(cut).encode()) + 8 - room
        if over <= 0 or not keep:
            return cut
        keep = keep[:max(0, len(keep) - over // 6 - 1)]  # an escape prints as 6 bytes at most


def gate_output(ws: Any, execution_id: str, command: int, stream: str, *,
                lines: tuple[int, int | None] | None = None, tail: int | None = None,
                max_bytes: int = 12000) -> dict[str, Any]:
    """Return one slice of a retained, masked gate stream, or why there is none.

    Read-only. States: ``retained`` (with a slice), ``running``, ``interrupted``
    and ``not-retained``. Line numbers count from the start of the whole stream;
    lines before ``first_retained_line`` were not kept.
    """
    if not EXECUTION_ID.fullmatch(execution_id):
        raise ExecutionRefused("the execution id must be exec- and 32 lowercase hex digits")
    approvals = ws.approvals()
    if not approvals:
        raise ExecutionRefused("no admitted run holds gate executions")
    run_id = approvals[0]["run_id"]
    store = ws.git._store_dir(run_id)
    fs = _launcher()._supervisor("_supervisor_admission.py").sibling("_file_safety.py")
    if not os.path.lexists(store):
        raise ExecutionRefused("the run store is absent")
    fs.validate_confined_directory(ws.git.hardened.pins.git_dir, store)
    answer: dict[str, Any] = {"execution_id": execution_id}
    completed = _store_read(fs, store, execution_id + ".completed.json", 1024 * 1024)
    if completed is None:
        started = _store_read(fs, store, execution_id + ".started.json", 1024 * 1024)
        if started is None:
            raise ExecutionRefused("the run store holds no such execution")
        runtime = decode_execution(started).get("runtime") or {}
        pid, start = runtime.get("supervisor_pid"), runtime.get("supervisor_start")
        live = isinstance(pid, int) and start is not None and _process_start(pid) == start
        return {**answer, "state": "running" if live else "interrupted"}
    record = decode_execution(completed)
    if not 1 <= command <= len(record["commands"]):
        raise ExecutionRefused(f"the execution holds no command {command}")
    try:
        retained = json.loads(_store_read(fs, store, GATE_OUTPUT_FILE, RETAIN_FILE_BYTES)
                              or b"{}")
        entry = next(e for e in retained.get("executions", [])
                     if e.get("execution_id") == execution_id)
        streams: Any = next((c.get("streams", {}) for c in entry.get("commands", [])
                        if c.get("index") == command), {})
        if not isinstance(streams, dict):
            raise TypeError("streams")
    except Exception:  # noqa: BLE001 - a missing or unreadable file retains nothing
        return {**answer, "state": "not-retained"}
    if stream not in streams:
        raise ExecutionRefused(f"command {command} holds no retained {stream}")
    try:
        kept = streams[stream]
        stored = kept["text"]
        total = kept["total_lines"]
        if (not isinstance(stored, str) or not isinstance(total, int) or total < 0
                or kept["digest_check"] not in ("match", "mismatch", "not-checkable")
                or not isinstance(kept["total_bytes"], int)
                or not isinstance(kept["whole"], bool)):
            raise TypeError("retained stream")
    except Exception:  # noqa: BLE001 - a malformed entry retains nothing usable
        return {**answer, "state": "not-retained"}
    # Masked before it was stored; masked again here as defence in depth.
    text = mask_stream(stored.encode("utf-8"), dict(os.environ))
    rows = text.split("\n")
    if rows and rows[-1] == "":
        rows.pop()
    offset = max(0, total - len(rows))
    first_kept = offset + 1
    if tail is not None:
        first, last = max(first_kept, total - tail + 1), total
    else:
        assert lines is not None
        first, last = max(lines[0], first_kept), min(lines[1] or total, total)
    tail_text = "" if lines is None or lines[1] is None else str(lines[1])

    cut = False

    def build(shown: list[str], next_line: int | None) -> dict[str, Any]:
        result: dict[str, Any] = {
            **answer, "state": "retained", "command": command, "stream": stream,
            "total_lines": total, "total_bytes": kept["total_bytes"],
            "first_retained_line": first_kept, "digest_check": kept["digest_check"],
            "first": first, "last": first + len(shown) - 1 if shown else None,
            "whole": (bool(kept["whole"]) and not cut and first == 1
                      and first + len(shown) - 1 == total),
            "lines": shown,
        }
        if next_line is not None:
            result["next"] = ["gate-output", ws.spec_rel, "--execution", execution_id,
                              "--command", str(command), "--stream", stream,
                              "--lines", f"{next_line}-{tail_text or last}",
                              "--max-bytes", str(max_bytes)]
        return result

    def printed(result: dict[str, Any]) -> int:
        # Measured exactly as the command line prints it.
        return len(json.dumps(result, indent=2, sort_keys=True).encode()) + 1

    shown: list[str] = []
    used = printed(build([], last)) + 16
    number = first
    while number <= last:
        row = f"{number}:{rows[number - 1 - offset]}"
        size = len(json.dumps(row).encode()) + 8  # indent, comma and line feed
        if used + size > max_bytes:
            if not shown:
                # One line larger than the page: show its cut start and move past
                # it, so ``next`` never repeats a page that cannot grow.
                shown.append(_cut_row(row, max_bytes - used))
                cut = True
                number += 1
            break
        shown.append(row)
        used += size
        number += 1
    result = build(shown, number if number <= last else None)
    while shown and printed(result) > max_bytes:
        shown.pop()
        result = build(shown, first + len(shown))
    return result


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    if sys.argv[1] == "--gate":
        # The parent persists this process's identity before allowing exec.
        if sys.stdin.buffer.read(1) != b"x":
            raise SystemExit(1)
        with Path(os.devnull).open("rb") as null:
            os.dup2(null.fileno(), 0)
        # The argv is the approved spec's validated declaration (see gate_declaration).
        # nosemgrep: python.lang.security.audit.dangerous-os-exec-tainted-env-args.dangerous-os-exec-tainted-env-args  # noqa: E501
        os.execvpe(sys.argv[2], sys.argv[2:], os.environ)
    elif sys.argv[1] == "--watchdog":
        _watchdog({"pgid": int(sys.argv[2]), "start": sys.argv[3]}, float(sys.argv[4]))
