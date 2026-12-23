"""The skill text and published docs define field withholding once and name it where it is used."""

import re
import unittest
from pathlib import Path

PACK = Path(__file__).resolve().parents[3]
ROOT = PACK.parents[1]
SKILL = PACK / ".apm" / "skills" / "shared-environment"
GUIDES = ROOT / "guides" / "platform-engineering"
HOW_TO = GUIDES / "how-to" / "operate-a-shared-environment.md"
REFERENCE = GUIDES / "reference" / "shared-environment-profile.md"
SETTINGS = ("session accounting", "field withholding")

# Each term the records define, as the bold lead-in of its single defining sentence.
DEFINED_ONCE = (
    "**`withhold_field`**",
    "**`withhold_errors`**",
    "**Path grammar.**",
    "**Tag form**",
    "**`withheld`**",
    "**matched**",
    "**`withhold_sha256`**",
    "**`query-with-withholding`**",
    "**`unwithholdable-output`**",
    "**Scope.**",
)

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
    return path.read_text(encoding="utf-8")


def h2_sections(text: str) -> dict[str, str]:
    """Map each H2 heading of a Markdown page to its body."""
    parts = re.split(r"^## (.+)$", text, flags=re.MULTILINE)
    return {parts[i].strip(): parts[i + 1] for i in range(1, len(parts) - 1, 2)}


class SkillTextTests(unittest.TestCase):
    def test_formats_defines_each_item_once(self) -> None:
        formats = read(SKILL / "references" / "formats.md")
        for term in DEFINED_ONCE:
            with self.subTest(term=term):
                self.assertEqual(formats.count(term), 1)

    def test_formats_states_the_plan_and_argv_scope(self) -> None:
        formats = read(SKILL / "references" / "formats.md")
        self.assertEqual(formats.count("`plan.json` and each call's `argv` are written as the plan gives them"), 1)

    def test_formats_has_the_withheld_fields_section_under_profile(self) -> None:
        formats = read(SKILL / "references" / "formats.md")
        self.assertLess(formats.index("## Profile"), formats.index("### Withheld fields"))
        self.assertLess(formats.index("### Withheld fields"), formats.index("## Capture run folder"))

    def test_skill_and_observe_name_the_setting(self) -> None:
        for name in ("SKILL.md", "references/observe.md"):
            with self.subTest(name=name):
                self.assertIn("withhold_field", read(SKILL / name))

    def test_review_names_the_withholding_check(self) -> None:
        self.assertIn("`capture_verify.py --profile P`", read(SKILL / "references" / "review.md"))
        self.assertIn("withholding check", read(SKILL / "references" / "review.md"))

    def test_review_states_the_tag_check_limit(self) -> None:
        review = " ".join(read(SKILL / "references" / "review.md").split())
        self.assertIn(
            "`tag_coverage.py` cannot judge lanes from a capture whose `Tags` are withheld", review
        )
        self.assertIn("A lane check needs a capture of a read whose `Tags` are not withheld", review)

    def test_other_files_link_to_formats_instead_of_defining(self) -> None:
        for name in ("SKILL.md", "references/observe.md", "references/review.md"):
            with self.subTest(name=name):
                text = read(SKILL / name)
                for term in DEFINED_ONCE:
                    self.assertNotIn(term, text)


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

    def test_entry_points_name_both_capabilities(self) -> None:
        for path in (
            PACK / "README.md",
            PACK / "JOURNEY.md",
            ROOT / "web" / "src" / "content" / "journeys" / "platform-engineering.md",
            ROOT / "web" / "src" / "content" / "packs" / "platform-engineering.md",
        ):
            text = read(path).lower()
            for phrase in SETTINGS:
                with self.subTest(path=path.name, phrase=phrase):
                    self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
