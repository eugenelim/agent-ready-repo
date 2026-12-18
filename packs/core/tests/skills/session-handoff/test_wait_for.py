"""Behaviour of the session-handoff blocking wait (AC-0013 to AC-0018, AC-0041)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import ModuleType

import pytest

CORE_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = CORE_ROOT / ".apm/skills/session-handoff/scripts/wait_for.py"


def run(*args: str, timeout: float = 30) -> subprocess.CompletedProcess[str]:
    """Run the script and return its completed process."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def load() -> ModuleType:
    """Import the script as a module for in-process checks."""
    spec = importlib.util.spec_from_file_location("_wait_for_under_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def output_lines(result: subprocess.CompletedProcess[str]) -> list[str]:
    """Return stdout and stderr lines together."""
    return (result.stdout + result.stderr).splitlines()


def test_file_appearing_before_timeout_exits_0(tmp_path: Path) -> None:
    target = tmp_path / "done.flag"
    timer = threading.Timer(0.5, target.write_text, args=("x",))
    timer.start()
    try:
        result = run("--file", str(target), "--timeout", "10", "--interval", "0.1")
    finally:
        timer.cancel()
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("met: file")


def test_file_missing_at_timeout_exits_1(tmp_path: Path) -> None:
    started = time.monotonic()
    result = run("--file", str(tmp_path / "never"), "--timeout", "1", "--interval", "0.1")
    assert result.returncode == 1
    assert result.stdout.startswith("timeout: file")
    assert time.monotonic() - started < 10


def test_log_line_already_present_matches_at_once(tmp_path: Path) -> None:
    log = tmp_path / "build.log"
    log.write_text("start\nBUILD OK\n")
    result = run("--log", str(log), "--pattern", "BUILD OK", "--timeout", "5")
    assert result.returncode == 0
    assert "BUILD OK" in result.stdout


def test_log_line_appended_later_matches(tmp_path: Path) -> None:
    log = tmp_path / "build.log"
    log.write_text("start\n")

    def append() -> None:
        with log.open("a") as handle:
            handle.write("tests passed\n")

    timer = threading.Timer(0.5, append)
    timer.start()
    try:
        result = run("--log", str(log), "--pattern", "passed", "--timeout", "10", "--interval", "0.1")
    finally:
        timer.cancel()
    assert result.returncode == 0


def test_log_without_match_times_out(tmp_path: Path) -> None:
    log = tmp_path / "build.log"
    log.write_text("still running\n")
    result = run("--log", str(log), "--pattern", "done", "--timeout", "1", "--interval", "0.1")
    assert result.returncode == 1


@pytest.mark.skipif(sys.platform == "win32", reason="--pid is POSIX-only")
def test_pid_exit_before_timeout_exits_0() -> None:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5)"])
    reaper = threading.Thread(target=child.wait)
    reaper.start()
    result = run("--pid", str(child.pid), "--timeout", "10", "--interval", "0.1")
    reaper.join()
    assert result.returncode == 0
    assert result.stdout.startswith(f"met: process {child.pid} exit")


@pytest.mark.skipif(sys.platform == "win32", reason="--pid is POSIX-only")
def test_pid_still_running_at_timeout_exits_1() -> None:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        result = run("--pid", str(child.pid), "--timeout", "1", "--interval", "0.1")
    finally:
        child.kill()
        child.wait()
    assert result.returncode == 1


def test_pid_on_windows_refuses_without_waiting(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    module = load()
    real_os = module.os

    class _Nt:
        """``os`` as the loaded module sees it, reporting Windows."""

        name = "nt"

        def __getattr__(self, attribute: str) -> object:
            return getattr(real_os, attribute)

    monkeypatch.setattr(module, "os", _Nt())
    started = time.monotonic()
    assert module.main(["--pid", "1", "--timeout", "60"]) == 2
    assert time.monotonic() - started < 5
    assert "Windows" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        ["--timeout", "0"],
        ["--timeout", "86401"],
        ["--timeout", "5", "--tail", "-1"],
        ["--timeout", "5", "--tail", "201"],
    ],
    ids=["timeout-zero", "timeout-over-day", "tail-negative", "tail-over-200"],
)
def test_out_of_range_values_refuse_without_waiting(tmp_path: Path, args: list[str]) -> None:
    started = time.monotonic()
    result = run("--file", str(tmp_path / "never"), *args)
    assert result.returncode == 2
    assert time.monotonic() - started < 10


def test_output_is_one_status_line_plus_bounded_tail(tmp_path: Path) -> None:
    log = tmp_path / "big.log"
    log.write_text("".join(f"line {i} " + "x" * 1000 + "\n" for i in range(100)) + "DONE\n")
    result = run("--log", str(log), "--pattern", "DONE", "--timeout", "5", "--tail", "7")
    lines = output_lines(result)
    assert result.returncode == 0
    assert len(lines) == 1 + 7
    assert all(len(line) <= 300 for line in lines)


def test_default_tail_is_20_lines(tmp_path: Path) -> None:
    target = tmp_path / "out.txt"
    target.write_text("".join(f"{i}\n" for i in range(50)))
    lines = output_lines(run("--file", str(target), "--timeout", "5"))
    assert len(lines) == 1 + 20


@pytest.mark.parametrize(
    "args",
    [
        ["--timeout", "0", "--file", "x"],
        ["--file", "x"],
        ["--log", "x", "--timeout", "5"],
        ["--pid", "0", "--timeout", "5"],
        ["--pid", "99999999999", "--timeout", "1"],
        ["--log", "x", "--pattern", "(", "--timeout", "5"],
        ["--bogus", "y" * 1000],
    ],
    ids=["bad-timeout", "missing-timeout", "log-without-pattern", "pid-zero", "pid-too-large", "bad-regex", "unknown-flag"],
)
def test_refusal_prints_one_bounded_line(args: list[str]) -> None:
    result = run(*args)
    lines = output_lines(result)
    assert result.returncode == 2
    assert len(lines) == 1
    assert len(lines[0]) <= 300


def test_match_at_start_of_a_line_longer_than_the_read_chunk(tmp_path: Path) -> None:
    log = tmp_path / "big.log"
    log.write_bytes(b"DONE" + b"z" * (3 * 1024 * 1024))
    result = run("--log", str(log), "--pattern", "DONE", "--timeout", "5", "--tail", "0")
    assert result.returncode == 0, result.stdout


def test_match_late_in_a_long_line(tmp_path: Path) -> None:
    log = tmp_path / "big.log"
    log.write_bytes(b"z" * (3 * 1024 * 1024) + b" DONE\n")
    result = run("--log", str(log), "--pattern", "DONE", "--timeout", "5", "--tail", "0")
    assert result.returncode == 0


def test_tail_lines_never_split_on_carriage_returns(tmp_path: Path) -> None:
    target = tmp_path / "out.txt"
    target.write_text("".join(f"a\rb\rc {i}\n" for i in range(30)))
    result = run("--file", str(target), "--timeout", "5", "--tail", "5")
    assert len((result.stdout + result.stderr).splitlines()) == 1 + 5
