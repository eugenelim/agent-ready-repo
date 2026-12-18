"""Claude Code adapter. The README's "Claude Code" block is its contract."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable
from pathlib import Path

from backends.base import (
    BASE_ALLOWLIST,
    GIT_ENV,
    QUOTA_TEXT,
    REVIEWER_TYPES,
    STRAY_STOP_TOKEN,
    Attempt,
    Invocation,
    Observation,
    base_env,
    check_instruction,
    check_rule_text,
    is_dir_path,
    path_spellings,
)

# Community-documented subtype for a --max-budget-usd stop; the pilot probe records the real one.
BUDGET_CAP_SUBTYPE = "error_max_budget_usd"
CLAUDE_HOME = Path("~/.config/model-bench/claude").expanduser()
WAIT_COMMAND = re.compile(r"^\s*(sleep|wait)\b|\bwhile\b.*\bsleep\b")
BARE_CD = re.compile(r"^\s*cd\s+[^;&|]+$")
BARE_EXPORT = re.compile(r"^\s*export\s+[A-Za-z_][A-Za-z0-9_]*=[^;&|]*$")
EDIT_TOOLS = frozenset({"Edit", "Write", "NotebookEdit", "MultiEdit"})


class ClaudeBackend:
    """Builds `claude -p` invocations and reads its stream-json events."""

    name = "claude-code"
    binary = "claude"
    init_skills = True
    reports_sandbox = True
    reports_cost = True
    env_allowlist = (*BASE_ALLOWLIST, "HOME")
    env_set_keys = (
        "DISABLE_AUTOUPDATER",
        "TMPDIR",
        "MBENCH_ATTEMPT",
        "GIT_CONFIG_GLOBAL",
        *GIT_ENV,
        "CLAUDE_CONFIG_DIR",
    )

    def settings(self, attempt: Attempt) -> dict[str, object]:
        """The --settings object: sandbox plus deny rules."""
        denied: list[str] = []
        for root in attempt.roots.all():
            denied.extend(path_spellings(root))
        check_rule_text(denied)
        check_rule_text(attempt.protected)
        rules: list[str] = []
        for root in denied:
            rules.extend([f"Read(/{root}/**)", f"Grep(/{root}/**)", f"Glob(/{root}/**)"])
        for rel in attempt.protected:
            rules.extend([f"Edit(./{rel})", f"Write(./{rel})"])
            if is_dir_path(attempt.workspace, rel):
                rules.extend([f"Edit(./{rel}/**)", f"Write(./{rel}/**)"])
        return {
            "sandbox": {
                "enabled": True,
                "autoAllowBashIfSandboxed": True,
                "allowUnsandboxedCommands": False,
                "network": {"allowedDomains": []},
                "filesystem": {
                    "denyRead": denied,
                    "denyWrite": [f"./{rel}" for rel in attempt.protected],
                },
            },
            "permissions": {"deny": rules},
        }

    def build(self, attempt: Attempt, parent_env: dict[str, str] | None = None) -> Invocation:
        """Build the README's argv, environment, and settings."""
        check_instruction(attempt.instruction)
        settings = self.settings(attempt)
        argv = [
            attempt.cli,
            "-p",
            attempt.instruction,
            "--model",
            attempt.model,
            "--output-format",
            "stream-json",
            "--verbose",
            "--setting-sources",
            "project",
            "--strict-mcp-config",
            "--no-session-persistence",
            "--permission-mode",
            "acceptEdits",
            "--disallowedTools",
            "WebFetch",
            "WebSearch",
            "--settings",
            json.dumps(settings, sort_keys=True, separators=(",", ":")),
        ]
        if attempt.effort:
            argv += ["--effort", attempt.effort]
        if attempt.max_budget_usd is not None:
            argv += ["--max-budget-usd", str(attempt.max_budget_usd)]
        env = base_env(dict(os.environ) if parent_env is None else parent_env, self.env_allowlist)
        env.update({
            "DISABLE_AUTOUPDATER": "1",
            "TMPDIR": str(attempt.tmp),
            "MBENCH_ATTEMPT": attempt.attempt_id,
            "GIT_CONFIG_GLOBAL": str(attempt.attempt_dir / "gitconfig"),
            **GIT_ENV,
        })
        if attempt.home_mode == "benchmark":
            env["CLAUDE_CONFIG_DIR"] = str(CLAUDE_HOME)
        return Invocation(argv, env, settings)

    def home_path(self, home_mode: str) -> Path:
        """The harness home the probe checks for writes."""
        return CLAUDE_HOME if home_mode == "benchmark" else Path("~/.claude").expanduser()

    def parse_version(self, text: str) -> str:
        """`claude --version` prints e.g. '2.1.345 (Claude Code)'."""
        return text.strip().split()[0] if text.strip() else ""

    def parse(self, lines: Iterable[str], exit_code: int | None, stderr: str) -> Observation:
        """Read signals from stream-json events; never from model text.

        Assistant events repeat one message id across content blocks, so
        messages are keyed by id. A message's role is "main" when the event has
        no parent_tool_use_id, otherwise the subagent_type of the Agent call
        that started it (README "Run metrics").
        """
        obs = Observation()
        messages: dict[str, dict[str, object]] = {}
        agent_types: dict[str, str] = {}
        tool_ids: set[str] = set()
        for raw in lines:
            line = raw.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                obs.parse_error = True
                continue
            kind, subtype = event.get("type"), event.get("subtype")
            parent = event.get("parent_tool_use_id")
            if kind == "system" and subtype == "init" and not parent:
                obs.model_reported = event.get("model")
                obs.version_reported = event.get("claude_code_version")
                obs.skills = tuple(event.get("skills") or ())
                obs.mcp_servers = tuple(
                    str(s.get("name", s)) if isinstance(s, dict) else str(s)
                    for s in event.get("mcp_servers") or ()
                )
                obs.sandbox_on = event.get("sandbox_enabled")
                obs.memory_path = (event.get("memory_paths") or {}).get("auto")
            elif kind == "system" and subtype == "api_retry":
                obs.api_retries += 1
            elif kind == "assistant":
                message = event.get("message") or {}
                key = str(message.get("id") or f"anon-{len(messages)}")
                entry = messages.setdefault(
                    key,
                    {"parent": parent, "tools": set(), "names": [], "reviewers": [],
                     "boundary": False, "usage": {}},
                )  # fmt: skip
                for block in message.get("content") or []:
                    if not (isinstance(block, dict) and block.get("type") == "tool_use"):
                        continue
                    tool_id = str(block.get("id") or "")
                    entry["tools"].add(tool_id)  # type: ignore[attr-defined]
                    tool_ids.add(tool_id)
                    name = str(block.get("name") or "")
                    entry["names"].append(name)  # type: ignore[attr-defined]
                    if name == "Bash":
                        command = str((block.get("input") or {}).get("command") or "")
                        for label, pattern in (
                            ("waits", WAIT_COMMAND),
                            ("bare_cd", BARE_CD),
                            ("bare_export", BARE_EXPORT),
                        ):
                            if pattern.search(command):
                                obs.bash_mix[label] = obs.bash_mix.get(label, 0) + 1
                    if name in EDIT_TOOLS and not parent:
                        entry["boundary"] = True
                    if block.get("name") in ("Agent", "Task"):
                        subagent = str(
                            (block.get("input") or {}).get("subagent_type") or "general-purpose"
                        )
                        agent_types[tool_id] = subagent
                        if subagent in REVIEWER_TYPES:
                            entry["reviewers"].append(subagent)  # type: ignore[attr-defined]
                        elif subagent == "implementer":
                            entry["boundary"] = True
                usage = message.get("usage") or {}
                if usage:
                    entry["usage"] = {
                        "input": int(usage.get("input_tokens") or 0),
                        "cache_read": int(usage.get("cache_read_input_tokens") or 0),
                        "cache_write": int(usage.get("cache_creation_input_tokens") or 0),
                        "output": int(usage.get("output_tokens") or 0),
                    }
            elif kind == "user":
                for block in (event.get("message") or {}).get("content") or []:
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        content = block.get("content")
                        text_out = content if isinstance(content, str) else json.dumps(content)
                        obs.tool_outputs.append(text_out)
                        obs.stop_token_hits += text_out.count(STRAY_STOP_TOKEN)
            elif kind == "result" and not parent:
                obs.result_seen = True
                obs.stop_reason = str(subtype) if subtype is not None else None
                obs.budget_capped = subtype == BUDGET_CAP_SUBTYPE
                usage = event.get("usage") or {}
                obs.tokens = {
                    "input": int(usage.get("input_tokens") or 0),
                    "cached_input": int(usage.get("cache_read_input_tokens") or 0),
                    "cache_write": int(usage.get("cache_creation_input_tokens") or 0),
                    "output": int(usage.get("output_tokens") or 0),
                }
                cost = event.get("total_cost_usd")
                obs.cost_usd = float(cost) if cost is not None else None
                obs.turns = int(event.get("num_turns") or 0)
                obs.permission_denials = len(event.get("permission_denials") or [])
                for model, use in (event.get("modelUsage") or {}).items():
                    obs.model_tokens[model] = sum(
                        int(use.get(k) or 0)
                        for k in (
                            "inputTokens",
                            "outputTokens",
                            "cacheReadInputTokens",
                            "cacheCreationInputTokens",
                        )
                    )
                if event.get("is_error") and QUOTA_TEXT.search(str(event.get("result") or "")):
                    obs.quota_hit = True
        obs.tool_calls = len(tool_ids)
        main = [m for m in messages.values() if not m["parent"]]
        obs.assistant_turns = len(main)
        obs.main_tool_calls = sum(len(m["tools"]) for m in main)  # type: ignore[arg-type]
        obs.multi_tool_turns = sum(1 for m in main if len(m["tools"]) >= 2)  # type: ignore[arg-type]
        # A round is a wave of reviewer dispatches; an implementer dispatch or a main-thread
        # edit between two dispatches starts the next wave (README "Run metrics").
        rounds, in_wave = 0, False
        for m in messages.values():
            if m["boundary"]:
                in_wave = False
            if m["reviewers"] and not in_wave:
                rounds += 1
                in_wave = True
        obs.review_rounds = rounds
        reads = [m["names"] for m in main]
        obs.bash_mix["back_to_back_reads"] = sum(
            1
            for a, b in zip(reads, reads[1:], strict=False)
            if a and b and set(a) == {"Read"} and set(b) == {"Read"}
        )
        for m in messages.values():
            for reviewer in m["reviewers"]:  # type: ignore[attr-defined]
                obs.review_dispatches[reviewer] = obs.review_dispatches.get(reviewer, 0) + 1
            role = "main" if not m["parent"] else agent_types.get(str(m["parent"]), "subagent")
            bucket = obs.role_tokens.setdefault(
                role, {"input": 0, "cache_write": 0, "cache_read": 0, "output": 0, "messages": 0}
            )
            bucket["messages"] += 1
            for field_name, value in m["usage"].items():  # type: ignore[attr-defined]
                bucket[field_name] += value
        if not obs.result_seen and messages:
            for bucket in obs.role_tokens.values():
                obs.tokens["input"] += bucket["input"]
                obs.tokens["cached_input"] += bucket["cache_read"]
                obs.tokens["cache_write"] += bucket["cache_write"]
                obs.tokens["output"] += bucket["output"]
            obs.tokens_lower_bound = True
        return obs
