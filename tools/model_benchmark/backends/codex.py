"""Codex CLI adapter. The README's "Codex CLI" block is its contract.

Codex reports no model ID, no cost, and no version in its JSON stream (probe
P6), so `model_reported` is None, cost comes from the matrix price table, and
the runner reads the version from `codex --version`.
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

CODEX_HOME = Path("~/.config/model-bench/codex").expanduser()
RETRY_TEXT = ("retry", "retrying", "reconnecting")


class CodexBackend:
    """Builds `codex exec --json` invocations and reads its JSON events."""

    name = "codex"
    binary = "codex"
    init_skills = False
    reports_sandbox = False
    reports_cost = False
    env_allowlist = BASE_ALLOWLIST
    env_set_keys = (
        "HOME",
        "CODEX_HOME",
        "TMPDIR",
        "MBENCH_ATTEMPT",
        "GIT_CONFIG_GLOBAL",
        *GIT_ENV,
    )

    def home_path(self, home_mode: str) -> Path:
        """The harness home the probe checks for writes."""
        return CODEX_HOME if home_mode == "benchmark" else Path("~/.codex").expanduser()

    def build(self, attempt: Attempt, parent_env: dict[str, str] | None = None) -> Invocation:
        """Build the README's argv and environment."""
        check_instruction(attempt.instruction)
        argv = [
            attempt.cli, "exec", "--json", "--ephemeral", "--ignore-user-config",
            "--skip-git-repo-check",
            "-s", "workspace-write", "-C", str(attempt.workspace), "-m", attempt.model,
            "-c", 'approval_policy="never"',
            "-c", "sandbox_workspace_write.network_access=false",
            "-c", "sandbox_workspace_write.exclude_slash_tmp=true",
            "-c", "sandbox_workspace_write.exclude_tmpdir_env_var=true",
        ]  # fmt: skip
        if attempt.effort:
            argv += ["-c", f'model_reasoning_effort="{attempt.effort}"']
        argv.append(attempt.instruction)
        env = base_env(dict(os.environ) if parent_env is None else parent_env, self.env_allowlist)
        env.update({
            "HOME": str(attempt.attempt_dir / "home"),
            "CODEX_HOME": str(self.home_path(attempt.home_mode)),
            "TMPDIR": str(attempt.tmp),
            "MBENCH_ATTEMPT": attempt.attempt_id,
            "GIT_CONFIG_GLOBAL": str(attempt.attempt_dir / "gitconfig"),
            **GIT_ENV,
        })
        return Invocation(argv, env, None)

    def parse_version(self, text: str) -> str:
        """`codex --version` prints e.g. 'codex-cli 0.178.0'."""
        parts = text.strip().split()
        return parts[-1] if parts else ""

    def parse(self, lines: Iterable[str], exit_code: int | None, stderr: str) -> Observation:
        """Read signals from Codex JSON events only."""
        obs = Observation()
        for raw in lines:
            line = raw.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                obs.parse_error = True
                continue
            kind = event.get("type")
            if kind == "turn.completed":
                obs.result_seen = True
                obs.turns += 1
                usage = event.get("usage") or {}
                cached = int(usage.get("cached_input_tokens") or 0)
                obs.tokens["input"] += max(0, int(usage.get("input_tokens") or 0) - cached)
                obs.tokens["cached_input"] += cached
                obs.tokens["cache_write"] += int(usage.get("cache_write_input_tokens") or 0)
                obs.tokens["output"] += int(usage.get("output_tokens") or 0)
            elif kind in ("turn.failed", "error"):
                message = str(
                    event.get("message") or (event.get("error") or {}).get("message") or ""
                )
                if QUOTA_TEXT.search(message):
                    obs.quota_hit = True
                elif any(word in message.lower() for word in RETRY_TEXT):
                    obs.api_retries += 1
            elif kind == "item.completed":
                item = event.get("item") or {}
                if item.get("type") in ("command_execution", "file_change"):
                    obs.tool_calls += 1
                if item.get("type") == "command_execution":
                    obs.tool_outputs.append(
                        str(item.get("aggregated_output") or "")
                        + f"\nexit={item.get('exit_code')}"
                    )
        obs.assistant_turns = obs.turns
        obs.main_tool_calls = obs.tool_calls
        obs.role_tokens = {
            "main": {
                "input": obs.tokens["input"],
                "cache_write": obs.tokens["cache_write"],
                "cache_read": obs.tokens["cached_input"],
                "output": obs.tokens["output"],
                "messages": obs.turns,
            }
        }
        return obs
