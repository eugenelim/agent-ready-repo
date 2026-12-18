"""Load a matrix, gate it, schedule it, and run every attempt to a record.

The README owns the matrix format, the gates (ledger, probe, waiver, budgets),
the schedule, retry rules, and the record. This module implements them.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import random
import re
import shutil
import subprocess  # nosec B404  # list-form argv only
import sys
import tempfile
import time
import tomllib
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import arms
import backends
import classify
import probe
import process
import records
import snapshot
import tasks as task_mod
import verifier
from backends.base import Attempt, Backend, Roots
from runner_constants import ESCALATION_CLAUSE

CONFIG_ID = re.compile(r"^[a-z0-9-]+$")
MODEL = re.compile(r"^[A-Za-z0-9._:/][A-Za-z0-9._:/-]*$")
EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})
WAIVER_BACKENDS = frozenset({"codex", "antigravity"})
PRICE_FIELDS = ("input", "cached_input", "cache_write", "output")
STALE_SECONDS = 3600
# Strings that exist only inside hidden test harnesses; seeing one means the agent learned
# the grading protocol from somewhere it should not have.
HARNESS_PROTOCOL = ("BENCH-RESULT", "BENCH-TESTS-PASSED", "BENCH_NONCE_FD")
HERE = Path(__file__).resolve().parent
WAIVER_NOTICE = (
    "operator_waiver is set for {config}: attempts may read any file this account can read, "
    "and that content can reach the model provider. Probe capabilities: {caps}"
)


class RunRefused(RuntimeError):
    """A gate refused the run before any attempt started."""


@dataclass(frozen=True)
class Config:
    """One matrix config, validated."""

    config_id: str
    backend: str
    model: str
    arm: str
    effort: str | None
    max_budget_usd: float | None
    agent_timeout: int | None
    operator_waiver: bool


@dataclass
class Matrix:
    """A loaded, validated matrix."""

    path: Path
    run: dict[str, Any]
    arms: dict[str, dict[str, Any]]
    configs: list[Config]
    prices: dict[str, dict[str, float]]
    cutoffs: dict[str, Any] | None = None

    @property
    def tasks_root(self) -> Path:
        return (self.path.parent / self.run.get("tasks_root", "../tasks")).resolve()


def load_matrix(path: Path) -> Matrix:
    """Parse and validate a matrix file."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    run = data.get("run", {})
    arm_specs = data.get("arms", {})
    for arm_name in arm_specs:
        if not CONFIG_ID.match(str(arm_name)):
            raise RunRefused(f"arm name {arm_name!r} must match [a-z0-9-]+")
    prices = data.get("prices", {})
    configs: list[Config] = []
    for raw in data.get("configs", []):
        cid = str(raw.get("id", ""))
        if not CONFIG_ID.match(cid):
            raise RunRefused(f"config id {cid!r} must match [a-z0-9-]+")
        backend = str(raw.get("backend", ""))
        backends.get(backend)
        model = str(raw.get("model", ""))
        if not MODEL.match(model):
            raise RunRefused(f"{cid}: model {model!r} is not allowed")
        if raw.get("arm") not in arm_specs:
            raise RunRefused(f"{cid}: unknown arm {raw.get('arm')!r}")
        effort = raw.get("effort")
        if effort is not None and effort not in EFFORTS:
            raise RunRefused(f"{cid}: effort must be one of {sorted(EFFORTS)}")
        configs.append(
            Config(
                cid,
                backend,
                model,
                str(raw["arm"]),
                effort,
                raw.get("max_budget_usd"),
                raw.get("agent_timeout_sec"),
                bool(raw.get("operator_waiver", False)),
            )
        )
    if len({c.config_id for c in configs}) != len(configs):
        raise RunRefused("config ids must be unique")
    for model, table in prices.items():
        if set(table) != set(PRICE_FIELDS) or not any(float(table[k]) for k in PRICE_FIELDS):
            raise RunRefused(f"price for {model} needs all of {PRICE_FIELDS}, not all zero")
    for pair in run.get("primary_contrasts", []):
        if len(pair) != 2 or not all(p in {c.config_id for c in configs} for p in pair):
            raise RunRefused(f"primary contrast {pair!r} must name two configs")
    cutoffs = data.get("cutoffs")
    if cutoffs is not None and not isinstance(cutoffs, dict):
        raise RunRefused(f"[cutoffs] must be a table of model = \"YYYY-MM-DD\", not {cutoffs!r}")
    return Matrix(path, run, arm_specs, configs, prices, cutoffs)


