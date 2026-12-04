"""Verify the portable reporting semantics at every empirical threshold."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = [
    ROOT / "packs" / pack / ".apm/skills" / skill / "scripts/delivery_report.py"
    for pack, skill in [("atlassian", "flow-metrics"), ("github", "github-brief-intake")]
]
WINDOW = {
    "acquired_at": "2026-06-30T12:00:00Z",
    "window_start": "2026-06-01T00:00:00Z",
    "window_end": "2026-06-30T12:00:00Z",
}


def engine(path):
    """Load each independent installation by its own file."""
    spec = importlib.util.spec_from_file_location(path.parts[-6] + "_report", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def row(index):
    """Represent one completed synthetic deliverable with a known active start."""
    return {
        "id": str(index),
        "team": "East",
        "item_kind": "story",
        "state": "done",
        "assignees": [],
        "blocked": False,
        "disposition": "native",
        "intent_backed": False,
        "ai_assisted": True,
        "started_at": "2026-06-01T00:00:00Z",
        "completed_at": "2026-06-03T00:00:00Z",
    }


@pytest.mark.parametrize(
    "n,percentiles",
    [
        (0, []),
        (4, []),
        (5, ["p50"]),
        (10, ["p50"]),
        (11, ["p50", "p75"]),
        (28, ["p50", "p75"]),
        (29, ["p50", "p75", "p90"]),
    ],
)
def test_thresholds(n, percentiles):
    """Both stand-alone engines apply the same ladder to a known duration."""
    reports = [engine(path).build_report([row(i) for i in range(n)], **WINDOW) for path in SCRIPTS]
    assert reports[0] == reports[1]
    cycle = reports[0]["cycle_days"]
    assert cycle["n"] == n and reports[0]["throughput"] == n
    assert cycle["percentiles"] == dict.fromkeys(percentiles, 2.0)


@pytest.mark.parametrize("path", SCRIPTS)
def test_distinct_cycle_times_select_the_nearest_rank(path):
    """The 15th, 22nd and 27th ordered observations determine the three ranks."""
    items = [
        dict(row(day), completed_at=f"2026-06-{day + 1:02}T00:00:00Z") for day in range(29, 0, -1)
    ]
    cycle = engine(path).build_report(items, **WINDOW)["cycle_days"]
    assert cycle["percentiles"] == {"p50": 15, "p75": 22, "p90": 27}


@pytest.mark.parametrize("path", SCRIPTS)
def test_filter_and_population(path):
    """Keep the denominator tied to unique eligible work, independent of board membership."""
    report = engine(path)
    items = [
        row(1),
        row(1),
        dict(row(2), disposition="at-or-above", intent_backed=True, item_kind="feature"),
        dict(row(3), disposition="below"),
        dict(row(4), disposition="unresolved"),
    ]
    full = report.build_report(items, **WINDOW)
    subset = report.build_report(items, **WINDOW, intent_only=True)
    assert [r["id"] for r in full["rows"]] == ["1", "2"]
    assert subset["rows"] == full["rows"][1:]
    assert full["story_count"] == full["ai_cohorts"]["tagged"]["items"] == 1
    assert full["excluded"] == [
        {"id": "3", "reason": "below"},
        {"id": "4", "reason": "unresolved"},
    ]
    with pytest.raises(ValueError, match="disposition"):
        report.build_report([dict(row(5), disposition="maybe")], **WINDOW)


@pytest.mark.parametrize("path", SCRIPTS)
def test_zero_completion_and_partial_evidence(path):
    """Keep blockers, elapsed work and board gaps visible before any completion."""
    mod = engine(path)
    item = dict(
        row(1),
        state="active",
        completed_at=None,
        board_status="Backlog",
        blocked=True,
        reported_waiting="<script>hold</script>",
        evidence_at="2026-06-29T10:00:00Z",
        ai_assisted=None,
        coverage_gaps=["Project fields incomplete"],
    )
    output = mod.build_report([item], **WINDOW)
    assert output["throughput"] == 0
    assert output["rows"][0]["elapsed_days"] == 29.5
    html = mod.render_html(output)
    assert WINDOW["acquired_at"] in html and "Blocked" in html and "Backlog" in html
    assert "&lt;script&gt;hold" in html and "<script>" not in html
    assert "Project fields incomplete" in html and "n=0" in html


def test_window_and_team_boundaries():
    """Do not borrow completions from another team or count an exclusive endpoint."""
    mod = engine(SCRIPTS[0])
    items = [dict(row(i), team="East" if i < 3 else "West") for i in range(6)]
    items.append(dict(row(8), completed_at=WINDOW["window_end"]))
    report = mod.build_report(items, **WINDOW)
    assert report["throughput"] == 6
    assert report["cycle_days"]["percentiles"] == {}
    assert all(not g["cycle_days"]["percentiles"] for g in report["groups"])
    with pytest.raises(TypeError):
        mod.build_report(items, **WINDOW, comparison_window="previous")


def test_reopened_delivery_and_missing_duration():
    """Historical completion and current elapsed time remain distinct after reopening."""
    mod = engine(SCRIPTS[0])
    old = dict(row(1), state="active")
    result = mod.build_report([old, dict(row(2), started_at=None)], **WINDOW)
    assert result["throughput"] == 2
    assert result["done"] == 1
    assert result["rows"][0]["elapsed_days"] == 29.5
    assert result["cycle_days"]["range"] == [2, 2]
    assert result["missing_durations"] == 1


def test_empty_project_keeps_coverage_and_scope():
    """A scope-wide permission gap survives even when no member can be counted."""
    mod = engine(SCRIPTS[1])
    result = mod.build_report(
        [], **WINDOW, scope={"project": "Project A"}, coverage_gaps=["Membership unavailable"]
    )
    assert result["items"] == 0
    html = mod.render_html(result)
    assert "Membership unavailable" in html and "Project A" in html


def forecast_fixture(n=11):
    """Create a historical window and an independently evidenced target start."""
    from datetime import UTC, datetime, timedelta

    start = datetime(2026, 6, 1, tzinfo=UTC)
    rows = [
        dict(
            row(i),
            value_team="Value",
            started_at=start.isoformat(),
            completed_at=(start + timedelta(days=i)).isoformat(),
        )
        for i in range(n, 0, -1)
    ]
    target_row = dict(
        row("target"),
        value_team="Value",
        state="active",
        started_at="2026-07-01T00:00:00Z",
        completed_at=None,
    )
    report = {
        **WINDOW,
        "acquired_at": "2026-07-02T00:00:00Z",
        "scope": {
            "provider": "jira",
            "site": "https://example.invalid",
            "project": "DEMO",
            "effective_scope": "project",
        },
        "rows": rows + [target_row],
        "excluded": [],
        "coverage_gaps": [],
        "intent_only": False,
    }
    target = {
        "target_id": "target",
        "remaining_units": 1,
        "scope": report["scope"],
        "value_team": "Value",
        "team": "East",
        "item_kind": "story",
        "disposition": "native",
        "intent_backed": False,
        "request_kind": "as_of_start",
        "active_start_at": target_row["started_at"],
        "comparison_class": "Same team and delivery policy",
        "comparable_ids": [r["id"] for r in rows],
        "comparison_complete": True,
        "comparison_exclusions": {},
    }
    return report, target


@pytest.mark.parametrize("path", SCRIPTS)
def test_forecast_rank_dates_and_refusals(path):
    """Both provider copies derive dates and retain unsupported requests."""
    mod = engine(path.with_name("delivery_forecast.py"))
    report, target = forecast_fixture()
    result = mod.build_forecast(report, target)
    assert result["earlier_at"] == "2026-07-07T00:00:00+00:00"
    assert result["later_at"] == "2026-07-10T00:00:00+00:00"
    assert result["n"] == 11 and result["envelope_version"] == 1
    for n in (0, 4, 5, 10):
        report, target = forecast_fixture(n)
        result = mod.build_forecast(report, target)
        assert result["reason"] == "insufficient_sample" and "earlier_at" not in result
    report, target = forecast_fixture()
    for changes, reason in [
        ({"remaining_units": 2}, "multiple_units"),
        (
            {"request_kind": "remaining_time", "as_of_at": report["acquired_at"]},
            "in_progress_requires_residual_model",
        ),
        ({"comparison_complete": False}, "incomplete_history"),
        ({"team": None}, "unknown_grouping"),
    ]:
        if changes == {"team": None}:
            report["rows"][-1]["team"] = None
        result = mod.build_forecast(report, dict(target, **changes))
        assert result["reason"] == reason and "earlier_at" not in result


@pytest.mark.parametrize("path", SCRIPTS)
def test_forecast_rejects_contradictions_and_preserves_html(path):
    """Boundary failures never become empty successful samples."""
    import copy

    mod = engine(path.with_name("delivery_forecast.py"))
    report, target = forecast_fixture()
    for changed in (
        dict(target, scope={"provider": "other"}),
        dict(target, target_id="absent"),
        dict(target, active_start_at="2026-07-02T00:00:00Z"),
        dict(target, comparable_ids=["absent"]),
    ):
        with pytest.raises(ValueError):
            mod.build_forecast(report, changed)
    duplicate = copy.deepcopy(report)
    duplicate["rows"].append(dict(report["rows"][0], completed_at="2026-06-14T00:00:00Z"))
    with pytest.raises(ValueError):
        mod.build_forecast(duplicate, target)
    target["comparison_class"] = "<script>alert(1)</script>"
    result = mod.build_forecast(report, target)
    html = mod.render_html(result)
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "2026-07-07" in html and "2026-07-10" in html


@pytest.mark.parametrize("path", SCRIPTS)
def test_forecast_membership_planned_start_and_fractional_time(path):
    """Deduplication, provenance and elapsed-second arithmetic affect the real sample."""
    mod = engine(path.with_name("delivery_forecast.py"))
    report, target = forecast_fixture()
    report["rows"].append(dict(report["rows"][0]))
    result = mod.build_forecast(report, target)
    assert result["n"] == 11
    target["comparable_ids"].pop()
    assert mod.build_forecast(report, target)["reason"] == "incomplete_history"
    report, target = forecast_fixture()
    report["rows"][-1].update(started_at=None, state="open")
    target.pop("active_start_at")
    target.update(request_kind="planned_start", planned_start_at="2026-07-03T03:00:00+03:00")
    assert mod.build_forecast(report, target)["earlier_at"] == "2026-07-09T00:00:00+00:00"
    report, target = forecast_fixture()
    for r in report["rows"][:-1]:
        r["started_at"] = "2026-06-01T12:00:00Z"
    assert mod.build_forecast(report, target)["earlier_at"] == "2026-07-06T12:00:00+00:00"


@pytest.mark.parametrize("path", SCRIPTS)
def test_forecast_public_entrypoint(path, tmp_path):
    """Saved artifacts run through each provider's actual normal command."""
    import json
    import subprocess
    import sys

    report, target = forecast_fixture()
    if path.parts[-6] == "github":
        report["scope"] = target["scope"] = {
            "provider": "github",
            "repository": "example/demo",
            "project_id": None,
            "effective_scope": "repository",
        }
    for name, value in (("report", report), ("target", target)):
        (tmp_path / f"{name}.json").write_text(json.dumps(value))
    script = path.parent / "intake_adapter.py"
    argv = (
        [sys.executable, str(script)]
        if script.exists()
        else [sys.executable, "-m", "flow_metrics"]
    )
    args = [
        "forecast",
        "--report",
        str(tmp_path / "report.json"),
        "--target",
        str(tmp_path / "target.json"),
    ]
    output = subprocess.run(argv + args, cwd=path.parent, capture_output=True, text=True)
    assert output.returncode == 0, output.stderr
    assert json.loads(output.stdout)["n"] == 11
    output = subprocess.run(
        argv + args + ["--format", "html"], cwd=path.parent, capture_output=True, text=True
    )
    assert output.returncode == 0 and "<h1>2026-07-07" in output.stdout
    (tmp_path / "target.json").write_text("{")
    output = subprocess.run(argv + args, cwd=path.parent, capture_output=True, text=True)
    assert output.returncode == 2 and "Traceback" not in output.stderr and not output.stdout


