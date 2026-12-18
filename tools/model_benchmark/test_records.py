"""Tests for records and the comparability key (core spec AC31)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import records  # noqa: E402

KEY_INPUTS = {
    "task_digests": {"t1": "a" * 64},
    "arm_digests": {"bare": "b" * 64},
    "configs": [{"id": "c1", "model": "m"}],
    "env": {"claude-code": ["PATH"]},
    "cli_versions": {"claude-code": "2.1.345"},
    "probe_digests": {"claude-code": "c" * 64},
    "verifier_image": "python@sha256:abc",
    "code_digest": "d" * 64,
    "escalation_clause": "clause",
    "seed": 1,
    "trials": 3,
    "max_retries": 2,
    "home": "benchmark",
    "prices": {},
    "host": {"os": "Darwin 25", "python": "3.15", "git": "2.56"},
}


def test_key_is_identical_for_identical_inputs() -> None:
    assert records.comparability_key(KEY_INPUTS) == records.comparability_key(dict(KEY_INPUTS))


@pytest.mark.parametrize("field", sorted(KEY_INPUTS))
def test_key_changes_when_any_input_changes(field: str) -> None:
    changed = dict(KEY_INPUTS)
    changed[field] = {"changed": True}
    assert records.comparability_key(changed) != records.comparability_key(KEY_INPUTS)


def test_append_and_read_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "trials.jsonl"
    records.append(
        path, {"kind": "attempt", "config_id": "c", "task_id": "t", "trial": 0, "outcome": "pass"}
    )
    assert records.read(path)[0]["outcome"] == "pass"


def test_torn_final_line_is_ignored_and_dropped(tmp_path: Path) -> None:
    path = tmp_path / "trials.jsonl"
    records.append(
        path, {"kind": "attempt", "config_id": "c", "task_id": "t", "trial": 0, "outcome": "pass"}
    )
    with Path(path).open("a", encoding="utf-8") as handle:
        handle.write('{"kind": "attem')
    assert len(records.read(path)) == 1
    records.append(
        path, {"kind": "attempt", "config_id": "c", "task_id": "t", "trial": 1, "outcome": "fail"}
    )
    assert [r["trial"] for r in records.read(path)] == [0, 1]


def test_corrupt_middle_line_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "trials.jsonl"
    path.write_text('not json\n{"schema_version": "1.0"}\n', encoding="utf-8")
    with pytest.raises(records.RecordError):
        records.read(path)


def test_unknown_major_version_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "trials.jsonl"
    path.write_text('{"schema_version": "2.0"}\n', encoding="utf-8")
    with pytest.raises(records.RecordError):
        records.read(path)


def test_outcome_validity_classes() -> None:
    assert records.is_valid("canary_hit")
    assert not records.is_valid("quota_stop")
    with pytest.raises(records.RecordError):
        records.is_valid("mystery")


def test_token_total_counts_the_four_budget_fields() -> None:
    record = {
        "tokens": {"input": 1, "cached_input": 2, "cache_write": 3, "output": 4, "reasoning": 100}
    }
    assert records.token_total(record) == 10