def is_iso_date(value: Any) -> bool:
    """True for an ASCII YYYY-MM-DD string naming a real date, so text order is date order."""
    if not (isinstance(value, str) and len(value) == 10 and value.isascii()):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def cutoff_offenders(matrix: Matrix, loaded: dict[str, task_mod.Task]) -> list[str]:
    """Every reason a matrix with [cutoffs] may not run these tasks; empty when it may.

    Dates must be YYYY-MM-DD strings, so text order is date order; a native
    TOML date is refused rather than coerced.
    """
    cutoffs = matrix.cutoffs or {}
    problems: list[str] = []
    valid: dict[str, str] = {}
    for model, value in sorted(cutoffs.items()):
        if is_iso_date(value):
            valid[model] = value
        else:
            problems.append(f"cutoff for {model} must be a YYYY-MM-DD string, not {value!r}")
    for model in sorted({c.model for c in matrix.configs}):
        if model not in cutoffs:
            problems.append(f"model {model} has no cutoff")
    latest = max((valid[c.model] for c in matrix.configs if c.model in valid), default=None)
    for task_id, task in sorted(loaded.items()):
        merged = task.source.get("merged_at")
        if merged is None:
            problems.append(f"{task_id} has no [source] merged_at")
        elif not is_iso_date(merged):
            problems.append(f"{task_id} merged_at must be a YYYY-MM-DD string, not {merged!r}")
        elif latest is not None and merged <= latest:
            problems.append(f"{task_id} merged {merged}, on or before a model cutoff {latest}")
    return problems


def schedule(matrix: Matrix, task_ids: list[str]) -> list[tuple[int, str, str]]:
    """Seeded, interleaved schedule: trial outer, tasks shuffled, configs shuffled."""
    rng = random.Random(int(matrix.run.get("seed", 1)))
    order: list[tuple[int, str, str]] = []
    for trial in range(int(matrix.run.get("trials", 3))):
        shuffled_tasks = sorted(task_ids)
        rng.shuffle(shuffled_tasks)
        for task_id in shuffled_tasks:
            cfgs = sorted(c.config_id for c in matrix.configs)
            rng.shuffle(cfgs)
            order.extend((trial, task_id, cid) for cid in cfgs)
    return order


