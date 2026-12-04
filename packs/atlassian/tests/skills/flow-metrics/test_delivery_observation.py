"""Jira native report mapping and acquisition coverage."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

PATH = (
    Path(__file__).resolve().parents[3]
    / ".apm/skills/flow-metrics/scripts/delivery_observation.py"
)


def load():
    spec = spec_from_file_location("jira_delivery_observation", PATH)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_native_state_assignment_blocking_and_completion():
    module = load()
    rows = module.normalize(
        {
            "acquired_at": "2026-01-10T00:00:00Z",
            "issues": [
                {
                    "key": "EX-1",
                    "fields": {
                        "status": {"statusCategory": {"key": "done"}},
                        "assignee": {"accountId": "owner"},
                        "created": "2026-01-01T00:00:00Z",
                        "resolutiondate": "2026-01-09T00:00:00Z",
                        "labels": ["ai-assisted"],
                        "issuelinks": [
                            {
                                "type": {"inward": "is blocked by"},
                                "inwardIssue": {
                                    "key": "EX-0",
                                    "fields": {"status": {"statusCategory": {"key": "new"}}},
                                },
                            }
                        ],
                    },
                }
            ],
        },
        native_scope=True,
    )
    assert rows[0]["state"] == "done"
    assert rows[0]["assignees"] == ["owner"]
    assert rows[0]["blocked"] is True
    assert rows[0]["ai_assisted"] is True
    assert rows[0]["disposition"] == "native"


def test_marker_needs_bridge_provenance():
    row = {
        "key": "EX-1",
        "fields": {
            "description": "<!-- working-view:x -->",
            "status": {"statusCategory": {"key": "new"}},
        },
    }
    module = load()
    assert module.normalize({"issues": [row]})[0]["disposition"] == "unresolved"
    assert (
        module.normalize(
            {"issues": [row]},
            provenance={
                "scope": {"provider": "jira", "site": None, "project": None},
                "items": {"EX-1": {"disposition": "at-or-above", "intent_backed": True}},
            },
        )[0]["disposition"]
        == "at-or-above"
    )


def test_origin_attestation_and_provider_story_type():
    module = load()
    snapshot = {
        "site": "https://jira.example.test",
        "project": "EX",
        "issues": [{"key": "EX-1", "fields": {"issuetype": {"name": "Story"}, "labels": []}}],
    }
    assert module.normalize(snapshot)[0]["disposition"] == "unresolved"
    row = module.normalize(snapshot, native_scope=True)[0]
    assert row["disposition"] == "native" and row["item_kind"] == "story"
    assert row["ai_assisted"] is False


def test_live_jira_reads_current_scope_and_all_accepted_history(tmp_path, monkeypatch):
    """Drive the installed Jira read protocol without credentials or network."""
    import json

    module = load()
    monkeypatch.syspath_prepend(str(PATH.parent))
    script = tmp_path / "jira.py"
    issue = {
        "key": "EX-1",
        "id": "10001",
        "fields": {
            "status": {"name": "Done", "statusCategory": {"key": "done"}},
            "issuetype": {"name": "Story"},
            "labels": ["ai-assisted"],
            "created": "2026-01-01T00:00:00Z",
            "resolutiondate": "2026-01-05T00:00:00Z",
        },
        "changelog": {
            "histories": [
                {
                    "created": "2026-01-02T00:00:00Z",
                    "items": [
                        {"field": "status", "fromString": "Open", "toString": "In Progress"}
                    ],
                },
                {
                    "created": "2026-01-04T00:00:00Z",
                    "items": [
                        {"field": "status", "fromString": "In Progress", "toString": "Done"}
                    ],
                },
            ],
            "total": 2,
        },
    }
    script.write_text(
        "import sys,json\n"
        "if 'get-project' in sys.argv:\n"
        " print(json.dumps({'self':'https://jira.example.test/rest/api/3/project/EX'}))\n"
        "elif 'search' in sys.argv:\n"
        f" print({json.dumps(issue)!r})\n"
        "else: raise SystemExit(2)\n"
    )
    monkeypatch.setenv("FLOW_METRICS_JIRA_SCRIPT", str(script))
    result = module.acquire("EX", "https://jira.example.test")
    row = module.normalize(result, native_scope=True)[0]
    assert row["started_at"] == "2026-01-02T00:00:00+00:00"
    assert row["completed_at"] == "2026-01-04T00:00:00+00:00"
    assert row["item_kind"] == "story" and row["ai_assisted"] is True
    from delivery_report import build_report

    report = build_report(
        [row],
        acquired_at=result["acquired_at"],
        window_start="2026-01-01T00:00:00Z",
        window_end="2026-01-10T00:00:00Z",
    )
    assert report["cycle_days"]["n"] == 1
    assert report["cycle_days"]["range"] == [2.0, 2.0]


def test_cached_snapshot_keeps_acquisition_and_refuses_hardlinks(tmp_path, monkeypatch):
    import os

    import pytest

    module = load()
    monkeypatch.syspath_prepend(str(PATH.parent))
    snapshot = tmp_path / "response.json"
    snapshot.write_text('{"acquired_at":"2026-01-10T00:00:00Z","issues":[]}')
    assert module.read_json(snapshot)["acquired_at"] == "2026-01-10T00:00:00Z"
    linked = tmp_path / "linked.json"
    os.link(snapshot, linked)
    with pytest.raises(ValueError):
        module.read_json(linked)


def test_cancelled_resolution_is_not_a_delivery_completion():
    row = load().normalize(
        {
            "issues": [
                {
                    "key": "EX-1",
                    "fields": {
                        "status": {"statusCategory": {"key": "done"}},
                        "resolution": {"name": "Duplicate"},
                        "resolutiondate": "2026-01-04T00:00:00Z",
                    },
                }
            ]
        },
        native_scope=True,
    )[0]
    assert row["state"] == "unknown" and row["completed_at"] is None
