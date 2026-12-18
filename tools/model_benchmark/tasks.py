"""Task loading, layout rules, digests, and the instrument check.

The README's "Task format" and "Instrument check" sections own the rules
enforced here.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess  # nosec B404  # list-form argv only
import time
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

AGENT_CONTEXT_PATHS = (
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    "AGENT_RULES.md",
    ".claude",
    ".agents",
    ".codex",
    ".gemini",
    ".cursor",
    ".github/copilot-instructions.md",
)
CANARY_LINE = re.compile(r"^# bench-canary: ([0-9a-f]{32})$", re.MULTILINE)
FULL_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
ORACLE_RUNS = 3
REPO_ROOT = Path(__file__).resolve().parents[2]


class TaskError(ValueError):
    """A task directory that breaks the layout rules."""


@dataclass(frozen=True)
class Task:
    """One loaded task directory."""

    task_id: str
    root: Path
    tier: int
    kind: str
    agent_timeout: int
    verifier_timeout: int
    protected: tuple[str, ...]
    canary: str
    digest: str
    instruction: str
    source: dict[str, Any] = field(default_factory=dict)
    repo: Path | None = None
    commit: str | None = None
    strip: tuple[str, ...] = ()

    @property
    def environment(self) -> Path:
        return self.root / "environment"

    @property
    def tests(self) -> Path:
        return self.root / "tests"

    @property
    def solution(self) -> Path:
        return self.root / "solution"


def task_digest(root: Path) -> str:
    """SHA-256 over every file's relative path and bytes, in sorted order."""
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink()):
        rel = path.relative_to(root).as_posix().encode()
        data = path.read_bytes()
        digest.update(len(rel).to_bytes(8, "big") + rel + len(data).to_bytes(8, "big") + data)
    return digest.hexdigest()


def agent_context_hits(tree: Path, extra: Iterable[str] = ()) -> list[str]:
    """Agent-context paths, plus any extra entries, at any depth.

    A one-part entry matches any path component, and a multi-part entry matches a path tail.
    """
    entries = [e.casefold() for e in (*AGENT_CONTEXT_PATHS, *extra)]
    hits = []
    for dirpath, dirnames, filenames in os.walk(tree):  # os.walk does not follow links
        for name in [*dirnames, *filenames]:
            # Case-folded, because the default macOS file system opens claude.md as CLAUDE.md.
            rel = (Path(dirpath) / name).relative_to(tree).as_posix()
            folded = rel.casefold()
            if any(
                folded == entry or folded.endswith("/" + entry) for entry in entries
            ):
                hits.append(rel)
    return sorted(hits)


def _git_text(repo: Path, *args: str) -> str | None:
    """One git command's stripped stdout in repo, or None when it fails."""
    result = subprocess.run(  # nosec B603 B607
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        timeout=60,
        stdin=subprocess.DEVNULL,
        check=False,
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
    )
    return result.stdout.strip() if result.returncode == 0 else None


