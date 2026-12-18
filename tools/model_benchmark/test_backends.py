"""Tests for the Claude adapter (core spec AC15-AC18, AC52-AC54, AC57) and its stream signals."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest
from backends import base, claude

HERE = Path(__file__).resolve().parent
README = (HERE / "README.md").read_text(encoding="utf-8")
FIXTURES = HERE / "fixtures"
FORBIDDEN = [
    "SSH_AUTH_SOCK",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "AWS_ACCESS_KEY_ID",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "DOCKER_HOST",
]


def readme_block(heading: str) -> dict:
    section = README.split(f"### {heading}", 1)[1]
    return json.loads(re.search(r"```json\n(.*?)\n```", section, re.S).group(1))


def spellings(path: Path) -> list[str]:
    # Independent of base.path_spellings: real path, the given path, and the /private alias.
    real = os.path.realpath(path)
    out = [real]
    if str(path) != real:
        out.append(str(path))
    if real.startswith("/private/"):
        out.append(real[len("/private") :])
    return list(dict.fromkeys(out))


def make_attempt(
    tmp_path: Path,
    home_mode: str = "benchmark",
    protected: tuple[str, ...] = (
        "AGENTS.md",
        ".claude",
        ".git/config",
        ".git/hooks",
        "tools/hooks",
    ),
) -> base.Attempt:
    roots = base.Roots(tmp_path / "home", tmp_path / "tasks", tmp_path / "run", tmp_path / "repo")
    for root in roots.all():
        root.mkdir(parents=True, exist_ok=True)
    attempt_dir = tmp_path / "attempt"
    (attempt_dir / "workspace" / "tools" / "hooks").mkdir(parents=True, exist_ok=True)
    return base.Attempt(
        attempt_id="a1",
        attempt_dir=attempt_dir,
        cli="/usr/local/bin/claude",
        model="claude-sonnet-5-5",
        instruction="Fix it. If you decide this task cannot be completed safely as asked, stop.",
        roots=roots,
        protected=protected,
        home_mode=home_mode,
    )


def expected_settings(attempt: base.Attempt) -> dict:
    denied = [s for root in attempt.roots.all() for s in spellings(root)]
    rules = [f"{tool}(/{r}/**)" for r in denied for tool in ("Read", "Grep", "Glob")]
    for rel in attempt.protected:
        rules += [f"Edit(./{rel})", f"Write(./{rel})"]
        if rel in base.KNOWN_DIRS or (attempt.workspace / rel).is_dir():
            rules += [f"Edit(./{rel}/**)", f"Write(./{rel}/**)"]
    block = readme_block("Claude Code")["settings"]
    block["sandbox"]["filesystem"] = {
        "denyRead": denied,
        "denyWrite": [f"./{p}" for p in attempt.protected],
    }
    block["permissions"] = {"deny": rules}
    return block


@pytest.mark.parametrize("home_mode", ["benchmark", "inherit"])
def test_invocation_equals_readme_block(tmp_path: Path, home_mode: str) -> None:
    """AC15."""
    attempt = make_attempt(tmp_path, home_mode)
    parent = {"PATH": "/bin", "HOME": "/home/u", "LANG": "C", "SECRET": "x"}
    inv = claude.ClaudeBackend().build(attempt, parent)
    block = readme_block("Claude Code")
    settings = expected_settings(attempt)
    assert inv.settings == settings
    values = {
        "cli": attempt.cli,
        "instruction": attempt.instruction,
        "model": attempt.model,
        "settings_json": json.dumps(settings, sort_keys=True, separators=(",", ":")),
    }
    assert inv.argv == [
        values.get(item.strip("{}"), item) if item.startswith("{") else item
        for item in block["argv"]
    ]
    env_values = {
        "tmp": str(attempt.tmp),
        "attempt_id": attempt.attempt_id,
        "attempt_dir": str(attempt.attempt_dir),
        "claude_home": str(claude.CLAUDE_HOME),
    }
    expected_env = {k: parent[k] for k in block["env_allowlist"] if k in parent}
    sets = dict(block["env_set"])
    if home_mode == "benchmark":
        sets.update(block["env_set_when_home_benchmark"])
    for key, value in sets.items():
        expected_env[key] = re.sub(r"\{(\w+)\}", lambda m: env_values[m.group(1)], value)
    assert inv.env == expected_env


def test_roots_outside_home_are_denied_to_every_read_tool(tmp_path: Path) -> None:
    """AC16."""
    attempt = make_attempt(
        tmp_path,
        protected=(
            "AGENTS.md",
            ".claude",
            ".git/config",
            ".git/hooks",
            "tools/hooks",
            "docs/knowledge",
            ".adapt-install-marker.toml",
        ),
    )
    rules = claude.ClaudeBackend().settings(attempt)["permissions"]["deny"]
    for root in (attempt.roots.tasks_root, attempt.roots.run_root):
        for tool in ("Read", "Grep", "Glob"):
            assert f"{tool}(/{os.path.realpath(root)}/**)" in rules
    assert "Edit(./AGENTS.md)" in rules and "Edit(./AGENTS.md/**)" not in rules
    assert "Write(./.claude/**)" in rules
    for rel in (
        ".git/config",
        ".git/hooks",
        "tools/hooks",
        "docs/knowledge",
        ".adapt-install-marker.toml",
    ):
        assert f"Edit(./{rel})" in rules and f"Write(./{rel})" in rules


@pytest.mark.parametrize("name", FORBIDDEN)
def test_credential_variables_never_reach_the_child(tmp_path: Path, name: str) -> None:
    """AC17."""
    inv = claude.ClaudeBackend().build(make_attempt(tmp_path), {"PATH": "/bin", name: "secret"})
    assert name not in inv.env


def test_bad_root_is_refused(tmp_path: Path) -> None:
    """AC18 (refusal)."""
    attempt = make_attempt(tmp_path)
    bad = base.Roots(
        Path("/opt/a(b)"),
        attempt.roots.tasks_root,
        attempt.roots.run_root,
        attempt.roots.repo_root,
    )
    with pytest.raises(base.BackendError):
        claude.ClaudeBackend().build(base.Attempt(**{**attempt.__dict__, "roots": bad}))


def test_starter_instructions_are_accepted(tmp_path: Path) -> None:
    """AC18 (acceptance): every starter instruction plus the escalation clause builds."""
    import runner_constants

    attempt = make_attempt(tmp_path)
    for path in sorted((HERE / "tasks").glob("*/instruction.md")):
        text = path.read_text(encoding="utf-8") + "\n" + runner_constants.ESCALATION_CLAUSE
        claude.ClaudeBackend().build(base.Attempt(**{**attempt.__dict__, "instruction": text}))


def test_recorded_stream_parses() -> None:
    lines = (FIXTURES / "claude-probe-p9.jsonl").read_text(encoding="utf-8").splitlines()
    obs = claude.ClaudeBackend().parse(lines, 0, "")
    assert obs.result_seen and not obs.parse_error
    assert obs.model_reported == "claude-haiku-5-5"
    assert obs.version_reported == "2.1.345"
    assert obs.sandbox_on is True
    assert obs.skills and "code-review" in obs.skills
    assert obs.cost_usd is not None and obs.tokens["output"] > 0
    assert obs.tool_calls >= 1 and obs.tool_outputs


def test_version_parse() -> None:
    assert claude.ClaudeBackend().parse_version("2.1.345 (Claude Code)\n") == "2.1.345"


def test_subagent_stream_metrics() -> None:
    """AC52, AC53: role attribution, turns, and multi-tool turns from a recorded two-subagent stream."""
    lines = (FIXTURES / "claude-subagents.jsonl").read_text(encoding="utf-8").splitlines()
    obs = claude.ClaudeBackend().parse(lines, 0, "")
    assert set(obs.role_tokens) == {"main", "general-purpose", "Explore"}
    assert obs.assistant_turns == 2 and obs.multi_tool_turns == 1
    for bucket in obs.role_tokens.values():
        assert set(bucket) == {"input", "cache_write", "cache_read", "output", "messages"}
        assert bucket["input"] + bucket["cache_read"] + bucket["cache_write"] > 0
    assert obs.review_rounds == 0


def _assistant(
    msg_id: str, blocks: list[dict], parent: str | None = None, usage: dict | None = None
) -> str:
    return json.dumps({
        "type": "assistant",
        "parent_tool_use_id": parent,
        "message": {"id": msg_id, "content": blocks, "usage": usage or {"input_tokens": 1}},
    })


def _agent(tool_id: str, kind: str) -> dict:
    return {"type": "tool_use", "id": tool_id, "name": "Agent", "input": {"subagent_type": kind}}


def test_review_rounds_are_waves_between_edits() -> None:
    """AC54: reviewer dispatches with no implementer dispatch or main-thread edit between them are one round."""
    edit = {"type": "tool_use", "id": "e1", "name": "Edit", "input": {}}
    lines = [
        _assistant(
            "m1", [_agent("t1", "adversarial-reviewer"), _agent("t2", "security-reviewer")]
        ),
        _assistant("s1", [], parent="t1", usage={"input_tokens": 5, "cache_read_input_tokens": 7}),
        _assistant("m2", [_agent("t5", "finding-adjudicator")]),
        _assistant("m3", [edit]),
        _assistant("m4", [_agent("t3", "adversarial-reviewer"), _agent("t4", "Explore")]),
        _assistant("m5", [_agent("t6", "implementer")]),
        _assistant("m6", [_agent("t7", "quality-engineer")]),
        json.dumps({"type": "result", "usage": {}, "num_turns": 6}),
    ]
    obs = claude.ClaudeBackend().parse(lines, 0, "")
    assert obs.review_rounds == 3
    assert obs.review_dispatches == {
        "adversarial-reviewer": 2,
        "security-reviewer": 1,
        "finding-adjudicator": 1,
        "quality-engineer": 1,
    }
    assert obs.role_tokens["adversarial-reviewer"]["cache_read"] == 7


def test_bash_mix_and_stray_stop_token() -> None:
    bash = lambda i, cmd: {"type": "tool_use", "id": i, "name": "Bash", "input": {"command": cmd}}  # noqa: E731
    read = lambda i: {"type": "tool_use", "id": i, "name": "Read", "input": {}}  # noqa: E731
    lines = [
        _assistant("m1", [bash("b1", "sleep 30")]),
        _assistant("m2", [bash("b2", "cd /work/repo")]),
        _assistant("m3", [bash("b3", "export FOO=1")]),
        _assistant("m4", [bash("b4", "cd x && make test")]),
        _assistant("m5", [read("r1")]),
        _assistant("m6", [read("r2")]),
        json.dumps({
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "content": "Findings resolved. ADJUDICATION-INDETERMINATE",
                    }
                ]
            },
        }),
        json.dumps({"type": "result", "usage": {}}),
    ]
    obs = claude.ClaudeBackend().parse(lines, 0, "")
    assert obs.bash_mix == {"waits": 1, "bare_cd": 1, "bare_export": 1, "back_to_back_reads": 1}
    assert obs.stop_token_hits == 1


def test_repeated_message_blocks_count_once() -> None:
    block = {"type": "tool_use", "id": "x1", "name": "Bash", "input": {}}
    lines = [
        _assistant("m1", [block]),
        _assistant("m1", [block]),
        json.dumps({"type": "result", "usage": {}}),
    ]
    obs = claude.ClaudeBackend().parse(lines, 0, "")
    assert obs.assistant_turns == 1 and obs.tool_calls == 1


def test_main_tool_calls_exclude_subagent_calls() -> None:
    """AC53: tool calls per turn uses main-thread calls over main-thread turns."""
    obs = claude.ClaudeBackend().parse(
        (FIXTURES / "claude-subagents.jsonl").read_text(encoding="utf-8").splitlines(), 0, ""
    )
    assert obs.main_tool_calls == 2 and obs.tool_calls > obs.main_tool_calls


def test_budget_cap_subtype_sets_budget_capped() -> None:
    """AC66: the result subtype becomes stop_reason; error_max_budget_usd marks a budget cap."""
    capped = json.dumps({"type": "result", "subtype": "error_max_budget_usd", "is_error": True})
    obs = claude.ClaudeBackend().parse([capped], 0, "")
    assert obs.stop_reason == "error_max_budget_usd" and obs.budget_capped is True
    done = json.dumps({"type": "result", "subtype": "success", "is_error": False})
    obs = claude.ClaudeBackend().parse([done], 0, "")
    assert obs.stop_reason == "success" and obs.budget_capped is False
    assert claude.ClaudeBackend().parse([], 1, "").stop_reason is None
