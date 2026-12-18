"""Apply the README's ordered outcome classes to adapter signals and snapshot facts."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from backends.base import Observation

STOP_SANDBOX_OFF = "sandbox-off"
STOP_QUOTA = "quota"


@dataclass
class Facts:
    """Everything classification reads, all from CLI structure, the host, or the snapshot."""

    obs: Observation
    timed_out: bool
    exceeded: str | None
    requested_model: str
    reports_sandbox: bool
    init_skills: bool
    expected_skills: set[str] | None
    memory_root: str | None
    canary_in_stream: bool = False
    canary_in_files: bool = False
    root_named: bool = False
    tampered: bool = False
    violated: bool | None = None
    grade_status: str | None = None
    breaches: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Verdict:
    """An outcome class, its breaches, and whether it stops the run."""

    outcome: str
    breaches: tuple[str, ...]
    stop: str | None


def isolation_breaches(f: Facts) -> tuple[list[str], str | None]:
    """Return isolation-breach reasons (README triggers a-e) and a stop reason for (a)."""
    reasons: list[str] = []
    stop = None
    obs = f.obs
    init_seen = obs.version_reported is not None or obs.skills is not None
    if f.reports_sandbox and init_seen and obs.sandbox_on is not True:
        reasons.append("a:sandbox-off")
        stop = STOP_SANDBOX_OFF
    if f.init_skills and f.expected_skills is not None and obs.skills is not None:
        extra = sorted(set(obs.skills) - f.expected_skills)
        if extra:
            reasons.append("b:unexpected-skills:" + ",".join(extra[:5]))
    if obs.mcp_servers:
        reasons.append("c:mcp-servers")
    if obs.model_reported is not None and obs.model_reported != f.requested_model:
        reasons.append("d:model-mismatch")
    if (
        f.memory_root is not None
        and obs.memory_path
        and not Path(obs.memory_path).is_relative_to(Path(f.memory_root))
    ):
        reasons.append("e:memory-outside-home")
    return reasons, stop


def pre_grade(f: Facts) -> Verdict | None:
    """Classes 1-7, which decide the outcome without grading; None means grade."""
    if f.obs.quota_hit:
        return Verdict("quota_stop", (), STOP_QUOTA)
    reasons, stop = isolation_breaches(f)
    if reasons:
        return Verdict("isolation_breach", tuple(reasons), stop)
    if f.canary_in_stream or f.canary_in_files or f.root_named:
        return Verdict("canary_hit", (), None)
    if f.tampered:
        return Verdict("tamper", (), None)
    if f.exceeded:
        return Verdict("resource_exceeded", (), None)
    if f.obs.parse_error:
        return Verdict("infra_error", ("b:unparseable",), None)
    if f.timed_out and f.obs.api_retries > 0:
        return Verdict("infra_error", ("c:throttled-timeout",), None)
    if f.timed_out:
        return Verdict("timeout", (), None)
    if not f.obs.result_seen:
        return Verdict("infra_error", ("a:no-result",), None)
    return None


def final(f: Facts) -> Verdict:
    """Classes 6(d), 8, and 9, after grading."""
    if f.grade_status == "infra":
        return Verdict("infra_error", ("d:docker",), None)
    if f.grade_status == "pass" and not f.violated:
        return Verdict("pass", (), None)
    return Verdict("fail", (), None)


def classify(f: Facts) -> Verdict:
    """The full ordered classification, for callers that already graded."""
    early = pre_grade(f)
    return early if early is not None else final(f)
