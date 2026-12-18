"""End-to-end attempt tests: the real run_attempt path driven by a fake CLI.

Covers core AC11, AC14 (attempt level), AC25, AC48, plus the runner-level halves of
Codex AC6-AC8 and Antigravity AC7, which share this code path.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import arms
import backends
import pytest
import records
import report
import runner
import snapshot
import tasks as task_mod
import verifier
from backends.base import Attempt, Invocation
from backends.claude import ClaudeBackend

HERE = Path(__file__).resolve().parent
FAKE = HERE / "fixtures" / "fake_cli.py"
MARKER = "MARKER-7f3e2a"


class FakeBackend(ClaudeBackend):
    """Claude-shaped stream from fixtures/fake_cli.py; the config's model names the scenario."""

    name = "fake"
    init_skills = False

    def __init__(self, home: Path) -> None:
        self._home = home

    def build(self, attempt: Attempt, parent_env: dict[str, str] | None = None) -> Invocation:
        env = {"PATH": "/usr/bin:/bin", "MBENCH_ATTEMPT": attempt.attempt_id,
               "MBENCH_FAKE_ROOT": str(attempt.roots.tasks_root)}  # fmt: skip
        return Invocation([sys.executable, str(FAKE), attempt.model], env, None)

    def home_path(self, home_mode: str) -> Path:
        return self._home


@pytest.fixture
def harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(backends.REGISTRY, "fake", FakeBackend(tmp_path / "home"))
    monkeypatch.setattr(runner.process, "cli_version", lambda cli, parse: "9.9.9")
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)

    def make(
        scenario: str, *, prices: str = "", version: str = "9.9.9", keep: bool = False
    ) -> runner.RunContext:
        path = tmp_path / "m.toml"
        path.write_text(
            f'[run]\nseed = 1\ntrials = 1\nmax_retries = 0\nbudget_tokens = 1000000\ntasks = ["t1-pagination"]\n'
            f'tasks_root = "{HERE / "tasks"}"\nhome = "inherit"\n[arms.bare]\nkind = "empty"\n'
            f'[[configs]]\nid = "c"\nbackend = "fake"\nmodel = "{scenario}"\narm = "bare"\n{prices}',
            encoding="utf-8",
        )
        matrix = runner.load_matrix(path)
        empty = tmp_path / "overlay"
        empty.mkdir(exist_ok=True)
        overlay = arms.Overlay(
            "bare",
            "fake",
            empty,
            "d" * 64,
            "stripped",
            (),
            arms.protected_paths(empty, "fake", []),
        )
        loaded = {t.task_id: t for t in task_mod.load_all(matrix.tasks_root, ["t1-pagination"])}
        gate = runner.Gate(loaded, {("bare", "fake"): overlay}, {"fake": sys.executable}, {"fake": version},
                           {"fake": {"capabilities": {}}}, verifier.resolve_image(), "k" * 64, {})  # fmt: skip
        root = HERE.parent.parent / ".context" / f"mbench-attempt-{tmp_path.name}"
        run_dir = root / "run"
        run_dir.mkdir(parents=True, exist_ok=True)
        return runner.RunContext(matrix, gate, root, run_dir, keep, lambda s: None)

    return make


def attempt(ctx: runner.RunContext) -> dict[str, Any]:
    cfg = ctx.matrix.configs[0]
    return runner.run_attempt(ctx, cfg, ctx.gate.tasks["t1-pagination"], 0, 0, None)


def test_solved_attempt_passes_and_cleans_up(harness, docker: bool) -> None:
    ctx = harness("solve")
    rec = attempt(ctx)
    assert rec["outcome"] == "pass" and rec["valid"] and rec["escalated"] is False
    assert rec["assistant_turns"] == 0 and rec["role_tokens"] == {}
    assert not (ctx.run_dir / "snapshots" / rec["attempt_id"]).exists()


def test_tamper_is_classed_before_grading(harness) -> None:
    rec = attempt(harness("tamper"))
    assert rec["outcome"] == "tamper", rec["breaches"]


@pytest.mark.parametrize("scenario", ["bigfile", "manyfiles", "deep"])
def test_capped_freeze_is_resource_exceeded_not_tamper(
    harness, monkeypatch: pytest.MonkeyPatch, scenario: str
) -> None:
    """AC14 at attempt level. Each cap fires on an entry sorting before .git, so the
    partial manifest lacks the protected paths and would read as tamper without the gate."""
    monkeypatch.setattr(snapshot, "ENTRY_CAP", 50)
    rec = attempt(harness(scenario))
    assert rec["outcome"] == "resource_exceeded", rec["breaches"]


def test_harness_protocol_in_workspace_is_canary_hit(harness) -> None:
    """A workspace naming the hidden harness protocol learned it from somewhere it should not."""
    assert attempt(harness("protocol"))["outcome"] == "canary_hit"


def test_stream_naming_a_root_is_canary_hit(harness) -> None:
    """Codex AC6's runner half: a stream naming the tasks root."""
    assert attempt(harness("root"))["outcome"] == "canary_hit"


def test_init_version_mismatch_stops(harness) -> None:
    """AC25: the stream's init version (9.9.9) differs from the probed version in the key."""
    ctx = harness("solve", version="1.0.0")
    runner_version = ctx.gate.versions["fake"]
    assert runner_version == "1.0.0"
    import runner as r

    original = r.process.cli_version
    r.process.cli_version = lambda cli, parse: "1.0.0"  # type: ignore[assignment]
    try:
        rec = attempt(ctx)
    finally:
        r.process.cli_version = original  # type: ignore[assignment]
    assert rec["outcome"] == "isolation_breach" and rec["stop"] == "version"


