"""Exercise confirmed batch creation across retries, concurrent callers and Jira readback."""

from __future__ import annotations

import copy
import importlib.util
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / ".apm/skills/jira-delivery/scripts/cluster.py"
SPEC = importlib.util.spec_from_file_location("atlassian_jira_delivery_cluster", SCRIPT)
assert SPEC and SPEC.loader
cluster = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cluster)
START = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def plan() -> dict:
    """A synthetic approved research and design handoff for two teams."""
    return {
        "batch": "6515d9e9-f56d-4447-8613-b670349ecd35",
        "research": "research/summary.md",
        "design": "design/accepted.md",
        "handoff_at": START.isoformat(),
        "site": "https://tracker.example.test",
        "project": "EX",
        "issue_type": "5",
        "actor": "service-1",
        "clusters": {"ui": "person-1", "data": "person-2"},
        "tickets": [
            {"id": item, "cluster": team, "summary": item, "description": "Acceptance criterion"}
            for item, team in (("form", "ui"), ("query", "data"))
        ],
    }


def test_partial_confirmation_restart_and_timing(tmp_path: Path, plan: dict) -> None:
    """Partial progress survives a process restart and retains the original completion times."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    view = cluster.preview(plan)
    args = {"plan": plan, "repository": tmp_path, "approved_digest": view["digest"]}
    with pytest.raises(ValueError, match="no local create claim"):
        cluster.process("recover", **args, ticket="form")
    with ThreadPoolExecutor(3) as pool:
        outcomes = list(
            pool.map(lambda _: cluster.process("claim", **args, ticket="form"), range(6))
        )
    assert [r["action"] for r in outcomes].count("create") == 1
    assert [r["action"] for r in outcomes].count("reconcile") == 5
    fields = copy.deepcopy(outcomes[0]["fields"])
    fields["assignee"]["accountId"] = "another-person"
    issue = {"id": "123", "key": "EX-1", "fields": fields}
    with pytest.raises(ValueError, match="assignee"):
        cluster.process("verify", **args, ticket="form", issue=issue)
    fields["assignee"]["accountId"] = "person-1"
    cluster.process("verify", **args, ticket="form", issue=issue, now=START + timedelta(seconds=1))
    observed = cluster.process("status", **args)
    assert observed["first_verified_ms"] == 1000 and observed["fully_assigned_ms"] is None
    assert cluster.process("claim", **args, ticket="form")["key"] == "EX-1"
    second = cluster.process("claim", **args, ticket="query")
    assert second["fields"]["assignee"] == {"accountId": "person-2"}
    issue = {"id": "456", "key": "EX-2", "fields": second["fields"]}
    for after in (9, 99):
        cluster.process(
            "verify", **args, ticket="query", issue=issue, now=START + timedelta(seconds=after)
        )
    assert cluster.process("status", **args)["fully_assigned_ms"] == 9000


def test_plan_rebinding_and_missing_approval(tmp_path: Path, plan: dict) -> None:
    """Changing an assignment invalidates both approval and an already-reserved batch."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    digest = cluster.preview(plan)["digest"]
    cluster.process("claim", plan, tmp_path, digest, "form")
    plan["clusters"]["ui"] = "person-3"
    with pytest.raises(ValueError, match="approved plan digest"):
        cluster.process("claim", plan, tmp_path, digest, "form")
    with pytest.raises(ValueError, match="already bound"):
        cluster.process("claim", plan, tmp_path, cluster.preview(plan)["digest"], "form")


@pytest.mark.parametrize(
    "case", ["site", "extra", "duplicate", "missing-cluster", "control", "clock"]
)
def test_invalid_plan_refused_before_claim(case: str, plan: dict) -> None:
    """Reject ambiguous identity, malformed content and unreviewed fields."""
    if case == "site":
        plan["site"] += "/elsewhere"
    elif case == "extra":
        plan["tickets"][0]["external_payload"] = True
    elif case == "duplicate":
        plan["tickets"][1]["id"] = "form"
    elif case == "missing-cluster":
        plan["tickets"][0]["cluster"] = "missing"
    elif case == "control":
        plan["tickets"][0]["description"] = "redacted\0test"
    else:
        plan["handoff_at"] = "2026-01-01"
    with pytest.raises(ValueError):
        cluster.preview(plan)
