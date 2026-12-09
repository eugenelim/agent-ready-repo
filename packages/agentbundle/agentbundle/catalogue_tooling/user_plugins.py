"""Build the portable plugin recipe for every eligible user-scope pack."""

from __future__ import annotations

import argparse
from pathlib import Path

from agentbundle.build.main import (
    _read_agent_plugin_pack_metadata,
    discover_packs,
    load_recipe,
    run_recipe,
)
from agentbundle.commands.validate import _allowed_scopes


def main() -> None:
    """Stage all selected packages or report an incomplete export."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packs_dir", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--exclude", action="append", default=[])
    args = parser.parse_args()
    packs = [
        pack
        for pack in discover_packs(args.packs_dir, diagnostic_route="agent-plugin")
        if pack.name not in args.exclude
        and "user" in _allowed_scopes(_read_agent_plugin_pack_metadata(pack))
    ]
    run_recipe(
        load_recipe("per-pack-agent-plugin"), packs, args.output,
        {"adapter": {}}, aggregate_scope="catalogue",
    )
    packages = args.output / "agent-plugins"
    if {pack.name for pack in packs} != {path.name for path in packages.iterdir()}:
        raise ValueError("portable build omitted a marketplace pack")


if __name__ == "__main__":
    main()
