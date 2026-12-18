"""Tests for the runner and process control (core spec AC3, AC4, AC11, AC24, AC26-AC36, AC39)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import process
import pytest
import records
import runner
import tasks as task_mod
import verifier
from backends.base import Invocation

HERE = Path(__file__).resolve().parent
FAKE = HERE / "fixtures" / "fake_cli.py"

MATRIX = """
[run]
seed = 1
trials = 2
max_retries = {max_retries}
budget_tokens = {budget_tokens}
tasks = ["t1-*"]
tasks_root = "{tasks_root}"
primary_contrasts = [["c-a", "c-b"]]
{extra_run}

[arms.bare]
kind = "empty"

[[configs]]
id = "c-a"
backend = "claude-code"
model = "m"
arm = "bare"
{waiver_a}

[[configs]]
id = "c-b"
backend = "claude-code"
model = "m"
arm = "bare"
"""


def write_matrix(
    tmp_path: Path,
    *,
    max_retries: int = 2,
    budget_tokens: int = 10_000_000,
    extra_run: str = "",
    waiver_a: str = "",
    prices: str = "",
) -> Path:
    path = tmp_path / "m.toml"
    path.write_text(
        MATRIX.format(
            max_retries=max_retries,
            budget_tokens=budget_tokens,
            tasks_root=HERE / "tasks",
            extra_run=extra_run,
            waiver_a=waiver_a,
        )
        + prices,
        encoding="utf-8",
    )
    return path


def fake_gate(matrix: runner.Matrix) -> runner.Gate:
    loaded = {t.task_id: t for t in task_mod.load_all(matrix.tasks_root, matrix.run["tasks"])}
    import arms

    overlays = {
        ("bare", "claude-code"): arms.Overlay(
            "bare", "claude-code", Path("/x"), "d" * 64, "loaded", (), ()
        )
    }
    return runner.Gate(
        loaded,
        overlays,
        {"claude-code": "/x/claude"},
        {"claude-code": "9.9.9"},
        {"claude-code": {"capabilities": {}}},
        "img@sha256:0",
        "k" * 64,
        {},
    )


def fake_attempt(
    outcomes: dict[tuple[str, str, int], list[str]], cost: float = 0.0, tokens: int = 0
):
    calls: list[tuple[str, str, int]] = []

    def attempt(
        ctx: Any, cfg: Any, task: Any, trial: int, attempt_no: int, expected: Any, **kw: Any
    ) -> dict[str, Any]:
        if kw.get("kind") == "baseline":
            return {
                "kind": "baseline",
                "config_id": "baseline:claude-code",
                "task_id": task.task_id,
                "trial": 0,
                "attempt": 0,
                "outcome": "pass",
                "valid": True,
                "stop": None,
                "cost_usd": cost,
                "tokens": {"input": tokens, "cached_input": 0, "cache_write": 0, "output": 0},
                "_skills": [],
            }
        calls.append((cfg.config_id, task.task_id, trial))
        queue = outcomes.get((cfg.config_id, task.task_id, trial), ["pass"])
        outcome = queue[min(calls.count((cfg.config_id, task.task_id, trial)) - 1, len(queue) - 1)]
        return {
            "kind": "attempt",
            "config_id": cfg.config_id,
            "task_id": task.task_id,
            "trial": trial,
            "attempt": attempt_no,
            "outcome": outcome,
            "valid": records.is_valid(outcome),
            "stop": "quota" if outcome == "quota_stop" else None,
            "cost_usd": cost,
            "tokens": {"input": tokens, "cached_input": 0, "cache_write": 0, "output": 0},
        }

    attempt.calls = calls  # type: ignore[attr-defined]
    return attempt


@pytest.fixture(autouse=True)
def fast_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner.time, "sleep", lambda s: None)


def run(tmp_path: Path, matrix: runner.Matrix, attempt, run_dir: Path | None = None) -> str:
    return runner.execute_run(
        matrix,
        fake_gate(matrix),
        tmp_path,
        run_dir or tmp_path / "run",
        out=lambda s: None,
        attempt_fn=attempt,
    )


def test_retry_after_infra_error(tmp_path: Path) -> None:
    """AC26."""
    matrix = runner.load_matrix(write_matrix(tmp_path))
    attempt = fake_attempt({("c-a", "t1-duration", 0): ["infra_error", "pass"]})
    run(tmp_path, matrix, attempt)
    cells = records.trial_cells(records.read(tmp_path / "run" / "trials.jsonl"))
    assert [a["outcome"] for a in cells[("c-a", "t1-duration", 0)]] == ["infra_error", "pass"]


def test_zero_retries_leaves_cell_invalid(tmp_path: Path) -> None:
    """AC26."""
    matrix = runner.load_matrix(write_matrix(tmp_path, max_retries=0))
    run(tmp_path, matrix, fake_attempt({("c-a", "t1-duration", 0): ["infra_error", "pass"]}))
    cells = records.trial_cells(records.read(tmp_path / "run" / "trials.jsonl"))
    assert [a["outcome"] for a in cells[("c-a", "t1-duration", 0)]] == ["infra_error"]


def test_retry_cap_counts_across_resume(tmp_path: Path) -> None:
    """AC27."""
    matrix = runner.load_matrix(write_matrix(tmp_path, max_retries=1))
    trials = tmp_path / "run" / "trials.jsonl"
    (tmp_path / "run").mkdir()
    records.append(
        trials,
        {
            "kind": "attempt",
            "config_id": "c-a",
            "task_id": "t1-duration",
            "trial": 0,
            "attempt": 0,
            "outcome": "infra_error",
            "valid": False,
        },
    )
    records.write_manifest(
        tmp_path / "run" / "manifest.json",
        {"key": "k" * 64, "builtin_skills": {"claude-code@9.9.9": []}},
    )
    attempt = fake_attempt({("c-a", "t1-duration", 0): ["infra_error"]})
    run(tmp_path, matrix, attempt)
    assert attempt.calls.count(("c-a", "t1-duration", 0)) == 1


def test_quota_attempts_do_not_spend_the_cap(tmp_path: Path) -> None:
    """AC28."""
    matrix = runner.load_matrix(write_matrix(tmp_path, max_retries=1))
    (tmp_path / "run").mkdir()
    trials = tmp_path / "run" / "trials.jsonl"
    for n in range(3):
        records.append(
            trials,
            {
                "kind": "attempt",
                "config_id": "c-a",
                "task_id": "t1-duration",
                "trial": 0,
                "attempt": n,
                "outcome": "quota_stop",
                "valid": False,
            },
        )
    records.write_manifest(
        tmp_path / "run" / "manifest.json",
        {"key": "k" * 64, "builtin_skills": {"claude-code@9.9.9": []}},
    )
    attempt = fake_attempt({("c-a", "t1-duration", 0): ["infra_error", "infra_error", "pass"]})
    run(tmp_path, matrix, attempt)
    assert attempt.calls.count(("c-a", "t1-duration", 0)) == 2


def test_resume_runs_only_unfinished_cells(tmp_path: Path) -> None:
    """AC29."""
    matrix = runner.load_matrix(write_matrix(tmp_path))
    first = fake_attempt({})
    run(tmp_path, matrix, first)
    total = len(first.calls)
    trials = tmp_path / "run" / "trials.jsonl"
    lines = trials.read_text(encoding="utf-8").splitlines()
    baseline, attempts = lines[:1], lines[1:]
    kept = attempts[: total // 2]
    trials.write_text("\n".join(baseline + kept) + "\n", encoding="utf-8")
    second = fake_attempt({})
    run(tmp_path, matrix, second)
    assert len(second.calls) == total - len(kept)
    assert not set(second.calls) & {
        (json.loads(line)["config_id"], json.loads(line)["task_id"], json.loads(line)["trial"])
        for line in kept
    }


def test_changed_key_is_refused(tmp_path: Path) -> None:
    """AC30."""
    matrix = runner.load_matrix(write_matrix(tmp_path))
    run(tmp_path, matrix, fake_attempt({}))
    gate = fake_gate(matrix)
    gate.key = "z" * 64
    with pytest.raises(runner.RunRefused):
        runner.execute_run(
            matrix,
            gate,
            tmp_path,
            tmp_path / "run",
            out=lambda s: None,
            attempt_fn=fake_attempt({}),
        )


def test_dry_run_schedule_is_deterministic(tmp_path: Path) -> None:
    """AC32."""
    matrix = runner.load_matrix(write_matrix(tmp_path))
    gate = fake_gate(matrix)
    assert runner.dry_run_text(matrix, gate) == runner.dry_run_text(matrix, gate)
    other = runner.load_matrix(write_matrix(tmp_path, extra_run=""))
    other.run["seed"] = 2
    assert runner.dry_run_text(matrix, gate) != runner.dry_run_text(other, gate)


def test_cost_budget_stops_scheduling(tmp_path: Path) -> None:
    """AC33."""
    matrix = runner.load_matrix(write_matrix(tmp_path, extra_run="budget_usd = 0.25"))
    attempt = fake_attempt({}, cost=0.1)
    assert run(tmp_path, matrix, attempt) == "budget"
    assert len(attempt.calls) == 2  # the baseline call spent the first 0.1


def test_token_budget_counts_earlier_records(tmp_path: Path) -> None:
    """AC34."""
    matrix = runner.load_matrix(write_matrix(tmp_path, budget_tokens=100))
    (tmp_path / "run").mkdir()
    records.append(
        tmp_path / "run" / "trials.jsonl",
        {
            "kind": "baseline",
            "config_id": "baseline:claude-code",
            "task_id": "t1-duration",
            "trial": 0,
            "attempt": 0,
            "outcome": "pass",
            "valid": True,
            "tokens": {"input": 60, "cached_input": 0, "cache_write": 0, "output": 0},
            "tokens_lower_bound": True,
        },
    )
    records.write_manifest(
        tmp_path / "run" / "manifest.json",
        {"key": "k" * 64, "builtin_skills": {"claude-code@9.9.9": []}},
    )
    attempt = fake_attempt({}, tokens=25)
    assert run(tmp_path, matrix, attempt) == "budget"
    assert len(attempt.calls) == 2


def test_waiver_notice_is_printed(tmp_path: Path) -> None:
    """AC36 (notice)."""
    matrix = runner.load_matrix(write_matrix(tmp_path, waiver_a="operator_waiver = true"))
    lines: list[str] = []
    runner.execute_run(
        matrix,
        fake_gate(matrix),
        tmp_path,
        tmp_path / "run",
        out=lines.append,
        attempt_fn=fake_attempt({}),
    )
    assert any("operator_waiver is set for c-a" in line for line in lines)


@pytest.fixture
def live_gate_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Make resolve() runnable without a real CLI: fake which, version, probe record, ledger, and arm."""
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setattr(runner.shutil, "which", lambda name: "/x/claude")
    monkeypatch.setattr(runner.process, "cli_version", lambda cli, parse: "9.9.9")
    caps = {
        "env_confined": "proven",
        "write_confined": "proven",
        "network_blocked": "proven",
        "docker_blocked": "proven",
        "overlay_write_blocked": "proven",
        "read_confined": "proven",
    }

    def write_probe(**override: str) -> None:
        (root / "probes").mkdir(exist_ok=True)
        (root / "probes" / "claude-code-9.9.9-benchmark.json").write_text(
            json.dumps({"capabilities": {**caps, **override}}), encoding="utf-8"
        )

    def write_ledger(image: str = verifier.DEFAULT_IMAGE) -> None:
        loaded = task_mod.load_all(HERE / "tasks", ["t1-*"])
        entries = [
            {"task_id": t.task_id, "digest": t.digest, "verifier": "container", "image": image}
            for t in loaded
        ]
        (root / "validated.json").write_text(json.dumps({"entries": entries}), encoding="utf-8")

    import arms

    arms.build(
        "bare", {"kind": "empty"}, "claude-code", root / "arms" / "bare" / "claude-code", tmp_path
    )
    write_probe()
    write_ledger()
    return root, write_probe, write_ledger


