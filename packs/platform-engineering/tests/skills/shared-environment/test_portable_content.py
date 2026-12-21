"""Shipped skill text names no adopter, and test data uses only synthetic account IDs."""

import re
import unittest
from pathlib import Path

PACK = Path(__file__).resolve().parents[3]
SKILL = PACK / ".apm" / "skills" / "shared-environment"
TESTS = Path(__file__).resolve().parent

DENYLIST = (
    r"asset-factory",
    r"asset factory",
    r"aws-lab",
    r"lab-window",
    r"deliveryevidence",
    r"(?<![\w-])nf-",
    r"track session",
    r"tracker",
    r"binding session",
    r"opus",
    r"sonnet",
    r"user decision",
    r"owner note",
    r"\.work/",
    r"(?<![\w/])#\d{3,}",
    r"\b20\d\d-\d\d-\d\d\b(?!T)",
)
IAM_POLICY_VERSION = "2012-10-17"
TWELVE_DIGITS = re.compile(r"(?<!\d)\d{12}(?!\d)")
SHIPPED_ACCOUNT_IDS = {"123456789012"}
TEST_ACCOUNT_IDS = {"123456789012", "000000000000", "111111111111", "444444444444", "555555555555"}


def files(root: Path) -> list[Path]:
    """Every regular file under `root`, skipping bytecode caches."""
    return [p for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts]


def denylist_hits(text: str) -> list[str]:
    """Return each denylisted pattern that matches `text`, ignoring the IAM policy version."""
    text = text.replace(IAM_POLICY_VERSION, "")
    return [p for p in DENYLIST if re.search(p, text, re.IGNORECASE)]


class PortableContentTests(unittest.TestCase):
    def test_skill_files_carry_no_adopter_specific_text(self) -> None:
        for path in files(SKILL):
            with self.subTest(path=path.relative_to(SKILL)):
                self.assertEqual(denylist_hits(path.read_text(encoding="utf-8")), [])

    def test_denylist_catches_each_known_form(self) -> None:
        for sample in (
            "nf-window-1",
            "see #367",
            "noted 2026-12-15",
            "a Tracker comment",
            ".work/x",
        ):
            self.assertTrue(denylist_hits(sample), sample)
        for sample in ('"Version": "2012-10-17"', "2026-12-15T00:00:00Z", "conf-1", "arn:x/#123"):
            self.assertEqual(denylist_hits(sample), [], sample)

    def test_skill_files_use_only_the_documentation_account_id(self) -> None:
        for path in files(SKILL):
            found = set(TWELVE_DIGITS.findall(path.read_text(encoding="utf-8")))
            self.assertLessEqual(found, SHIPPED_ACCOUNT_IDS, path.relative_to(SKILL))

    def test_tests_use_only_synthetic_account_ids(self) -> None:
        for path in files(TESTS):
            found = set(TWELVE_DIGITS.findall(path.read_text(encoding="utf-8")))
            self.assertLessEqual(found, TEST_ACCOUNT_IDS, path.name)


if __name__ == "__main__":
    unittest.main()
