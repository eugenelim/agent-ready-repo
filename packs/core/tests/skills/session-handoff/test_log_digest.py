"""Behaviour of the session-handoff log digest (AC-0019 to AC-0021, AC-0042)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

CORE_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = CORE_ROOT / ".apm/skills/session-handoff/scripts/log_digest.py"


def run(*args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    """Run the script and return its completed process."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], input=stdin, capture_output=True, timeout=60, check=False
    )


def lines_of(result: subprocess.CompletedProcess[bytes]) -> list[str]:
    """Return stdout and stderr lines together, decoded."""
    return (result.stdout + result.stderr).decode("utf-8").splitlines()


@pytest.fixture()
def mixed_log(tmp_path: Path) -> Path:
    """A 200-line log with two errors."""
    body = [f"ok {i}" for i in range(200)]
    body[50] = "ERROR: first failure"
    body[120] = "Traceback (most recent call last):"
    path = tmp_path / "mixed.log"
    path.write_text("\n".join(body) + "\n")
    return path


def test_single_10_mib_line_stays_within_bounds(tmp_path: Path) -> None:
    path = tmp_path / "one.log"
    path.write_bytes(b"e" * 10_485_760)
    result = run(str(path))
    lines = lines_of(result)
    assert result.returncode == 0
    assert len(lines) <= 60
    assert all(len(line) <= 300 for line in lines)


def test_long_lines_with_many_rows_stay_within_bounds(tmp_path: Path) -> None:
    path = tmp_path / "wide.log"
    path.write_text("".join("error " + "z" * 5000 + "\n" for _ in range(500)))
    lines = lines_of(run(str(path), "--max-lines", "25", "--tail", "200"))
    assert len(lines) <= 25
    assert all(len(line) <= 300 for line in lines)


def test_digest_names_counts_first_match_block_and_tail(mixed_log: Path) -> None:
    lines = lines_of(run(str(mixed_log)))
    assert lines[0] == "lines: 200"
    assert lines[1] == "matching: 2"
    block_start = lines.index("ERROR: first failure")
    assert lines[block_start + 1 : block_start + 6] == [f"ok {i}" for i in range(51, 56)]
    assert lines[-20:] == [f"ok {i}" for i in range(180, 200)]


def test_no_match_reports_none(tmp_path: Path) -> None:
    path = tmp_path / "clean.log"
    path.write_text("all good\nstill good\n")
    lines = lines_of(run(str(path)))
    assert "first match: none" in lines
    assert "matching: 0" in lines


def test_default_pattern_is_case_insensitive(tmp_path: Path) -> None:
    path = tmp_path / "case.log"
    path.write_text("Build Failed here\n")
    assert "matching: 1" in lines_of(run(str(path)))


def test_reads_standard_input() -> None:
    lines = lines_of(run("-", stdin=b"a\nerror b\nc\n"))
    assert lines[:2] == ["lines: 3", "matching: 1"]


def test_tight_limit_keeps_counts_and_block_and_drops_oldest_tail(mixed_log: Path) -> None:
    lines = lines_of(run(str(mixed_log), "--max-lines", "12", "--tail", "20"))
    assert len(lines) <= 12
    assert lines[:2] == ["lines: 200", "matching: 2"]
    assert "ERROR: first failure" in lines
    assert lines[-1] == "ok 199"
    assert "ok 180" not in lines


@pytest.mark.parametrize(
    "args",
    [["--max-lines", "9"], ["--max-lines", "501"], ["--tail", "-1"], ["--tail", "201"]],
    ids=["max-under-10", "max-over-500", "tail-negative", "tail-over-200"],
)
def test_out_of_range_values_refuse_with_one_line(mixed_log: Path, args: list[str]) -> None:
    result = run(str(mixed_log), *args)
    assert result.returncode == 2
    assert len(lines_of(result)) == 1


def test_match_past_the_kept_head_of_a_long_line_counts(tmp_path: Path) -> None:
    path = tmp_path / "long.log"
    path.write_text("ok line\n" + "x" * 2000 + " ERROR here\n" + "y" * 3_000_000 + " FAIL late\ndone\n")
    lines = lines_of(run(str(path)))
    assert "matching: 2" in lines
    assert "first match: none" not in lines


def test_carriage_returns_do_not_add_output_lines(tmp_path: Path) -> None:
    path = tmp_path / "progress.log"
    path.write_text("".join(f"10 pct\r50 pct\r100 pct step {i}\x0c\u2028x\n" for i in range(100)))
    result = run(str(path), "--max-lines", "10")
    text = (result.stdout + result.stderr).decode("utf-8")
    assert len(text.splitlines()) <= 10
