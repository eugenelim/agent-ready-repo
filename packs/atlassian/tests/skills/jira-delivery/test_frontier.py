"""Exercise Jira dependency release, including stale proof and partial graphs."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / ".apm/skills/jira-delivery/scripts/frontier.py"
spec = importlib.util.spec_from_file_location("atlassian_jira_delivery_frontier", SCRIPT)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def item(key: str, *edges: str, **fields: object) -> dict[str, object]:
    """Build a synthetic evidence row with a pinned source revision."""
    return {
        "id": key,
        "revision": "r1",
        "hold": False,
        "owner": None,
        "depends_on": list(edges),
        "accepted_revision": None,
        "proof": None,
    } | fields


def test_mixed_selection() -> None:
    """Verified foundation unlocks work independently of its open children."""
    rows = [
        item("1", accepted_revision="r1", proof="review-1"),
        item("2", "1"),
        item("3", "4"),
        item("4", "3"),
        item("5", "3"),
        item("6", "99"),
        item("7"),
        item("8", owner="worker-1"),
        item("9", "8"),
    ]
    assert [r["state"] for r in module.frontier(rows)] == [
        "accepted",
        "ready",
        "blocked",
        "blocked",
        "blocked",
        "blocked",
        "ready",
        "owned",
        "blocked",
    ]


@pytest.mark.parametrize(
    "overrides",
    [
        {"accepted_revision": "older", "proof": "p"},
        {"accepted_revision": "r1"},
        {"accepted_revision": "r1", "proof": "p", "hold": True},
    ],
)
def test_unusable_acceptance(overrides: dict[str, object]) -> None:
    """Changed target, absent proof and a hold each prevent release."""
    assert module.frontier([item("1", **overrides), item("2", "1")])[1]["state"] == "blocked"


def test_duplicate_identity_refused_and_duplicate_edge_held() -> None:
    """Refuse ambiguous identity and keep a malformed chain from launch."""
    with pytest.raises(ValueError):
        module.frontier([item("1"), item("1")])
    assert module.frontier([item("1", "2", "2"), item("2")])[0]["state"] == "blocked"
