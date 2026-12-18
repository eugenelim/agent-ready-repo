"""Spawn an agent CLI, watch its size, and kill every process it left behind.

The README's "Backend invocations" common rules (spawn, shutdown, monitor)
are implemented here, shared by `run` and `probe`.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess  # nosec B404  # list-form argv only
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from backends.base import Invocation
from limits import ATTEMPT_DIR_CAP as DIR_CAP
from limits import ENTRY_CAP, STREAM_CAP

SAMPLE_SECONDS = 2.0


@dataclass(frozen=True)
class ProcessResult:
    """How a CLI run ended."""

    exit_code: int | None
    timed_out: bool
    exceeded: str | None
    stderr: str
    wall_sec: float


def dir_usage(root: Path) -> tuple[int, int]:
    """Return (bytes, entries) under root without following links."""
    size = entries = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        entries += len(dirnames) + len(filenames)
        for name in filenames:
            try:
                size += (Path(dirpath) / name).lstat().st_size
            except OSError:
                continue
        if entries > ENTRY_CAP:
            break
    return size, entries


def marked_pids(marker: str) -> list[int]:
    """PIDs whose environment holds MBENCH_ATTEMPT=<marker>.

    Linux reads /proc/<pid>/environ; macOS needs `ps -E` (lower-case -e shows no
    environment there). Only process metadata is read, never workspace files.
    """
    needle = f"MBENCH_ATTEMPT={marker}"
    own = os.getpid()
    pids: list[int] = []
    proc_root = Path("/proc")
    if proc_root.is_dir():
        for entry in proc_root.iterdir():
            if not entry.name.isdigit() or int(entry.name) == own:
                continue
            try:
                environ = (entry / "environ").read_bytes()
            except OSError:
                continue
            if needle.encode() in environ.split(b"\0"):
                pids.append(int(entry.name))
        return pids
    try:
        out = subprocess.run(  # nosec B603 B607
            ["ps", "-axEww", "-o", "pid=,command="],
            capture_output=True,
            text=True,
            timeout=30,
            stdin=subprocess.DEVNULL,
            check=False,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if (
            len(parts) == 2
            and parts[0].isdigit()
            and int(parts[0]) != own
            and needle in parts[1].split()
        ):
            pids.append(int(parts[0]))
    return pids


def wait_unreaped(pid: int, timeout: float) -> bool:
    """Wait for a child to exit without reaping it; False on timeout."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT | os.WNOHANG) is not None:
                return True
        except ChildProcessError:
            return True
        time.sleep(0.1)
    return False


def kill_all(pgid: int | None, marker: str) -> None:
    """Kill the CLI's process group and every marked process, twice, 2 s apart."""
    for round_ in range(2):
        if pgid is not None:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(pgid, signal.SIGKILL)
        for pid in marked_pids(marker):
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)
        if round_ == 0:
            time.sleep(2)


def execute(
    inv: Invocation, cwd: Path, timeout: float, stream_path: Path, watch_dir: Path, marker: str
) -> ProcessResult:
    """Run one CLI to completion or limit, then leave no process behind."""
    start = time.monotonic()
    proc = subprocess.Popen(  # nosec B603  # argv built by an adapter from fixed lists
        inv.argv,
        cwd=cwd,
        env=inv.env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    pgid = proc.pid
    exceeded: list[str] = []
    stderr_chunks: list[bytes] = []
    done = threading.Event()

    def pump() -> None:
        written = 0
        assert proc.stdout is not None
        with Path(stream_path).open("wb") as out:
            for chunk in iter(lambda: proc.stdout.read(65536), b""):  # type: ignore[union-attr]
                written += len(chunk)
                if written > STREAM_CAP:
                    exceeded.append("stream")
                    kill_all(pgid, marker)
                    return
                out.write(chunk)

    def drain_stderr() -> None:
        assert proc.stderr is not None
        for chunk in iter(lambda: proc.stderr.read(65536), b""):  # type: ignore[union-attr]
            if sum(map(len, stderr_chunks)) < 1024 * 1024:
                stderr_chunks.append(chunk)

    def watch() -> None:
        while not done.wait(SAMPLE_SECONDS):
            size, entries = dir_usage(watch_dir)
            if size > DIR_CAP or entries > ENTRY_CAP:
                exceeded.append("attempt-dir")
                kill_all(pgid, marker)
                return

    threads = [threading.Thread(target=f, daemon=True) for f in (pump, drain_stderr, watch)]
    for thread in threads:
        thread.start()
    # Wait without reaping, so the group is killed while its leader still holds the id.
    timed_out = not wait_unreaped(proc.pid, timeout)
    done.set()
    kill_all(pgid, marker)
    with contextlib.suppress(subprocess.TimeoutExpired):
        proc.wait(timeout=30)
    for thread in threads[:2]:
        thread.join(timeout=10)
    return ProcessResult(
        exit_code=None if timed_out else proc.returncode,
        timed_out=timed_out and not exceeded,
        exceeded=exceeded[0] if exceeded else None,
        stderr=b"".join(stderr_chunks).decode("utf-8", "replace"),
        wall_sec=time.monotonic() - start,
    )


def cli_version(cli: str, parse) -> str:  # type: ignore[no-untyped-def]
    """Read `<cli> --version` from the same absolute path the attempt will run."""
    out = subprocess.run(  # nosec B603
        [cli, "--version"],
        capture_output=True,
        text=True,
        timeout=60,
        stdin=subprocess.DEVNULL,
        check=False,
    )
    return str(parse(out.stdout or out.stderr))
