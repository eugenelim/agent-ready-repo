"""Compare independently scoped provider representations with an external expected observation."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ACQUIRED = "2026-06-30T12:00:00Z"
START = "2026-06-05T12:00:00Z"
END = "2026-06-07T12:00:00Z"
WINDOW = {"acquired_at": ACQUIRED, "window_start": "2026-06-01T00:00:00Z", "window_end": ACQUIRED}


def module(path: Path):
    """Import by pack-qualified name so the two installed implementations stay independent."""
    spec = importlib.util.spec_from_file_location(path.parents[4].name + path.stem, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def fixture(provider: str, n: int, *, open_work: bool = False):
    """Project the same synthetic work identities and facts onto two independent selections."""
    snap = {"acquired_at": ACQUIRED, "issues": [], "coverage_gaps": []}
    origin = {}
    if provider == "github":
        scope = {"provider": provider, "repository": "example/payments"}
        snap.update(repository=scope["repository"], project_items=[])
    else:
        scope = {"provider": provider, "site": "https://jira.example.test", "project": "PAY"}
        snap.update(site=scope["site"], project="PAY")
    for i in range(1, n + 1):
        active = open_work and i == n
        work = f"work-{i}"
        team, value_team, epic = "Payments", "Commerce", "Settlement"
        tags = ["ai-assisted"] if i % 3 else []
        if provider == "github":
            number = 100 + i
            identity = f"github:example/payments#{number}"
            node = f"I_{number}"
            snap["issues"].append({
                "number": number,
                "node_id": node,
                "state": "open" if active else "closed",
                "state_reason": None if active else "completed",
                "type": {"name": "Story"},
                "assignees": [{"login": "owner"}],
                "labels": tags,
                "started_at": START,
                "blocked": active,
                "blocker_ids": ["example/payments#900"] if active else [],
                "closed_at": None if active else END,
                "reported_waiting": "Awaiting approval" if active else None,
                "evidence_at": END,
                "repository_url": "https://api.github.com/repos/example/payments",
            })
            fields = {
                "team": team,
                "epic": epic,
                "value_team": value_team,
                "Status": "Backlog" if active else "Done",
            }
            snap["project_items"].append({
                "content": {"id": node},
                "fieldValues": {
                    "nodes": [{"field": {"name": k}, "name": v} for k, v in fields.items()]
                },
            })
        else:
            identity = f"PAY-{i}"
            status = {
                "statusCategory": {"key": "new" if active else "done"},
                "name": "Backlog" if active else "Done",
            }
            deps = (
                [
                    {
                        "type": {"inward": "is blocked by"},
                        "inwardIssue": {
                            "key": "PAY-900",
                            "fields": {"status": {"statusCategory": {"key": "new"}}},
                        },
                    }
                ]
                if active
                else []
            )
            snap["issues"].append({
                "key": identity,
                "fields": {
                    "status": status,
                    "issuetype": {"name": "Story"},
                    "assignee": {"accountId": "owner"},
                    "labels": tags,
                    "started_at": START,
                    "resolutiondate": None if active else END,
                    "issuelinks": deps,
                    "team": team,
                    "epic": epic,
                    "value_team": value_team,
                    "reported_waiting": "Awaiting approval" if active else None,
                    "evidence_at": END,
                },
            })
        origin[identity] = {
            "disposition": "at-or-above",
            "intent_backed": True,
            "canonical_id": work,
        }
    return snap, {"scope": scope, "items": origin}


@pytest.mark.parametrize("n", [4, 5, 10, 11, 28, 29])
def test_agreement_from_native_records(n):
    """Resolve the same canonical records and compare each report to declared expectations."""
    expected = {f"work-{i}" for i in range(1, n + 1)}
    for pack, skill, provider in [
        ("atlassian", "flow-metrics", "jira"),
        ("github", "github-brief-intake", "github"),
    ]:
        scripts = ROOT / f"packs/{pack}/.apm/skills/{skill}/scripts"
        snap, origin = fixture(provider, n)
        observations = module(scripts / "delivery_observation.py").normalize(
            snap, provenance=origin
        )
        result = module(scripts / "delivery_report.py").build_report(observations, **WINDOW)
        assert {r["canonical_id"] for r in result["rows"]} == expected
        assert all(
            (r["state"], r["assignees"], r["blocked"], r["elapsed_days"])
            == ("done", ["owner"], False, 2.0)
            for r in result["rows"]
        )
        assert result["throughput"] == result["story_count"] == n
        assert result["cycle_days"]["percentiles"] == {
            key: 2.0 for key, threshold in [("p50", 5), ("p75", 11), ("p90", 29)] if n >= threshold
        }


@pytest.mark.parametrize(
    "pack,skill,provider",
    [("atlassian", "flow-metrics", "jira"), ("github", "github-brief-intake", "github")],
)
def test_open_prerequisite_and_binding(pack, skill, provider):
    """One work record has backlog state and an evidenced open dependency in both forms."""
    scripts = ROOT / f"packs/{pack}/.apm/skills/{skill}/scripts"
    snap, origin = fixture(provider, 1, open_work=True)
    read = module(scripts / "delivery_observation.py").normalize
    result = module(scripts / "delivery_report.py").build_report(
        read(snap, provenance=origin), **WINDOW
    )
    (observation,) = result["rows"]
    assert result["throughput"] == 0
    assert (
        observation["canonical_id"],
        observation["state"],
        observation["board_status"],
        observation["blocked"],
        observation["reported_waiting"],
        observation["evidence_at"],
    ) == ("work-1", "open", "Backlog", True, "Awaiting approval", END)
    with pytest.raises(ValueError, match="scope"):
        read(snap, provenance={**origin, "scope": {"provider": "another organization"}})
