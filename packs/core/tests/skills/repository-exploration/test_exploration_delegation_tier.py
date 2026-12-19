"""Source checks for the repository-exploration delegation-tier rule."""

from __future__ import annotations

import re
from pathlib import Path

SKILL = Path(__file__).resolve().parents[3] / ".apm/skills/repository-exploration/SKILL.md"


def _text() -> str:
    """Return the skill text with whitespace collapsed."""
    return re.sub(r"\s+", " ", SKILL.read_text(encoding="utf-8"))


def test_bounded_lookup_searches_directly() -> None:
    """A bounded lookup is answered by direct search, not delegation."""
    assert "**Bounded lookup.**" in _text()
    assert "search directly, without delegating" in _text()


def test_gathering_goes_to_the_lighter_tier() -> None:
    """Delegated gathering uses the host's lighter tier, only when delegation is authorized."""
    text = _text()
    assert "When delegation is authorized and saves the caller's context" in text
    assert (
        "file discovery, caller and dependent lists, and evidence extraction to the host's "
        "lighter, faster agent or model tier" in text
    )


def test_judgment_escalates_to_the_strongest_tier() -> None:
    """Only cross-component tracing, conflicting evidence or risky changes escalate."""
    assert (
        "strongest reasoning tier only when the question needs tracing behavior across "
        "components, resolving conflicting evidence, or judging a risky change" in _text()
    )


def test_dispatch_names_the_tier() -> None:
    """The rule tells the caller to name the tier, since children inherit the parent's model."""
    assert "name the tier whenever the host lets you" in _text()


def test_rule_names_no_host_model() -> None:
    """The shipped rule stays adapter-neutral: no vendor model family names."""
    section = SKILL.read_text(encoding="utf-8").split("## Choosing who explores", 1)[1]
    section = section.split("\n## ", 1)[0].lower()
    for name in ("astra", "sol", "terra", "opus", "sonnet", "haiku", "fable", "gemini", "gpt"):
        assert not re.search(rf"\b{name}\b", section), name
