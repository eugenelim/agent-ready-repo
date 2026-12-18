"""Tests for the antigravity adapter (Google Antigravity CLI, `agy`).

Antigravity is a distribution-only, least-privilege adapter. It
projects skills to the shared `.agents/skills/` home and agents to
`.agents/agents/` (rewritten to `.gemini/config/agents/` at user scope), and
drops every other primitive.

Spec: docs/specs/antigravity-adapter/spec.md
"""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from agentbundle.build.adapters import ADAPTERS, antigravity, registry
from agentbundle.build.contract import load as load_contract

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
CONTRACT_PATH = PACKAGE_ROOT / "agentbundle" / "_data" / "adapter.toml"

# AC-0013: the tool names Google documents for a subagent `tools` list. Held
# here as a literal so a contract edit cannot widen it silently.
_DOCUMENTED_TOOLS = frozenset(
    {
        "read_file",
        "edit_file",
        "write_file",
        "run_command",
        "search_web",
        "grep_search",
        "find_by_name",
        "list_dir",
    }
)


class AntigravityContractTests(unittest.TestCase):
    """AC-0001, AC-0003, AC-0004, AC-0005, AC-0009 (map values), AC-0013."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.contract = load_contract(CONTRACT_PATH)
        cls.adapter = cls.contract["adapter"]["antigravity"]
        cls.mapping = cls.contract["frontmatter-mapping"]["antigravity-agent-frontmatter"]

    def _projection(self, primitive: str) -> dict:
        matches = [p for p in self.adapter["projection"] if p["primitive"] == primitive]
        self.assertEqual(len(matches), 1, f"exactly one {primitive} projection")
        return matches[0]

    def test_projects_exactly_skill_and_agent(self) -> None:
        """AC-0001: skill and agent project; every other primitive drops."""
        modes = {p["primitive"]: p["mode"] for p in self.adapter["projection"]}
        self.assertEqual(
            modes,
            {
                "skill": "direct-directory",
                "agent": "direct-file",
                "command": "dropped",
                "hook-body": "dropped",
                "hook-wiring": "dropped",
            },
        )
        self.assertEqual(self._projection("skill")["target-path"], ".agents/skills/")
        agent = self._projection("agent")
        self.assertEqual(agent["target-path"], ".agents/agents/")
        self.assertEqual(agent["frontmatter-mapping"], "antigravity-agent-frontmatter")
        self.assertEqual(self.adapter["projections"]["kiro-ide-hook"], {"mode": "dropped"})

    def test_contract_version_is_0_19(self) -> None:
        """AC-0003: one minor above the T0-recorded 0.18, history names the adapter."""
        self.assertEqual(self.contract["contract"]["version"], "0.19")
        self.assertIn("v0.19 (Antigravity CLI adapter)", CONTRACT_PATH.read_text(encoding="utf-8"))

    def test_joins_shared_skills_cohort(self) -> None:
        """AC-0004."""
        self.assertIn("antigravity", self.contract["contract"]["shared-prefixes"][".agents/skills/"])

    def test_allowed_prefixes_are_narrow(self) -> None:
        """AC-0005: exact lists, so `.agents/hooks.json` or `.gemini/settings.json` never pass."""
        scope = self.adapter["scope"]
        self.assertEqual(scope["repo"], ".")
        self.assertEqual(scope["user"], "~")
        self.assertEqual(
            scope["allowed-prefixes"]["repo"],
            [".agents/skills/", ".agents/agents/", ".agentbundle/"],
        )
        self.assertEqual(
            scope["allowed-prefixes"]["user"],
            [".agents/skills/", ".gemini/config/agents/", ".agentbundle/"],
        )

    def test_model_map_lighter_tiers_to_flash(self) -> None:
        """AC-0009 map values: `opus` is absent, so it drops and inherits."""
        self.assertEqual(self.mapping["model"]["values"], {"sonnet": "flash", "haiku": "flash"})

    def test_tool_map_values(self) -> None:
        """AC-0010 map values; AC-0013 every value is a documented name."""
        values = self.mapping["tools"]["values"]
        self.assertEqual(
            values,
            {
                "Read": "read_file",
                "Edit": "edit_file",
                "MultiEdit": "edit_file",
                "Write": "write_file",
                "Bash": "run_command",
                "WebSearch": "search_web",
                "Grep": "grep_search",
                "Glob": "find_by_name",
                "LS": "list_dir",
            },
        )
        self.assertLessEqual(set(values.values()), _DOCUMENTED_TOOLS)


class _ProjectionCase(unittest.TestCase):
    """Drive `antigravity.project` over a temporary pack holding one agent."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.contract = load_contract(CONTRACT_PATH)

    def project_agent(self, source: str | bytes, stem: str = "probe") -> tuple[str | None, str]:
        """Project one agent; return (projected text or None, captured stderr)."""
        data = source.encode("utf-8") if isinstance(source, str) else source
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            agents = root / "pack" / ".apm" / "agents"
            agents.mkdir(parents=True)
            (agents / f"{stem}.md").write_bytes(data)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                antigravity.project(root / "pack", self.contract, root / "out")
            target = root / "out" / ".agents" / "agents" / f"{stem}.md"
            text = target.read_bytes().decode("utf-8") if target.exists() else None
        return text, stderr.getvalue()

    def assert_skipped(self, source: str | bytes) -> str:
        text, log = self.project_agent(source)
        self.assertIsNone(text, f"expected a skip, got:\n{text}")
        lines = [line for line in log.splitlines() if "skipping agent 'probe'" in line]
        self.assertEqual(len(lines), 1, log)
        return lines[0]

    def assert_projected(self, source: str | bytes) -> str:
        text, log = self.project_agent(source)
        self.assertIsNotNone(text, log)
        assert text is not None
        return text


