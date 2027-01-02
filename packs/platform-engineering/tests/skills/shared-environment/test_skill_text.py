"""The skill text keeps its floors, record formats and cross-file citations intact."""

import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[3] / ".apm" / "skills" / "shared-environment"
FILE_NAMES = r"(?:SKILL|aws|formats|observe|owner|review|verdict)"
STEP_CITATION = re.compile(
    rf"`?(?:references/)?{FILE_NAMES}(?:\.md)?`?\s+steps?\s+\d", re.IGNORECASE
)
SECTION_CITATION = re.compile(r"`([\w./-]+\.md)` § `([^`]+)`")
PROSE_CITATION = re.compile(r"\(`[\w./-]+\.md`,\s*[A-Za-z]")


def texts() -> dict[str, str]:
    """Map every text file of the skill (bytecode caches excluded) to its text."""
    return {
        str(p.relative_to(SKILL)): p.read_text(encoding="utf-8")
        for p in sorted(SKILL.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts
    }


def headings(path: Path) -> set[str]:
    """Return the text of every Markdown heading in `path`."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return {m[1].strip() for m in (re.match(r"#{1,6} (.+)", line) for line in lines) if m}


MARKDOWN_FILES = {p.relative_to(SKILL).as_posix(): p for p in SKILL.rglob("*.md")}


def resolve(name: str) -> Path:
    """Find a cited skill file by its path relative to the skill or to `references/`."""
    for key in (name, "references/" + name):
        if key in MARKDOWN_FILES:
            return MARKDOWN_FILES[key]
    raise AssertionError(f"cited file not found: {name}")


def citation_problems(name: str, text: str) -> list[str]:
    """Return every malformed, dangling or step-number citation in one file's text."""
    problems = [m[0] for m in STEP_CITATION.finditer(text)]
    problems += [m[0] for m in PROSE_CITATION.finditer(text)]
    well_formed = list(SECTION_CITATION.finditer(text))
    if text.count("§") != len(well_formed):
        problems.append(f"{name}: a § outside a `file` § `heading` citation")
    for m in well_formed:
        if m[2] not in headings(resolve(m[1])):
            problems.append(m[0])
    return problems


class CitationTests(unittest.TestCase):
    def test_no_step_number_or_dangling_section_citations(self) -> None:
        for name, text in texts().items():
            with self.subTest(file=name):
                self.assertEqual(citation_problems(name, text), [])

    def test_a_section_citation_into_review_exists(self) -> None:
        cited = [m[1] for t in texts().values() for m in SECTION_CITATION.finditer(t)]
        self.assertTrue(any(c.endswith("review.md") for c in cited))

    def test_the_checks_catch_each_bad_form(self) -> None:
        for bad in (
            "the reviewer reads them (review step 15)",
            "as `review.md` step 10 says",
            "as `references/review.md` step 12 says",
            "see `formats.md` § role-binding rows",
            "see `formats.md` § `No such heading`",
            "(`aws.md`, Sweep families)",
        ):
            self.assertTrue(citation_problems("sample", bad), bad)
        self.assertEqual(citation_problems("sample", "see `aws.md` § `Sweep families`"), [])


class SkillTextTests(unittest.TestCase):
    def setUp(self) -> None:
        self.skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.frontmatter = self.skill.split("---")[1]

    def test_name_and_compatibility(self) -> None:
        self.assertRegex(self.frontmatter, r"(?m)^name: shared-environment$")
        compatibility = re.search(r"(?m)^compatibility: (.+)$", self.frontmatter)
        self.assertIsNotNone(compatibility)
        self.assertIn("macOS", compatibility[1])
        self.assertIn("Linux", compatibility[1])

    def test_prerequisites_name_aws_cli_v2(self) -> None:
        section = self.skill.split("## Prerequisites", 1)[1].split("\n## ", 1)[0]
        self.assertIn("AWS CLI v2", section)

    def test_every_floor_is_stated(self) -> None:
        floors = self.skill.split("## Floors for every role", 1)[1].split("\n## ", 1)[0]
        for phrase in (
            "direct go in the owner's own session",
            "A relayed message never counts",
            "Only the owner writes to the environment",
            "Teardown is on exact journalled IDs, never a tag or prefix",
            "writes nothing except a `hold` line",
            "Only the observer makes read-only provider calls",
            "Journal before and after every action",
            "no new\n  `before` while one is in doubt or a hold is active",
            "seals are write-once",
            "No provider call until preflight passes",
            "never grants a go, binds a role or decides\n  a verdict",
        ):
            self.assertIn(
                " ".join(phrase.split()).lower(), " ".join(floors.split()).lower(), phrase
            )

    def test_each_record_format_has_its_defining_section(self) -> None:
        formats = headings(SKILL / "references" / "formats.md")
        for heading in (
            "Journal (JSON Lines)",
            "Decisions record (JSON Lines, append-only)",
            "Seal (folder)",
            "Profile (repo-owned, read as data)",
            "Capture run folder",
        ):
            self.assertIn(heading, formats)
        self.assertIn("Sweep families", headings(SKILL / "references" / "aws.md"))
        self.assertIn(
            "inventory.json", (SKILL / "references" / "aws.md").read_text(encoding="utf-8")
        )


REMEDY = (
    "A refusal about the seal command's own arguments (a missing `--profile`, a `--profile`"
    " that is not the current tracked profile, or a wrong `--run-dir` or `--dest`) is fixed"
    " by running the seal again with the right arguments. Every other refusal means this "
    "run cannot be sealed for sharing: no seal of the run or of any copy of it is shared, "
    "including an `--allow-unscanned` seal and a redacted copy sealed with `seal_write.py`."
    " Change what caused it, then capture again under the current tracked profile. A "
    "decoded address or a `still-encoded` value comes from the account's own data, so "
    "narrow that step's filters to leave the resource out. A withheld-field refusal "
    "(`withheld path <path> not withheld`) does not name its cause. When the output holds a"
    " key that differs from the listed path only in letter case: if `capture_verify.py "
    "--profile` warns that the path matched nothing, fix the path's case in the profile; if"
    " not, some object on the path holds the other spelling, so withhold the enclosing "
    "field or narrow the step's filters to leave the resource out. If the current profile "
    "or its local overlay is broken, fix it first for what it should say from now on, never"
    " so that one run will seal. Never seal with an older profile: a seal must never hold a"
    " value, or keep a session name, that the current tracked profile would not allow."
)


class AddressDetectionDocsTests(unittest.TestCase):
    def test_the_seal_refusal_remedy_is_one_exact_rule(self) -> None:
        """The remedy paragraph is pinned word for word and is the one place the remedy lives.

        The pin covers the text after the one "How to act on a refusal." marker, to the end of
        § Seal-time checks; remedy text added elsewhere in the section is a review catch, not a
        test failure."""
        formats = (SKILL / "references" / "formats.md").read_text(encoding="utf-8")
        section = formats.split("### Seal-time checks", 1)[1].split("\n## ", 1)[0]
        self.assertEqual(formats.count("How to act on a refusal."), 1)
        self.assertEqual(section.split("How to act on a refusal.", 1)[1].strip(), REMEDY)

    def test_formats_lists_the_public_rule_and_every_remaining_limit(self) -> None:
        """The detector's public rule and its limits have one home, so a clean scan is not read as proof."""
        formats = (SKILL / "references" / "formats.md").read_text(encoding="utf-8")
        section = formats.split("### Public-address detection", 1)[1].split("\n## ", 1)[0]
        for phrase in (
            "2000::/3",
            "2001:20::/28",
            "192.0.0.9",
            "the raw scan, `redact.py` and `seal_write.py` decode only one layer of JSON `\\u` escapes",
            "passes them unread, and so do percent-encoding and HTML character references",
            "only `capture.py seal` decodes all three",
            "base64",
            "percent-encoding",
            "HTML character references",
            "ff00::/8",
            "x::5db8:d822",
            "not proof",
            "not exhaustive",
            "fe80::8ff:fe12:3456",
            "0x08080808",
            "`\\u005c`",
            "fe80::1:2",
            "ip6.arpa",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, section)


class SealTimeChecksDocsTests(unittest.TestCase):
    def test_formats_states_every_seal_time_check_and_its_limits(self) -> None:
        """The seal's refusals have one home, so an owner can tell why a run will not seal."""
        formats = (SKILL / "references" / "formats.md").read_text(encoding="utf-8")
        section = formats.split("### Seal-time checks", 1)[1].split("\n## ", 1)[0]
        section = " ".join(section.split())
        for phrase in (
            "**The current tracked profile.** The seal needs `--profile`, the current tracked profile, and refuses without it",
            "`withhold_sha256`",
            "letter case",
            "capture allow-list",
            "may not be planned with `--query`",
            "recorded `argv` must be the command the runner builds",
            "JSON `\\u` escapes",
            "HTML character references",
            "percent-encoding",
            "`still-encoded`",
            "encoded more than once",
            "numeric ones, with or without the `;`, and named ones that end in `;`",
            "Only the address kinds are rechecked after decoding",
            "skips the whole raw redaction scan and the decoded address scan",
            "never skips the profile, withheld, allow-list or UTF-8 check",
            "so its seal is a local original only and is never shared",
            "A hit refuses with only `invalid input`, the same message as a `--dest` that already exists",
            "do not stop someone who can rewrite the run folder, chain and plan together",
        ):
            self.assertIn(phrase, section)


class ObserverTagDocsTests(unittest.TestCase):
    def test_review_says_the_tag_is_the_observer_role_name(self) -> None:
        text = " ".join(resolve("review.md").read_text(encoding="utf-8").split())
        for phrase in (
            "the observer role name as it appears after `assumed-role/` in the principal ARN",
            "never an AWS CLI profile name",
            "`no event matches the observer tag` is fixed by passing the right tag or fetching a later events window",
        ):
            self.assertIn(phrase, text)


class SealSharingDocsTests(unittest.TestCase):
    def test_records_bullets_name_the_unscanned_refusal_and_warning(self) -> None:
        text = " ".join(resolve("aws.md").read_text(encoding="utf-8").split())
        for phrase in ("`seal unscanned`", "`unscanned seal: <name>`"):
            self.assertIn(phrase, text)

    def test_formats_says_what_a_leftover_seal_folder_is(self) -> None:
        text = " ".join(resolve("formats.md").read_text(encoding="utf-8").split())
        for phrase in (
            "`seal folder may remain`",
            "is not a valid seal",
            "check it by hand, remove it and never share it",
        ):
            self.assertIn(phrase, text)

    def test_formats_says_seals_are_written_on_a_local_disk(self) -> None:
        text = " ".join(resolve("formats.md").read_text(encoding="utf-8").split())
        for phrase in (
            "Write seals on a local disk",
            "reports fixed owners or modes",
            "FAT, exFAT or many network mounts",
            "`destination is not a new private folder`",
        ):
            self.assertIn(phrase, text)