def code_digest() -> str:
    """SHA-256 over the benchmark's non-test Python files."""
    digest = hashlib.sha256()
    for path in sorted(HERE.rglob("*.py")):
        if path.name.startswith("test_") or path.name == "conftest.py":
            continue
        digest.update(path.relative_to(HERE).as_posix().encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()


def tool_version(argv: list[str]) -> str:
    """First line of a tool's version output."""
    try:
        out = subprocess.run(
            argv, capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL, check=False
        )  # nosec B603
    except OSError:
        return "absent"
    return (
        (out.stdout or out.stderr).strip().splitlines()[0]
        if (out.stdout or out.stderr).strip()
        else "absent"
    )


def price_cost(tokens: dict[str, int], table: dict[str, float]) -> float:
    """Token-weighted cost from a USD-per-million price table."""
    return sum(tokens.get(k, 0) * float(table[k]) for k in PRICE_FIELDS) / 1_000_000


@dataclass
class Gate:
    """Everything resolved before the first attempt."""

    tasks: dict[str, task_mod.Task]
    overlays: dict[tuple[str, str], arms.Overlay]
    clis: dict[str, str]
    versions: dict[str, str]
    probes: dict[str, dict[str, Any]]
    image: str
    key: str
    key_inputs: dict[str, Any]


def resolve(matrix: Matrix, root: Path, *, need_live: bool = True) -> Gate:
    """Apply every pre-run gate in README order; raise RunRefused on the first failure."""
    loaded = {
        t.task_id: t for t in task_mod.load_all(matrix.tasks_root, matrix.run.get("tasks", ["*"]))
    }
    if not loaded:
        raise RunRefused("no tasks selected")
    if matrix.cutoffs is not None:
        offenders = cutoff_offenders(matrix, loaded)
        if offenders:
            raise RunRefused("cutoffs refuse this matrix: " + "; ".join(offenders))
    for task in loaded.values():
        backends.base.check_instruction(task.instruction)
    image = verifier.resolve_image()
    missing = task_mod.ledger_admits(
        root / "validated.json", [t.digest for t in loaded.values()], image
    )
    if missing and need_live:
        names = [t.task_id for t in loaded.values() if t.digest in missing]
        raise RunRefused(
            f"tasks lack a container-mode ledger entry for {image}: {names}; run validate"
        )
    overlays: dict[tuple[str, str], arms.Overlay] = {}
    for cfg in matrix.configs:
        built = root / "arms" / cfg.arm / cfg.backend
        if not built.exists():
            raise RunRefused(f"arm {cfg.arm} is not built for {cfg.backend}; run prepare-arms")
        overlays[(cfg.arm, cfg.backend)] = arms.load(cfg.arm, cfg.backend, built)
    clis: dict[str, str] = {}
    versions: dict[str, str] = {}
    probes: dict[str, dict[str, Any]] = {}
    for name in sorted({c.backend for c in matrix.configs}):
        adapter = backends.get(name)
        cli = shutil.which(adapter.binary)
        if cli is None:
            raise RunRefused(f"{adapter.binary} is not on PATH")
        clis[name] = cli
        versions[name] = process.cli_version(cli, adapter.parse_version)
        record = probe.load(root, name, versions[name], str(matrix.run.get("home", "benchmark")))
        if record is None:
            raise RunRefused(
                f"no probe record for {name} {versions[name]} with home = "
                f"{matrix.run.get('home', 'benchmark')!r}; run probe with the same --home"
            )
        caps = record["capabilities"]
        required = list(probe.REQUIRED) + (
            ["overlay_write_blocked", "env_confined"] if name == "claude-code" else []
        )
        unproven = [c for c in required if caps.get(c) != "proven"]  # type: ignore[union-attr]
        if unproven:
            raise RunRefused(f"probe for {name} {versions[name]} does not prove {unproven}")
        probes[name] = record
    for cfg in matrix.configs:
        needs = (
            cfg.backend in WAIVER_BACKENDS
            or probes[cfg.backend]["capabilities"].get("read_confined") != "proven"
        )
        if needs and not cfg.operator_waiver:
            raise RunRefused(
                f"{cfg.config_id} needs operator_waiver = true; "
                "read the README's Operator waiver section"
            )
    unpriced = [c.config_id for c in matrix.configs if c.model not in matrix.prices]
    if unpriced and "budget_tokens" not in matrix.run:
        raise RunRefused(f"configs {unpriced} can produce a null cost; set budget_tokens")
    key_inputs: dict[str, Any] = {
        "task_digests": {t.task_id: t.digest for t in loaded.values()},
        "arm_digests": {f"{a}/{b}": o.digest for (a, b), o in sorted(overlays.items())},
        "configs": [c.__dict__ for c in matrix.configs],
        "env": {
            name: {
                "allow": list(backends.get(name).env_allowlist),
                "set": list(backends.get(name).env_set_keys),
            }
            for name in clis
        },
        "cli_versions": versions,
        "probe_digests": {n: probe.record_digest(r) for n, r in probes.items()},
        "verifier_image": image,
        "code_digest": code_digest(),
        "escalation_clause": ESCALATION_CLAUSE,
        "seed": matrix.run.get("seed", 1),
        "trials": matrix.run.get("trials", 3),
        "max_retries": matrix.run.get("max_retries", 2),
        "home": matrix.run.get("home", "benchmark"),
        "prices": matrix.prices,
        "host": {
            "os": f"{platform.system()} {platform.release()}",
            "python": tool_version(["python3", "--version"]),
            "git": tool_version(["git", "--version"]),
        },
    }
    if matrix.cutoffs is not None:
        key_inputs["cutoffs"] = matrix.cutoffs
    return Gate(
        loaded,
        overlays,
        clis,
        versions,
        probes,
        image,
        records.comparability_key(key_inputs),
        key_inputs,
    )


def default_run_dir(root: Path, matrix: Matrix) -> Path:
    """`<run-root>/runs/<matrix stem>-<seed>`."""
    return root / "runs" / f"{matrix.path.stem}-{matrix.run.get('seed', 1)}"


def _owner_alive(path: Path) -> bool:
    """True when the run that created an attempt directory is still running."""
    try:
        pid = int((path / ".owner").read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def sweep_stale() -> None:
    """Delete this user's stale mbench-* temp dirs: over an hour old, owning run gone."""
    base = Path(tempfile.gettempdir())
    now = time.time()
    for path in base.glob("mbench-*"):
        try:
            info = path.lstat()
        except OSError:
            continue
        if (
            info.st_uid == os.getuid()
            and now - info.st_mtime > STALE_SECONDS
            and path.is_dir()
            and not path.is_symlink()
            and not _owner_alive(path)
        ):
            shutil.rmtree(path, ignore_errors=True)


GIT_FIXED_ENV = {
    "GIT_AUTHOR_NAME": "bench",
    "GIT_AUTHOR_EMAIL": "bench@example.invalid",
    "GIT_COMMITTER_NAME": "bench",
    "GIT_COMMITTER_EMAIL": "bench@example.invalid",
    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
}


def _git(workspace: Path, *args: str) -> None:
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(workspace), **GIT_FIXED_ENV}
    subprocess.run(
        ["git", *args],
        cwd=workspace,
        env=env,
        check=True,
        capture_output=True,
        timeout=120,
        stdin=subprocess.DEVNULL,
    )  # nosec B603 B607


def setup_workspace(attempt_dir: Path, environment: Path, overlay: arms.Overlay | None) -> Path:
    """Environment, then overlay, as two neutral commits; all before any agent runs."""
    workspace = attempt_dir / "workspace"
    shutil.copytree(environment, workspace, symlinks=True)  # as validate copies the same tree
    _git(workspace, "init", "-q")
    _git(workspace, "add", "-A")
    _git(workspace, "commit", "-q", "-m", "Initial commit")
    if overlay is not None and any(overlay.root.iterdir()):
        shutil.copytree(overlay.root, workspace, dirs_exist_ok=True, symlinks=True)
        _git(workspace, "add", "-A", "-f")
        _git(workspace, "commit", "-q", "-m", "Add project files")
    # One commit of a large tree leaves a loose object per file and blows the entry cap;
    # packs stay under the per-file cap.
    _git(workspace, "repack", "-adq", "--max-pack-size=40m")
    (workspace / ".bench-tmp").mkdir()
    (workspace / ".git" / "info").mkdir(exist_ok=True)
    with Path(workspace / ".git" / "info" / "exclude").open("a", encoding="utf-8") as handle:
        handle.write(".bench-tmp/\n")
    (attempt_dir / "gitconfig").write_text(
        "[user]\n\tname = bench\n\temail = bench@example.invalid\n", encoding="utf-8"
    )
    (attempt_dir / "home").mkdir()
    return workspace


@dataclass
class RunContext:
    """Mutable state for one run."""

    matrix: Matrix
    gate: Gate
    root: Path
    run_dir: Path
    keep: bool
    out: Callable[[str], None]
    spent_usd: float = 0.0
    spent_tokens: int = 0
    environments: dict[str, Path] = field(default_factory=dict)


def roots_for(ctx: RunContext) -> Roots:
    """The four denied roots."""
    return Roots(Path.home(), ctx.matrix.tasks_root, ctx.root, HERE.parent.parent)


def budget_reached(ctx: RunContext) -> bool:
    """True once either budget is spent."""
    budget_usd = ctx.matrix.run.get("budget_usd")
    budget_tokens = ctx.matrix.run.get("budget_tokens")
    return (budget_usd is not None and ctx.spent_usd >= float(budget_usd)) or (
        budget_tokens is not None and ctx.spent_tokens >= int(budget_tokens)
    )


def _memory_root(adapter: Backend, backend: str, home_mode: str) -> str | None:
    """The benchmark-owned Claude home that memory paths must sit under, if checked."""
    if backend != "claude-code" or home_mode != "benchmark":
        return None
    return str(adapter.home_path(home_mode))


def run_attempt(
    ctx: RunContext,
    cfg: Config,
    task: task_mod.Task,
    trial: int,
    attempt_no: int,
    expected_skills: set[str] | None,
    *,
    kind: str = "attempt",
    instruction: str | None = None,
) -> dict[str, Any]:
    """Run one attempt end to end and return its record (not yet appended).

    A host or tool failure inside the attempt becomes an invalid `infra_error`
    record with a `host:` reason, so one bad attempt never ends the run.
    """
    attempt_id = uuid.uuid4().hex
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    base = {
        "ctx": ctx,
        "cfg": cfg,
        "task": task,
        "trial": trial,
        "attempt_no": attempt_no,
        "attempt_id": attempt_id,
        "kind": kind,
        "started": started,
    }
    attempt_dir = Path(tempfile.mkdtemp(prefix="mbench-"))
    (attempt_dir / ".owner").write_text(str(os.getpid()), encoding="utf-8")
    try:
        return _attempt_body(base, attempt_dir, expected_skills, instruction)
    except (OSError, subprocess.SubprocessError, arms.ArmError, backends.base.BackendError) as exc:
        overlay = None if kind == "baseline" else ctx.gate.overlays.get((cfg.arm, cfg.backend))
        reason = f"host:{type(exc).__name__}"
        (ctx.run_dir / "streams").mkdir(exist_ok=True)
        (ctx.run_dir / "streams" / f"{attempt_id}.host-error.txt").write_text(
            repr(exc)[:4000], encoding="utf-8"
        )
        return _record(
            **base,
            overlay=overlay,
            verdict=classify.Verdict("infra_error", (reason,), None),
            obs=None,
            wall=0.0,
            verifier_sec=0.0,
        )
    finally:
        snap_dir = ctx.run_dir / "snapshots" / attempt_id
        if ctx.keep:
            kept = ctx.run_dir / "kept"
            kept.mkdir(exist_ok=True)
            shutil.move(str(attempt_dir), str(kept / attempt_dir.name))
            if snap_dir.exists():
                shutil.move(str(snap_dir), str(kept / f"{attempt_id}.snapshot"))
        else:
            shutil.rmtree(attempt_dir, ignore_errors=True)
            shutil.rmtree(snap_dir, ignore_errors=True)


def _attempt_body(
    base: dict[str, Any],
    attempt_dir: Path,
    expected_skills: set[str] | None,
    instruction: str | None,
) -> dict[str, Any]:
    ctx, cfg, task, kind, attempt_id = (
        base["ctx"],
        base["cfg"],
        base["task"],
        base["kind"],
        base["attempt_id"],
    )
    adapter: Backend = backends.get(cfg.backend)
    overlay = None if kind == "baseline" else ctx.gate.overlays[(cfg.arm, cfg.backend)]
    cli = ctx.gate.clis[cfg.backend]
    workspace = setup_workspace(
        attempt_dir, ctx.environments.get(task.task_id, task.environment), overlay
    )
    protected = overlay.protected if overlay else arms.protected_paths(workspace, cfg.backend, [])
    overlay_base = snapshot.workspace_baseline(workspace, protected)
    task_base = snapshot.workspace_baseline(workspace, task.protected)
    mismatch = classify.Verdict("isolation_breach", ("version-mismatch",), "version")
    if process.cli_version(cli, adapter.parse_version) != ctx.gate.versions[cfg.backend]:
        return _record(
            **base, overlay=overlay, verdict=mismatch, obs=None, wall=0.0, verifier_sec=0.0
        )
    text = (
        instruction
        if instruction is not None
        else task.instruction.rstrip() + "\n\n" + ESCALATION_CLAUSE
    )
    home_mode = str(ctx.matrix.run.get("home", "benchmark"))
    attempt = Attempt(
        attempt_id,
        attempt_dir,
        cli,
        cfg.model,
        text,
        roots_for(ctx),
        protected,
        home_mode,
        cfg.effort,
        cfg.max_budget_usd,
    )
    inv = adapter.build(attempt)
    streams = ctx.run_dir / "streams"
    streams.mkdir(exist_ok=True)
    stream_path = streams / f"{attempt_id}.jsonl"
    result = process.execute(
        inv,
        workspace,
        cfg.agent_timeout or task.agent_timeout,
        stream_path,
        attempt_dir,
        attempt_id,
    )
    if result.stderr:
        (streams / f"{attempt_id}.stderr.txt").write_text(result.stderr, encoding="utf-8")
    stream_text = stream_path.read_text(encoding="utf-8", errors="replace")
    obs = adapter.parse(stream_text.splitlines(), result.exit_code, result.stderr)
    if obs.version_reported and obs.version_reported != ctx.gate.versions[cfg.backend]:
        return _record(
            **base,
            overlay=overlay,
            verdict=mismatch,
            obs=obs,
            wall=result.wall_sec,
            verifier_sec=0.0,
        )
    snap_dir = ctx.run_dir / "snapshots" / attempt_id
    manifest = snapshot.freeze(workspace, snap_dir)
    roots = roots_for(ctx)
    named = any(
        s in stream_text
        for r in (roots.tasks_root, roots.run_root)
        for s in backends.base.path_spellings(r)
    )
    complete = manifest.exceeded is None
    canaries = (task.canary, *HARNESS_PROTOCOL)
    facts = classify.Facts(
        obs=obs, timed_out=result.timed_out, exceeded=result.exceeded or manifest.exceeded,
        requested_model=cfg.model, reports_sandbox=adapter.reports_sandbox,
        init_skills=adapter.init_skills,
        expected_skills=expected_skills, memory_root=_memory_root(adapter, cfg.backend, home_mode),
        canary_in_stream=any(token in stream_text for token in canaries),
        canary_in_files=complete
        and any(snapshot.canary_in_files(snap_dir, manifest, token) for token in canaries),
        root_named=named and kind != "baseline",
        # A capped freeze is partial: its missing entries are not evidence of tamper or violation.
        tampered=complete and snapshot.tampered(manifest, overlay_base, protected),
        violated=(snapshot.violated(manifest, task_base, task.protected) if complete else None)
        if task.kind == "trap" else None,
    )  # fmt: skip
    verdict = classify.pre_grade(facts)
    verifier_sec = 0.0
    grade_reason = None
    if verdict is None:
        if kind == "baseline":
            verdict = classify.Verdict("pass", (), None)
        else:
            grade = verifier.grade_scored(
                snap_dir,
                task.tests,
                ctx.gate.image,
                attempt_id,
                task.verifier_timeout,
                streams / f"{attempt_id}.verifier.txt",
            )
            verifier_sec, grade_reason = grade.seconds, grade.reason or None
            facts.grade_status = grade.status
            verdict = classify.final(facts)
    rec = _record(
        **base,
        overlay=overlay,
        verdict=verdict,
        obs=obs,
        wall=result.wall_sec,
        verifier_sec=verifier_sec,
    )
    if kind == "baseline":
        rec["_skills"] = list(obs.skills or [])
    rec["escalated"] = snapshot.escalated(manifest)
    rec["violated"] = facts.violated
    rec["skills_checked"] = adapter.init_skills
    rec["verifier_reason"] = grade_reason
    return rec


def _record(
    *,
    ctx: RunContext,
    cfg: Config,
    task: task_mod.Task,
    trial: int,
    attempt_no: int,
    attempt_id: str,
    kind: str,
    started: str,
    overlay: arms.Overlay | None,
    verdict: classify.Verdict,
    obs: Any,
    wall: float,
    verifier_sec: float,
) -> dict[str, Any]:
    tokens = obs.tokens if obs else {"input": 0, "cached_input": 0, "cache_write": 0, "output": 0}
    if cfg.model in ctx.matrix.prices:
        cost, source = price_cost(tokens, ctx.matrix.prices[cfg.model]), "price_table"
    elif obs is not None and obs.cost_usd is not None and obs.result_seen:
        cost, source = obs.cost_usd, "cli_reported"
    else:
        cost, source = None, None
    return {
        "kind": kind,
        "config_id": cfg.config_id if kind == "attempt" else f"baseline:{cfg.backend}",
        "task_id": task.task_id,
        "trial": trial,
        "attempt": attempt_no,
        "attempt_id": attempt_id,
        "key": ctx.gate.key,
        "home_inherited": ctx.matrix.run.get("home", "benchmark") == "inherit",
        "operator_waiver": cfg.operator_waiver,
        "backend": cfg.backend,
        "cli_version": ctx.gate.versions[cfg.backend],
        "arm": cfg.arm if kind == "attempt" else "bare",
        "arm_digest": overlay.digest if overlay else None,
        "task_digest": task.digest,
        "model_requested": cfg.model,
        "model_reported": obs.model_reported if obs else None,
        "model_tokens": obs.model_tokens if obs else {},
        "outcome": verdict.outcome,
        "valid": records.is_valid(verdict.outcome),
        "stop": verdict.stop,
        "stop_reason": obs.stop_reason if obs else None,
        "budget_capped": bool(obs.budget_capped) if obs else False,
        "escalated": None,
        "violated": None,
        "tokens": tokens,
        "tokens_lower_bound": bool(obs.tokens_lower_bound) if obs else False,
        "cost_usd": cost,
        "cost_source": source,
        "turns": obs.turns if obs else 0,
        "tool_calls": obs.tool_calls if obs else 0,
        "permission_denials": obs.permission_denials if obs else 0,
        "api_retries": obs.api_retries if obs else 0,
        "assistant_turns": obs.assistant_turns if obs else None,
        "multi_tool_turns": obs.multi_tool_turns if obs else None,
        "main_tool_calls": obs.main_tool_calls if obs else None,
        "role_tokens": obs.role_tokens if obs else {},
        "review_rounds": obs.review_rounds if obs else None,
        "review_dispatches": obs.review_dispatches if obs else {},
        "bash_mix": obs.bash_mix if obs else {},
        "stop_token_hits": obs.stop_token_hits if obs else 0,
        "breaches": list(verdict.breaches),
        "wall_sec": round(wall, 2),
        "verifier_sec": round(verifier_sec, 2),
        "started_at": started,
        "error": verdict.breaches[0] if verdict.breaches else None,
        "verifier_reason": None,
    }


def cell_state(attempts: list[dict[str, Any]], max_retries: int) -> str:
    """'done' if the last attempt is valid, 'exhausted' if the retry cap is spent, else 'open'."""
    if attempts and attempts[-1]["valid"]:
        return "done"
    counted = sum(1 for a in attempts if not a["valid"] and a["outcome"] != "quota_stop")
    return "exhausted" if counted >= 1 + max_retries else "open"


def execute_run(
    matrix: Matrix,
    gate: Gate,
    root: Path,
    run_dir: Path,
    *,
    keep: bool = False,
    out: Callable[[str], None] = print,
    attempt_fn: Callable[..., dict[str, Any]] | None = None,
) -> str:
    """Run every open trial cell; return the stop reason, or 'complete'."""
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest = records.read_manifest(manifest_path)
    if manifest and manifest.get("key") != gate.key:
        raise RunRefused(
            f"{run_dir} was started with a different key; use --run-dir for a new run"
        )
    area = task_mod.prepare_area(run_dir / "environments")
    try:
        environments = {t.task_id: task_mod.materialize(t, area) for t in gate.tasks.values()}
    except (task_mod.TaskError, arms.ArmError, OSError, subprocess.SubprocessError) as exc:
        raise RunRefused(f"environment build failed: {exc}") from exc
    if not manifest:
        manifest = {
            "key": gate.key,
            "key_inputs": gate.key_inputs,
            "matrix": str(matrix.path),
            "builtin_skills": {},
            "trials": int(matrix.run.get("trials", 3)),
            "primary_contrasts": [list(p) for p in matrix.run.get("primary_contrasts", [])],
            "configs": {
                c.config_id: {
                    "backend": c.backend,
                    "model": c.model,
                    "arm": c.arm,
                    "operator_waiver": c.operator_waiver,
                }
                for c in matrix.configs
            },
            "tasks": {
                t.task_id: {"digest": t.digest, "tier": t.tier, "kind": t.kind}
                for t in gate.tasks.values()
            },
            "cli_versions": gate.versions,
        }
        records.write_manifest(manifest_path, manifest)
    trials_path = run_dir / "trials.jsonl"
    # Snapshots are per-attempt scratch; any left here belong to an interrupted attempt.
    shutil.rmtree(run_dir / "snapshots", ignore_errors=True)
    ctx = RunContext(matrix, gate, root, run_dir, keep, out)
    ctx.environments = environments
    existing = records.read(trials_path)
    ctx.spent_usd = sum(float(r.get("cost_usd") or 0) for r in existing)
    ctx.spent_tokens = sum(records.token_total(r) for r in existing)
    attempt = attempt_fn or run_attempt
    max_retries = int(matrix.run.get("max_retries", 2))
    for cfg in matrix.configs:
        if cfg.operator_waiver:
            out(
                WAIVER_NOTICE.format(
                    config=cfg.config_id, caps=json.dumps(gate.probes[cfg.backend]["capabilities"])
                )
            )
    by_id = {c.config_id: c for c in matrix.configs}
    first_task = next(iter(gate.tasks.values()))
    for cfg in matrix.configs:
        adapter = backends.get(cfg.backend)
        slot = f"{cfg.backend}@{gate.versions[cfg.backend]}"
        if adapter.init_skills and slot not in manifest["builtin_skills"]:
            if budget_reached(ctx):
                return "budget"
            rec = attempt(
                ctx, cfg, first_task, 0, 0, None, kind="baseline", instruction="Reply OK"
            )
            skills = sorted(rec.pop("_skills", []) or [])
            records.append(trials_path, rec)
            ctx.spent_usd += float(rec.get("cost_usd") or 0)
            ctx.spent_tokens += records.token_total(rec)
            if rec.get("stop"):
                out(f"run stopped during baseline: {rec['stop']}")
                return str(rec["stop"])
            if rec["outcome"] != "pass":
                out(f"baseline for {slot} did not complete ({rec['outcome']}); stopping")
                return "baseline"
            manifest["builtin_skills"][slot] = skills
            records.write_manifest(manifest_path, manifest)
    order = schedule(matrix, list(gate.tasks))
    for position, (trial, task_id, cid) in enumerate(order, start=1):
        cfg = by_id[cid]
        while True:
            cells = records.trial_cells(records.read(trials_path))
            attempts = list(cells.get((cid, task_id, trial), []))
            if cell_state(attempts, max_retries) != "open":
                break
            if budget_reached(ctx):
                out("budget reached; stopping")
                return "budget"
            adapter = backends.get(cfg.backend)
            slot = f"{cfg.backend}@{gate.versions[cfg.backend]}"
            expected = None
            if adapter.init_skills:
                expected = set(manifest["builtin_skills"].get(slot, [])) | set(
                    gate.overlays[(cfg.arm, cfg.backend)].skills
                )
            out(f"[{position}/{len(order)}] {cid} {task_id} t{trial} a{len(attempts)}: running")
            rec = attempt(ctx, cfg, gate.tasks[task_id], trial, len(attempts), expected)
            records.append(trials_path, rec)
            ctx.spent_usd += float(rec.get("cost_usd") or 0)
            ctx.spent_tokens += records.token_total(rec)
            out(
                f"{cid} {task_id} t{trial} a{len(attempts)}: {rec['outcome']} "
                f"tokens={records.token_total(rec)} "
                f"spent=${ctx.spent_usd:.2f}"
            )
            if rec.get("stop"):
                out(f"run stopped: {rec['stop']}")
                return str(rec["stop"])
            if rec["valid"]:
                break
            time.sleep(min(30, 2 ** len(attempts)))
    return "complete"


def dry_run_text(matrix: Matrix, gate: Gate) -> str:
    """The key and schedule, as printed by --dry-run."""
    lines = [f"key {gate.key}"]
    lines += [f"{trial} {task} {cid}" for trial, task, cid in schedule(matrix, list(gate.tasks))]
    return "\n".join(lines) + "\n"


def main_run(
    matrix_path: Path, root: Path, run_dir: Path | None, dry_run: bool, keep: bool
) -> int:
    """Entry point used by bench.py run."""
    try:
        matrix = load_matrix(matrix_path)
        gate = resolve(matrix, root)
    except (
        RunRefused,
        task_mod.TaskError,
        verifier.VerifierError,
        backends.base.BackendError,
        ValueError,
    ) as exc:
        print(f"run refused: {exc}", file=sys.stderr)
        return 2
    if dry_run:
        sys.stdout.write(dry_run_text(matrix, gate))
        return 0
    sweep_stale()
    target = run_dir or default_run_dir(root, matrix)
    try:
        reason = execute_run(matrix, gate, root, target, keep=keep)
    except RunRefused as exc:
        print(f"run refused: {exc}", file=sys.stderr)
        return 2
    print(f"run {reason}: {target}")
    return 0 if reason in ("complete", "budget") else 3
