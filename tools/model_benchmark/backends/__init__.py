"""Backend registry. Each harness is one adapter behind `backends.base.Backend`."""

from __future__ import annotations

from backends.antigravity import AntigravityBackend
from backends.base import Backend
from backends.claude import ClaudeBackend
from backends.codex import CodexBackend

REGISTRY: dict[str, Backend] = {
    "claude-code": ClaudeBackend(),
    "codex": CodexBackend(),
    "antigravity": AntigravityBackend(),
}


def get(name: str) -> Backend:
    """Return the adapter for a backend name."""
    try:
        return REGISTRY[name]
    except KeyError:
        raise ValueError(f"unknown backend {name!r}; known: {sorted(REGISTRY)}") from None
