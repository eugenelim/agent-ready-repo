"""Tests for the Codex adapter (Codex spec AC1-AC5; AC6-AC8 runner halves live in test_attempt.py)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from backends import base, codex

HERE = Path(__file__).resolve().parent
README = (HERE / "README.md").read_text(encoding="utf-8")
FORBIDDEN = ["SSH_AUTH_SOCK", "GH_TOKEN", "GITHUB_TOKEN", "AWS_ACCESS_KEY_ID", "ANTHROPIC_API_KEY",
             "OPENAI_API_KEY", "GEMINI_API_KEY", "DOCKER_HOST"]  # fmt: skip


def block() -> dict:
    section = README.split("### Codex CLI", 1)[1]
    return json.loads(re.search(r"```json\n(.*?)\n```", section, re.S).group(1))


def attempt(
    tmp_path: Path, home_mode: str = "benchmark", effort: str | None = None
) -> base.Attempt:
    roots = base.Roots(tmp_path / "h", tmp_path / "t", tmp_path / "r", tmp_path / "p")
    return base.Attempt("a1", tmp_path / "att", "/bin/codex", "gpt-x", "Fix it.", roots, ("AGENTS.md",),
                        home_mode, effort)  # fmt: skip


def sub(value: str, values: dict[str, str]) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: values[m.group(1)], value)


@pytest.mark.parametrize("home_mode", ["benchmark", "inherit"])
def test_invocation_equals_readme_block(tmp_path: Path, home_mode: str) -> None:
    """AC1."""
    a = attempt(tmp_path, home_mode)
    parent = {"PATH": "/bin", "LANG": "C", "HOME": "/home/u", "SECRET": "x"}
    inv = codex.CodexBackend().build(a, parent)
    home = (
        str(codex.CODEX_HOME) if home_mode == "benchmark" else str(Path("~/.codex").expanduser())
    )
    values = {
        "cli": a.cli,
        "workspace": str(a.workspace),
        "model": a.model,
        "instruction": a.instruction,
        "attempt_dir": str(a.attempt_dir),
        "codex_home": home,
        "tmp": str(a.tmp),
        "attempt_id": a.attempt_id,
    }
    b = block()
    assert inv.argv == [sub(x, values) for x in b["argv"]]
    expected = {k: parent[k] for k in b["env_allowlist"] if k in parent}
    expected.update({k: sub(v, values) for k, v in b["env_set"].items()})
    assert inv.env == expected


def test_effort_flag(tmp_path: Path) -> None:
    inv = codex.CodexBackend().build(attempt(tmp_path, effort="high"), {"PATH": "/bin"})
    assert inv.argv[-3:-1] == ["-c", 'model_reasoning_effort="high"']


@pytest.mark.parametrize("name", FORBIDDEN)
def test_home_and_forbidden_env(tmp_path: Path, name: str) -> None:
    """AC2."""
    a = attempt(tmp_path)
    inv = codex.CodexBackend().build(a, {"PATH": "/bin", "HOME": "/home/u", name: "s"})
    assert name not in inv.env
    assert inv.env["HOME"] == str(a.attempt_dir / "home")


def turn(inp: int, cached: int, out: int, reasoning: int) -> str:
    return json.dumps({
        "type": "turn.completed",
        "usage": {
            "input_tokens": inp,
            "cached_input_tokens": cached,
            "cache_write_input_tokens": 0,
            "output_tokens": out,
            "reasoning_output_tokens": reasoning,
        },
    })


def test_two_turn_token_mapping() -> None:
    """AC3."""
    lines = [
        json.dumps({"type": "thread.started"}),
        json.dumps({
            "type": "item.completed",
            "item": {"type": "command_execution", "aggregated_output": "ok", "exit_code": 0},
        }),
        json.dumps({"type": "item.completed", "item": {"type": "file_change"}}),
        turn(1000, 600, 50, 20),
        turn(500, 100, 30, 10),
    ]
    obs = codex.CodexBackend().parse(lines, 0, "")
    assert obs.tokens == {"input": 800, "cached_input": 700, "cache_write": 0, "output": 80}
    assert obs.turns == 2 and obs.tool_calls == 2 and obs.model_reported is None


def test_recorded_stream_parses() -> None:
    lines = (HERE / "fixtures" / "codex-probe-p5.jsonl").read_text(encoding="utf-8").splitlines()
    obs = codex.CodexBackend().parse(lines, 0, "")
    assert obs.result_seen and obs.turns == 1 and obs.tokens["input"] > 0


def test_no_turn_completed_is_no_result() -> None:
    """AC4 (the classifier maps no result to infra_error)."""
    obs = codex.CodexBackend().parse([json.dumps({"type": "thread.started"})], 1, "")
    assert not obs.result_seen


def test_quota_signal() -> None:
    """AC5."""
    obs = codex.CodexBackend().parse(
        [json.dumps({"type": "turn.failed", "error": {"message": "You've hit your usage limit"}})],
        1,
        "",
    )
    assert obs.quota_hit


def test_agent_text_is_not_quota() -> None:
    line = json.dumps({
        "type": "item.completed",
        "item": {"type": "agent_message", "text": "usage limit reached"},
    })
    assert not codex.CodexBackend().parse([line], 0, "").quota_hit


def test_version_parse() -> None:
    assert codex.CodexBackend().parse_version("codex-cli 0.178.0\n") == "0.178.0"


def test_run_metrics_for_codex() -> None:
    """AC52 (Codex reports main only; multi-tool and review rounds are unknown)."""
    obs = codex.CodexBackend().parse([turn(100, 40, 5, 0)], 0, "")
    assert obs.assistant_turns == 1 and obs.multi_tool_turns is None and obs.review_rounds is None
    assert obs.role_tokens == {
        "main": {"input": 60, "cache_write": 0, "cache_read": 40, "output": 5, "messages": 1}
    }


def test_stop_reason_is_null() -> None:
    """AC66: Codex reports no result subtype."""
    lines = (HERE / "fixtures" / "codex-probe-p5.jsonl").read_text(encoding="utf-8").splitlines()
    obs = codex.CodexBackend().parse(lines, 0, "")
    assert obs.stop_reason is None and obs.budget_capped is False
