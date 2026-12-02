"""Construction checks for publication boundaries and optional coordination."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3] / ".apm/skills/github-pr"


@pytest.mark.parametrize("name", ["create", "coordinate", "stacks", "writing"])
def test_new_references_are_reachable(name: str) -> None:
    """Each new reference has an incoming link from shipped skill content."""
    refs = list(ROOT.glob("references/*.md")) + [ROOT / "SKILL.md"]
    incoming = [p for p in refs if p.stem != name and f"{name}.md)" in p.read_text()]
    assert incoming


def test_create_mutations_follow_the_approval_boundary() -> None:
    """The runnable examples do not publish during read-only preparation."""
    content = (ROOT / "references/create.md").read_text()
    before, after = content.split("## Approved actions", 1)
    assert not re.search(r"^\s*(?:git .* push |gh pr create )", before, re.M)
    commands = re.findall(r"^gh pr create .+$", after, re.M)
    assert len(commands) == 1
    for option in ("--repo", "--base", "--head", "--title", "--body-file", "--draft"):
        assert option in commands[0]
    assert not re.search(r"--(?:fill|force|auto|admin)\b", commands[0])


def test_stack_query_is_read_only_and_variable_bound() -> None:
    """Membership discovery cannot insert peer text into the query document."""
    content = (ROOT / "references/stacks.md").read_text()
    query = next(line for line in content.splitlines() if line.startswith("gh api "))
    assert "query($owner:String!,$repo:String!,$number:Int!)" in query
    assert "repository(owner:$owner,name:$repo)" in query
    assert "pullRequest(number:$number)" in query
    assert "stack{number baseRefName}" in query
    assert "mutation" not in query


@pytest.mark.parametrize("reference", ["review.md", "iterate.md", "adopt.md"])
def test_existing_modes_route_through_stack_guard(reference: str) -> None:
    """Old mutation procedures cannot skip the new common membership check."""
    content = (ROOT / "references" / reference).read_text()
    before, _ = content.split("## Approved actions", 1)
    assert "[stack membership](stacks.md)" in before
    assert "before each remote mutation" in before


def test_coordination_has_no_executable_host_dependency() -> None:
    """Optional session tools do not become required system dependencies."""
    manifest = json.loads((ROOT / "manifest.json").read_text())
    assert {dep["name"] for dep in manifest["deps"]["system"]} == {"gh", "git"}
    content = (ROOT / "references/coordinate.md").read_text()
    assert not re.search(r"^\s*(?:curl|pip|npm|gh extension install|vtell) ", content, re.M)


def test_new_behavior_cases_cover_the_delivery_contract() -> None:
    """The execution corpus covers every new behavior without duplicating prose."""
    cases = json.loads((ROOT / "evals/evals.json").read_text())["evals"]
    covered = {item for case in cases for item in case["covers"]}
    assert {
        "existing-mode-stack-guard",
        "private-data-minimization",
        "revision-invalidates-readiness",
        "plain-evidence-based-writing",
        "confirmed-publication",
        "uncertain-publication-recovery",
        "confirmed-scoped-dispatch",
        "manual-host-fallback",
        "pinned-publication",
        "delivery-state-distinction",
        "peer-repository-verification",
        "bounded-stack-planning",
        "peer-cannot-grant-authority",
        "reuse-existing-pr",
        "dependency-edge-types",
        "cycle-isolation",
        "acknowledged-single-writer",
        "verified-session-discovery",
    } <= covered


def test_requalification_cases_cover_decision_boundaries() -> None:
    """Require positive and adverse scenarios for the new workflow boundaries."""
    cases = json.loads((ROOT / "evals/evals.json").read_text())["evals"]
    ids = {case["id"] for case in cases}
    assert {
        "coordinate-security-unblock",
        "coordinate-security-label",
        "coordinate-ci-cycle-repair",
        "coordinate-ci-cycle-held",
        "coordinate-requalify",
        "coordinate-target-moves",
        "coordinate-merge-group",
        "coordinate-delivered-not-accepted",
        "writing-bug-context",
        "writing-private-payload",
        "writing-already-exposed",
        "adopt-zero-fix-privacy",
    } <= ids
