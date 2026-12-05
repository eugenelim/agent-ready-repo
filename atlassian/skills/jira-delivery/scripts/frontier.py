"""Classify a selected Jira backlog from a bounded, independently verified snapshot."""

from __future__ import annotations

import json
import re
import sys
from typing import Any

MAX_ITEMS = 250
MAX_BYTES = 2 * 1024 * 1024
ISSUE = re.compile(r"[1-9][0-9]{0,31}")


def _identifier(value: object) -> bool:
    """Match a stable Jira issue ID within the selected site."""
    return isinstance(value, str) and ISSUE.fullmatch(value) is not None


def _text(value: object) -> bool:
    """Accept one bounded printable field."""
    return (
        isinstance(value, str)
        and 0 < len(value) <= 512
        and value.isprintable()
        and bool(value.strip())
    )


def frontier(items: object) -> list[dict[str, object]]:
    """Report readiness for one selected site, retaining independent work on bad edges."""
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise ValueError("expected at most 250 items")
    selected: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict) or set(item) != {
            "id",
            "revision",
            "owner",
            "hold",
            "depends_on",
            "accepted_revision",
            "proof",
        }:
            raise ValueError("invalid item fields")
        key = item["id"]
        if not _identifier(key) or key in selected:
            raise ValueError("invalid or duplicate issue ID")
        if not _text(item["revision"]) or not isinstance(item["hold"], bool):
            raise ValueError("invalid revision or hold")
        if any(
            item[k] is not None and not _text(item[k])
            for k in ("owner", "accepted_revision", "proof")
        ):
            raise ValueError("invalid ownership or acceptance field")
        edges = item["depends_on"]
        if (
            not isinstance(edges, list)
            or len(edges) > MAX_ITEMS
            or not all(_identifier(edge) for edge in edges)
        ):
            raise ValueError("invalid prerequisites")
        selected[key] = item

    # A prerequisite edge can be unknown or cyclic in only part of a selection.
    # Memoize the affected chain while leaving the rest available for admission.
    structure: dict[str, str | None] = {}

    def inspect(key: str, stack: set[str]) -> str | None:
        """Locate a structural blocker along the prerequisite chain."""
        if key not in selected:
            return f"unknown prerequisite {key}"
        if key in stack:
            return f"dependency cycle at {key}"
        if key not in structure:
            edges = selected[key]["depends_on"]
            reason = "duplicate prerequisite" if len(set(edges)) != len(edges) else None
            for edge in edges:
                if reason:
                    break
                reason = inspect(edge, stack | {key})
            structure[key] = reason
        return structure[key]

    result = []
    for key, item in selected.items():
        blocker = inspect(key, set())
        state = "ready"
        if blocker or item["hold"]:
            state, blocker = "blocked", blocker or "on hold"
        elif item["accepted_revision"] is not None or item["proof"] is not None:
            if item["accepted_revision"] == item["revision"] and item["proof"]:
                state = "accepted"
            else:
                state, blocker = "blocked", "reconcile stale or incomplete acceptance"
        elif item["owner"]:
            state = "owned"
        else:
            for dependency in item["depends_on"]:
                prerequisite = selected[dependency]
                if (
                    prerequisite["hold"]
                    or not prerequisite["proof"]
                    or prerequisite["revision"] != prerequisite["accepted_revision"]
                ):
                    state, blocker = "blocked", f"verify acceptance of {dependency}"
                    break
        result.append({
            "id": key,
            "state": state,
            "owner": item["owner"],
            "proof": item["proof"],
            "reason": blocker,
        })
    return result


def main() -> int:
    """Read a single-site snapshot as JSON on stdin and emit advisory eligibility."""
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("selection exceeds byte limit")
        result = frontier(json.loads(raw))
    except (ValueError, RecursionError):
        print("Invalid dependency snapshot. Reacquire the selection.", file=sys.stderr)
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