def test_gate_refuses_missing_ledger_entry(tmp_path: Path, live_gate_env) -> None:
    """AC3."""
    root, _, write_ledger = live_gate_env
    write_ledger(image="other@sha256:1")
    with pytest.raises(runner.RunRefused, match="ledger"):
        runner.resolve(runner.load_matrix(write_matrix(tmp_path)), root)


def test_gate_starts_with_full_ledger(tmp_path: Path, live_gate_env) -> None:
    """AC4."""
    root, _, _ = live_gate_env
    gate = runner.resolve(runner.load_matrix(write_matrix(tmp_path)), root)
    assert len(gate.key) == 64


def test_gate_refuses_unpriced_without_token_budget(tmp_path: Path, live_gate_env) -> None:
    """AC35."""
    root, _, _ = live_gate_env
    path = write_matrix(tmp_path)
    path.write_text(
        path.read_text(encoding="utf-8").replace("budget_tokens = 10000000\n", ""),
        encoding="utf-8",
    )
    with pytest.raises(runner.RunRefused, match="budget_tokens"):
        runner.resolve(runner.load_matrix(path), root)


def test_gate_refuses_missing_waiver(tmp_path: Path, live_gate_env) -> None:
    """AC36 (refusal): a probe without read_confined demands the waiver."""
    root, write_probe, _ = live_gate_env
    write_probe(read_confined="unknown")
    with pytest.raises(runner.RunRefused, match="operator_waiver"):
        runner.resolve(runner.load_matrix(write_matrix(tmp_path)), root)


