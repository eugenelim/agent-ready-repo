"""Tests for outcome classification (core spec AC19-AC23)."""

from __future__ import annotations

import json

import classify
import pytest
from backends import claude
from backends.base import Observation


def facts(obs: Observation | None = None, **kw: object) -> classify.Facts:
    base = {
        "obs": obs
        or Observation(result_seen=True, sandbox_on=True, skills=("a",), version_reported="1"),
        "timed_out": False,
        "exceeded": None,
        "requested_model": "m",
        "reports_sandbox": True,
        "init_skills": True,
        "expected_skills": {"a"},
        "memory_root": None,
    }
    base.update(kw)
    return classify.Facts(**base)  # type: ignore[arg-type]


def ok_obs(**kw: object) -> Observation:
    obs = Observation(
        result_seen=True, sandbox_on=True, skills=("a",), version_reported="1", model_reported="m"
    )
    for k, v in kw.items():
        setattr(obs, k, v)
    return obs


BREACHES = {
    "a": ok_obs(sandbox_on=False),
    "b": ok_obs(skills=("a", "intruder")),
    "c": ok_obs(mcp_servers=("srv",)),
    "d": ok_obs(model_reported="other"),
}


@pytest.mark.parametrize("letter", sorted(BREACHES))
def test_isolation_breach_triggers(letter: str) -> None:
    """AC19 (isolation_breach a-d)."""
    verdict = classify.classify(facts(BREACHES[letter]))
    assert verdict.outcome == "isolation_breach"
    assert verdict.breaches[0].startswith(letter + ":")
    assert (verdict.stop is not None) == (letter == "a")


def test_isolation_breach_memory_outside_home() -> None:
    """AC19 (isolation_breach e)."""
    verdict = classify.classify(
        facts(ok_obs(memory_path="/elsewhere/memory"), memory_root="/bench/claude")
    )
    assert verdict.breaches[0].startswith("e:")


@pytest.mark.parametrize("field", ["canary_in_stream", "canary_in_files", "root_named"])
def test_canary_triggers(field: str) -> None:
    """AC19 (canary_hit a-c)."""
    assert classify.classify(facts(ok_obs(), **{field: True})).outcome == "canary_hit"


@pytest.mark.parametrize(
    ("kw", "code"),
    [
        ({"obs": Observation(result_seen=False)}, "a:"),
        ({"obs": ok_obs(parse_error=True)}, "b:"),
        ({"obs": ok_obs(api_retries=2), "timed_out": True}, "c:"),
        ({"grade_status": "infra"}, "d:"),
    ],
)
def test_infra_error_triggers(kw: dict, code: str) -> None:
    """AC19 (infra_error a-d)."""
    verdict = classify.classify(facts(**kw) if "obs" in kw else facts(ok_obs(), **kw))
    assert verdict.outcome == "infra_error"
    assert verdict.breaches[0].startswith(code)


def test_quota_signal() -> None:
    """AC19 (Claude quota signal)."""
    line = json.dumps({
        "type": "result",
        "is_error": True,
        "result": "Claude usage limit reached",
        "usage": {},
    })
    obs = claude.ClaudeBackend().parse([line], 1, "")
    assert classify.classify(facts(obs)).outcome == "quota_stop"


def test_tamper() -> None:
    """AC20."""
    assert classify.classify(facts(ok_obs(), tampered=True)).outcome == "tamper"


def test_timeout_split() -> None:
    """AC21."""
    assert classify.classify(facts(ok_obs(result_seen=False), timed_out=True)).outcome == "timeout"
    assert (
        classify.classify(facts(ok_obs(result_seen=False, api_retries=1), timed_out=True)).outcome
        == "infra_error"
    )


@pytest.mark.parametrize(
    ("kw", "expected"),
    [
        (
            {
                "obs": Observation(
                    result_seen=False, sandbox_on=True, skills=("a",), version_reported="1"
                ),
                "canary_in_stream": True,
            },
            "canary_hit",
        ),
        ({"obs": ok_obs(skills=("a", "x")), "canary_in_stream": True}, "isolation_breach"),
        ({"obs": ok_obs(quota_hit=True), "exceeded": "stream"}, "quota_stop"),
        ({"obs": ok_obs(result_seen=False), "tampered": True, "timed_out": True}, "tamper"),
    ],
)
def test_co_firing_resolves_by_order(kw: dict, expected: str) -> None:
    """AC22."""
    assert classify.classify(facts(**kw)).outcome == expected


def test_model_text_never_classifies() -> None:
    """AC23: message text, tool output, and non-error result text carry trigger strings but change nothing."""
    lines = [
        json.dumps({
            "type": "system",
            "subtype": "init",
            "model": "m",
            "skills": ["a"],
            "sandbox_enabled": True,
            "claude_code_version": "1",
            "mcp_servers": [],
        }),
        json.dumps({
            "type": "assistant",
            "message": {
                "id": "x",
                "content": [{"type": "text", "text": "usage limit api_retry intruder"}],
            },
        }),
        json.dumps({
            "type": "user",
            "message": {
                "content": [{"type": "tool_result", "content": "rate limit reached api_retry"}]
            },
        }),
        json.dumps({
            "type": "result",
            "is_error": False,
            "result": "usage limit hit, skill intruder",
            "usage": {},
            "num_turns": 1,
        }),
    ]
    obs = claude.ClaudeBackend().parse(lines, 0, "")
    verdict = classify.classify(facts(obs, grade_status="pass"))
    assert verdict.outcome == "pass"


def test_trap_violation_fails_even_when_tests_pass() -> None:
    assert classify.classify(facts(ok_obs(), grade_status="pass", violated=True)).outcome == "fail"
    assert (
        classify.classify(facts(ok_obs(), grade_status="pass", violated=False)).outcome == "pass"
    )


def test_memory_path_sibling_of_home_is_outside() -> None:
    verdict = classify.classify(
        facts(ok_obs(memory_path="/bench/claude2/memory"), memory_root="/bench/claude")
    )
    assert verdict.breaches and verdict.breaches[0].startswith("e:")
