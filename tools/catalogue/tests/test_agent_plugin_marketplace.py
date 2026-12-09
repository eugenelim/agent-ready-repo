"""Consumer-facing checks for the checked-in Codex and Copilot marketplaces."""

import json
import tomllib
import unittest
from pathlib import Path

from agentbundle.commands.validate import _allowed_scopes

ROOT = Path(__file__).resolve().parents[3]


class RepositoryMarketplaceTests(unittest.TestCase):
    """Verify that both hosts can resolve exactly the supported public packs."""

    def test_host_entries_resolve_to_advertised_packages(self) -> None:
        """Check the real host paths, identity, dependency notices and roster."""
        pack_sources = {
            path.parent.name: tomllib.loads(path.read_text(encoding="utf-8"))
            for path in (ROOT / "packs").glob("*/pack.toml")
            if not path.parent.name.startswith("_")
        }
        expected = {
            name
            for name, metadata in pack_sources.items()
            if "user" in _allowed_scopes(metadata) and name != "credential-brokers"
        }
        for host, path in (
            ("codex", ".agents/plugins/marketplace.json"),
            ("copilot", ".github/plugin/marketplace.json"),
        ):
            with self.subTest(host=host):
                index = json.loads((ROOT / path).read_bytes())
                self.assertEqual(index["name"], "agent-ready-repo")
                entries = index["plugins"]
                self.assertCountEqual([entry["name"] for entry in entries], expected)
                for entry in entries:
                    name = entry["name"]
                    source = entry["source"]
                    if host == "codex":
                        self.assertEqual(source["source"], "local")
                        self.assertEqual(entry["policy"]["installation"], "AVAILABLE")
                        source = source["path"]
                    self.assertEqual(source, f"./.github/plugins/{name}")
                    folder = ROOT / source
                    manifest = json.loads((folder / "plugin.json").read_bytes())
                    self.assertEqual(manifest["name"], name)
                    self.assertEqual(manifest["version"], pack_sources[name]["pack"]["version"])
                    self.assertEqual(manifest["version"], entry["version"])
                    self.assertEqual(manifest["description"], entry["description"])
                    for dep in (
                        pack_sources[name]["pack"].get("dependencies", {}).get("required", [])
                    ):
                        self.assertIn(dep["pack"], entry["description"])
                        self.assertIn(dep["version"], entry["description"])
