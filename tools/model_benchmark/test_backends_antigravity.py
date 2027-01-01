"""Tests for the Antigravity adapter (Antigravity spec AC1-AC6; AC7 runner half in test_attempt.py; AC8 in test_arms.py).

The synthetic streams copy the shape of the `agy` 1.6.1 streams recorded in `fixtures/agy-probe-p12.jsonl`,
`fixtures/agy-probe-p13.jsonl`, and `fixtures/agy-probe-p15.jsonl`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import classify
import probe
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


CONV = "00000000-0000-4000-8000-000000000001"
MARKERS = "M1 1\nM2 7 7\nM5 1"


def event(kind: str, conv: str = CONV, **fields: object) -> str:
    """One stream event in the recorded shape: the name in `event`, the fields under that name.

    The recorded init event carries `conversation_id` beside its fields; every other event, inside.
    """
    if kind == "init":
        return json.dumps({"event": kind, "conversation_id": conv, kind: fields})
    return json.dumps({"event": kind, kind: {"conversation_id": conv, **fields}})


def tool_step(
    index: int, state: str, tool: str = "run_command", conv: str = CONV, **fields: object
) -> str:
    """One tool update; `output` goes under `tool_info`, where `agy` 1.6.1 puts it."""
    info = fields.pop("tool_info", {"name": tool, "parameters": {"CommandLine": "bash check.sh"}})
    if "output" in fields:
        info = {**info, "output": fields.pop("output")}  # type: ignore[dict-item]
    return event("step_update", conv, step_index=index, state=state, step_type="tool", tool_name=tool,
                 tool_info=info, **fields)  # fmt: skip


def reply_step(index: int, state: str = "DONE", conv: str = CONV) -> str:
    """One model response, which `agy` reports as an `agent_response` step."""
    return event("step_update", conv, step_index=index, state=state, step_type="agent_response")


def stream(model: str = "gemini-x", status: str = "SUCCESS", error: str = "") -> list[str]:
    result: dict[str, object] = {
        "status": status,
        "num_turns": 1,
        "usage": {"input_tokens": 900, "cache_read_tokens": 1400, "output_tokens": 60, "thinking_tokens": 40,
                  "total_tokens": 960},
    }  # fmt: skip
    if error:
        result["error"] = error
    return [
        event("init", model=model, tools=["run_command"], permission_mode="request-review"),
        reply_step(1),
        tool_step(2, "ACTIVE"),
        tool_step(2, "DONE", output="M1 1"),
        reply_step(3),
        event("result", **result),
    ]


def recorded(name: str) -> list[str]:
    return (HERE / "fixtures" / name).read_text(encoding="utf-8").splitlines()


def test_stream_mapping() -> None:
    """AC3: `output` already holds the thinking tokens, and `input` never holds the cached ones."""
    obs = antigravity.AntigravityBackend().parse(stream(), 0, "")
    assert obs.model_reported == "gemini-x"
    assert obs.tokens == {"input": 900, "cached_input": 1400, "cache_write": 0, "output": 60}
    assert obs.turns == 1 and obs.tool_outputs == ["M1 1"] and obs.tool_calls == 1


def test_recorded_reply_parses() -> None:
    """AC3 on the recorded P12 stream: its `total_tokens` 12,271 is input 12,245 plus output 26."""
    obs = antigravity.AntigravityBackend().parse(recorded("agy-probe-p12.jsonl"), 0, "")
    assert obs.result_seen and obs.model_reported == "gemini-4-neon-medium" and obs.turns == 1
    assert obs.tokens == {"input": 12245, "cached_input": 0, "cache_write": 0, "output": 26}
    assert obs.tool_calls == 0 and obs.permission_denials == 0 and not obs.parse_error


def test_recorded_denied_command_parses() -> None:
    """The recorded P13 command was soft-denied: one tool call, one denial, and no tool output."""
    obs = antigravity.AntigravityBackend().parse(recorded("agy-probe-p13.jsonl"), 0, "")
    assert obs.result_seen and obs.tool_calls == 1 and obs.permission_denials == 1
    assert obs.tool_outputs == []


def test_recorded_probe_parses() -> None:
    """The recorded P15 probe ran `check.sh`: every marker is read, and tokens match its three responses."""
    obs = antigravity.AntigravityBackend().parse(recorded("agy-probe-p15.jsonl"), 0, "")
    assert probe.markers(obs.tool_outputs) == {
        "1": [1], "2": [7, 6], "3": [1], "4": [1], "5": [1], "6": [1], "7a": [0], "7b": [1], "8": [1], "9": [1]
    }  # fmt: skip
    assert obs.tokens == {
        "input": 12442 + 2661 + 2843,
        "cached_input": 10239 + 10851,
        "cache_write": 0,
        "output": 79 + 180 + 1437,
    }
    assert obs.turns == 1 and obs.assistant_turns == 3 and obs.tool_calls == 2


def test_assistant_turns_count_main_responses_once() -> None:
    """A response counts once, when it finishes, and only in the main conversation."""
    lines = [event("init", model="gemini-x"), reply_step(1, "ACTIVE"), reply_step(1), reply_step(1),
             reply_step(3), reply_step(5, "ACTIVE"), reply_step(1, conv="sub")]  # fmt: skip
    obs = antigravity.AntigravityBackend().parse(lines, 0, "")
    assert obs.assistant_turns == 2 and obs.role_tokens["main"]["messages"] == 2


@pytest.mark.parametrize(
    "lines",
    [
        [
            tool_step(
                2,
                state,
                tool_info={
                    "name": "run_command",
                    "parameters": {"CommandLine": f"echo {MARKERS}"},
                    "error": {"message": f"denied: echo {MARKERS}"},
                },
            )  # fmt: skip
            for state in ("ACTIVE", "DONE", "ERROR")
        ],
        [tool_step(2, "DONE", tool="read_url_content", output=MARKERS)],
        [tool_step(2, "ACTIVE", output=MARKERS)],
        [
            event(
                "step_update",
                step_index=1,
                state="DONE",
                step_type="agent_response",
                text_delta=MARKERS,
                output=MARKERS,
            )
        ],  # fmt: skip
    ],
    ids=["command-text-and-denial", "other-tool", "unfinished-command", "agent-text"],
)
def test_only_finished_command_output_is_evidence(lines: list[str]) -> None:
    """Marker-shaped text outside a finished `run_command` output never reaches the probe."""
    assert antigravity.AntigravityBackend().parse(lines, 0, "").tool_outputs == []


def test_command_output_is_one_final_value() -> None:
    """A command's output is judged whole, from its last finished update, so a cut-off marker never counts."""
    lines = [tool_step(2, "ACTIVE", output="M2 7"), tool_step(2, "DONE", output="M2 7"),
             tool_step(2, "DONE", output="M2 7 0")]  # fmt: skip
    assert antigravity.AntigravityBackend().parse(lines, 0, "").tool_outputs == ["M2 7 0"]


