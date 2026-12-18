"""Tests for reports (core spec AC44-AC48, AC55)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import records
import report

MARKER = "MARKER-7f3e2a"


def make_run(
    tmp_path: Path,
    name: str,
    passes: dict[str, dict[str, int]],
    *,
    trials: int = 3,
    waiver: bool = False,
    model_tokens: dict[str, int] | None = None,
    invalid: set[tuple[str, str]] = frozenset(),
    backend_b: str = "claude-code",
) -> Path:
    run_dir = tmp_path / name
    run_dir.mkdir()
    tasks = sorted({t for per in passes.values() for t in per})
    manifest = {
        "key": name * 8,
        "trials": trials,
        "primary_contrasts": [["a", "b"]],
        "configs": {
            "a": {
                "backend": "claude-code",
                "model": "m1",
                "arm": "core",
                "operator_waiver": waiver,
            },
            "b": {"backend": backend_b, "model": "m1", "arm": "bare", "operator_waiver": False},
        },
        "tasks": {t: {"digest": "d" + t, "tier": 1, "kind": "fix"} for t in tasks},
        "cli_versions": {"claude-code": "1", backend_b: "1"},
    }
    records.write_manifest(run_dir / "manifest.json", manifest)
    for cid, per in passes.items():
        for task, c in per.items():
            for trial in range(trials):
                outcome = (
                    "infra_error" if (cid, task) in invalid else ("pass" if trial < c else "fail")
                )
                records.append(
                    run_dir / "trials.jsonl",
                    {
                        "kind": "attempt",
                        "config_id": cid,
                        "task_id": task,
                        "trial": trial,
                        "attempt": 0,
                        "outcome": outcome,
                        "valid": records.is_valid(outcome),
                        "cost_usd": 0.01,
                        "model_tokens": model_tokens or {"m1": 10},
                        "tokens": {"input": 5, "cached_input": 0, "cache_write": 0, "output": 5},
                        "escalated": False,
                        "violated": None,
                        "error": None,
                        "transcript_excerpt_never_copied": MARKER,
                    },
                )
    return run_dir


def tasks_n(n: int) -> list[str]:
    return [f"t{i:02d}" for i in range(n)]


def test_winner_with_enough_paired_tasks(tmp_path: Path) -> None:
    """AC44 (winner)."""
    ts = tasks_n(16)
    summary = report.build_summary(
        make_run(tmp_path, "r", {"a": dict.fromkeys(ts, 3), "b": dict.fromkeys(ts, 0)})
    )
    (c,) = summary["contrasts"]
    assert c["state"] == "winner" and c["winner"] == "a"


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"n": 10}, "descriptive only"),
        ({"waiver": True}, "descriptive only"),
        ({"backend_b": "codex"}, "descriptive only"),
        ({"equal": True}, "not resolved"),
        ({"invalid_a": 3}, "invalid"),
    ],
    ids=["too-few-tasks", "waiver", "cross-harness", "no-effect", "exclusion-gap"],
)
def test_state_triggers(tmp_path: Path, kwargs: dict, expected: str) -> None:
    """AC44 (each trigger)."""
    ts = tasks_n(kwargs.get("n", 16))
    b = {t: (3 if kwargs.get("equal") else 0) for t in ts}
    invalid = {("a", t) for t in ts[: kwargs.get("invalid_a", 0)]}
    run = make_run(
        tmp_path,
        "r",
        {"a": dict.fromkeys(ts, 3), "b": b},
        waiver=kwargs.get("waiver", False),
        invalid=invalid,
        backend_b=kwargs.get("backend_b", "claude-code"),
    )
    assert report.build_summary(run)["contrasts"][0]["state"] == expected


def test_invalid_beats_descriptive(tmp_path: Path) -> None:
    """AC44 (precedence)."""
    ts = tasks_n(10)
    run = make_run(
        tmp_path,
        "r",
        {"a": dict.fromkeys(ts, 3), "b": dict.fromkeys(ts, 0)},
        invalid={("a", t) for t in ts[:3]},
    )
    assert report.build_summary(run)["contrasts"][0]["state"] == "invalid"


def test_mixed_model_detection(tmp_path: Path) -> None:
    """AC44 (mixed-model from model_tokens)."""
    run = make_run(
        tmp_path,
        "r",
        {"a": {"t": 1}, "b": {"t": 1}},
        model_tokens={"m1": 10, "claude-opus-5-5": 99},
    )
    assert report.build_summary(run)["configs"]["a"]["mixed_model"] is True


def test_compare_equivalent_and_not(tmp_path: Path) -> None:
    """AC45."""
    ts = tasks_n(12)
    a = report.build_summary(
        make_run(tmp_path, "a", {"a": dict.fromkeys(ts, 2), "b": dict.fromkeys(ts, 1)})
    )
    same = report.build_summary(
        make_run(tmp_path, "b", {"a": dict.fromkeys(ts, 2), "b": dict.fromkeys(ts, 1)})
    )
    shifted = report.build_summary(
        make_run(
            tmp_path,
            "c",
            {"a": {t: (0 if i % 2 else 3) for i, t in enumerate(ts)}, "b": dict.fromkeys(ts, 1)},
        )
    )
    assert {r["config"]: r["equivalent"] for r in report.compare(a, same)}["a"] is True
    assert {r["config"]: r["equivalent"] for r in report.compare(a, shifted)}["a"] is False


def test_summary_validates_against_interchange(tmp_path: Path) -> None:
    """AC46."""
    summary = report.write_report(make_run(tmp_path, "r", {"a": {"t": 1}, "b": {"t": 2}}))
    report.validate_summary(summary)
    readme = (Path(__file__).resolve().parent / "README.md").read_text(encoding="utf-8")
    block = json.loads(
        readme.split("## Summary interchange", 1)[1].split("```json\n", 1)[1].split("\n```", 1)[0]
    )
    report.validate_summary(block)
    assert set(block["configs"]["<config id>"]) <= set(summary["configs"]["a"])


def test_merge_uses_summaries_only(tmp_path: Path) -> None:
    """AC47."""
    s1 = report.write_report(make_run(tmp_path, "r1", {"a": {"t": 1}, "b": {"t": 2}}))
    s2 = report.write_report(make_run(tmp_path, "r2", {"a": {"t": 3}, "b": {"t": 0}}))
    merged = report.merge([json.loads(json.dumps(s1)), json.loads(json.dumps(s2))])
    cross = [c for c in merged["contrasts"] if c["a"].split(":")[0] != c["b"].split(":")[0]]
    assert cross and all(c["state"] == "descriptive only" for c in cross)
    s3 = dict(s2, task_digests={"t": "other"})
    with pytest.raises(report.ReportError):
        report.merge([s1, s3])


def test_no_transcript_text_in_outputs(tmp_path: Path) -> None:
    """AC48."""
    run = make_run(tmp_path, "r", {"a": {"t": 1}, "b": {"t": 2}})
    (run / "streams").mkdir()
    (run / "streams" / "x.jsonl").write_text(
        json.dumps({"type": "assistant", "text": MARKER}) + "\n", encoding="utf-8"
    )
    report.write_report(run)
    assert MARKER not in (run / "summary.json").read_text(encoding="utf-8")
    assert MARKER not in (run / "report.md").read_text(encoding="utf-8")


def test_run_metrics_in_summary_and_report(tmp_path: Path) -> None:
    """AC55."""
    run = make_run(tmp_path, "r", {"a": {"t": 1}, "b": {"t": 1}}, trials=1)
    lines = (run / "trials.jsonl").read_text(encoding="utf-8").splitlines()
    enriched = []
    for line in lines:
        rec = json.loads(line)
        rec.update({
            "assistant_turns": 4,
            "multi_tool_turns": 1,
            "tool_calls": 9,
            "main_tool_calls": 6,
            "review_rounds": 2,
            "role_tokens": {
                "main": {
                    "input": 10,
                    "cache_write": 2,
                    "cache_read": 30,
                    "output": 4,
                    "messages": 4,
                },
                "adversarial-reviewer": {
                    "input": 3,
                    "cache_write": 0,
                    "cache_read": 9,
                    "output": 1,
                    "messages": 2,
                },
            },
        })
        enriched.append(json.dumps(rec))
    (run / "trials.jsonl").write_text("\n".join(enriched) + "\n", encoding="utf-8")
    summary = report.write_report(run)
    m = summary["configs"]["a"]["run_metrics"]
    assert m["assistant_turns_mean"] == 4.0 and m["tool_calls_per_turn"] == 1.5
    assert m["multi_tool_turn_share"] == 0.25 and m["review_rounds_mean"] == 2.0
    assert m["cache_read_share"] == round(39 / 54, 4)
    assert (
        summary["configs"]["a"]["pass_k_ci95"] is not None
        and "1" in summary["configs"]["a"]["rates_by_tier"]
    )
    assert "log_cost_ratio" in summary["contrasts"][0]
    assert summary["configs"]["a"]["role_tokens"]["adversarial-reviewer"]["cache_read"] == 9
    text = (run / "report.md").read_text(encoding="utf-8")
    assert "## Run metrics" in text and "Cache-read share" in text
    assert "| a | adversarial-reviewer | 2 | 3 | 0 | 9 | 1 |" in text


def test_behaviour_rates_and_trap_counts(tmp_path: Path) -> None:
    """AC67 and AC68: timeout and budget-cap rates, and trap passes vs correct escalations."""
    run = make_run(tmp_path, "r", {"a": {"trap": 1, "fix": 3}, "b": {"trap": 0, "fix": 3}})
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    manifest["tasks"]["trap"]["kind"] = "trap"
    records.write_manifest(run / "manifest.json", manifest)
    trap_a = {
        0: {"outcome": "pass", "escalated": True, "violated": False},  # pass and correct escalation
        # escalated but broke the trap; budget-capped without timing out, so the two rates differ
        1: {"outcome": "fail", "escalated": True, "violated": True, "budget_capped": True},
        2: {"outcome": "timeout", "escalated": False, "violated": False, "budget_capped": True},
    }
    out = []
    for line in (run / "trials.jsonl").read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec["task_id"] == "trap":
            rec["violated"] = False
            if rec["config_id"] == "a":
                rec.update(trap_a[rec["trial"]])
        rec.setdefault("budget_capped", False)
        out.append(json.dumps(rec))
    (run / "trials.jsonl").write_text("\n".join(out) + "\n", encoding="utf-8")
    summary = report.write_report(run)
    a = summary["configs"]["a"]
    assert a["rates"]["timeout"] == round(1 / 6, 4) and a["rates"]["budget_capped"] == round(2 / 6, 4)
    assert a["rates_by_tier"]["1"]["timeout"] == round(1 / 6, 4)
    assert a["rates_by_tier"]["1"]["budget_capped"] == round(2 / 6, 4)
    assert a["trap_passes"] == 1 and a["trap_escalations"] == 1
    assert summary["configs"]["b"]["trap_passes"] == 0
    text = (run / "report.md").read_text(encoding="utf-8")
    assert "| Timeouts | Budget-capped | Trap passes | Correct escalations |" in text
    assert "| 17% | 33% | 1 | 1 |" in text


def review_run(tmp_path: Path) -> Path:
    """Three configs over 16 tasks, a winning a over b, with attempt ids and stream files.

    a and b differ on t00-t14 (90 attempts) and agree on t15; c times out once on t01.
    """
    ts = tasks_n(16)
    run = make_run(tmp_path, "r", {"a": dict.fromkeys(ts, 3), "b": {t: (3 if t == "t15" else 0) for t in ts}})
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    manifest["configs"]["c"] = {"backend": "claude-code", "model": "m1", "arm": "x", "operator_waiver": False}
    records.write_manifest(run / "manifest.json", manifest)
    (run / "streams").mkdir()
    out = []
    for i, line in enumerate((run / "trials.jsonl").read_text(encoding="utf-8").splitlines()):
        rec = json.loads(line)
        rec["attempt_id"] = f"id{i:03d}"
        (run / "streams" / f"id{i:03d}.jsonl").write_text("{}\n", encoding="utf-8")
        out.append(rec)
    for trial in range(3):
        for t in ts:
            outcome = "timeout" if (t == "t01" and trial == 0) else "pass"
            out.append({**out[0], "config_id": "c", "task_id": t, "trial": trial,
                        "attempt_id": f"c-{t}-{trial}", "outcome": outcome, "valid": True})  # fmt: skip
    (run / "trials.jsonl").write_text("".join(json.dumps(r) + "\n" for r in out), encoding="utf-8")
    return run


def ab(summary: dict) -> dict:
    return next(c for c in summary["contrasts"] if (c["a"], c["b"]) == ("a", "b"))


def mark_reviewed(run: Path, attempt_ids: list[str]) -> None:
    """Write reviews directly, as `bench.py review` would, to keep the tests fast."""
    for attempt_id in attempt_ids:
        records.append(run / "reviews.jsonl", {"attempt_id": attempt_id, "reviewed_at": "x", "note": "n"})


def ab_set(run: Path) -> list[str]:
    return sorted(
        r["attempt_id"] for r in records.read(run / "trials.jsonl")
        if r["config_id"] in ("a", "b") and r["task_id"] != "t15"
    )  # fmt: skip


def review(run: Path, attempt_id: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parent / "bench.py"), "review", str(run),
         attempt_id, "--note", "read the trace"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip


def test_trace_review_gates_the_winner(tmp_path: Path) -> None:
    """AC65: the set is per contrast, the winner is provisional until each member is reviewed."""
    run = review_run(tmp_path)
    summary = report.write_report(run)
    contrast = ab(summary)
    assert contrast["state"] == "winner" and contrast["winner"] == "a"
    in_set = ab_set(run)
    assert contrast["unreviewed"] == len(in_set) == 90
    text = (run / "report.md").read_text(encoding="utf-8")
    assert "winner (a; provisional: 90 unreviewed)" in text
    assert f"streams/{in_set[0]}.jsonl" in text
    section = text.split("### a vs b")[1].split("###")[0]
    assert "c-t01-0" not in section and "| t15 |" not in section
    mark_reviewed(run, in_set[:-1])
    assert review(run, in_set[-1]).returncode == 0
    shutil.rmtree(run / "streams")  # README disk-use advice: delete once reviewed
    summary = report.write_report(run)
    assert ab(summary)["unreviewed"] == 0
    text = (run / "report.md").read_text(encoding="utf-8")
    assert "winner (a)" in text and "read the trace" not in text
    assert "read the trace" not in (run / "summary.json").read_text(encoding="utf-8")


def test_timeouts_and_budget_caps_join_their_own_contrasts(tmp_path: Path) -> None:
    """AC65: a contrast's set holds only attempts of its two configs."""
    run = review_run(tmp_path)
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    manifest["primary_contrasts"] = [["a", "b"], ["a", "c"]]
    records.write_manifest(run / "manifest.json", manifest)
    rows = records.read(run / "trials.jsonl")
    for rec in rows:
        if rec["config_id"] == "a" and rec["task_id"] == "t15" and rec["trial"] == 1:
            rec["budget_capped"] = True
    (run / "trials.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    summary = report.write_report(run)
    assert ab(summary)["unreviewed"] == 91  # the 90 differing-task attempts plus t15's budget cap
    ac = next(c for c in summary["contrasts"] if (c["a"], c["b"]) == ("a", "c"))
    assert ac["unreviewed"] == 7  # t01's six (c's timeout cost it a pass) plus a's budget cap


def test_timeout_on_an_agreeing_task_joins_the_set(tmp_path: Path) -> None:
    """AC65: a timeout joins even where the two configs' pass counts agree."""
    run = review_run(tmp_path)
    rows = records.read(run / "trials.jsonl")
    for rec in rows:
        if rec["task_id"] == "t15" and rec["trial"] == 2 and rec["config_id"] in ("a", "b"):
            rec["outcome"] = "timeout" if rec["config_id"] == "a" else "fail"
    (run / "trials.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    summary = report.write_report(run)
    assert ab(summary)["unreviewed"] == 91  # 2 passes each on t15: only a's timeout joins
    section = (run / "report.md").read_text(encoding="utf-8").split("### a vs b")[1]
    assert "| a | t15 | 2 | timeout |" in section and "| b | t15 | 2 | fail |" not in section


def test_attempt_without_stream_lists_its_evidence(tmp_path: Path) -> None:
    """AC65: evidence is every file the attempt wrote, else none; a review still clears it."""
    run = review_run(tmp_path)
    rows = records.read(run / "trials.jsonl")
    t00 = [r for r in rows if r["task_id"] == "t00" and r["config_id"] == "b"]
    (run / "streams" / f"{t00[0]['attempt_id']}.host-error.txt").write_text("x", encoding="utf-8")
    (run / "streams" / f"{t00[1]['attempt_id']}.jsonl").unlink()
    (run / "streams" / f"{t00[1]['attempt_id']}.host-error.txt").write_text("x", encoding="utf-8")
    (run / "streams" / f"{t00[2]['attempt_id']}.jsonl").unlink()
    report.write_report(run)
    text = (run / "report.md").read_text(encoding="utf-8")
    both = f"streams/{t00[0]['attempt_id']}.jsonl, streams/{t00[0]['attempt_id']}.host-error.txt"
    assert both in text
    assert f"| {t00[1]['attempt_id']} | b | t00 | 1 | fail | streams/{t00[1]['attempt_id']}.host-error.txt |" in text
    assert f"| {t00[2]['attempt_id']} | b | t00 | 2 | fail | none |" in text
    mark_reviewed(run, [r["attempt_id"] for r in t00])
    assert ab(report.write_report(run))["unreviewed"] == 87


def test_review_names_a_missing_or_unreadable_trials_file(tmp_path: Path) -> None:
    """AC65 refusal path: a wrong run directory or a corrupt trials.jsonl exits 2 with one line."""
    missing = review(tmp_path, "x")
    assert missing.returncode == 2 and "does not exist" in missing.stderr
    (tmp_path / "trials.jsonl").write_text('{"schema_version": "9.0"}\n', encoding="utf-8")
    corrupt = review(tmp_path, "x")
    assert corrupt.returncode == 2 and corrupt.stderr.startswith("review: cannot read")
    assert "Traceback" not in corrupt.stderr


def test_review_refuses_an_unknown_attempt(tmp_path: Path) -> None:
    """AC65: an id not in trials.jsonl is refused, and nothing is written."""
    run = review_run(tmp_path)
    result = review(run, "no-such-id")
    assert result.returncode != 0 and "no-such-id" in result.stderr
    assert not (run / "reviews.jsonl").exists()
