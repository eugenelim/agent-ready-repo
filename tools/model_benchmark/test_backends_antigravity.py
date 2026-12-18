"""Tests for the Antigravity adapter (Antigravity spec AC1-AC6; AC7 runner half in test_attempt.py; AC8 in test_arms.py). Streams are synthetic."""

from __future__ import annotations

import json
import re
from pathlib import Path

import classify
import pytest
from backends import antigravity, base

HERE = Path(__file__).resolve().parent
README = (HERE / "README.md").read_text(encoding="utf-8")
FORBIDDEN = ["SSH_AUTH_SOCK", "GH_TOKEN", "GITHUB_TOKEN", "AWS_ACCESS_KEY_ID", "ANTHROPIC_API_KEY",
             "OPENAI_API_KEY", "GEMINI_API_KEY", "DOCKER_HOST"]  # fmt: skip


def block() -> dict:
    section = README.split("### Antigravity CLI", 1)[1]
    return json.loads(re.search(r"```json\n(.*?)\n```", section, re.S).group(1))


def attempt(tmp_path: Path, home_mode: str = "benchmark") -> base.Attempt:
    roots = base.Roots(tmp_path / "h", tmp_path / "t", tmp_path / "r", tmp_path / "p")
    return base.Attempt(
        "a1", tmp_path / "att", "/bin/agy", "gemini-x", "Fix it.", roots, ("AGENTS.md",), home_mode
    )


@pytest.mark.parametrize("home_mode", ["benchmark", "inherit"])
def test_invocation_equals_readme_block(tmp_path: Path, home_mode: str) -> None:
    """AC1."""
    a = attempt(tmp_path, home_mode)
    parent = {"PATH": "/bin", "HOME": "/home/u", "SECRET": "x"}
    inv = antigravity.AntigravityBackend().build(a, parent)
    b = block()
    settings_json = json.dumps(b["settings"], sort_keys=True, separators=(",", ":"))
    home = str(antigravity.AGY_HOME) if home_mode == "benchmark" else "/home/u"
    values = {
        "cli": a.cli,
        "instruction": a.instruction,
        "model": a.model,
        "settings_json": settings_json,
        "agy_home": home,
        "tmp": str(a.tmp),
        "attempt_id": a.attempt_id,
        "attempt_dir": str(a.attempt_dir),
    }
    sub = lambda v: re.sub(r"\{(\w+)\}", lambda m: values[m.group(1)], v)  # noqa: E731
    assert inv.argv == [sub(x) for x in b["argv"]]
    expected = {k: parent[k] for k in b["env_allowlist"] if k in parent}
    expected.update({k: sub(v) for k, v in b["env_set"].items()})
    assert inv.env == expected


@pytest.mark.parametrize("name", FORBIDDEN)
def test_forbidden_env(tmp_path: Path, name: str) -> None:
    """AC2."""
    assert (
        name
        not in antigravity
        .AntigravityBackend()
        .build(attempt(tmp_path), {"PATH": "/b", name: "s"})
        .env
    )


def stream(model: str = "gemini-x", status: str = "success", error: str = "") -> list[str]:
    return [
        json.dumps({
            "type": "init",
            "model": model,
            "tools": ["shell"],
            "permission_mode": "accept-edits",
        }),
        json.dumps({"type": "step_update", "tool": "shell", "tool_output": "M1 1"}),
        json.dumps({
            "type": "result",
            "status": status,
            "num_turns": 3,
            "error": error,
            "usage": {
                "input_tokens": 900,
                "cache_read_tokens": 400,
                "output_tokens": 60,
                "thinking_tokens": 40,
            },
        }),
    ]


def test_stream_mapping() -> None:
    """AC3."""
    obs = antigravity.AntigravityBackend().parse(stream(), 0, "")
    assert obs.model_reported == "gemini-x"
    assert obs.tokens == {"input": 500, "cached_input": 400, "cache_write": 0, "output": 100}
    assert obs.turns == 3 and obs.tool_outputs == ["M1 1"]


def test_model_mismatch_is_breach() -> None:
    """AC4."""
    obs = antigravity.AntigravityBackend().parse(stream(model="other"), 0, "")
    facts = classify.Facts(obs=obs, timed_out=False, exceeded=None, requested_model="gemini-x", reports_sandbox=False,
                           init_skills=False, expected_skills=None, memory_root=None)  # fmt: skip
    assert classify.classify(facts).outcome == "isolation_breach"


def test_no_result_is_no_result() -> None:
    """AC5."""
    assert not antigravity.AntigravityBackend().parse(stream()[:2], 0, "").result_seen


def test_quota_signal() -> None:
    """AC6."""
    obs = antigravity.AntigravityBackend().parse(
        stream(status="error", error="quota exceeded"), 1, ""
    )
    assert obs.quota_hit


def test_role_tokens_are_main_only() -> None:
    """AC52 (Antigravity)."""
    obs = antigravity.AntigravityBackend().parse(stream(), 0, "")
    assert obs.role_tokens == {
        "main": {"input": 500, "cache_write": 0, "cache_read": 400, "output": 100, "messages": 3}
    }


def test_stop_reason_is_null() -> None:
    """AC66: Antigravity reports a status, not a result subtype."""
    obs = antigravity.AntigravityBackend().parse(stream(), 0, "")
    assert obs.stop_reason is None and obs.budget_capped is False
