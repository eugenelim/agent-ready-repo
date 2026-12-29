"""The published shared-environment guides and site pages name field withholding.

These pins read `guides/` and `web/`, which sit above the platform-engineering
pack, so they live here rather than in the pack suite (see `tests/AGENTS.md`).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUIDES = ROOT / "guides" / "platform-engineering"
HOW_TO = GUIDES / "how-to" / "operate-a-shared-environment.md"
REFERENCE = GUIDES / "reference" / "shared-environment-profile.md"
SETTINGS = ("session accounting", "field withholding")

REFERENCE_SECTIONS = {
    "Lanes": ("lane", "isolation", "budget", "budget_period"),
    "Spend cap": ("cap", "cap_window"),
    "Kept session prefix": ("keep_session_prefix",),
    "Records bucket": ("records_bucket",),
    "Inventory age": ("inventory_max_age_hours",),
    "Session accounting": ("expected_events",),
    "Listed values file": ("--listed-values-file",),
    "Withheld fields": ("withhold_field",),
}


def read(path: Path) -> str:
    """Return a repository file as text."""
    return path.read_text(encoding="utf-8")


def h2_sections(text: str) -> dict[str, str]:
    """Map each H2 heading of a Markdown page to its body."""
    parts = re.split(r"^## (.+)$", text, flags=re.MULTILINE)
    return {parts[i].strip(): parts[i + 1] for i in range(1, len(parts) - 1, 2)}


class PublishedDocsTests(unittest.TestCase):
    def test_how_to_has_both_sections_and_the_reference_link(self) -> None:
        text = read(HOW_TO)
        sections = h2_sections(text)
        self.assertIn("Account for Session Manager sessions", sections)
        self.assertIn("Withhold fields from captures", sections)
        self.assertIn("](../reference/shared-environment-profile.md)", text)

    def test_reference_has_the_headings_and_names_each_setting(self) -> None:
        sections = h2_sections(read(REFERENCE))
        self.assertEqual(list(sections), list(REFERENCE_SECTIONS))
        for heading, settings in REFERENCE_SECTIONS.items():
            for setting in settings:
                with self.subTest(heading=heading, setting=setting):
                    self.assertIn("`" + setting + "`", sections[heading])

    def test_site_pages_name_both_capabilities(self) -> None:
        for path in (
            ROOT / "web" / "src" / "content" / "journeys" / "platform-engineering.md",
            ROOT / "web" / "src" / "content" / "packs" / "platform-engineering.md",
        ):
            text = read(path).lower()
            for phrase in SETTINGS:
                with self.subTest(path=path.parent.name, phrase=phrase):
                    self.assertIn(phrase, text)