def _frontmatter_lines(text: str) -> list[str]:
    return text.split("---\n")[1].splitlines()


class AgentProjectionTests(_ProjectionCase):
    """AC-0008, AC-0009, AC-0010, AC-0011, AC-0012, AC-0016."""

    def test_fields_body_and_mapping(self) -> None:
        """AC-0008 subset and verbatim body; AC-0010 order and de-duplication."""
        body = "Body line one.\r\n\n  indented: not frontmatter\n"
        text = self.assert_projected(
            "---\nname: reviewer\ndescription: Reviews code\n"
            "tools: Bash, Read, Edit, MultiEdit, Grep, Glob, LS, Write, WebSearch\n"
            "model: sonnet\ncolor: blue\nskills: []\nmetadata:\n  boundaries: [x]\n---\n" + body
        )
        self.assertEqual(
            _frontmatter_lines(text),
            [
                'name: "reviewer"',
                'description: "Reviews code"',
                'tools: ["run_command", "read_file", "edit_file", "grep_search", '
                '"find_by_name", "list_dir", "write_file", "search_web"]',
                'model: "flash"',
            ],
        )
        self.assertTrue(text.endswith("---\n" + body))

    def test_model_tiers(self) -> None:
        """AC-0009: sonnet/haiku → flash; opus, absent and other values drop."""
        for source_model, expected in (
            ("sonnet", 'model: "flash"'),
            ("haiku", 'model: "flash"'),
            ("opus", None),
            ("inherit", None),
            (None, None),
        ):
            with self.subTest(model=source_model):
                line = f"model: {source_model}\n" if source_model else ""
                text = self.assert_projected(f"---\ndescription: d\n{line}---\n")
                model_lines = [x for x in _frontmatter_lines(text) if x.startswith("model:")]
                self.assertEqual(model_lines, [expected] if expected else [])

    def test_name_falls_back_to_stem(self) -> None:
        text = self.assert_projected("---\ndescription: d\n---\n")
        self.assertIn('name: "probe"', _frontmatter_lines(text))

    def test_unmapped_tool_dropped_and_logged(self) -> None:
        """AC-0011."""
        text, log = self.project_agent("---\ndescription: d\ntools: Read, WebFetch, Read\n---\n")
        assert text is not None
        self.assertIn('tools: ["read_file"]', _frontmatter_lines(text))
        drops = [x for x in log.splitlines() if "'probe'" in x and "'WebFetch'" in x]
        self.assertEqual(len(drops), 1, log)

    def test_no_tools_key_projects_no_tools(self) -> None:
        """AC-0012."""
        text = self.assert_projected("---\ndescription: d\n---\n")
        self.assertFalse(any(x.startswith("tools:") for x in _frontmatter_lines(text)))

    def test_nothing_maps_skips_agent(self) -> None:
        """AC-0016: omission would mean every default tool, so the agent is skipped."""
        for tools in ("WebFetch", "[WebFetch, mcp__srv__tool]"):
            with self.subTest(tools=tools):
                line = self.assert_skipped(f"---\ndescription: d\ntools: {tools}\n---\n")
                self.assertIn("no declared tool", line)


