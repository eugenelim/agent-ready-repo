"""Build the portable plugin recipe for every eligible user-scope pack."""

from __future__ import annotations

import argparse
from pathlib import Path

from agentbundle.build.main import (
    _load_distribution_route_contract,
    _read_agent_plugin_pack_metadata,
    _resolve_distribution_route,
    _route_operations,
    load_recipe,
    run_recipe,
)
from agentbundle.commands.validate import _allowed_scopes


def main() -> None:
    """Stage all selected packages or report an incomplete export."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packs_dir", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--recipe", required=True)
    parser.add_argument("--exclude", action="append", default=[])
    args = parser.parse_args()
    recipe = load_recipe(args.recipe)
    route = _resolve_distribution_route(recipe, _load_distribution_route_contract())
    packs = [
        pack
        for pack in route.behavior.discover_packs(args.packs_dir, _route_operations())
        if pack.name not in args.exclude
        and "user" in _allowed_scopes(_read_agent_plugin_pack_metadata(pack))
    ]
    run_recipe(
        recipe, packs, args.output,
        {"adapter": {}}, aggregate_scope="catalogue",
    )
    packages = args.output / route.output_subdir
    if {pack.name for pack in packs} != {path.name for path in packages.iterdir()}:
        raise ValueError("portable build omitted a marketplace pack")


if __name__ == "__main__":
    main()
