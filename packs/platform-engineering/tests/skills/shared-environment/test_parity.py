"""Structure checks for the single shared-environment skill."""

import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[3] / ".apm" / "skills" / "shared-environment"
SCRIPT_FILES = {p.stem: p for p in (SKILL / "scripts").glob("*.py")}
REFERENCE_FILES = {p.stem: p for p in (SKILL / "references").glob("*.md")}


class StructureTests(unittest.TestCase):
    def test_one_skill_one_scripts_folder(self) -> None:
        self.assertEqual(len(list(SKILL.glob("references/formats.md"))), 1)
        for name in (
            "envlib",
            "envappend",
            "envwrite",
            "hold_append",
            "journal_append",
            "unexplained_events",
        ):
            self.assertTrue(SCRIPT_FILES[name].is_file(), name)

    def test_role_files_exist_and_are_named_in_skill(self) -> None:
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for role in ("owner", "observe", "review"):
            self.assertIn(role, REFERENCE_FILES)
            self.assertIn("references/" + role + ".md", text)
        self.assertIn("binding", text)

    def test_hold_append_is_the_only_non_owner_append(self) -> None:
        source = (SKILL / "scripts" / "hold_append.py").read_text(encoding="utf-8")
        self.assertEqual(
            re.findall(r"allowed_kinds=\{[^}]*\}", source), ['allowed_kinds={"hold"}']
        )
        for name in (
            "policy_diff",
            "tag_coverage",
            "unexplained_events",
            "journal_verify",
            "decisions_check",
            "seal_verify",
            "redaction_scan",
            "preflight",
        ):
            text = SCRIPT_FILES[name].read_text(encoding="utf-8")
            self.assertNotIn("envwrite", text)
            self.assertNotIn("envappend", text)
            self.assertNotRegex(text, r"open\([^)]*['\"][wax]['\"]")


if __name__ == "__main__":
    unittest.main()


class SmokeTests(unittest.TestCase):
    def test_every_cli_prints_help(self) -> None:
        import subprocess
        import sys

        for path in sorted((SKILL / "scripts").glob("*.py")):
            if path.name.startswith("env") or path.name in (
                "aws_adapter.py",
                "records.py",
                "inventory.py",
            ):
                continue
            with self.subTest(script=path.name):
                result = subprocess.run(
                    [sys.executable, "-I", "-B", str(path), "--help"],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("usage", result.stdout.lower() + result.stderr.lower())
