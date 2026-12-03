"""Executable evidence for issue-backed delivery reporting."""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

PACK = Path(__file__).resolve().parents[3]
PACKAGE = PACK / ".apm/skills/ai-adoption-report/scripts/ai_adoption_report"
MODULE_NAME = "_atlassian_ai_adoption_report_delivery_tests"


@pytest.fixture(scope="module")
def cli() -> Any:
    """Load this skill under a pack-specific package identity."""
    spec = importlib.util.spec_from_file_location(
        MODULE_NAME,
        PACKAGE / "__init__.py",
        submodule_search_locations=[str(PACKAGE)],
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def delivery(cli: Any) -> Any:
    """Load delivery through its real package dispatch."""
    import importlib

    return importlib.import_module(f"{MODULE_NAME}.delivery")


@pytest.fixture
def snapshot() -> dict[str, Any]:
    """Return independent copies of the five-story synthetic snapshot."""
    return json.loads((Path(__file__).parent / "stories.json").read_text())


def test_reconciles_five_unique_stories(delivery: Any, snapshot: dict[str, Any]) -> None:
    """Shared team membership preserves global denominator and drill-downs."""
    report = delivery.build_report(snapshot)
    result = report["summary"]
    assert (result["total"], result["completed"], result["open"]) == (5, 4, 1)
    assert (result["assisted"], result["unassisted"], result["unknown"]) == (2, 1, 2)
    assert result["coverage"] == {"numerator": 3, "denominator": 5}
    assert result["assisted_of_all"] == {"numerator": 2, "denominator": 5}
    assert result["assisted_of_classified"] == {"numerator": 2, "denominator": 3}
    assert report["shared_membership"] == [{"id": "101", "teams": ["A", "B"]}]
    assert [(row["team"], row["summary"]["total"]) for row in report["teams"]] == [
        ("A", 3),
        ("B", 3),
    ]
    assert {(row["team"], row["epic"]): row["issue_ids"] for row in report["groups"]} == {
        ("A", "E1"): ["101", "102", "105"],
        ("B", "E1"): ["101"],
        ("B", "E2"): ["103", "104"],
    }
    assert not result["comparison_available"]
    assert result["cohorts"]["assisted"]["cycle_days"] == {
        "n": 2,
        "p50": None,
        "p75": None,
        "p90": None,
    }


def test_story_evidence_and_business_impact(delivery: Any, snapshot: dict[str, Any]) -> None:
    """Cycle evidence and paired business impact retain distinct meanings."""
    report = delivery.build_report(snapshot)
    story = report["stories"][0]
    assert story["assistance"] == {
        "state": "assisted",
        "source": "configured assistance label",
        "label": "ai-assisted",
        "label_present": True,
        "field_value": None,
    }
    assert story["cycle_days"] == 3
    assert story["impact"] is None
    assert report["stories"][1]["impact"]["baseline"] == 14
    assert report["stories"][-1]["cycle_days"] is None
    assert report["stories"][-1]["blocker"] == "waiting on review"
    text = delivery.render_markdown(report, title="Synthetic report")
    assert "2/5 (40.0%)" in text
    assert "2/3 (66.7%)" in text
    assert "Cycle samples" in text
    assert "nothing recorded" in text
    assert "associations" in text


@pytest.mark.parametrize(
    ("team", "epic", "expected"),
    [("A", None, 3), ("B", "E2", 2), (None, "E1", 3), (None, "missing", 0)],
)
def test_scope_drilldown(
    delivery: Any, snapshot: dict[str, Any], team: str | None, epic: str | None, expected: int
) -> None:
    """Intersected scope selectors reproduce their included story counts."""
    result = delivery.build_report(snapshot, team=team, epic=epic)
    assert result["summary"]["total"] == expected
    assert len(result["stories"]) == expected


def test_retry_duplicate_and_split_membership(delivery: Any, snapshot: dict[str, Any]) -> None:
    """Repeated exports join immutable identities and merge memberships once."""
    repeat = copy.deepcopy(snapshot["stories"][0])
    snapshot["stories"][0]["teams"] = ["A"]
    repeat["teams"] = ["B"]
    snapshot["stories"] += [repeat, copy.deepcopy(repeat)]
    result = delivery.build_report(snapshot)
    assert result["summary"]["total"] == 5
    assert result["stories"][0]["teams"] == ["A", "B"]


def test_conflicting_duplicate_refused(delivery: Any, cli: Any, snapshot: dict[str, Any]) -> None:
    """Unordered contradictory observations cannot silently win a join."""
    duplicate = copy.deepcopy(snapshot["stories"][0])
    duplicate["status"] = "in progress"
    snapshot["stories"].append(duplicate)
    with pytest.raises(cli.ValidationError, match="conflicting snapshots"):
        delivery.build_report(snapshot)


def test_missing_mapping_names_scope_and_withholds(
    delivery: Any, snapshot: dict[str, Any]
) -> None:
    """Affected story identities and missing teams remain inspectable."""
    snapshot["teams_with_current_mapping"] = ["A"]
    report = delivery.build_report(snapshot)
    assert report["partial"]
    assert report["missing_mapping_teams"] == ["B"]
    assert report["affected_issue_ids"] == ["101", "103", "104"]
    assert report["summary"]["cohorts"] is None
    assert report["summary"]["total"] == 5
    assert not delivery.build_report(snapshot, team="A")["partial"]


def test_stale_mapping_withholds(delivery: Any, snapshot: dict[str, Any]) -> None:
    """A mapping from a different snapshot leaves all selected teams partial."""
    snapshot["mapping_snapshot_at"] = "2026-01-30T23:59:59Z"
    report = delivery.build_report(snapshot)
    assert report["missing_mapping_teams"] == ["A", "B"]
    assert report["summary"]["cohorts"] is None


def test_unreadable_team_is_visible(delivery: Any, snapshot: dict[str, Any]) -> None:
    """Missing team permissions cannot disappear into a complete total."""
    snapshot["stories"][3]["teams"] = []
    report = delivery.build_report(snapshot)
    assert report["partial"]
    assert report["unmapped_issue_ids"] == ["104"]
    assert report["summary"]["total"] == 4


@pytest.mark.parametrize(
    ("labels", "classification", "expected", "source"),
    [
        ([], None, "unknown", "nothing recorded"),
        (None, None, "unknown", "nothing recorded"),
        (
            ["ai-assisted"],
            "team-reviewed-no-assistance",
            "unknown",
            "conflicting assistance evidence",
        ),
        ([], "assisted", "assisted", "explicit assistance field"),
        ([], "team-reviewed-no-assistance", "unassisted", "explicit assistance field"),
    ],
)
def test_assistance_states(
    delivery: Any,
    snapshot: dict[str, Any],
    labels: Any,
    classification: str | None,
    expected: str,
    source: str,
) -> None:
    """A missing tag and a contradictory explicit denial remain unknown."""
    row = snapshot["stories"][0]
    row["labels"], row["classification"] = labels, classification
    state = delivery.build_report(snapshot)["stories"][0]["assistance"]
    assert state["state"] == expected
    assert state["source"] == source


@pytest.mark.parametrize(
    ("count", "p50", "p75", "p90"),
    [(4, None, None, None), (5, 3, None, None), (11, 6, 9, None), (29, 15, 22.5, 27)],
)
def test_distribution_floors(
    delivery: Any, count: int, p50: float | None, p75: float | None, p90: float | None
) -> None:
    """The published percentile floors hold at every boundary."""
    result = delivery._distribution(list(range(1, count + 1)))
    assert result == {"n": count, "p50": p50, "p75": p75, "p90": p90}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("cycle_days", -1),
        ("cycle_days", float("nan")),
        ("rework_count", True),
        ("teams", "A"),
        ("id", 101),
    ],
)
def test_invalid_story_inputs(
    delivery: Any, cli: Any, snapshot: dict[str, Any], field: str, value: Any
) -> None:
    """Malformed boundary data produces an actionable validation failure."""
    snapshot["stories"][0][field] = value
    with pytest.raises(cli.ValidationError):
        delivery.build_report(snapshot)