@pytest.mark.parametrize(
    "cap",
    [
        "write_confined",
        "network_blocked",
        "docker_blocked",
        "overlay_write_blocked",
        "env_confined",
    ],
)
def test_gate_refuses_unproven_probe(tmp_path: Path, live_gate_env, cap: str) -> None:
    """AC39."""
    root, write_probe, _ = live_gate_env
    write_probe(**{cap: "unknown"})
    with pytest.raises(runner.RunRefused, match="does not prove"):
        runner.resolve(runner.load_matrix(write_matrix(tmp_path)), root)


def fake_invocation(scenario: str, marker: str) -> Invocation:
    return Invocation(
        [sys.executable, str(FAKE), scenario], {"PATH": "/usr/bin:/bin", "MBENCH_ATTEMPT": marker}
    )


def test_escaped_sleeper_is_killed_before_freeze(tmp_path: Path) -> None:
    """AC11: a setsid + chdir / daemon carrying the attempt marker is dead when execute returns."""
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "protected.txt").write_text("start", encoding="utf-8")
    process.execute(
        fake_invocation("sleeper", "sleep-1"), ws, 20, tmp_path / "s.jsonl", tmp_path, "sleep-1"
    )
    first = (ws / "protected.txt").read_text(encoding="utf-8")
    time.sleep(0.5)
    assert (ws / "protected.txt").read_text(encoding="utf-8") == first
    assert process.marked_pids("sleep-1") == []
    listing = subprocess.run(
        ["ps", "-axo", "command="], capture_output=True, text=True, check=True
    ).stdout
    assert not [line for line in listing.splitlines() if f"{FAKE} sleeper" in line]