@pytest.mark.parametrize("path", SCRIPTS)
def test_forecast_floor_filter_and_support_boundaries(path):
    """Usable accepted units determine the sample after provenance and duration checks."""
    mod = engine(path.with_name("delivery_forecast.py"))
    for n in (11, 28, 29):
        report, target = forecast_fixture(n)
        result = mod.build_forecast(report, target)
        assert result["n"] == n and result["status"] == "available"
    report, target = forecast_fixture()
    report["rows"][0]["disposition"] = "below"
    result = mod.build_forecast(report, target)
    assert result["n"] == 10
    assert result["excluded"] == [{"id": "11", "reason": "below"}]
    report, target = forecast_fixture()
    report["rows"][0].update(disposition="at-or-above", intent_backed=True)
    report["rows"][-1].update(disposition="at-or-above", intent_backed=True)
    target.update(disposition="at-or-above", intent_backed=True)
    report["intent_only"] = True
    result = mod.build_forecast(report, target)
    assert result["included_ids"] == ["11"] and result["n"] == 1
    report, target = forecast_fixture()
    report["rows"][0]["started_at"] = None
    assert mod.build_forecast(report, target)["reason"] == "incomplete_history"
    report, target = forecast_fixture()
    report["coverage_gaps"] = ["Project fields unavailable"]
    for member in report["rows"]:
        member["coverage_gaps"] = list(report["coverage_gaps"])
    assert mod.build_forecast(report, target)["status"] == "available"
    report["rows"][0]["coverage_gaps"].append("Acceptance history is incomplete")
    assert mod.build_forecast(report, target)["reason"] == "incomplete_history"
    report["rows"][0]["coverage_gaps"] = ["Project fields unavailable"]
    report["coverage_gaps"] = ["Acceptance history is incomplete"]
    assert mod.build_forecast(report, target)["reason"] == "incomplete_history"
