"""Adapter registry — keyed by contract adapter name."""

from __future__ import annotations

import warnings
from pathlib import Path
from types import ModuleType
from typing import Callable, Mapping

from agentbundle.build.adapters import (
    antigravity,
    claude_code,
    codex,
    copilot,
    cursor,
    gemini,
    kiro,
    kiro_cli,
    kiro_ide,
)


def _kiro_alias_project(
    pack_path: Path,
    contract: dict,
    output_root: Path,
    *,
    preserve_existing_metadata: bool = False,
) -> None:
    """Deprecated alias: `kiro` → `kiro-ide`. Emits a build-time warning."""
    warnings.warn(
        "kiro: deprecated alias for kiro-ide; update allowed-adapters in pack.toml",
        DeprecationWarning,
        stacklevel=2,
    )
    kiro_ide.project(
        pack_path,
        contract,
        output_root,
        preserve_existing_metadata=preserve_existing_metadata,
    )


# Original callable registry (hyphenated contract names) — preserved for
# F-build's recipe runner which keys recipes by contract names.
ADAPTERS: dict[str, Callable] = {
    "claude-code": claude_code.project,
    "kiro-ide": kiro_ide.project,
    "kiro-cli": kiro_cli.project,
    "kiro": _kiro_alias_project,  # deprecated alias → kiro-ide
    "copilot": copilot.project,
    "cursor": cursor.project,
    "codex": codex.project,
    "gemini": gemini.project,
    "antigravity": antigravity.project,
}

# Module-keyed registry — the surface the build CLI requires.
# Keys are the Python module names (`claude_code`, etc.) which is what the
# CLI's `list-targets` and the AC's test reference. Values are the adapter
# modules themselves so callers can introspect any future per-adapter
# attribute the sibling spec pins onto `AdapterModule`.
registry: Mapping[str, ModuleType] = {
    "claude_code": claude_code,
    "kiro_ide": kiro_ide,
    "kiro_cli": kiro_cli,
    "kiro": kiro,  # legacy module; use kiro_ide for new code
    "copilot": copilot,
    "cursor": cursor,
    "codex": codex,
    "gemini": gemini,
    "antigravity": antigravity,
}
