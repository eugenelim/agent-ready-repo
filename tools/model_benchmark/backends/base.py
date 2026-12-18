"""The backend interface every harness adapter implements.

An adapter only builds an invocation and reports signals from its stream.
`classify.py` turns signals into outcome classes; the runner never orders an
adapter's internal stages.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

RULE_TEXT = re.compile(r"^[A-Za-z0-9._/@+~ -]+$")
QUOTA_TEXT = re.compile(r"(usage|rate)[ _-]?limit|quota", re.IGNORECASE)
REVIEWER_TYPES = frozenset({
    "adversarial-reviewer",
    "security-reviewer",
    "quality-engineer",
    "frontend-reviewer",
    "design-reviewer",
    "shaping-reviewer",
    "experience-reviewer",
    "discovery-threat-reviewer",
    "discovery-reliability-reviewer",
    "finding-adjudicator",
})
STRAY_STOP_TOKEN = "ADJUDICATION-INDETERMINATE"
KNOWN_DIRS = frozenset({".claude", ".agents", ".codex", ".gemini", ".cursor", ".git/hooks"})
GIT_ENV = {
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_COUNT": "2",
    "GIT_CONFIG_KEY_0": "core.fsmonitor",
    "GIT_CONFIG_VALUE_0": "false",
    "GIT_CONFIG_KEY_1": "core.hooksPath",
    "GIT_CONFIG_VALUE_1": "/dev/null",
}
BASE_ALLOWLIST = ("PATH", "LANG", "LC_ALL", "TERM", "USER", "LOGNAME", "SHELL")


class BackendError(ValueError):
    """An invocation that would be unsafe to build."""


@dataclass(frozen=True)
class Roots:
    """The four denied roots, as given."""

    home: Path
    tasks_root: Path
    run_root: Path
    repo_root: Path

    def all(self) -> tuple[Path, ...]:
        return (self.home, self.tasks_root, self.run_root, self.repo_root)


@dataclass(frozen=True)
class Attempt:
    """Everything an adapter needs to build one invocation."""

    attempt_id: str
    attempt_dir: Path
    cli: str
    model: str
    instruction: str
    roots: Roots
    protected: tuple[str, ...]
    home_mode: str = "benchmark"
    effort: str | None = None
    max_budget_usd: float | None = None

    @property
    def workspace(self) -> Path:
        return self.attempt_dir / "workspace"

    @property
    def tmp(self) -> Path:
        return self.workspace / ".bench-tmp"


@dataclass(frozen=True)
class Invocation:
    """A built command: argv, the full child environment, and settings if any."""

    argv: list[str]
    env: dict[str, str]
    settings: dict[str, object] | None = None


@dataclass
class Observation:
    """Signals an adapter reads from CLI-authored structure only."""

    result_seen: bool = False
    parse_error: bool = False
    model_reported: str | None = None
    version_reported: str | None = None
    skills: tuple[str, ...] | None = None
    mcp_servers: tuple[str, ...] = ()
    sandbox_on: bool | None = None
    memory_path: str | None = None
    quota_hit: bool = False
    api_retries: int = 0
    tokens: dict[str, int] = field(
        default_factory=lambda: {"input": 0, "cached_input": 0, "cache_write": 0, "output": 0}
    )
    tokens_lower_bound: bool = False
    cost_usd: float | None = None
    model_tokens: dict[str, int] = field(default_factory=dict)
    turns: int = 0
    tool_calls: int = 0
    permission_denials: int = 0
    tool_outputs: list[str] = field(default_factory=list)
    assistant_turns: int | None = None
    main_tool_calls: int | None = None
    multi_tool_turns: int | None = None
    role_tokens: dict[str, dict[str, int]] = field(default_factory=dict)
    review_rounds: int | None = None
    review_dispatches: dict[str, int] = field(default_factory=dict)
    bash_mix: dict[str, int] = field(default_factory=dict)
    stop_token_hits: int = 0
    stop_reason: str | None = None
    budget_capped: bool = False


class Backend(Protocol):
    """The two-call interface: build an invocation, parse its stream."""

    name: str
    binary: str
    init_skills: bool
    reports_sandbox: bool
    reports_cost: bool
    env_allowlist: tuple[str, ...]
    env_set_keys: tuple[str, ...]

    def build(self, attempt: Attempt) -> Invocation: ...

    def parse(self, lines: Iterable[str], exit_code: int | None, stderr: str) -> Observation: ...

    def parse_version(self, text: str) -> str: ...

    def home_path(self, home_mode: str) -> Path: ...


def path_spellings(path: Path) -> list[str]:
    """Every real-path spelling of a path, for example /tmp and /private/tmp."""
    real = os.path.realpath(path)
    spellings = [real]
    if str(path) != real:
        spellings.append(str(path))
    for prefix in ("/private/var/", "/private/tmp/", "/private/etc/"):
        if real.startswith(prefix):
            spellings.append(real[len("/private") :])
    seen: list[str] = []
    for item in spellings:
        if item not in seen:
            seen.append(item)
    return seen


def check_rule_text(values: Iterable[str]) -> None:
    """Refuse any value that could change rule syntax or be read as an option."""
    for value in values:
        if not RULE_TEXT.match(value) or value.startswith("-"):
            raise BackendError(f"value not allowed in rule text or argv: {value!r}")


def check_instruction(text: str) -> None:
    """Refuse an instruction that a CLI could read as an option."""
    if text.lstrip().startswith("-"):
        raise BackendError("instruction must not start with '-'")


def base_env(parent: dict[str, str], allowlist: Iterable[str]) -> dict[str, str]:
    """Copy only allowlisted variables from the parent environment."""
    return {key: parent[key] for key in allowlist if key in parent}


def is_dir_path(workspace: Path, rel: str) -> bool:
    """Whether a protected path names a directory, per the README rule."""
    return rel in KNOWN_DIRS or (workspace / rel).is_dir()
