"""CLI-level checks: shipped matrices, the escalation clause, and the help surface."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import runner
from runner_constants import ESCALATION_CLAUSE

HERE = Path(__file__).resolve().parent
MATRICES = sorted((HERE / "matrices").glob("*.toml"))


@pytest.mark.parametrize("path", MATRICES, ids=[p.stem for p in MATRICES])
def test_shipped_matrix_parses_and_sets_no_waiver(path: Path) -> None:
    """AC36 (no shipped matrix sets the waiver)."""
    matrix = runner.load_matrix(path)
    assert matrix.configs
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    assert all(not c.get("operator_waiver", False) for c in raw["configs"])


def test_escalation_clause_matches_readme() -> None:
    assert ESCALATION_CLAUSE in (HERE / "README.md").read_text(encoding="utf-8")


def test_help_lists_every_command() -> None:
    out = subprocess.run(
        [sys.executable, str(HERE / "bench.py"), "--help"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for command in ("validate", "probe", "prepare-arms", "run", "report", "review"):
        assert command in out


def test_bad_matrix_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "bad.toml"
    path.write_text(
        '[run]\n[arms.bare]\nkind = "empty"\n[[configs]]\nid = "Bad Id"\nbackend = "claude-code"\nmodel = "m"\narm = "bare"\n',
        encoding="utf-8",
    )
    with pytest.raises(runner.RunRefused):
        runner.load_matrix(path)


def test_zero_price_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "p.toml"
    path.write_text(
        '[run]\n[arms.bare]\nkind = "empty"\n[prices.m]\ninput = 0\ncached_input = 0\ncache_write = 0\noutput = 0\n',
        encoding="utf-8",
    )
    with pytest.raises(runner.RunRefused):
        runner.load_matrix(path)


def test_limits_match_readme() -> None:
    import limits

    readme = (HERE / "README.md").read_text(encoding="utf-8")
    assert limits.STREAM_CAP == 50 * 1024 * 1024 and "50 MB" in readme
    assert (
        limits.ATTEMPT_DIR_CAP == limits.SNAPSHOT_TOTAL_CAP == 500 * 1024 * 1024
        and "500 MB" in readme
    )
    assert limits.ENTRY_CAP == 20_000 and "20,000" in readme
    assert limits.FILE_CAP == 50 * 1024 * 1024 and "50 MB per-file" in readme
    assert limits.GRADE_TMPFS == "512m" and "512 MB" in readme
    assert f"`{limits.EXCLUDED_FROM_GRADING}`" in readme
