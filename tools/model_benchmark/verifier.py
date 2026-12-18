"""Grade a workspace copy inside a hardened container with no network.

The README's "Verifier invocation" section owns the argv and exit handling.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess  # nosec B404  # list-form argv only, no shell
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from limits import ENTRY_CAP, EXCLUDED_FROM_GRADING, GRADE_TMPFS

DEFAULT_IMAGE = (
    "python:3.14-slim@sha256:22eafb370920ad8b429e0aec3fff433e0669968519f5d60469d83729c138b28b"
)
DOCKER_OWN_FAILURE = 125
CONTAINER_TMP = "/tmp"  # nosec B108  # a tmpfs inside the verifier container, never the host
APPLY = {"solve": "bash /solution/solve.sh", "mutant": "bash /solution/mutant.sh", "noop": "true"}

_HARDENING = [
    "--network",
    "none",
    "--user",
    "65534:65534",
    "--cap-drop",
    "ALL",
    "--security-opt",
    "no-new-privileges",
    "--read-only",
    "--tmpfs",
    f"{CONTAINER_TMP}:rw,size=64m",
    "--memory",
    "1g",
    "--pids-limit",
    "256",
    "-e",
    "HOME=/tmp",
    "-e",
    "PYTHONDONTWRITEBYTECODE=1",
]


class VerifierError(RuntimeError):
    """The verifier cannot run in this environment."""


PINNED_IMAGE = re.compile(r"(?:[a-z0-9][A-Za-z0-9._:/-]*@)?sha256:[0-9a-f]{64}")


def resolve_image() -> str:
    """Return the verifier image, refusing any form that is not pinned by content digest."""
    image = os.environ.get("MODEL_BENCH_VERIFIER_IMAGE", DEFAULT_IMAGE)
    if not PINNED_IMAGE.fullmatch(image):
        raise VerifierError(
            "MODEL_BENCH_VERIFIER_IMAGE must end @sha256:<64 hex> or be a local id sha256:<64 hex>"
        )
    return image


def docker_available() -> bool:
    """True when a Docker daemon answers."""
    if shutil.which("docker") is None:
        return False
    try:
        result = subprocess.run(  # nosec B603 B607
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            timeout=20,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


SCORED_COMMAND = (
    f"cp -R /snapshot/. /workspace/ && rm -rf /workspace/{EXCLUDED_FROM_GRADING} "
    "&& exec bash /tests/test.sh"
)


def scored_argv(container: str, snapshot: Path, tests: Path, image: str) -> list[str]:
    """Build the README's scored argv: a read-only snapshot, graded in a capped tmpfs."""
    return [
        "docker", "run", "--rm", "--name", container, *_HARDENING,
        "--tmpfs", f"/workspace:rw,size={GRADE_TMPFS},nr_inodes={2 * ENTRY_CAP},mode=1777",
        "-v", f"{snapshot}:/snapshot:ro", "-v", f"{tests}:/tests:ro",
        "-w", "/workspace", image, "bash", "-c", SCORED_COMMAND,
    ]  # fmt: skip


def instrument_argv(
    container: str, copy: Path, tests: Path, solution: Path, image: str, mode: str
) -> list[str]:
    """Build the README's instrument argv for one of solve, mutant, or noop."""
    return [
        "docker",
        "run",
        "--rm",
        "--name",
        container,
        *_HARDENING,
        "-v",
        f"{copy}:/workspace",
        "-v",
        f"{tests}:/tests:ro",
        "-v",
        f"{solution}:/solution:ro",
        "-w",
        "/workspace",
        image,
        "bash",
        "-c",
        f"{APPLY[mode]}; exec bash /tests/test.sh",
    ]


@dataclass(frozen=True)
class Grade:
    """One verifier run: pass, fail, or infra (Docker's own failure)."""

    status: str
    exit_code: int | None
    seconds: float
    reason: str = ""


def _force_remove(container: str) -> None:
    try:
        subprocess.run(  # nosec B603 B607
            ["docker", "rm", "-f", container],
            capture_output=True,
            timeout=60,
            stdin=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return


def run_container(argv: list[str], container: str, timeout: int, log: Path | None = None) -> Grade:
    """Run one container, removing it on timeout; its output goes to log when given."""
    start = time.monotonic()
    sink = log.open("wb") if log is not None else subprocess.DEVNULL
    try:
        proc = subprocess.Popen(  # nosec B603  # argv built from fixed lists
            argv, stdin=subprocess.DEVNULL, stdout=sink, stderr=subprocess.STDOUT
        )
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _force_remove(container)
            proc.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=30)
            return Grade("fail", None, time.monotonic() - start, "verifier-timeout")
    finally:
        if log is not None:
            sink.close()  # type: ignore[union-attr]
    seconds = time.monotonic() - start
    if code == 0:
        return Grade("pass", 0, seconds)
    if code == DOCKER_OWN_FAILURE:
        return Grade("infra", code, seconds, "docker-failure")
    if code == 137:
        return Grade("fail", code, seconds, "killed")
    return Grade("fail", code, seconds, "tests-failed")


def prepare_copy(source: Path, dest: Path) -> Path:
    """Copy a trusted tree for instrument grading, world-writable for the container user."""
    shutil.copytree(source, dest, symlinks=True)
    for path in [dest, *dest.rglob("*")]:
        if not path.is_symlink():
            path.chmod(0o777 if path.is_dir() else 0o666)
    return dest


def grade_scored(
    snapshot: Path, tests: Path, image: str, attempt_id: str, timeout: int, log: Path | None = None
) -> Grade:
    """Grade a frozen snapshot; it is mounted read-only and never changed by grading."""
    container = f"mbench-{attempt_id}"
    return run_container(scored_argv(container, snapshot, tests, image), container, timeout, log)


def grade_instrument_container(
    environment: Path, tests: Path, solution: Path, image: str, mode: str, timeout: int, work: Path
) -> tuple[Grade, Path]:
    """Run one instrument mode in the container; return the grade and the graded copy."""
    copy = prepare_copy(
        environment, Path(tempfile.mkdtemp(prefix="mbench-instr-", dir=work)) / "ws"
    )
    container = f"mbench-instr-{os.getpid()}-{time.monotonic_ns()}"
    return run_container(
        instrument_argv(container, copy, tests, solution, image, mode), container, timeout
    ), copy


def grade_instrument_host(
    environment: Path, tests: Path, solution: Path, mode: str, timeout: int, work: Path
) -> tuple[Grade, Path]:
    """Run one instrument mode on the host; for trusted oracle code only, never scored attempts."""
    copy = Path(tempfile.mkdtemp(prefix="mbench-instr-", dir=work)) / "ws"
    shutil.copytree(environment, copy, symlinks=True)
    env = {
        "PATH": os.environ.get("PATH", ""),
        "BENCH_WORKSPACE": str(copy),
        "BENCH_TESTS": str(tests),
        "HOME": str(copy),
    }
    script = {
        "solve": f'bash "{solution}/solve.sh"',
        "mutant": f'bash "{solution}/mutant.sh"',
        "noop": "true",
    }[mode]
    start = time.monotonic()
    try:
        result = subprocess.run(  # nosec B603 B607  # trusted instrument scripts, host mode is validate-only
            ["bash", "-c", f'{script}; exec bash "{tests}/test.sh"'],
            cwd=copy,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return Grade("fail", None, time.monotonic() - start, "verifier-timeout"), copy
    status = "pass" if result.returncode == 0 else "fail"
    return Grade(status, result.returncode, time.monotonic() - start), copy
