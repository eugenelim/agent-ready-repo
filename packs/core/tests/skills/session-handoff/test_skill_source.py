"""Source checks for the session-handoff skill text (AC-0001 to AC-0012, AC-0047, AC-0059, AC-0062).

Phrases are matched after collapsing whitespace and case, so line wrapping and a
sentence-initial capital do not change the result.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest

CORE_ROOT = Path(__file__).resolve().parents[3]
SKILL_DIR = CORE_ROOT / ".apm/skills/session-handoff"


def normalized(path: Path) -> str:
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8")).casefold()


def frontmatter() -> dict[str, str]:
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    block = text.split("---", 2)[1]
    fields = {}
    for line in block.splitlines():
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return fields


def test_frontmatter_name_and_description_length() -> None:
    fields = frontmatter()
    assert fields["name"] == "session-handoff"
    assert 0 < len(fields["description"]) <= 450


SKILL_PHRASES = [
    "before you pause, write a handoff note",
    "assets/handoff.md",
    "read the handoff note and only the files it names",
    "cannot clear or compact its own context",
    "about 200k tokens",
    "retire an owner session when its unit is verified done",
    "never retire a session on elapsed time alone",
    "ask the owner before reading a path outside the repository",
]

COORDINATION_PHRASES = [
    "message only on done, blocked, needs-decision or handoff-ready",
    "a sweep that finds no change ends without output",
    "at most 5 tool calls",
    "read no peer transcript",
    "notify after 15 minutes, reassign after 30, reassign after 8 when the worker produced no output,"
    " and hand to the owner after 2 automatic reassigns",
    "--target takes a full commit ID",
]


@pytest.mark.parametrize("phrase", SKILL_PHRASES)
def test_skill_body_pins_phrase(phrase: str) -> None:
    assert phrase.casefold() in normalized(SKILL_DIR / "SKILL.md")


@pytest.mark.parametrize("phrase", COORDINATION_PHRASES)
def test_coordination_reference_pins_phrase(phrase: str) -> None:
    assert phrase.casefold() in normalized(SKILL_DIR / "references/coordination.md")


def test_assets_template_exists() -> None:
    assert (SKILL_DIR / "assets/handoff.md").is_file()


def test_no_host_specific_command_in_skill() -> None:
    banned = re.compile(r"vtell|vstat|vflow|vrefer|vrun|velaterm", re.IGNORECASE)
    hits = [
        str(path.relative_to(SKILL_DIR))
        for path in SKILL_DIR.rglob("*")
        if path.is_file() and banned.search(path.read_text(encoding="utf-8", errors="replace"))
    ]
    assert hits == []


def test_eval_queries_have_enough_of_each_kind() -> None:
    queries = json.loads((SKILL_DIR / "evals/eval_queries.json").read_text(encoding="utf-8"))
    positives = [q for q in queries if q["should_trigger"] is True]
    negatives = [q for q in queries if q["should_trigger"] is False]
    assert len(positives) >= 8
    assert len(negatives) >= 8


def test_skill_is_listed_for_pack_evals() -> None:
    pack = tomllib.loads((CORE_ROOT / "pack.toml").read_text(encoding="utf-8"))
    assert "session-handoff" in pack["pack"]["evals"]["skills"]
