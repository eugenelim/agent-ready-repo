"""Durable projection check for architect's `design-reviewer` subagent.

The architect-design-reviewer agent must project across **all eight**
adapters architect declares in `allowed-adapters`. The per-adapter projection
*mechanism* is covered elsewhere with synthetic agents; this test pins the
*real* architect agent across every route so a future adapter change that drops
it fails here. It also lands the deferred `kiro-cli` confirmation
(`kiro-cli` is the one adapter architect ships that the research pack does not).

Naming varies per adapter (codex emits `.toml`, copilot `.agent.md`, kiro remaps
frontmatter, …), so the assertion globs `design-reviewer*` under the projected
output rather than hard-coding one extension.
"""

from __future__ import annotations

import tempfile
import tomllib
import unittest
from pathlib import Path

from agentbundle.build.adapters import ADAPTERS
from agentbundle.build.contract import load as load_contract

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACT_PATH = REPO_ROOT / "contracts" / "adapter.toml"
ARCHITECT_PACK = REPO_ROOT / "packs" / "architect"
AGENT_NAME = "design-reviewer"


def _architect_allowed_adapters() -> list[str]:
    data = tomllib.loads((ARCHITECT_PACK / "pack.toml").read_text(encoding="utf-8"))
    return list(data["pack"]["install"]["allowed-adapters"])


class ArchitectDesignReviewerProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.contract = load_contract(CONTRACT_PATH)
        cls.adapters = _architect_allowed_adapters()

    def test_source_agent_present(self) -> None:
        self.assertTrue(
            (ARCHITECT_PACK / ".apm" / "agents" / f"{AGENT_NAME}.md").exists(),
            "architect must ship .apm/agents/design-reviewer.md",
        )

    def test_allowed_adapters_are_the_expected_eight(self) -> None:
        # Pin the eight so this test (and its "all eight" claim) stays honest if the
        # list ever changes — update deliberately, with the projection re-checked.
        self.assertEqual(
            set(self.adapters),
            {"claude-code", "codex", "copilot", "kiro-ide", "kiro-cli", "cursor", "gemini", "antigravity"},
        )

    def test_design_reviewer_projects_for_every_allowed_adapter(self) -> None:
        for adapter in self.adapters:
            with self.subTest(adapter=adapter):
                self.assertIn(adapter, ADAPTERS, f"no projector registered for {adapter!r}")
                with tempfile.TemporaryDirectory() as tmp:
                    out = Path(tmp) / "out"
                    ADAPTERS[adapter](ARCHITECT_PACK, self.contract, out)
                    hits = list(out.rglob(f"{AGENT_NAME}*"))
                    self.assertTrue(
                        hits,
                        f"{adapter}: design-reviewer agent did not project under {out}",
                    )
                    self.assertTrue(
                        any("agents" in h.parts for h in hits),
                        f"{adapter}: design-reviewer projected but not under an agents/ route: {hits}",
                    )
                    if adapter == "cursor":
                        # cursor encodes the read-only contract as a `readonly`
                        # frontmatter flag (it drops the source `tools:` allowlist
                        # and derives the flag for a non-mutating agent). Assert it
                        # survives projection so the read-only guarantee holds at
                        # the one target that represents it as a flag rather than a
                        # tools list — the design-reviewer flags, never rewrites.
                        agent_hit = next(h for h in hits if "agents" in h.parts)
                        self.assertIn(
                            "readonly",
                            agent_hit.read_text(encoding="utf-8"),
                            "cursor: design-reviewer must project with the readonly flag",
                        )

    def test_gate_script_file_safety_mirror_matches_its_source_of_truth(self) -> None:
        """`check_document_architecture.py`'s vendored sibling must not drift.

        `packages/agentbundle/agentbundle/build/self_host.py:118-150` declares
        `packs/core/.apm/skills/close-work/scripts/file_safety.py` as the source
        of both the `_data/` and `catalogue_tooling` copies, so that file — not
        the generated `catalogue_tooling` module — is this mirror's source of
        truth. `make build-self` writes no destination under `packs/`, so
        nothing regenerates this copy; this assertion is the only thing
        keeping it from drifting silently.
        """
        mirror = ARCHITECT_PACK / ".apm" / "skills" / "architect-design" / "scripts" / "file_safety.py"
        canonical = (
            REPO_ROOT / "packs" / "core" / ".apm" / "skills" / "close-work" / "scripts" / "file_safety.py"
        )
        self.assertEqual(mirror.read_bytes(), canonical.read_bytes())
