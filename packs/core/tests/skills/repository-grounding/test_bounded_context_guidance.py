"""The guidance that tells agents to use the bounded reading and gate tools stays in place."""

from __future__ import annotations

from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[3] / ".apm"
GROUNDING = CORE / "skills" / "repository-grounding" / "SKILL.md"
EXPLORATION = CORE / "skills" / "repository-exploration" / "SKILL.md"
SESSION_LOOP = CORE / "skills" / "work-loop" / "references" / "session-loop.md"
SUPERVISOR_MODE = CORE / "skills" / "work-loop" / "references" / "supervisor-mode.md"
SUPERVISOR = CORE / "skills" / "work-loop" / "references" / "supervisor.md"
STATE_SCHEMA = CORE / "skills" / "work-loop" / "references" / "state-schema.md"
ADVERSARIAL = CORE / "agents" / "adversarial-reviewer.md"
QUALITY = CORE / "agents" / "quality-engineer.md"
SECURITY = CORE / "agents" / "security-reviewer.md"


def _flat(path: Path) -> str:
    """The file's text with line breaks folded, so wrapped phrases still match."""
    return " ".join(path.read_text(encoding="utf-8").split())


@pytest.mark.parametrize("phrase", [
    "scripts/inspect-repo.py' read PATH:N-M",
    "scripts/inspect-repo.py' search PATTERN",
    "scripts/inspect-repo.py' list",
    "scripts/git-context.py' overview",
    "scripts/git-context.py' patch",
    "scripts/git-context.py' show REV PATH[:N-M]",
    "`--lines N-M` picks another range",
    "# next: <arguments>",
    "status=stale",
])
def test_grounding_skill_documents_the_tools(phrase: str) -> None:
    assert phrase in _flat(GROUNDING)


def test_exploration_skill_documents_the_locator_body() -> None:
    text = _flat(EXPLORATION)
    assert "numbered lines under a byte budget" in text
    assert "`--lines N-M` picks another range" in text


@pytest.mark.parametrize("path", [SESSION_LOOP, SUPERVISOR_MODE])
def test_work_loop_review_prep_locates_git_context_and_falls_back(path: Path) -> None:
    text = _flat(path)
    assert "`../repository-grounding/scripts/git-context.py`" in text
    assert "overview --range <base>..HEAD" in text
    assert "--expect <fingerprint>" in text
    # A patch without the overview's selector compares a different view and is stale.
    assert "`patch` with the overview's selector" in text or "patch --range <base>..HEAD" in text
    assert "absent or answers `unavailable`" in text


@pytest.mark.parametrize("path", [ADVERSARIAL, QUALITY, SECURITY])
def test_reviewer_agents_use_overview_and_patch_when_supplied(path: Path) -> None:
    text = _flat(path)
    assert "brief supplies a `git-context.py overview` command" in text
    assert "with the same selector and `--expect <fingerprint>`" in text
    assert "git diff <base>..HEAD" in text


def test_supervisor_reference_documents_display_and_gate_output() -> None:
    text = _flat(SUPERVISOR)
    assert '{"execution": {...}, "display": {...}}' in text
    assert "gate-output <spec-dir> --execution <id>" in text
    for status in ("timed-out", "output-overflow", "signalled", "stream-error",
                   "launch-failed", "not-run"):
        assert f"`{status}`" in text
    assert "`running`, `interrupted` or `not-retained`" in text


def test_state_schema_lists_gate_output() -> None:
    assert "<run-id>/gate-output.json" in _flat(STATE_SCHEMA)
