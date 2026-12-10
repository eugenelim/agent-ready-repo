"""Adopter journey with a real Codex install, Git baseline and a scripted tracker."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]


def test_installed_tracker_shaping_journey(tmp_path: Path, monkeypatch) -> None:
    """Exercise the installed host boundary and verify a commit-free shaping journey."""
    repo = tmp_path / "adopter"
    user_root = tmp_path / "user"
    user_root.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "agentbundle",
            "install",
            str(ROOT),
            "--pack",
            "product-engineering",
            "--scope",
            "repo",
            "--adapter",
            "codex",
            "--yes",
            "--output",
            str(repo),
        ],
        cwd=tmp_path,
        env={
            **os.environ,
            "PYTHONPATH": str(ROOT / "packages/agentbundle"),
            "AGENTBUNDLE_USER_ROOT": str(user_root),
        },
        check=True,
    )
    skill = repo / ".agents/skills/intent"
    refs = skill / "references"
    tree = (refs / "tracker-intents.md").read_text()
    assert "tracker-intents.md" in (skill / "SKILL.md").read_text()
    for name in ("frame", "de-risk", "decompose"):
        assert "tracker" in (refs / f"{name}.md").read_text().lower()
    assert "bounded" in (refs / "frame.md").read_text() and "Reconciled" in tree
    (repo / "AGENTS.md").write_text("Use tracker-owned shaping in Linear for the product team.")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "Initialize synthetic policy",
        ],
        cwd=repo,
        check=True,
    )

    def git(*args: str) -> bytes:
        """Read the adopter repository independently of the tracker simulation."""
        return subprocess.check_output(["git", *args], cwd=repo)

    before = git("rev-parse", "HEAD"), git("status", "--porcelain")
    assert before[1] == b""
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    script = skill / "scripts/tracker_session.py"
    spec = importlib.util.spec_from_file_location(
        "installed_product_intent_tracker_session", script
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, mod)
    spec.loader.exec_module(mod)

    # Scripted decisions stand in for the operator and tracker. These observations
    # are synthetic evidence, never claims about an actual pilot or design review.
    tracker = {
        "strategy": {
            "level": "product-strategy",
            "outcome": "Reduce cleanup time",
            "research": "Pilot owners spend 20 minutes a week on expired exports.",
        },
        "capability": {
            "level": "capability",
            "parent": "strategy",
            "outcome": "Control expiry",
            "design": "Old exports lack the timestamps needed for default expiry.",
        },
        "feature": {"level": "feature", "parent": "capability", "outcome": "Default new exports"},
        "sibling": {"level": "feature", "outcome": "Review existing exports"},
    }
    assert (
        mod.classify_parent(
            visible=True,
            parent_level=None,
            allowed_levels=frozenset({"capability"}),
            root_allowed=False,
        )
        == "missing"
    )
    tracker["sibling"]["parent"] = "capability"
    for child in ("feature", "sibling"):
        parent = tracker[tracker[child]["parent"]]["level"]
        assert (
            mod.classify_parent(
                visible=True,
                parent_level=parent,
                allowed_levels=frozenset({"capability"}),
                root_allowed=False,
            )
            == "valid"
        )

    accepted = mod.Snapshot(
        mod.Scope("site", "team", "feature", "owner", "build", "private", "app", "new-exports"),
        "revision-3",
        "material-3",
        "policy-1",
    )
    receipts = {}
    retained = {"authorized-launch": (10, tracker["feature"]["outcome"])}
    elapsed = 0

    class Host:
        """Record a synthetic native launch and its separately retained scope."""

        def accepted(self, launch_id: str):
            """Resolve the only grant issued in this exercise."""
            assert launch_id == "authorized-launch"
            return accepted

        def current(self, pinned):
            """Confirm the synthetic policy and authorized scope."""
            assert pinned == accepted
            if elapsed >= retained["authorized-launch"][0]:
                retained.clear()
                raise PermissionError("retained grant expired")
            return accepted

        def lookup(self, launch_id: str):
            """Return a native receipt when one has been recorded."""
            return receipts.get(launch_id)

        def start_or_lookup(self, launch_id: str, pinned):
            """Simulate an acknowledged native session for the accepted feature."""
            return receipts.setdefault(
                launch_id, mod.Receipt(launch_id, "session-1", pinned, "v1")
            )

    receipt = mod.start_session(Host(), "authorized-launch")
    trace = (receipt.session_id, receipt.accepted.scope.item, receipt.accepted.revision, "PR-1")
    assert trace == ("session-1", "feature", "revision-3", "PR-1")
    tracker["sibling"]["priority"] = "next: pilot cleanup time exceeds target"
    elapsed = 10
    with pytest.raises(PermissionError, match="expired"):
        mod.follow_up(Host(), "authorized-launch", "Review pilot feedback")
    assert not retained
    assert tracker["feature"]["outcome"] not in repr(receipts)
    assert len(receipts) == 1
    assert (git("rev-parse", "HEAD"), git("status", "--porcelain")) == before
    assert not (repo / "docs/product/intents").exists()
