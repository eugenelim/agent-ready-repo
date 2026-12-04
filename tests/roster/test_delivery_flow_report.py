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
        dict(row(day), completed_at=f"2026-06-{day + 1:02}T00:00:00Z")
        for day in range(29, 0, -1)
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
