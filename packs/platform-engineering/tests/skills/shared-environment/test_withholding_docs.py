"""The skill text defines field withholding once and names it where it is used.

The published guides and site pages are pinned in
`tests/roster/test_shared_environment_docs.py`, because they sit outside this pack.
"""

import unittest
from pathlib import Path

PACK = Path(__file__).resolve().parents[3]
SKILL = PACK / ".apm" / "skills" / "shared-environment"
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


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class SkillTextTests(unittest.TestCase):
    def test_formats_defines_each_item_once(self) -> None:
        formats = read(SKILL / "references" / "formats.md")
        for term in DEFINED_ONCE:
            with self.subTest(term=term):
                self.assertEqual(formats.count(term), 1)

    def test_formats_states_the_plan_and_argv_scope(self) -> None:
        formats = read(SKILL / "references" / "formats.md")
        self.assertEqual(
            formats.count(
                "`plan.json`, each call's `argv` and the `identity` rows (the runner's own "
                "caller-identity check) are written as given"
            ),
            1,
        )

    def test_formats_names_the_read_back_refusal_and_the_single_object_walk(self) -> None:
        formats = " ".join(read(SKILL / "references" / "formats.md").split())
        self.assertIn(
            "a rewritten percent-encoded `>` string would not read back, after unquoting only, "
            "to the withheld document",
            formats,
        )
        self.assertIn("walks an object as a one-item list that stays an object", formats)
        self.assertIn("is withheld whole, keys included", formats)
        self.assertIn("such as `Statement[].Resource`, refuses", formats)
        self.assertIn("a tag map under another name, such as `TagsToAdd`", formats)
        self.assertIn("carries the stream name in `logStreamName` and again inside `arn`", formats)
        self.assertIn(
            "session accounting needs a `lookup-events` capture with none of those fields withheld",
            formats,
        )
        owner = " ".join(read(SKILL / "references" / "owner.md").split())
        self.assertIn("can also mean the capture withholds a field the match needs", owner)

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
            "`tag_coverage.py` cannot judge lanes or the tracking tag from a capture whose `Tags` "
            "are withheld",
            review,
        )
        self.assertIn(
            "A lane check or a tracking-tag check needs a capture of a read whose `Tags` are not "
            "withheld",
            review,
        )

    def test_other_files_link_to_formats_instead_of_defining(self) -> None:
        for name in ("SKILL.md", "references/observe.md", "references/review.md"):
            with self.subTest(name=name):
                text = read(SKILL / name)
                for term in DEFINED_ONCE:
                    self.assertNotIn(term, text)


class PackEntryPointTests(unittest.TestCase):
    def test_pack_entry_points_name_both_capabilities(self) -> None:
        for path in (PACK / "README.md", PACK / "JOURNEY.md"):
            text = read(path).lower()
            for phrase in SETTINGS:
                with self.subTest(path=path.name, phrase=phrase):
                    self.assertIn(phrase, text)
