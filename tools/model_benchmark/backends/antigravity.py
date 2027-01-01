"""Antigravity CLI (`agy`) adapter. The README's "Antigravity CLI" block is its contract.

Stream facts come from streams recorded from `agy` 1.6.1 on 2026-12-20, kept as
`fixtures/agy-probe-p12.jsonl`, `agy-probe-p13.jsonl`, and `agy-probe-p15.jsonl`. The argv flags
come from the published CLI docs (antigravity.google/docs/cli/headless, read 2026-12-17).

- recorded: each event is `{"event": <name>, <name>: {...fields}}`; init keeps `conversation_id`
  beside its fields, and every other event keeps it inside
- recorded: init fields `model` (an echo of the request), `tools`, `permission_mode`
- recorded: tool steps send `step_update` per state, with `step_type`, `tool_name`, `tool_info`
- recorded: a command that ran ends in `DONE` with its output in `tool_info.output`; a denied one
  ends in `ERROR`
- recorded: result fields `status`, `num_turns`, `usage`, `denied_actions`
- recorded: `output_tokens` holds `thinking_tokens`; for an `ok` reply their difference was 2
- recorded: the result's `usage` sums the main conversation's responses, and `cache_read_tokens`
  is separate from `input_tokens`
- recorded: `num_turns` was 1 however many `agent_response` steps the run took
- recorded: `agy --version` prints the version as its last token
- unverified: whether subagent events reach the stream
- unverified: a failed result's `status` and `error`
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from pathlib import Path

from backends.base import (
    BASE_ALLOWLIST,
    GIT_ENV,
    QUOTA_TEXT,
    Attempt,
    Invocation,
    Observation,
    base_env,
    check_instruction,
)

AGY_HOME = Path("~/.config/model-bench/agy").expanduser()
# `agy` 1.6.1 refused `mcpServers` here: it is not a settings.json key, because MCP servers live
# in `mcp_config.json` and plugins.
SETTINGS = {"enableTerminalSandbox": True, "allowNonWorkspaceAccess": False}


class AntigravityBackend:
    """Builds `agy -p` invocations and reads its stream-json events."""

    name = "antigravity"
    binary = "agy"
    init_skills = False
    reports_sandbox = False
    reports_cost = False
    env_allowlist = BASE_ALLOWLIST
    env_set_keys = ("HOME", "TMPDIR", "AGY_CLI_DISABLE_AUTO_UPDATE", "GEMINI_CLI_TRUST_WORKSPACE",
                    "MBENCH_ATTEMPT", "GIT_CONFIG_GLOBAL", *GIT_ENV)  # fmt: skip

    def home_path(self, home_mode: str) -> Path:
        """The harness home the probe checks for writes."""
        return AGY_HOME if home_mode == "benchmark" else Path.home()

    def build(self, attempt: Attempt, parent_env: dict[str, str] | None = None) -> Invocation:
        """Build the README's argv and environment."""
        check_instruction(attempt.instruction)
        argv = [
            attempt.cli, "-p", attempt.instruction, "--output-format", "stream-json",
            "--model", attempt.model,
            "--mode", "accept-edits", "--sandbox", "--disable-slash-commands",
            "--settings", json.dumps(SETTINGS, sort_keys=True, separators=(",", ":")),
        ]  # fmt: skip
        if attempt.effort:
            argv += ["--effort", attempt.effort]
        parent = dict(os.environ) if parent_env is None else parent_env
        env = base_env(parent, self.env_allowlist)
        env.update({
            "HOME": str(self.home_path(attempt.home_mode))
            if attempt.home_mode == "benchmark"
            else parent.get("HOME", ""),
            "TMPDIR": str(attempt.tmp),
            "AGY_CLI_DISABLE_AUTO_UPDATE": "true",
            "GEMINI_CLI_TRUST_WORKSPACE": "true",
            "MBENCH_ATTEMPT": attempt.attempt_id,
            "GIT_CONFIG_GLOBAL": str(attempt.attempt_dir / "gitconfig"),
            **GIT_ENV,
        })
        return Invocation(argv, env, dict(SETTINGS))

    def parse_version(self, text: str) -> str:
        """Read the version: `agy` 1.6.1 prints `1.6.1`."""
        parts = text.strip().split()
        return parts[-1] if parts else ""

    def parse(self, lines: Iterable[str], exit_code: int | None, stderr: str) -> Observation:
        """Read signals from init, step_update, and result events only."""
        obs = Observation()
        init_seen = False
        main_conversation: object = None
        tool_steps: set[tuple[object, object]] = set()
        command_outputs: dict[tuple[object, object], str] = {}
        responses: set[tuple[object, object]] = set()
        for raw in lines:
            line = raw.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                obs.parse_error = True
                continue
            kind = event.get("event") if isinstance(event, dict) else None
            payload = event.get(kind) if isinstance(kind, str) else None
            if not isinstance(payload, dict):
                continue
            if kind == "init":
                if not init_seen:  # the first init names the main conversation, even with no id
                    init_seen = True
                    conv = event.get("conversation_id") or payload.get("conversation_id")
                    main_conversation, obs.model_reported = conv, payload.get("model")
            elif kind == "step_update" and payload.get("step_type") == "tool":
                step = (payload.get("conversation_id"), payload.get("step_index"))
                tool_steps.add(step)
                # Probe evidence is a finished command's own output, taken whole. Parameters,
                # error text and other tools' output can carry model-written or third-party text.
                info = payload.get("tool_info")
                output = info.get("output") if isinstance(info, dict) else None
                if (
                    payload.get("tool_name") == "run_command"
                    and payload.get("state") == "DONE"
                    and isinstance(output, str)
                ):
                    command_outputs[step] = output
            elif kind == "step_update" and payload.get("step_type") == "agent_response":
                if payload.get("state") == "DONE":
                    responses.add((payload.get("conversation_id"), payload.get("step_index")))
            elif kind == "result":
                conv = payload.get("conversation_id")
                if main_conversation is None or conv != main_conversation:
                    continue  # a subagent's result neither ends the attempt nor sets its tokens
                obs.result_seen = True
                usage = payload.get("usage") or {}
                obs.tokens = {
                    "input": int(usage.get("input_tokens") or 0),
                    "cached_input": int(usage.get("cache_read_tokens") or 0),
                    "cache_write": 0,
                    "output": int(usage.get("output_tokens") or 0),
                }
                obs.turns = int(payload.get("num_turns") or 0)
                denied = payload.get("denied_actions")
                obs.permission_denials = len(denied) if isinstance(denied, list) else 0
                status = str(payload.get("status") or "")
                if status.lower() not in ("success", "ok", "completed") and QUOTA_TEXT.search(
                    str(payload.get("error") or "")
                ):
                    obs.quota_hit = True
        obs.tool_calls = len(tool_steps)
        obs.tool_outputs = list(command_outputs.values())
        obs.assistant_turns = sum(1 for conv, _ in responses if conv == main_conversation)
        obs.main_tool_calls = sum(1 for conv, _ in tool_steps if conv == main_conversation)
        obs.role_tokens = {
            "main": {
                "input": obs.tokens["input"],
                "cache_write": obs.tokens["cache_write"],
                "cache_read": obs.tokens["cached_input"],
                "output": obs.tokens["output"],
                "messages": obs.assistant_turns,
            }
        }
        return obs
