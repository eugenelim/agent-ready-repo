"""Trial records, the run manifest, and the comparability key.

This module is the single writer and reader of ``trials.jsonl`` and
``manifest.json``. The README's "Trial record" and "Comparability key"
sections own the field set and the key inputs.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"
VALID_OUTCOMES = frozenset({
    "pass",
    "fail",
    "timeout",
    "canary_hit",
    "tamper",
    "resource_exceeded",
})
INVALID_OUTCOMES = frozenset({"infra_error", "isolation_breach", "quota_stop"})
TOKEN_FIELDS = ("input", "cached_input", "cache_write", "output")


class RecordError(ValueError):
    """A record file or key input that this version cannot accept."""


def canonical_json(value: Any) -> str:
    """Serialise with sorted keys and no insignificant whitespace."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def comparability_key(inputs: Mapping[str, Any]) -> str:
    """Return the SHA-256 of the canonical key-input object."""
    return hashlib.sha256(canonical_json(dict(inputs)).encode()).hexdigest()


def is_valid(outcome: str) -> bool:
    """Return whether an outcome class counts toward scores."""
    if outcome in VALID_OUTCOMES:
        return True
    if outcome in INVALID_OUTCOMES:
        return False
    raise RecordError(f"unknown outcome class: {outcome}")


def append(path: Path, record: Mapping[str, Any]) -> None:
    """Append one record and make it durable before returning."""
    line = canonical_json({"schema_version": SCHEMA_VERSION, **record}) + "\n"
    with Path(path).open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def read(path: Path) -> list[dict[str, Any]]:
    """Read every record, ignoring only a torn final line with no newline."""
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    torn_tail = not text.endswith("\n")
    records: list[dict[str, Any]] = []
    for index, line in enumerate(lines):
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            if torn_tail and index == len(lines) - 1:
                break
            raise RecordError(f"{path}: unparseable record on line {index + 1}") from None
        major = str(record.get("schema_version", "")).split(".")[0]
        if major != SCHEMA_VERSION.split(".")[0]:
            raise RecordError(
                f"{path}: unsupported schema_version {record.get('schema_version')!r}"
            )
        records.append(record)
    if torn_tail and lines[-1]:
        _truncate_torn_tail(path, len(text.encode()) - len(lines[-1].encode()))
    return records


def _truncate_torn_tail(path: Path, keep_bytes: int) -> None:
    """Drop a torn final line so the next append starts on a fresh line."""
    with Path(path).open("r+b") as handle:
        handle.truncate(keep_bytes)


def token_total(record: Mapping[str, Any]) -> int:
    """Sum the README's budget token fields for one record."""
    tokens = record.get("tokens") or {}
    return sum(int(tokens.get(field) or 0) for field in TOKEN_FIELDS)


def trial_cells(
    records: Iterable[Mapping[str, Any]],
) -> dict[tuple[str, str, int], list[Mapping[str, Any]]]:
    """Group attempt records by trial cell (config, task, trial), in order."""
    cells: dict[tuple[str, str, int], list[Mapping[str, Any]]] = {}
    for record in records:
        if record.get("kind") != "attempt":
            continue
        cell = (record["config_id"], record["task_id"], int(record["trial"]))
        cells.setdefault(cell, []).append(record)
    return cells


def write_manifest(path: Path, manifest: Mapping[str, Any]) -> None:
    """Write the manifest atomically."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        canonical_json({"schema_version": SCHEMA_VERSION, **manifest}) + "\n", encoding="utf-8"
    )
    Path(tmp).replace(path)


def read_manifest(path: Path) -> dict[str, Any]:
    """Read the manifest, or return an empty mapping when absent."""
    if not path.exists():
        return {}
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data
