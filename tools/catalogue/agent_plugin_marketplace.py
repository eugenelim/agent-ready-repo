"""Build both repository marketplace indexes and their shared portable packages.

Set PYTHONPATH=packages/agentbundle:packages/credbroker. Use --output NEW_DIR
to produce a fresh tree ready to copy into the checkout, or --check to compare
a fresh build with all three tracked surfaces, including executable bits.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from agentbundle.catalogue_tooling.file_safety import validate_confined_directory

ROOT = Path(__file__).resolve().parents[2]
PACKAGES = Path(".github/plugins")
CODEX = Path(".agents/plugins/marketplace.json")
COPILOT = Path(".github/plugin/marketplace.json")
MARKETPLACE = "agent-ready-repo"


def generate(destination: Path) -> None:
    """Generate into a new directory so existing outputs survive any refusal."""
    destination.mkdir(exist_ok=False)
    entries = []
    with tempfile.TemporaryDirectory() as scratch:
        build = Path(scratch)
        subprocess.run(
            [
                sys.executable, "-m", "agentbundle.catalogue_tooling.user_plugins",
                str(ROOT / "packs"), str(build), "--recipe", "per-pack-agent-plugin",
                "--exclude", "credential-brokers",
            ],
            check=True,
        )
        packages = build / "agent-plugins"
        for package in sorted(packages.iterdir()):
            manifest = json.loads((package / "plugin.json").read_bytes())
            entries.append({
                "name": manifest["name"],
                "source": "./" + (PACKAGES / package.name).as_posix(),
                "description": manifest["description"],
                "version": manifest["version"],
            })
        (destination / PACKAGES).parent.mkdir(parents=True)
        # Both the build and its package paths were audited by the exporter.
        shutil.copytree(packages, destination / PACKAGES)
    owner = {"name": MARKETPLACE}
    for path, catalogue in (
        (COPILOT, {"name": MARKETPLACE, "owner": owner, "plugins": entries}),
        (
            CODEX,
            {
                "name": MARKETPLACE,
                "plugins": [
                    {
                        **entry,
                        "source": {"source": "local", "path": entry["source"]},
                        "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                        "category": "Productivity",
                    }
                    for entry in entries
                ],
            },
        ),
    ):
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(catalogue, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    """Generate a fresh candidate or compare it against the repository."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.output:
        generate(args.output)
        return 0
    with tempfile.TemporaryDirectory() as scratch:
        candidate = Path(scratch) / "marketplace"
        generate(candidate)
        for path in (PACKAGES, CODEX, COPILOT):
            validate_confined_directory(ROOT, (ROOT / path).parent)
            result = subprocess.run(
                [
                    "git",
                    "-c",
                    "core.fileMode=true",
                    "diff",
                    "--no-index",
                    "--quiet",
                    "--no-ext-diff",
                    "--no-textconv",
                    "--",
                    str(candidate / path),
                    str(ROOT / path),
                ],
                check=False,
            )
            if result.returncode:
                print(f"Marketplace drift or comparison failure in {path}")
                return 1
    print("Repository plugin packages and both marketplace indexes match.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