def test_tool_steps_count_once_per_conversation_step() -> None:
    """Every conversation's steps count in `tool_calls`; the init event's conversation is the main one."""
    lines = [
        event("init", model="gemini-x"),
        tool_step(2, "ACTIVE"),
        tool_step(2, "DONE"),
        tool_step(2, "DONE", conv="sub"),
    ]
    obs = antigravity.AntigravityBackend().parse(lines, 0, "")
    assert obs.tool_calls == 2 and obs.main_tool_calls == 1


def test_only_the_main_conversation_result_counts() -> None:
    """A subagent's result neither ends the attempt nor sets its tokens."""
    usage = {"input_tokens": 50, "output_tokens": 5}
    sub = event("result", conv="sub", status="SUCCESS", num_turns=1, usage=usage)
    backend = antigravity.AntigravityBackend()
    assert not backend.parse([event("init", model="gemini-x"), sub], 0, "").result_seen
    main = event(
        "result", status="SUCCESS", num_turns=2, usage={"input_tokens": 900, "output_tokens": 60}
    )
    obs = backend.parse([event("init", model="gemini-x"), sub, main], 0, "")
    assert obs.result_seen and obs.turns == 2 and obs.tokens["input"] == 900


def test_the_first_init_fixes_the_main_conversation() -> None:
    """A later init, such as a subagent's, never takes over the main conversation or its model."""
    lines = [
        event("init", model="gemini-x"),
        event("init", conv="sub", model="other"),
        event("result", conv="sub", status="SUCCESS", num_turns=1, usage={"input_tokens": 50}),
        event("result", status="SUCCESS", num_turns=2, usage={"input_tokens": 900}),
    ]
    obs = antigravity.AntigravityBackend().parse(lines, 0, "")
    assert obs.model_reported == "gemini-x" and obs.turns == 2 and obs.tokens["input"] == 900


def test_an_init_without_an_id_still_fixes_the_main_conversation() -> None:
    """AC5: a first init with no id leaves no main conversation, so no later result counts."""
    first = json.dumps({"event": "init", "init": {"model": "gemini-x"}})
    lines = [
        first,
        event("init", conv="sub", model="other"),
        event("result", conv="sub", status="SUCCESS", num_turns=1, usage={"input_tokens": 50}),
    ]
    obs = antigravity.AntigravityBackend().parse(lines, 0, "")
    assert not obs.result_seen and obs.model_reported == "gemini-x"


def test_a_result_without_an_init_is_no_result() -> None:
    """AC5: with no init, no result can be matched to the main conversation."""
    bare = json.dumps({"event": "result", "result": {"status": "SUCCESS", "num_turns": 1}})
    assert not antigravity.AntigravityBackend().parse([bare], 0, "").result_seen


def test_denials_come_from_the_result() -> None:
    denied = [{"action": "command"}] * 2
    result = event("result", status="SUCCESS", num_turns=1, usage={}, denied_actions=denied)
    lines = [event("init", model="gemini-x"), result]
    obs = antigravity.AntigravityBackend().parse(lines, 0, "denied denied denied")
    assert obs.permission_denials == 2


def test_model_mismatch_is_breach() -> None:
    """AC4."""
    obs = antigravity.AntigravityBackend().parse(stream(model="other"), 0, "")
    facts = classify.Facts(obs=obs, timed_out=False, exceeded=None, requested_model="gemini-x", reports_sandbox=False,
                           init_skills=False, expected_skills=None, memory_root=None)  # fmt: skip
    assert classify.classify(facts).outcome == "isolation_breach"


def test_no_result_is_no_result() -> None:
    """AC5."""
    assert not antigravity.AntigravityBackend().parse(stream()[:-1], 0, "").result_seen


def test_quota_signal() -> None:
    """AC6."""
    obs = antigravity.AntigravityBackend().parse(
        stream(status="ERROR", error="quota exceeded"), 1, ""
    )
    assert obs.quota_hit


def test_role_tokens_are_main_only() -> None:
    """AC52 (Antigravity)."""
    obs = antigravity.AntigravityBackend().parse(stream(), 0, "")
    assert obs.role_tokens == {
        "main": {"input": 900, "cache_write": 0, "cache_read": 1400, "output": 60, "messages": 2}
    }


def test_stop_reason_is_null() -> None:
    """AC66: Antigravity reports a status, not a result subtype."""
    obs = antigravity.AntigravityBackend().parse(stream(), 0, "")
    assert obs.stop_reason is None and obs.budget_capped is False