class AgentRefusalTests(_ProjectionCase):
    """AC-0034 and AC-0036: each condition skips the agent with one log line."""

    REFUSED = {
        "bom": "\ufeff---\ndescription: d\n---\n",
        "no description": "---\nname: x\n---\n",
        "quoted tools key": '---\ndescription: d\n"tools": [Bash]\n---\n',
        "one-space quoted tools": "---\ndescription: d\nmetadata:\n \"tools\": [Bash]\n---\n",
        "single-quoted disallowedTools": "---\ndescription: d\n'disallowedTools': [Bash]\n---\n",
        "flow mapping": "---\ndescription: d\nmetadata: {tools: Bash}\n---\n",
        "explicit key": "---\ndescription: d\n? tools\n: Read\n---\n",
        "permissionMode": "---\ndescription: d\npermissionMode: default\n---\n",
        "lone CR": "---\ndescription: d\nmodel: sonnet\rdisallowedTools: [Bash]\n---\n",
        "U+2028": "---\ndescription: d\nmodel: sonnet\u2028disallowedTools: [Bash]\n---\n",
        "tab before comment": "---\ndescription: d\t# x\n---\n",
        "tab-indented metadata": "---\ndescription: d\nmetadata:\n\ta: b\n---\n",
        "merge-key description": "---\ndescription: <<\n---\n",
        "block list tools": "---\ndescription: d\ntools:\n- Read\n---\n",
        "tools trailing comment": "---\ndescription: d\ntools: Read # , Bash\n---\n",
        "bracketed tools trailing comment": "---\ndescription: d\ntools: [Read] #, Bash]\n---\n",
        "bare name": "---\nname:\ndescription: d\n---\n",
        "at-sign description": "---\ndescription: @foo\n---\n",
        "open bracket description": "---\ndescription: [x\n---\n",
        "equals description": "---\ndescription: =\n---\n",
        "dot-number name": "---\nname: .5\ndescription: d\n---\n",
        "float description": "---\ndescription: .5e+3\n---\n",
        "date description": "---\ndescription: 2026-12-18\n---\n",
        "indented item after tools": "---\ndescription: d\ntools: Read, Bash\n  - x\n---\n",
        "indented item after metadata then tools": (
            "---\ndescription: d\nmetadata:\ntools: Read, Bash\n  - x\n---\n"
        ),
        "mixed nested key then item": "---\ndescription: d\nmetadata:\n  a: b\n  - c\n---\n",
        "mixed nested item then key": "---\ndescription: d\nmetadata:\n  - c\n  a: b\n---\n",
        "repeated nested key": "---\ndescription: d\nmetadata:\n  a: b\n  a: c\n---\n",
        "flow nested key": "---\ndescription: d\nmetadata:\n  [a, b]: c\n---\n",
        "explicit nested key": "---\ndescription: d\nmetadata:\n  ? x: y\n---\n",
        "merge nested key": "---\ndescription: d\nmetadata:\n  <<: [Read]\n---\n",
        "bare tools": "---\ndescription: d\ntools:\n---\n",
        "empty tools list": "---\ndescription: d\ntools: []\n---\n",
        "null tools": "---\ndescription: d\ntools: null\n---\n",
        "boolean tools": "---\ndescription: d\ntools: yes\n---\n",
        "boolean description": "---\ndescription: yes\n---\n",
        "repeated key": "---\ndescription: d\ndescription: e\n---\n",
        "undefined escape": '---\ndescription: "\\q"\n---\n',
        "trailing whitespace": "---\ndescription: d \n---\n",
        "unterminated": "---\ndescription: d\n",
    }

    def test_each_condition_skips(self) -> None:
        for label, source in self.REFUSED.items():
            with self.subTest(label):
                self.assert_skipped(source)


