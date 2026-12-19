"""Source checks for the work-loop long-session guidance.

Each test pins one shipped rule by reading the source file it lives in, so
removing the rule turns the test red.
"""

from __future__ import annotations

import re
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parents[3]
AGENTS = PACK_ROOT / ".apm/agents"
WORK_LOOP = PACK_ROOT / ".apm/skills/work-loop"
SKILL = WORK_LOOP / "SKILL.md"
SESSION_LOOP = WORK_LOOP / "references/session-loop.md"

BRIEF_ONLY = (
    "Work from the brief you were given. Do not invoke the `work-loop` skill; read a "
    "work-loop file only where this definition names it, and only the part it names."
)
DISPATCHED_AGENTS = (
    AGENTS / "implementer.md",
    AGENTS / "adversarial-reviewer.md",
    AGENTS / "quality-engineer.md",
    AGENTS / "security-reviewer.md",
)


def read(path: Path) -> str:
    """Return a source file's text with whitespace collapsed."""
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


def section(text: str, heading: str) -> str:
    """Return one ``## `` section of collapsed text, heading included."""
    start = text.index(f"## {heading} ")
    end = text.find(" ## ", start + 3)
    return text[start:] if end == -1 else text[start:end]


def test_session_loop_bounds_command_output() -> None:
    """Large output goes to a file or is bounded, and the exit status is read first."""
    text = section(read(SESSION_LOOP), "Implement and verify")
    assert (
        "Send a command that may print a lot, such as a file dump, search, diff or log, to a "
        "file, or bound it with line ranges, match limits or summary flags. Check the exit "
        "status first, then read only the lines you need." in text
    )


def test_session_loop_defers_clear_and_resume_and_messages_to_session_handoff() -> None:
    """Clear-and-resume and peer messages have one home, the session-handoff skill."""
    text = " ".join(section(read(SESSION_LOOP), "Long sessions").split())
    assert (
        "For pausing at a finished unit past about 200k tokens, offering the owner a "
        "clear-and-resume, and keeping messages between long-lived sessions short, "
        "follow the `session-handoff` skill." in text
    )
    assert "Record the unit's state in the spec, plan and ledger before the handoff note." in text
    for copy in ("cannot clear or compact", "in a few hundred characters"):
        assert copy not in text, copy
    handoff = read(PACK_ROOT / ".apm/skills/session-handoff/SKILL.md")
    assert "An agent cannot clear or compact its own context." in handoff


def test_session_loop_hands_a_unit_to_a_fresh_subagent_not_a_fork() -> None:
    """Whole-unit delegation starts from a brief, because a fork inherits the context."""
    text = section(read(SESSION_LOOP), "Long sessions")
    assert (
        "dispatch a fresh-context subagent with a brief, not a fork of this conversation" in text
    )


def test_context_hygiene_never_rereads_a_resident_skill_or_reference() -> None:
    """The re-read floor covers skills and references and bounds re-reads after compaction."""
    text = read(SKILL)
    assert (
        "Floor: read targeted line ranges, never re-read a resident file, skill or reference "
        "unless it changed; "
        "after compaction, re-read only the section you need." in text
    )


def test_description_excludes_coordination_only_sessions() -> None:
    """A session that only relays messages between sessions does not load the skill."""
    head = SKILL.read_text(encoding="utf-8").split("\n---", 1)[0]
    assert "coordination-only work such as relaying messages between sessions" in head


def test_dispatched_agents_work_from_the_brief() -> None:
    """Each agent the loop dispatches works from its brief, not the work-loop skill."""
    for path in DISPATCHED_AGENTS:
        assert BRIEF_ONLY in read(path), path.name


SEED_AGENTS = PACK_ROOT / "seeds/AGENTS.md"


def test_seed_agents_md_carries_the_working_in_a_session_rules() -> None:
    """Every session loads the seed, so the rules no skill catches live there."""
    text = section(read(SEED_AGENTS), "Working in a session")
    for rule in (
        "Wait on a job with one blocking command that returns when it finishes",
        "Do not check on it turn by turn.",
        "Read a large log or output through a filter",
        "Do not re-read a file you already have unless it changed.",
        "A message that only informs needs no reply.",
        "In a long session, after a compaction or a clear, resume from the handoff note or ledger",
    ):
        assert rule in text, rule