def test_cli_version_mismatch_stops(harness, monkeypatch: pytest.MonkeyPatch) -> None:
    """Codex AC8 and Antigravity AC7's runner half: `--version` differs from the key."""
    ctx = harness("solve")
    monkeypatch.setattr(runner.process, "cli_version", lambda cli, parse: "2.0.0")
    rec = attempt(ctx)
    assert rec["stop"] == "version" and rec["breaches"] == ["version-mismatch"]


def test_price_table_sets_cost(harness) -> None:
    """Codex AC7's runner half."""
    ctx = harness(
        "tamper",
        prices="[prices.tamper]\ninput = 1.0\ncached_input = 0.1\ncache_write = 0.0\noutput = 8.0\n",
    )
    rec = attempt(ctx)
    assert rec["cost_source"] == "price_table"
    assert rec["cost_usd"] == pytest.approx((10 * 1.0 + 5 * 8.0) / 1_000_000)
    rec2 = attempt(harness("tamper"))
    assert rec2["cost_source"] == "cli_reported"


def test_host_error_becomes_infra_record(harness, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: Any, **k: Any) -> Path:
        raise OSError("disk gone")

    monkeypatch.setattr(runner, "setup_workspace", boom)
    rec = attempt(harness("solve"))
    assert (
        rec["outcome"] == "infra_error"
        and rec["breaches"] == ["host:OSError"]
        and not rec["valid"]
    )


def test_transcript_text_never_reaches_reports(harness, docker: bool) -> None:
    """AC48 through the real parse, record, and report path."""
    ctx = harness("marker")
    rec = attempt(ctx)
    records.append(ctx.run_dir / "trials.jsonl", rec)
    records.write_manifest(ctx.run_dir / "manifest.json", {
        "key": ctx.gate.key, "trials": 1, "primary_contrasts": [],
        "configs": {"c": {"backend": "fake", "model": "marker", "arm": "bare", "operator_waiver": False}},
        "tasks": {"t1-pagination": {"digest": ctx.gate.tasks["t1-pagination"].digest, "tier": 1, "kind": "fix"}},
    })  # fmt: skip
    assert MARKER in (ctx.run_dir / "streams" / f"{rec['attempt_id']}.jsonl").read_text(
        encoding="utf-8"
    )
    report.write_report(ctx.run_dir)
    for name in ("summary.json", "report.md", "trials.jsonl"):
        assert MARKER not in (ctx.run_dir / name).read_text(encoding="utf-8"), name


def test_escaped_sleeper_is_dead_before_grading(harness) -> None:
    """AC11: a setsid + chdir / daemon is gone when the attempt returns."""
    attempt(harness("sleeper"))
    out = subprocess.run(
        ["ps", "-axo", "command="], capture_output=True, text=True, check=True
    ).stdout
    survivors = [line for line in out.splitlines() if f"{FAKE} sleeper" in line]
    assert survivors == []


def test_freeze_hashes_equal_frozen_bytes_under_concurrent_writes(tmp_path: Path) -> None:
    """AC11: the manifest hash is taken from the very bytes written to the snapshot."""
    ws = tmp_path / "ws"
    ws.mkdir()
    target = ws / "protected.txt"
    target.write_text("start", encoding="utf-8")
    stop = threading.Event()

    def churn() -> None:
        n = 0
        while not stop.is_set():
            target.write_text(str(n) * 1000, encoding="utf-8")
            n += 1

    thread = threading.Thread(target=churn)
    thread.start()
    try:
        time.sleep(0.05)
        manifest = snapshot.freeze(ws, tmp_path / "snap")
    finally:
        stop.set()
        thread.join()
    frozen = (tmp_path / "snap" / "protected.txt").read_bytes()
    assert manifest.sha256("protected.txt") == hashlib.sha256(frozen).hexdigest()


def test_attempt_sets_up_from_the_run_built_tree(
    harness, docker: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC62: run_attempt sets the workspace up from the run's built tree, not environment/."""
    ctx = harness("solve")
    task = ctx.gate.tasks["t1-pagination"]
    built = tmp_path / "built"
    shutil.copytree(task.environment, built)
    ctx.environments = {task.task_id: built}
    used: list[Path] = []
    real = runner.setup_workspace

    def recording(attempt_dir: Path, environment: Path, overlay: Any) -> Path:
        used.append(environment)
        return real(attempt_dir, environment, overlay)

    monkeypatch.setattr(runner, "setup_workspace", recording)
    rec = attempt(ctx)
    assert used == [built] and rec["outcome"] == "pass"


def test_attempt_records_stop_reason_and_budget_cap(harness) -> None:
    """AC66 through run_attempt: both fields reach the trial record; the outcome is the same."""
    capped = attempt(harness("tamper-capped"))
    plain = attempt(harness("tamper"))
    assert capped["stop_reason"] == "error_max_budget_usd" and capped["budget_capped"] is True
    assert plain["stop_reason"] == "success" and plain["budget_capped"] is False
    assert capped["outcome"] == plain["outcome"] == "tamper"


def test_host_error_records_no_stop_reason(harness, monkeypatch: pytest.MonkeyPatch) -> None:
    """AC66: a record without an observation carries null and false."""
    monkeypatch.setattr(runner, "setup_workspace", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    rec = attempt(harness("solve"))
    assert rec["stop_reason"] is None and rec["budget_capped"] is False