class AgentAcceptanceTests(_ProjectionCase):
    """AC-0036 positives and AC-0034 scalar decoding."""

    def test_blank_and_comment_lines_accepted(self) -> None:
        text = self.assert_projected("---\n# note\n\ndescription: d\n\n---\n")
        self.assertIn('description: "d"', _frontmatter_lines(text))

    def test_crlf_frontmatter_accepted(self) -> None:
        text = self.assert_projected("---\r\ndescription: d\r\ntools: [Read]\r\n---\r\nbody\r\n")
        self.assertIn('tools: ["read_file"]', _frontmatter_lines(text))
        self.assertTrue(text.endswith("---\nbody\r\n"))

    def test_quoted_scalars_decode(self) -> None:
        cases = {
            '"a: b # c"': "a: b # c",
            "'it''s'": "it's",
            '"say \\"hi\\" \\\\ \\t\\x07\\u2028\\uFFFE"': 'say "hi" \\ \t\x07\u2028\ufffe',
            '"null"': "null",
            "\U0001F600 ok": "\U0001F600 ok",
        }
        for source, decoded in cases.items():
            with self.subTest(source):
                text = self.assert_projected(f"---\ndescription: {source}\n---\n")
                self.assertIn(f"description: {antigravity._quote(decoded)}", _frontmatter_lines(text))

    def test_quote_escapes_breaks_and_noncharacters(self) -> None:
        quoted = antigravity._quote('a"\\\t\n\r\x85\u2028\u2029\ufeff\ufffe\uffff\x7f\U0001F600')
        self.assertEqual(
            quoted,
            '"a\\"\\\\\\x09\\x0a\\x0d\\x85\\u2028\\u2029\\ufeff\\ufffe\\uffff\\x7f\U0001F600"',
        )


class AntigravitySkillAndRegistryTests(unittest.TestCase):
    """AC-0006 repo-relative half; AC-0028 registry."""

    def test_registered(self) -> None:
        self.assertIs(ADAPTERS["antigravity"], antigravity.project)
        self.assertIs(registry["antigravity"], antigravity)

    def test_projects_only_skills_and_agents(self) -> None:
        contract = load_contract(CONTRACT_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apm = root / "pack" / ".apm"
            for rel, content in {
                "skills/demo/SKILL.md": "---\nname: demo\ndescription: d\n---\n",
                "agents/helper.md": "---\ndescription: d\n---\nbody\n",
                "commands/run.md": "---\ndescription: d\n---\nrun\n",
                "hooks/session-start.py": "print('x')\n",
                "hook-wiring/session-start.toml": "[[hooks.SessionStart]]\n",
            }.items():
                path = apm / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8", newline="\n")
            out = root / "out"
            antigravity.project(root / "pack", contract, out)
            written = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
        self.assertEqual(written, [".agents/agents/helper.md", ".agents/skills/demo/SKILL.md"])


if __name__ == "__main__":
    unittest.main()
