"""Shared content checks and trusted runtime discovery for Jira delivery entry points."""

from __future__ import annotations

import importlib.metadata
import re
from pathlib import Path
from typing import Any

_SENSITIVE_KEY = re.compile(
    r"(?i)(?:authorization|cookie|set-cookie|password|passwd|pwd|secret|"
    r"client[_-]?secret|private[_-]?key|(?:api|access|refresh)[_-]?(?:key|token)|token)"
)
_SENSITIVE_TEXT = re.compile(
    r"(?i)\b(?:password|passwd|pwd|secret|client[_ -]?secret|private[_ -]?key|api[_ -]?key|"
    r"access[_ -]?token|refresh[_ -]?token|token|cookie|set-cookie|authorization)\s*[:=]\s*\S+"
    r"|\b(?:bearer|basic)\s+[a-z0-9+/_.=-]{8,}"
    r"|-----BEGIN (?:[A-Z0-9 ]*PRIVATE KEY|OPENSSH PRIVATE KEY)-----"
    r"|\b[^\s@]+@[^\s@]+\.[^\s@]+\b"
    r"|\b(?:ignore (?:all |any )?(?:previous|prior) instructions|mark this ready|"
    r"dispatch this|change the rules|write the raw payload)\b"
)


def reject_sensitive(value: object) -> None:
    """Refuse restricted nested values before persistence, preview or rendering."""
    pending: list[Any] = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            for key, child in item.items():
                if not isinstance(key, str) or _SENSITIVE_KEY.fullmatch(key):
                    raise ValueError("restricted content")
                pending.append(child)
        elif isinstance(item, (list, tuple)):
            pending.extend(item)
        elif isinstance(item, str) and (
            _SENSITIVE_TEXT.search(item) or not item.replace("\n", " ").isprintable()
        ):
            raise ValueError("restricted content")


def trusted_core_runtime(repository: Path) -> Path:
    """Resolve the trusted installation without loading code from the target checkout."""
    root = repository.resolve(strict=True)
    sibling = Path(__file__).resolve().parents[2] / "work-intake/scripts/refresh.py"
    candidates = [sibling]
    for folder in [
        Path.home() / ".agents/skills",
        Path.home() / ".codex/skills",
        Path.home() / ".claude/skills",
    ]:
        candidates.append(folder / "work-intake/scripts/refresh.py")
    try:
        distribution = importlib.metadata.distribution("agentbundle")
        candidates.append(
            Path(str(distribution.locate_file("agentbundle/_data/work_intake_refresh.py")))
        )
    except importlib.metadata.PackageNotFoundError:
        pass
    for path in candidates:
        if not path.is_file() or path.resolve(strict=True) != path:
            continue
        # A fixed sibling is part of this executing skill installation. Other
        # candidates must be installed independently of the selected checkout.
        if path != sibling and path.is_relative_to(root):
            continue
        return path
    raise ValueError("install the trusted core work-intake runtime")