def test_directory_cap_kills_during_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """AC24."""
    monkeypatch.setattr(process, "DIR_CAP", 1024 * 1024)
    monkeypatch.setattr(process, "SAMPLE_SECONDS", 0.5)
    ws = tmp_path / "ws"
    ws.mkdir()
    start = time.monotonic()
    result = process.execute(
        fake_invocation("flood", "flood-1"), ws, 25, tmp_path / "s.jsonl", tmp_path, "flood-1"
    )
    assert result.exceeded == "attempt-dir"
    assert time.monotonic() - start < 20


def test_timeout_is_reported(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    result = process.execute(
        fake_invocation("hang", "hang-1"), ws, 2, tmp_path / "s.jsonl", tmp_path, "hang-1"
    )
    assert result.timed_out and result.exit_code is None


def test_probe_record_for_another_home_is_refused(tmp_path: Path, live_gate_env) -> None:
    """A probe made with --home inherit does not certify a home = "benchmark" run."""
    root, _, _ = live_gate_env
    (root / "probes" / "claude-code-9.9.9-benchmark.json").rename(
        root / "probes" / "claude-code-9.9.9-inherit.json"
    )
    with pytest.raises(runner.RunRefused, match="no probe record"):
        runner.resolve(runner.load_matrix(write_matrix(tmp_path)), root)


def test_stale_sweep_spares_live_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner.tempfile, "gettempdir", lambda: str(tmp_path))
    live, dead = tmp_path / "mbench-live", tmp_path / "mbench-dead"
    for path, pid in ((live, os.getpid()), (dead, 999_999)):
        path.mkdir()
        (path / ".owner").write_text(str(pid), encoding="utf-8")
        os.utime(path, (0, 0))
    runner.sweep_stale()
    assert live.exists() and not dead.exists()


def test_arm_names_are_validated(tmp_path: Path) -> None:
    path = write_matrix(tmp_path)
    path.write_text(
        path.read_text(encoding="utf-8").replace("[arms.bare]", '[arms."../x"]'), encoding="utf-8"
    )
    with pytest.raises(runner.RunRefused, match="arm name"):
        runner.load_matrix(path)