def test_unsafe_markdown_is_escaped(delivery: Any, snapshot: dict[str, Any]) -> None:
    """Tracker text cannot inject Markdown links or HTML into the report."""
    snapshot["stories"][0]["blocker"] = "<img src=x onerror=x>|[click](https://example.test)"
    text = delivery.render_markdown(delivery.build_report(snapshot), title="<script>x</script>")
    assert "<script>" not in text
    assert "<img" not in text
    assert "\\|" in text
    assert "\\[click\\]" in text


def test_cli_output_collision_and_json_format(
    cli: Any, tmp_path: Path, monkeypatch: Any, snapshot: dict[str, Any]
) -> None:
    """Real dispatch retains sidecar-only output and collision semantics."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "snapshot.json").write_text(json.dumps(snapshot))
    assert (
        cli.main([
            "delivery",
            "--input",
            "snapshot.json",
            "--output",
            "report.md",
            "--format",
            "json",
        ])
        == 0
    )
    assert not (tmp_path / "report.md").exists()
    assert json.loads((tmp_path / "report.json").read_text())["summary"]["total"] == 5
    assert cli.main(["delivery", "--input", "snapshot.json", "--output", "report.md"]) == 2
    assert not (tmp_path / "report.md").exists()
    assert (
        cli.main([
            "delivery",
            "--input",
            "snapshot.json",
            "--output",
            "snapshot.md",
            "--overwrite",
        ])
        == 2
    )
    assert json.loads((tmp_path / "snapshot.json").read_text()) == snapshot


def test_cli_confined_input(cli: Any, tmp_path: Path, monkeypatch: Any) -> None:
    """Paths outside the workspace fail before reading data."""
    child = tmp_path / "workspace"
    child.mkdir()
    monkeypatch.chdir(child)
    assert cli.main(["delivery", "--input", "../outside.json", "--output", "report.md"]) == 2


def test_jira_flow_join_via_cli(cli: Any, tmp_path: Path, monkeypatch: Any) -> None:
    """Bounded Jira exports join real flow JSONL shapes without hand-built rows."""
    monkeypatch.chdir(tmp_path)
    config = {
        "site": "tracker.example.test",
        "window": ["2026-01-01", "2026-01-31"],
        "flow_window": ["2026-01-01", "2026-01-31"],
        "snapshot_at": "2026-01-31T23:59:59Z",
        "value_team": "V",
        "value_teams": {"V": ["A", "B"]},
        "membership_basis": "synthetic January snapshot",
        "fields": {"team": "customfield_1", "epic": "parent", "assistance": "customfield_2"},
        "explicit_unassisted_field": "reviewed-none",
    }
    jira = {
        "startAt": 0,
        "total": 2,
        "issues": [
            {
                "id": "101",
                "key": "TEST-1",
                "fields": {
                    "parent": {"key": "TEST-10"},
                    "customfield_1": [{"value": "A"}, {"value": "B"}],
                    "labels": ["ai-assisted"],
                    "status": {"name": "Done"},
                },
            },
            {
                "id": "102",
                "key": "TEST-2",
                "fields": {
                    "parent": {"key": "TEST-10"},
                    "customfield_1": "B",
                    "customfield_2": {"value": "reviewed-none"},
                    "labels": [],
                    "status": {"name": "Done"},
                },
            },
        ],
    }
    flow = {
        "key": "TEST-1",
        "cycle_eligible": True,
        "cycle_time_hours": 72,
        "delivered_in_window": True,
        "wip_at_to": False,
        "rework_count": 2,
    }
    (tmp_path / "config.json").write_text(json.dumps(config))
    (tmp_path / "jira.json").write_text(json.dumps(jira))
    (tmp_path / "flow.jsonl").write_text(json.dumps(flow) + "\n")
    argv = [
        "delivery",
        "--jira-input",
        "jira.json",
        "--config",
        "config.json",
        "--flow-input",
        "flow.jsonl",
        "--output",
        "report.md",
    ]
    assert cli.main(argv) == 0
    report = json.loads((tmp_path / "report.json").read_text())
    assert report["summary"]["total"] == 2
    assert report["summary"]["completed"] == 1
    assert report["summary"]["delivery_unknown"] == 1
    assert report["stories"][0]["cycle_days"] == 3
    assert report["stories"][0]["rework_count"] == 2
    assert report["stories"][1]["assistance"]["state"] == "unassisted"
    assert report["stories"][0]["provenance"] == {"jira": "jira.json", "flow": "flow.jsonl"}
    jira["total"] = 3
    (tmp_path / "jira.json").write_text(json.dumps(jira))
    assert cli.main([*argv, "--overwrite"]) == 2
    assert json.loads((tmp_path / "report.json").read_text()) == report


def test_existing_modes_still_dispatch(cli: Any, monkeypatch: Any, tmp_path: Path) -> None:
    """Adding delivery preserves parser and validation for existing entry points."""
    monkeypatch.chdir(tmp_path)
    parser = cli.build_parser()
    assert (
        parser.parse_args(["baseline", "--baseline", "a", "--current", "b", "--output", "r"]).mode
        == "baseline"
    )
    assert parser.parse_args(["cohort", "--input", "a", "--output", "r"]).mode == "cohort"
    assert (
        parser.parse_args([
            "program",
            "--inputs",
            "data",
            "--window",
            "2026-01-01..2026-01-31",
            "--output",
            "r",
        ]).mode
        == "program"
    )


def test_boolean_custom_assistance_field(delivery: Any, snapshot: dict[str, Any]) -> None:
    """Configured boolean fields preserve explicit positive and negative evidence."""
    snapshot["assistance_field_values"] = {"assisted": True, "unassisted": False}
    snapshot["stories"][0]["classification"] = False
    snapshot["stories"][1]["classification"] = True
    report = delivery.build_report(snapshot)
    assert report["stories"][0]["assistance"]["state"] == "unknown"
    assert report["stories"][0]["assistance"]["source"] == "conflicting assistance evidence"
    assert report["stories"][1]["assistance"]["state"] == "assisted"


def test_jira_cli_array_shape(cli: Any, tmp_path: Path, monkeypatch: Any) -> None:
    """The standard Jira search export is accepted with complete-export evidence."""
    monkeypatch.chdir(tmp_path)
    config = {
        "site": "tracker.example.test",
        "window": ["2026-01-01", "2026-01-31"],
        "snapshot_at": "2026-01-31T23:59:59Z",
        "value_teams": {"V": ["A"]},
        "fields": {"team": "team", "epic": "parent"},
        "jira_export_complete": True,
    }
    (tmp_path / "config.json").write_text(json.dumps(config))
    (tmp_path / "jira.json").write_text(
        json.dumps([
            {
                "id": "101",
                "key": "TEST-1",
                "fields": {
                    "team": "A",
                    "parent": {"key": "TEST-10"},
                    "labels": ["ai-assisted"],
                    "status": {"name": "Done"},
                },
            }
        ])
    )
    argv = [
        "delivery",
        "--jira-input",
        "jira.json",
        "--config",
        "config.json",
        "--output",
        "report.md",
    ]
    assert cli.main(argv) == 0
    result = json.loads((tmp_path / "report.json").read_text())
    assert result["summary"]["total"] == 1
    assert result["summary"]["completed"] == 0
    assert result["summary"]["delivery_unknown"] == 1
    config["jira_export_complete"] = False
    (tmp_path / "config.json").write_text(json.dumps(config))
    assert cli.main([*argv, "--overwrite"]) == 2


@pytest.mark.parametrize("mode", ["baseline", "cohort", "program"])
def test_existing_report_generation(cli: Any, tmp_path: Path, monkeypatch: Any, mode: str) -> None:
    """Existing modes continue generating reports through their full public entry points."""
    monkeypatch.chdir(tmp_path)
    source = {
        "meta": {
            "scope": {"project": "TEST"},
            "window": {"from": "2026-01-01", "to": "2026-01-31"},
            "state_config_sha": "synthetic-state",
            "issuetype_config_sha": "synthetic-types",
            "schema_version": "1.0",
            "generated_at": "2026-01-31T23:59:59Z",
        },
        "aggregates": {},
        "cohort_breakdown": {"cohort": {}, "control": {}},
    }
    (tmp_path / "inputs").mkdir()
    (tmp_path / "inputs/a.json").write_text(json.dumps(source))
    if mode == "baseline":
        prior = copy.deepcopy(source)
        prior["meta"]["window"] = {"from": "2025-12-01", "to": "2025-12-31"}
        (tmp_path / "prior.json").write_text(json.dumps(prior))
        argv = ["baseline", "--baseline", "prior.json", "--current", "inputs/a.json"]
    elif mode == "cohort":
        argv = ["cohort", "--input", "inputs/a.json"]
    else:
        argv = ["program", "--inputs", "inputs", "--window", "2026-01-01..2026-01-31"]
    assert cli.main([*argv, "--output", "report.md"]) == 0
    assert (tmp_path / "report.md").exists()
    assert (tmp_path / "report.json").exists()


@pytest.mark.parametrize("portable", [False, True])
@pytest.mark.parametrize("kind", ["leaf-link", "ancestor-link", "fifo", "hardlink"])
def test_unsafe_input_entries_refused(
    delivery: Any, cli: Any, tmp_path: Path, monkeypatch: Any, kind: str, portable: bool
) -> None:
    """Both helper branches reject links and special files before input parsing."""
    import importlib
    import os

    helper = importlib.import_module(f"{MODULE_NAME}.file_safety")
    if portable:
        monkeypatch.setattr(helper, "_supports_descriptor_walk", lambda: False)
    monkeypatch.chdir(tmp_path)
    real = tmp_path / "real"
    real.mkdir()
    original = real / "snapshot.json"
    original.write_text("{}")
    target = tmp_path / "input.json"
    if kind == "leaf-link":
        target.symlink_to(original)
    elif kind == "ancestor-link":
        (tmp_path / "linked").symlink_to(real, target_is_directory=True)
        target = tmp_path / "linked/snapshot.json"
    elif kind == "fifo":
        if not hasattr(os, "mkfifo"):
            pytest.skip("named pipes are unavailable on this host")
        os.mkfifo(target)
    else:
        os.link(original, target)
    with pytest.raises(cli.ValidationError):
        delivery._read(str(target))


@pytest.mark.parametrize("portable", [False, True])
def test_identity_change_before_open_refused(
    delivery: Any, cli: Any, tmp_path: Path, monkeypatch: Any, portable: bool
) -> None:
    """Both helper branches reject a file replaced between inspection and open."""
    import importlib
    import os

    helper = importlib.import_module(f"{MODULE_NAME}.file_safety")
    descriptor_walk = helper._supports_descriptor_walk()
    if not portable and not descriptor_walk:
        pytest.skip("directory descriptors are unavailable on this host")
    monkeypatch.setattr(helper, "_supports_descriptor_walk", lambda: not portable)
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "snapshot.json"
    target.write_text("{}")
    replacement = tmp_path / "replacement.json"
    replacement.write_text('{"stories": []}')
    original_open = os.open

    def replacing_open(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        if Path(path).name == "snapshot.json":
            replacement.replace(target)
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(helper.os, "open", replacing_open)
    with pytest.raises(cli.ValidationError, match="changed while opening"):
        delivery._read("snapshot.json")


def test_completed_outside_window_is_not_open(delivery: Any, snapshot: dict[str, Any]) -> None:
    """Window throughput and current open state use distinct evidence."""
    snapshot["stories"][0]["delivered_in_window"] = False
    result = delivery.build_report(snapshot)["summary"]
    assert result["completed"] == 3
    assert result["open"] == 1


def test_portable_reader_accepts_regular_input(
    delivery: Any, tmp_path: Path, monkeypatch: Any
) -> None:
    """The helper fallback supports a host without directory descriptors."""
    import importlib

    helper = importlib.import_module(f"{MODULE_NAME}.file_safety")
    monkeypatch.setattr(helper, "_supports_descriptor_walk", lambda: False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "snapshot.json").write_text('{"site": "tracker.example.test"}')
    assert delivery._read("snapshot.json") == {"site": "tracker.example.test"}


def test_many_distinct_epics_do_not_rescan_all_stories(
    delivery: Any, snapshot: dict[str, Any]
) -> None:
    """Grouping cost stays bounded as each story introduces a distinct epic."""

    class CountedEpic(str):
        comparisons = 0
        __hash__ = str.__hash__

        def __eq__(self, other: Any) -> bool:
            type(self).comparisons += 1
            return super().__eq__(other)

    template = snapshot["stories"][0]
    snapshot["stories"] = [
        {**template, "id": str(index), "teams": ["A"], "epic": CountedEpic(f"E{index:04d}")}
        for index in range(200)
    ]
    report = delivery.build_report(snapshot)
    assert len(report["groups"]) == 200
    assert report["summary"]["total"] == 200
    assert all(group["summary"]["total"] == 1 for group in report["groups"])
    assert CountedEpic.comparisons < 4000


@pytest.mark.parametrize(
    ("pagination", "attested"),
    [
        ({"isLast": True}, False),
        ({"isLast": True, "startAt": 4}, False),
        ({"isLast": True, "startAt": 4}, True),
        ({"total": 1, "startAt": 0, "nextPageToken": "more"}, True),
        ({"total": 1}, False),
        ({"total": 2, "startAt": 0}, True),
    ],
)
def test_api_final_page_cannot_claim_complete_export(
    cli: Any, tmp_path: Path, monkeypatch: Any, pagination: dict[str, Any], attested: bool
) -> None:
    """Final-page markers and contradictory pagination cannot certify whole scopes."""
    monkeypatch.chdir(tmp_path)
    config = {
        "site": "tracker.example.test",
        "window": ["2026-01-01", "2026-01-31"],
        "snapshot_at": "2026-01-31T23:59:59Z",
        "value_teams": {"V": ["A"]},
        "fields": {"team": "team", "epic": "parent"},
        "jira_export_complete": attested,
    }
    issue = {"id": "101", "key": "TEST-1", "fields": {"team": "A", "labels": []}}
    (tmp_path / "config.json").write_text(json.dumps(config))
    (tmp_path / "jira.json").write_text(json.dumps({"issues": [issue], **pagination}))
    argv = [
        "delivery",
        "--jira-input",
        "jira.json",
        "--config",
        "config.json",
        "--output",
        "report.md",
    ]
    assert cli.main(argv) == 2
    assert not (tmp_path / "report.md").exists()
    assert not (tmp_path / "report.json").exists()


def test_markdown_delivery_flags_reconcile_throughput(
    delivery: Any, snapshot: dict[str, Any]
) -> None:
    """Story rows explain throughput even when status and window delivery differ."""
    snapshot["stories"][0]["delivered_in_window"] = False
    snapshot["stories"][0]["wip_at_to"] = False
    snapshot["stories"][4]["delivered_in_window"] = None
    snapshot["stories"][4]["wip_at_to"] = None
    report = delivery.build_report(snapshot)
    assert report["summary"]["completed"] == 3
    text = delivery.render_markdown(report, title="Delivery evidence")
    lines = text.splitlines()
    header_index = next(index for index, line in enumerate(lines) if line.startswith("| Key |"))
    headers = [cell.strip() for cell in lines[header_index].strip("|").split("|")]
    rows = {}
    for line in lines[header_index + 2 :]:
        if not line.startswith("|"):
            break
        values = [cell.strip() for cell in line.strip("|").split("|")]
        rows[values[0]] = dict(zip(headers, values, strict=True))
    assert sum(row["Delivered in window"] == "true" for row in rows.values()) == 3
    assert sum(row["Status"] == "done" for row in rows.values()) == 4
    assert rows["101"]["Delivered in window"] == "false"
    assert rows["101"]["WIP at window end"] == "false"
    assert rows["105"]["Delivered in window"] == "unknown"
    assert rows["105"]["WIP at window end"] == "unknown"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("value_team", ["V"]),
        ("value_team", {"name": "V"}),
        ("value_team", 7),
        ("value_teams", ["V"]),
        ("member_teams_at_snapshot", "A"),
        ("membership_basis", ["snapshot"]),
        ("mapping_snapshot_at", {}),
        ("teams_with_current_mapping", "A"),
        ("assistance_label", ["ai-assisted"]),
    ],
)
def test_malformed_scope_inputs_exit_two(
    cli: Any, tmp_path: Path, monkeypatch: Any, snapshot: dict[str, Any], field: str, value: Any
) -> None:
    """Malformed scope and definition fields produce validation exits through the CLI."""
    monkeypatch.chdir(tmp_path)
    snapshot["value_teams"] = {"V": ["A", "B"]}
    snapshot[field] = value
    # The legacy membership source is exercised when that field is the malformed target.
    if field == "member_teams_at_snapshot":
        snapshot.pop("value_teams")
    (tmp_path / "snapshot.json").write_text(json.dumps(snapshot))
    assert cli.main(["delivery", "--input", "snapshot.json", "--output", "report.md"]) == 2
    assert not (tmp_path / "report.md").exists()


def test_exclusive_percentiles_round_like_flow_metrics(delivery: Any) -> None:
    """Public distribution values follow the flow serializer's four-decimal precision."""
    assert delivery._distribution([index / 7 for index in range(1, 30)]) == {
        "n": 29,
        "p50": 2.1429,
        "p75": 3.2143,
        "p90": 3.8571,
    }