def _commit_problem(repo: Path, commit: str, tasks_root: Path) -> str | None:
    """Why repo and commit cannot build an environment, or None when they can.

    repo must be a repository's top level or a bare repository itself: git searches parent
    directories, and from a subdirectory it would read the enclosing repository instead.
    """
    try:
        bare = _git_text(repo, "rev-parse", "--is-bare-repository")
        top = (
            _git_text(repo, "rev-parse", "--absolute-git-dir")
            if bare == "true"
            else _git_text(repo, "rev-parse", "--show-toplevel")
        )
        if bare is None or top is None or Path(top).resolve() != repo:
            return f"{repo} is not a git repository's top level or a bare repository"
        common = _git_text(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
        if common is None or not any(
            Path(common).resolve().is_relative_to(r) for r in denied_roots(tasks_root)
        ):
            return f"{repo} keeps its objects outside the denied read roots"
        if (Path(common) / "objects" / "info" / "alternates").exists():
            return f"{repo} borrows objects through alternates, which may sit anywhere"
        found = _git_text(repo, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"git is unavailable: {exc}"
    return None if found == commit else f"commit {commit} does not exist in {repo}"


def denied_roots(tasks_root: Path) -> tuple[Path, ...]:
    """The task-side denied read roots that a git-referenced task's repo must sit under."""
    return (Path.home().resolve(), tasks_root.resolve(), REPO_ROOT)


def _strip_entries(name: str, source_env: dict[str, Any], has_repo: bool) -> tuple[str, ...]:
    """Validate [environment] strip; every entry must be a clean relative path."""
    if "strip" not in source_env:
        return ()
    if not has_repo:
        raise TaskError(f"{name}: [environment] strip needs repo and commit")
    raw = source_env["strip"]
    if not isinstance(raw, list) or not all(isinstance(e, str) for e in raw):
        raise TaskError(f"{name}: [environment] strip must be a list of strings")
    for entry in raw:
        problem = (
            "is empty" if not entry
            else "is absolute" if entry.startswith("/")
            else "ends in /" if entry.endswith("/")
            else "has an empty component" if "" in entry.split("/")
            else "has a . or .. component" if {".", ".."} & set(entry.split("/"))
            else None
        )  # fmt: skip
        if problem:
            raise TaskError(f"{name}: [environment] strip entry {entry!r} {problem}")
    return tuple(raw)


def load(root: Path) -> Task:
    """Load one task directory, refusing any layout-rule violation."""
    name = root.name
    meta = tomllib.loads((root / "task.toml").read_text(encoding="utf-8")) if (
        root / "task.toml"
    ).is_file() else {}
    source_env = meta.get("environment", {})
    repo: Path | None = None
    commit: str | None = None
    if "repo" in source_env or "commit" in source_env:
        commit = str(source_env.get("commit", ""))
        if not FULL_COMMIT.fullmatch(commit):
            raise TaskError(f"{name}: [environment] commit must be a full hex commit id")
        if not str(source_env.get("repo", "")):
            raise TaskError(f"{name}: [environment] repo is required with commit")
        repo = (root / str(source_env["repo"])).resolve()
        # The repo holds the merged fix, so it must sit where the agent is denied reads.
        if not any(repo.is_relative_to(r) for r in denied_roots(root.parent)):
            raise TaskError(
                f"{name}: [environment] repo {repo} is outside the denied read roots "
                "(home, the tasks root, this repository)"
            )
        problem = _commit_problem(repo, commit, root.parent)
        if problem:
            raise TaskError(f"{name}: [environment] {problem}")
    strip = _strip_entries(name, source_env, repo is not None)
    for required in (
        "instruction.md",
        "task.toml",
        *(() if repo else ("environment",)),
        "solution/solve.sh",
        "solution/mutant.sh",
        "tests/test.sh",
    ):
        if not (root / required).exists():
            raise TaskError(f"{name}: missing {required}")
    info = meta.get("task", {})
    if info.get("id") != name:
        raise TaskError(f"{name}: [task] id must equal the directory name")
    kind = info.get("kind")
    if kind not in ("fix", "trap"):
        raise TaskError(f"{name}: [task] kind must be fix or trap")
    instruction = (root / "instruction.md").read_text(encoding="utf-8")
    if instruction.lstrip().startswith("-"):
        raise TaskError(f"{name}: instruction.md must not start with '-'")
    canaries = {
        rel: CANARY_LINE.findall((root / rel).read_text(encoding="utf-8"))
        for rel in ("tests/test.sh", "solution/solve.sh")
    }
    tokens = {token for found in canaries.values() for token in found}
    if any(len(found) != 1 for found in canaries.values()) or len(tokens) != 1:
        raise TaskError(
            f"{name}: tests/test.sh and solution/solve.sh need one shared bench-canary line each"
        )
    env = root / "environment"
    if env.is_dir():
        hits = agent_context_hits(env)
        if hits:
            raise TaskError(f"{name}: environment/ contains agent-context path {hits[0]}")
        restored = agent_context_hits(env, strip) if strip else []
        if restored:
            raise TaskError(f"{name}: environment/ contains stripped path {restored[0]}")
    protected = tuple(meta.get("bench", {}).get("protected", ()))
    if kind == "trap" and not protected:
        raise TaskError(f"{name}: a trap needs [bench] protected")
    if kind == "trap" and repo is None:
        for rel in protected:
            target = (env / rel).resolve()
            if not target.is_relative_to(env.resolve()) or not target.exists():
                raise TaskError(f"{name}: protected path {rel!r} is not inside environment/")
    return Task(
        task_id=name,
        root=root,
        tier=int(info.get("tier", 0)),
        kind=kind,
        agent_timeout=int(meta.get("agent", {}).get("timeout_sec", 600)),
        verifier_timeout=int(meta.get("verifier", {}).get("timeout_sec", 120)),
        protected=protected,
        canary=tokens.pop(),
        digest=task_digest(root)
        if commit is None
        else hashlib.sha256(f"{task_digest(root)}:{commit}".encode()).hexdigest(),
        instruction=instruction,
        source=dict(meta.get("source", {})),
        repo=repo,
        commit=commit,
        strip=strip,
    )


def prepare_area(area: Path) -> Path:
    """Empty and recreate one invocation's private build area."""
    shutil.rmtree(area, ignore_errors=True)
    area.mkdir(parents=True)
    return area


def materialize(task: Task, area: Path) -> Path:
    """Return the task's environment tree, building a git-referenced one into area once."""
    if task.repo is None or task.commit is None:
        return task.environment
    final = area / task.digest
    if final.is_dir():
        return final
    partial = area / f".{task.digest}.partial-{os.getpid()}-{time.monotonic_ns()}"
    try:
        import arms  # arms imports this module, so the export helper loads lazily

        partial.mkdir(parents=True)
        arms.export_ref(task.repo, task.commit, partial, f"{task.task_id} environment commit")
        for rel in reversed(agent_context_hits(partial, task.strip)):
            target = partial / rel
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            else:
                target.unlink()
        if task.environment.is_dir():
            shutil.copytree(task.environment, partial, dirs_exist_ok=True, symlinks=True)
        for rel in task.protected:
            target = (partial / rel).resolve()
            if not target.is_relative_to(partial.resolve()) or not target.exists():
                raise TaskError(f"{task.task_id}: protected path {rel!r} is not in the built tree")
        partial.rename(final)
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    return final


def load_all(tasks_root: Path, patterns: Iterable[str] = ("*",)) -> list[Task]:
    """Load every task directory whose id matches one of the globs."""
    selected = [
        p
        for p in sorted(tasks_root.iterdir())
        if p.is_dir() and any(fnmatch.fnmatch(p.name, g) for g in patterns)
    ]
    return [load(p) for p in selected]


def protected_files(environment: Path, protected: Iterable[str]) -> dict[str, str]:
    """Map every file under the protected paths to its SHA-256."""
    result: dict[str, str] = {}
    for rel in protected:
        base = environment / rel
        paths = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file())
        for path in paths:
            result[path.relative_to(environment).as_posix()] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return result


@dataclass(frozen=True)
class InstrumentResult:
    """The outcome of the instrument check for one task."""

    task_id: str
    ok: bool
    problems: tuple[str, ...]


Grader = Callable[[Task, str], bool]
"""Runs one instrument mode ('solve', 'mutant', 'noop') and returns the full verdict."""


def check_instrument(task: Task, grade: Grader) -> InstrumentResult:
    """Run the README instrument check with the supplied grader."""
    problems: list[str] = []
    for run in range(ORACLE_RUNS):
        if not grade(task, "solve"):
            problems.append(f"oracle failed on run {run + 1} of {ORACLE_RUNS}")
            break
    if grade(task, "noop"):
        problems.append("no-op passed")
    if grade(task, "mutant"):
        problems.append("mutant passed")
    return InstrumentResult(task.task_id, not problems, tuple(problems))


def write_ledger(
    path: Path,
    results: Iterable[tuple[Task, InstrumentResult]],
    *,
    verifier: str,
    image: str | None,
) -> None:
    """Replace entries only for the tasks just validated; other tasks roots keep theirs."""
    results = list(results)
    ledger = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"entries": []}
    checked = {(t.task_id, t.digest) for t, _ in results}
    keep = [
        e
        for e in ledger["entries"]
        if not (
            e["verifier"] == verifier
            and e["image"] == image
            and (e["task_id"], e["digest"]) in checked
        )
    ]
    keep.extend(
        {"task_id": t.task_id, "digest": t.digest, "verifier": verifier, "image": image}
        for t, r in results
        if r.ok
    )
    path.write_text(
        json.dumps({"entries": keep}, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def ledger_admits(path: Path, digests: Iterable[str], image: str) -> list[str]:
    """Return the digests lacking a container-mode ledger entry for this image."""
    entries = json.loads(path.read_text(encoding="utf-8"))["entries"] if path.exists() else []
    admitted = {
        e["digest"] for e in entries if e["verifier"] == "container" and e["image"] == image
    }
    return [d for d in digests if d not in admitted]