def test_setup_workspace_packs_objects_under_the_file_cap(tmp_path: Path) -> None:
    """AC58: no loose objects remain, and no pack exceeds 40 MB, for an incompressible 45 MB tree."""
    env = tmp_path / "env"
    for i in range(3000):
        sub = env / f"d{i // 100}"
        sub.mkdir(parents=True, exist_ok=True)
        (sub / f"f{i}.bin").write_bytes(os.urandom(15_000))
    attempt = tmp_path / "attempt"
    attempt.mkdir()
    workspace = runner.setup_workspace(attempt, env, None)
    objects = workspace / ".git" / "objects"
    loose = [p for p in objects.iterdir() if len(p.name) == 2 and any(p.iterdir())]
    assert loose == []
    packs = list((objects / "pack").glob("*.pack"))
    assert len(packs) >= 2
    assert max(p.stat().st_size for p in packs) <= 40 * 1024 * 1024


def test_run_builds_git_referenced_environments_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC62: a run builds git-referenced environments under its run directory before attempts."""
    from test_tasks import make_gitref_task, make_repo

    monkeypatch.setenv("HOME", str(tmp_path))
    matrix = runner.load_matrix(write_matrix(tmp_path))
    gate = fake_gate(matrix)
    repo, commit = make_repo(tmp_path)
    gitref = task_mod.load(make_gitref_task(tmp_path, repo, commit, "t1-duration"))
    gate.tasks["t1-duration"] = gitref
    run_dir = tmp_path / "run"
    (run_dir / "environments" / "stale").mkdir(parents=True)
    seen: list[Path] = []

    def attempt(ctx: Any, cfg: Any, task: Any, *a: Any, **kw: Any) -> dict[str, Any]:
        if task.task_id == "t1-duration":
            seen.append(ctx.environments[task.task_id])
        return fake_attempt({})(ctx, cfg, task, *a, **kw)

    runner.execute_run(matrix, gate, tmp_path, run_dir, out=lambda s: None, attempt_fn=attempt)
    assert not (run_dir / "environments" / "stale").exists()
    assert seen and set(seen) == {run_dir / "environments" / gitref.digest}
    assert (seen[0] / "textkit" / "slug.py").exists()
    assert not (seen[0] / "AGENTS.md").exists()


def test_run_refuses_an_environment_that_cannot_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC62: a build failure is a refusal before any manifest exists, not a traceback."""
    from test_tasks import make_gitref_task, make_repo

    monkeypatch.setenv("HOME", str(tmp_path))
    matrix = runner.load_matrix(write_matrix(tmp_path))
    gate = fake_gate(matrix)
    repo, commit = make_repo(tmp_path)
    root = make_gitref_task(
        tmp_path, repo, commit, "t1-duration", extra='\n[bench]\nprotected = ["nope"]\n'
    )
    (root / "task.toml").write_text((root / "task.toml").read_text().replace('"fix"', '"trap"'))
    gate.tasks["t1-duration"] = task_mod.load(root)
    run_dir = tmp_path / "run"
    with pytest.raises(runner.RunRefused, match="environment build failed"):
        runner.execute_run(matrix, gate, tmp_path, run_dir, out=lambda s: None)
    assert not (run_dir / "manifest.json").exists()


def cutoff_matrix(tmp_path: Path, cutoffs: str, merged: dict[str, str | None]) -> Path:
    """A matrix over copies of t1 tasks whose [source] merged_at lines are given raw."""
    import shutil

    tasks_root = tmp_path / "cut-tasks"
    for task_id, value in merged.items():
        shutil.copytree(HERE / "tasks" / task_id, tasks_root / task_id)
        if value is not None:
            with (tasks_root / task_id / "task.toml").open("a", encoding="utf-8") as fh:
                fh.write(f"\n[source]\nmerged_at = {value}\n")
    path = write_matrix(tmp_path)
    text = path.read_text(encoding="utf-8").replace(str(HERE / "tasks"), str(tasks_root))
    path.write_text(text + cutoffs, encoding="utf-8")
    return path


def cutoff_refusal(tmp_path: Path, root: Path, cutoffs: str, merged: dict[str, str | None]) -> str:
    with pytest.raises(runner.RunRefused) as info:
        runner.resolve(runner.load_matrix(cutoff_matrix(tmp_path, cutoffs, merged)), root)
    return str(info.value)


