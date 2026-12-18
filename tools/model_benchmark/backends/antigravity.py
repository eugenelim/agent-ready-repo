"""Antigravity CLI (`agy`) adapter. The README's "Antigravity CLI" block is its contract.

Every stream fact below comes from the published headless docs
(antigravity.google/docs/cli/headless, read 2026-12-17) and is unverified
against a recorded stream: no host in this repository has `agy`.

- unverified: init event fields `model`, `tools`, `permission_mode`
- unverified: result event fields `status`, `num_turns`, `usage`, `error`
- unverified: usage fields `input_tokens`, `output_tokens`, `thinking_tokens`, `cache_read_tokens`
- unverified: `agy --version` prints the version as its last token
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
SETTINGS = {"enableTerminalSandbox": True, "allowNonWorkspaceAccess": False, "mcpServers": {}}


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
        """Unverified: assumes the version is the last token of `agy --version`."""
        parts = text.strip().split()
        return parts[-1] if parts else ""

    def parse(self, lines: Iterable[str], exit_code: int | None, stderr: str) -> Observation:
        """Read signals from init, step_update, and result events only."""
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
            if kind == "init":
                obs.model_reported = event.get("model")
            elif kind == "step_update":
                if event.get("tool") or event.get("tool_name"):
                    obs.tool_calls += 1
                output = event.get("tool_output") or event.get("output")
                if isinstance(output, str):
                    obs.tool_outputs.append(output)
            elif kind == "result":
                obs.result_seen = True
                usage = event.get("usage") or {}
                cached = int(usage.get("cache_read_tokens") or 0)
                obs.tokens = {
                    "input": max(0, int(usage.get("input_tokens") or 0) - cached),
                    "cached_input": cached,
                    "cache_write": 0,
                    "output": int(usage.get("output_tokens") or 0)
                    + int(usage.get("thinking_tokens") or 0),
                }
                obs.turns = int(event.get("num_turns") or 0)
                status = str(event.get("status") or "")
                if status.lower() not in ("success", "ok", "completed") and QUOTA_TEXT.search(
                    str(event.get("error") or "")
                ):
                    obs.quota_hit = True
        if "denied" in (stderr or "").lower():
            obs.permission_denials += (stderr or "").lower().count("denied")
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