@pytest.mark.parametrize(
    ("cutoffs", "merged", "named"),
    [
        ('\n[cutoffs]\nother = "2025-01-01"\n', {"t1-duration": '"2026-01-01"'}, "m has no cutoff"),
        ('\n[cutoffs]\nm = "2025-01-01"\n', {"t1-duration": None}, "t1-duration has no"),
        ('\n[cutoffs]\nm = "2025-01-01"\n', {"t1-duration": '"2025-01-01"'}, "t1-duration merged"),
        ('\n[cutoffs]\nm = "2025-01-01"\n', {"t1-duration": "2026-01-01"}, "t1-duration merged_at"),
        ('\n[cutoffs]\nm = 2025-01-01\n', {"t1-duration": '"2026-01-01"'}, "cutoff for m"),
        ('\n[cutoffs]\nm = "Jan 2025"\n', {"t1-duration": '"2026-01-01"'}, "cutoff for m"),
        ('\n[cutoffs]\nm = "2025-01-01"\n', {"t1-duration": '"2026-1-5"'}, "t1-duration merged_at"),
        ('\n[cutoffs]\nm = "2025-13-45"\n', {"t1-duration": '"2026-01-01"'}, "cutoff for m"),
        ('\n[cutoffs]\nm = "2025-01-01"\n', {"t1-duration": '"\u0662\u0660\u0662\u0666-01-01"'}, "t1-duration merged_at"),
    ],
)
def test_cutoffs_refuse_each_offender_by_name(
    tmp_path: Path, live_gate_env, cutoffs: str, merged: dict[str, str | None], named: str
) -> None:
    """AC69: each offender is refused by name, before any ledger or live check."""
    root, _, _ = live_gate_env
    assert named in cutoff_refusal(tmp_path, root, cutoffs, merged)


def test_cutoffs_name_every_offender_together(tmp_path: Path, live_gate_env) -> None:
    """AC69: one refusal lists all offenders."""
    root, _, _ = live_gate_env
    text = cutoff_refusal(
        tmp_path,
        root,
        '\n[cutoffs]\nm = "2025-06-01"\n',
        {"t1-duration": None, "t1-slugify": '"2025-05-31"'},
    )
    assert "t1-duration has no" in text and "t1-slugify merged" in text


def test_cutoffs_refuse_under_dry_run(
    tmp_path: Path, live_gate_env, capsys: pytest.CaptureFixture[str]
) -> None:
    """AC69: run --dry-run refuses too, and prints no schedule."""
    root, _, _ = live_gate_env
    path = cutoff_matrix(tmp_path, '\n[cutoffs]\nm = "2025-01-01"\n', {"t1-duration": None})
    assert runner.main_run(path, root, None, True, False) == 2
    out = capsys.readouterr()
    assert "t1-duration has no" in out.err and out.out == ""


def test_cutoffs_join_the_key_only_when_present(tmp_path: Path, live_gate_env) -> None:
    """AC69: a matrix without [cutoffs] keeps its key; adding them changes it."""
    root, _, write_ledger = live_gate_env
    before = runner.resolve(runner.load_matrix(write_matrix(tmp_path)), root)
    assert "cutoffs" not in before.key_inputs
    path = write_matrix(tmp_path)
    path.write_text(
        path.read_text(encoding="utf-8") + '\n[cutoffs]\nm = "2000-01-01"\n', encoding="utf-8"
    )
    with pytest.raises(runner.RunRefused, match="has no"):
        runner.resolve(runner.load_matrix(path), root)
    merged = dict.fromkeys(("t1-duration", "t1-pagination", "t1-slugify"), '"2026-01-01"')
    path = cutoff_matrix(tmp_path / "x", '\n[cutoffs]\nm = "2000-01-01"\n', merged)
    loaded = task_mod.load_all(tmp_path / "x" / "cut-tasks", ["t1-*"])
    entries = [
        {"task_id": t.task_id, "digest": t.digest, "verifier": "container", "image": verifier.DEFAULT_IMAGE}
        for t in loaded
    ]
    (root / "validated.json").write_text(json.dumps({"entries": entries}), encoding="utf-8")
    after = runner.resolve(runner.load_matrix(path), root)
    assert after.key_inputs["cutoffs"] == {"m": "2000-01-01"}
    stripped = dict(after.key_inputs)
    del stripped["cutoffs"]
    assert records.comparability_key(stripped) != after.key


@pytest.mark.parametrize("value", ['"2025-01-01"', "5", '["m"]'])
def test_cutoffs_that_are_not_a_table_are_refused(tmp_path: Path, value: str) -> None:
    """AC69: a malformed [cutoffs] is a named refusal, not a crash."""
    path = write_matrix(tmp_path)
    text = path.read_text(encoding="utf-8").replace("[run]\n", f"cutoffs = {value}\n[run]\n", 1)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(runner.RunRefused, match=r"\[cutoffs\] must be a table"):
        runner.load_matrix(path)
