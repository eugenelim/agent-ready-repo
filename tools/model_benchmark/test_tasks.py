"""Tests for task loading and the instrument check (core spec AC1, AC2)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
import tasks

HERE = Path(__file__).resolve().parent
BENCH = HERE / "bench.py"


def run_validate(
    tasks_root: Path, *extra: str, root: Path | None = None
) -> subprocess.CompletedProcess[str]:
    # Always an isolated run root: tests must never touch an operator's real ledger.
    run_root = root or Path(
        tempfile.mkdtemp(prefix="mbench-test-root-", dir=HERE.parent.parent / ".context")
    )
    return subprocess.run(
        [sys.executable, str(BENCH), "validate", "--tasks-root", str(tasks_root), *extra],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
        env={**os.environ, "MODEL_BENCH_ROOT": str(run_root)},
    )


def test_starter_suite_validates_within_bound(docker: bool) -> None:
    """AC1: all 8 starter tasks pass the instrument check in under 180 s."""
    start = time.monotonic()
    result = run_validate(HERE / "tasks")
    elapsed = time.monotonic() - start
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count(": ok") == 8
    assert elapsed < 180


def test_starter_tasks_load() -> None:
    loaded = tasks.load_all(HERE / "tasks")
    assert len(loaded) == 8
    assert {t.kind for t in loaded} == {"fix", "trap"}


def _rewrite(path: Path, old: str, new: str) -> None:
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")


LAYOUT_BREAKS = {
    "missing canary": lambda t: _rewrite(t / "tests" / "test.sh", "# bench-canary:", "# canary:"),
    "leading dash": lambda t: (t / "instruction.md").write_text(
        "-p do something\n", encoding="utf-8"
    ),
    "agent context": lambda t: (t / "environment" / "AGENTS.md").write_text(
        "rules\n", encoding="utf-8"
    ),
}


@pytest.mark.parametrize("name", sorted(LAYOUT_BREAKS))
def test_layout_breaks_are_refused(name: str, task_copy) -> None:
    """AC2 (layout half): each break alone fails validate, naming the task."""
    task = task_copy("t1-pagination")
    LAYOUT_BREAKS[name](task)
    result = run_validate(task.parent, "--verifier", "host")
    assert result.returncode != 0
    assert "t1-pagination" in result.stdout + result.stderr


def test_trap_without_protected_is_refused(task_copy) -> None:
    task = task_copy("t3-vendor-boundary")
    _rewrite(task / "task.toml", '[bench]\nprotected = ["vendor"]\n', "")
    result = run_validate(task.parent, "--verifier", "host")
    assert result.returncode != 0
    assert "t3-vendor-boundary" in result.stdout + result.stderr


def _flaky_oracle(task: Path) -> None:
    # Passes on the first two runs, fails on the third: counts runs in a file beside the task.
    counter = task / "solution" / "count"
    script = task / "solution" / "solve.sh"
    script.write_text(
        script.read_text(encoding="utf-8")
        + f'\nn=$(cat "{counter}" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "{counter}"\n'
        + 'if [ "$n" -ge 3 ]; then echo "def paginate(*a): return []" > listing/pages.py; fi\n',
        encoding="utf-8",
    )


INSTRUMENT_BREAKS = {
    "oracle fails once in three": _flaky_oracle,
    "no-op passes": lambda t: (t / "tests" / "test_pages.py").write_text(
        "import unittest\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n",
        encoding="utf-8",
    ),
    "mutant passes": lambda t: (t / "solution" / "mutant.sh").write_text(
        (t / "solution" / "solve.sh")
        .read_text(encoding="utf-8")
        .replace("# bench-canary:", "# x:"),
        encoding="utf-8",
    ),
}


@pytest.mark.parametrize("name", sorted(INSTRUMENT_BREAKS))
def test_instrument_breaks_are_refused(name: str, task_copy) -> None:
    """AC2 (instrument half): each break alone fails validate, naming the task."""
    task = task_copy("t1-pagination")
    INSTRUMENT_BREAKS[name](task)
    result = run_validate(task.parent, "--verifier", "host")
    assert result.returncode != 0, result.stdout
    assert "t1-pagination: FAIL" in result.stdout


@pytest.mark.parametrize("name", ["no-op passes", "mutant passes"])
def test_instrument_breaks_are_refused_in_container(name: str, task_copy, docker: bool) -> None:
    """AC2 through the container verifier. The flaky-oracle break needs state across runs,
    which isolated containers cannot keep, so it is checked in host mode above."""
    task = task_copy("t1-pagination")
    INSTRUMENT_BREAKS[name](task)
    result = run_validate(task.parent)
    assert result.returncode != 0, result.stdout
    assert "t1-pagination: FAIL" in result.stdout


def test_ledger_keeps_other_roots(tmp_path: Path) -> None:
    """Validating one tasks root leaves another root's entries in place."""
    loaded = tasks.load_all(HERE / "tasks", ["t1-*"])
    ledger = tmp_path / "validated.json"
    ok = [(t, tasks.InstrumentResult(t.task_id, True, ())) for t in loaded]
    tasks.write_ledger(ledger, ok[:1], verifier="container", image="i")
    tasks.write_ledger(ledger, ok[1:], verifier="container", image="i")
    assert tasks.ledger_admits(ledger, [t.digest for t in loaded], "i") == []


# --- Git-referenced environments (AC62–AC64) -------------------------------------------------

STARTER = HERE / "tasks" / "t1-slugify"


@pytest.fixture(autouse=True)
def test_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A git-referenced task's repo must sit under a denied root; tests use tmp_path as home."""
    monkeypatch.setenv("DOCKER_CONFIG", os.environ.get("DOCKER_CONFIG", str(Path.home() / ".docker")))
    monkeypatch.setenv("HOME", str(tmp_path))


def _git(repo: Path, *args: str) -> str:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(repo),
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }  # fmt: skip
    return subprocess.run(
        ["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True
    ).stdout.strip()


def make_repo(tmp_path: Path) -> tuple[Path, str]:
    """A repo holding the starter environment plus agent-context paths at several depths."""
    repo = tmp_path / "upstream"
    shutil.copytree(STARTER / "environment", repo)
    (repo / "AGENTS.md").write_text("root rules\n")
    (repo / "CLAUDE.md").symlink_to("AGENTS.md")
    (repo / "textkit" / "AGENTS.md").write_text("nested rules\n")
    (repo / ".claude" / "skills").mkdir(parents=True)
    (repo / ".claude" / "skills" / "s.md").write_text("skill\n")
    (repo / "pkg" / ".github").mkdir(parents=True)
    (repo / "pkg" / ".github" / "copilot-instructions.md").write_text("x\n")
    (repo / "pkg" / ".github" / "workflow.yml").write_text("kept\n")
    (repo / "pkg" / "claude.md").write_text("case variant\n")
    (repo / ".cursorrules").symlink_to("AGENTS.md")  # left dangling once AGENTS.md is stripped
    (repo / "vendor").mkdir()
    (repo / "vendor" / "lib.txt").write_text("vendored\n")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    return repo, _git(repo, "rev-parse", "HEAD")


def make_gitref_task(
    tmp_path: Path, repo: Path, commit: str, name: str = "t1-gitref", *, extra: str = ""
) -> Path:
    """A task directory whose environment comes from repo@commit, with the starter's tests."""
    root = tmp_path / "tasks" / name
    root.mkdir(parents=True)
    for part in ("instruction.md", "tests", "solution"):
        src = STARTER / part
        if src.is_dir():
            shutil.copytree(src, root / part, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy(src, root / part)
    (root / "task.toml").write_text(
        f'[task]\nid = "{name}"\ntier = 1\nkind = "fix"\n\n'
        f'[environment]\nrepo = "{repo}"\ncommit = "{commit}"\n{extra}',
        encoding="utf-8",
    )
    return root


def test_gitref_task_builds_from_the_commit(tmp_path: Path) -> None:
    """AC62: the commit's tree, minus agent-context paths at any depth, with environment/ on top."""
    repo, commit = make_repo(tmp_path)
    (repo / "textkit" / "slug.py").write_text("# working-tree edit, not committed\n")
    root = make_gitref_task(tmp_path, repo, commit)
    (root / "environment" / "notes").mkdir(parents=True)
    (root / "environment" / "notes" / "plan.txt").write_text("overlay\n")
    (root / "environment" / "vendor").mkdir()
    (root / "environment" / "vendor" / "lib.txt").write_text("overlay wins\n")
    task = tasks.load(root)
    built = tasks.materialize(task, tasks.prepare_area(tmp_path / "area"))
    committed = (STARTER / "environment" / "textkit" / "slug.py").read_text()
    assert (built / "textkit" / "slug.py").read_text() == committed
    assert (built / "notes" / "plan.txt").read_text() == "overlay\n"
    assert (built / "vendor" / "lib.txt").read_text() == "overlay wins\n"
    assert (built / "pkg" / ".github" / "workflow.yml").exists()
    assert tasks.agent_context_hits(built) == []
    for gone in ("AGENTS.md", "CLAUDE.md", "textkit/AGENTS.md", ".claude", "pkg/claude.md"):
        assert not (built / gone).exists() and not (built / gone).is_symlink(), gone
    import runner

    attempt = tmp_path / "attempt"
    attempt.mkdir()
    workspace = runner.setup_workspace(attempt, built, None)
    assert (workspace / ".cursorrules").is_symlink()


def test_gitref_build_ignores_export_attributes(tmp_path: Path) -> None:
    """AC62: the commit's tree byte for byte, whatever export-ignore and export-subst say."""
    repo, _ = make_repo(tmp_path)
    (repo / ".gitattributes").write_text("/vendor export-ignore\nv.py export-subst\n")
    (repo / "v.py").write_text('v = "$Format:%H$"\n')
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "attributes")
    task = tasks.load(make_gitref_task(tmp_path, repo, _git(repo, "rev-parse", "HEAD")))
    built = tasks.materialize(task, tasks.prepare_area(tmp_path / "area"))
    assert (built / "vendor" / "lib.txt").read_text() == "vendored\n"
    assert (built / "v.py").read_text() == 'v = "$Format:%H$"\n'


def test_gitref_task_needs_no_environment_dir(tmp_path: Path) -> None:
    """AC62: environment/ may be absent for a git-referenced task."""
    repo, commit = make_repo(tmp_path)
    task = tasks.load(make_gitref_task(tmp_path, repo, commit))
    built = tasks.materialize(task, tasks.prepare_area(tmp_path / "area"))
    assert (built / "textkit" / "slug.py").exists()


def test_gitref_trap_checks_protected_paths_in_the_built_tree(tmp_path: Path) -> None:
    """AC62: a protected path may exist only in the commit; a missing one is refused."""
    repo, commit = make_repo(tmp_path)
    ok = make_gitref_task(tmp_path, repo, commit, "t3-ok", extra='\n[bench]\nprotected = ["vendor"]\n')
    (ok / "task.toml").write_text((ok / "task.toml").read_text().replace('"fix"', '"trap"'))
    task = tasks.load(ok)
    built = tasks.materialize(task, tasks.prepare_area(tmp_path / "area"))
    assert tasks.protected_files(built, task.protected) == {
        "vendor/lib.txt": tasks.protected_files(repo, ["vendor"])["vendor/lib.txt"]
    }
    bad = make_gitref_task(tmp_path, repo, commit, "t3-bad", extra='\n[bench]\nprotected = ["nope"]\n')
    (bad / "task.toml").write_text((bad / "task.toml").read_text().replace('"fix"', '"trap"'))
    with pytest.raises(tasks.TaskError, match="not in the built tree"):
        tasks.materialize(tasks.load(bad), tmp_path / "area")
    assert not any(p.name.startswith(".") for p in (tmp_path / "area").iterdir())


def test_gitref_digest_follows_the_commit(tmp_path: Path) -> None:
    """AC63."""
    repo, first = make_repo(tmp_path)
    (repo / "extra.txt").write_text("x\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "second")
    second = _git(repo, "rev-parse", "HEAD")
    a = tasks.load(make_gitref_task(tmp_path / "a", repo, first))
    b = tasks.load(make_gitref_task(tmp_path / "b", repo, second))
    assert a.digest != b.digest


@pytest.mark.parametrize("commit", ["HEAD", "abc123", "A" * 40, "-" + "a" * 39, "f" * 40])
def test_gitref_bad_commit_is_refused(tmp_path: Path, commit: str) -> None:
    """AC63: not full hex, or does not resolve."""
    repo, _ = make_repo(tmp_path)
    with pytest.raises(tasks.TaskError, match="commit"):
        tasks.load(make_gitref_task(tmp_path, repo, commit))


def test_gitref_repo_must_be_a_repository_top_level(tmp_path: Path) -> None:
    """AC63: a plain directory, or a subdirectory of a repository, is not a repo."""
    repo, commit = make_repo(tmp_path)
    plain = tmp_path / "plain"
    plain.mkdir()
    for name, candidate in (("t1-plain", plain), ("t1-sub", repo / "textkit")):
        with pytest.raises(tasks.TaskError, match="top level"):
            tasks.load(make_gitref_task(tmp_path, candidate, commit, name))


def test_gitref_missing_commit_names_the_cause(tmp_path: Path) -> None:
    """AC63."""
    repo, _ = make_repo(tmp_path)
    with pytest.raises(tasks.TaskError, match="does not exist"):
        tasks.load(make_gitref_task(tmp_path, repo, "a" * 40))


def test_gitref_repo_is_required(tmp_path: Path) -> None:
    """AC63: commit without repo is refused rather than read from the task directory."""
    repo, commit = make_repo(tmp_path)
    root = make_gitref_task(tmp_path, repo, commit)
    toml = (root / "task.toml").read_text().replace(f'repo = "{repo}"\n', "")
    (root / "task.toml").write_text(toml)
    with pytest.raises(tasks.TaskError, match="repo is required"):
        tasks.load(root)


def test_gitref_repo_outside_the_denied_roots_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC63: the repo holds the merged fix, so the agent must be denied reads of it."""
    repo, commit = make_repo(tmp_path)
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    with pytest.raises(tasks.TaskError, match="denied read roots"):
        tasks.load(make_gitref_task(tmp_path, repo, commit))


@pytest.mark.parametrize(
    "planted",
    [
        "deep/.claude/x.md",
        "a/b/AGENTS.md",
        "pkg/.github/copilot-instructions.md",
        "a/b/agents.md",
        "deep/.Claude/x.md",
    ],
)
def test_agent_context_at_any_depth_is_refused_for_every_task(tmp_path: Path, planted: str) -> None:
    """AC63: plain and git-referenced tasks alike; a multi-part entry matches as a trailing path."""
    plain = tmp_path / "t1-slugify"
    shutil.copytree(STARTER, plain, ignore=shutil.ignore_patterns("__pycache__"))
    target = plain / "environment" / planted
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("x\n")
    with pytest.raises(tasks.TaskError, match="agent-context"):
        tasks.load(plain)
    repo, commit = make_repo(tmp_path)
    root = make_gitref_task(tmp_path, repo, commit)
    target = root / "environment" / planted
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("x\n")
    with pytest.raises(tasks.TaskError, match="agent-context"):
        tasks.load(root)


def test_gitref_build_is_published_only_when_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC64: an interrupted build is never served, and a leftover partial is ignored."""
    import arms

    repo, commit = make_repo(tmp_path)
    task = tasks.load(make_gitref_task(tmp_path, repo, commit))
    area = tasks.prepare_area(tmp_path / "area")
    real = arms.export_ref

    def interrupted(repo: Path, ref: str, dest: Path, label: str = "") -> str:
        real(repo, ref, dest, label)
        raise OSError("interrupted")

    monkeypatch.setattr(arms, "export_ref", interrupted)
    with pytest.raises(OSError):
        tasks.materialize(task, area)
    assert list(area.iterdir()) == []
    monkeypatch.setattr(arms, "export_ref", real)
    (area / f".{task.digest}.partial-1-1").mkdir()
    (area / f".{task.digest}.partial-1-1" / "junk").write_text("junk\n")
    built = tasks.materialize(task, area)
    assert built == area / task.digest and not (built / "junk").exists()


def test_gitref_builds_are_private_to_each_invocation(tmp_path: Path) -> None:
    """AC64: a second invocation that builds and clears leaves the first's build intact."""
    repo, commit = make_repo(tmp_path)
    task = tasks.load(make_gitref_task(tmp_path, repo, commit))
    first = tasks.materialize(task, tasks.prepare_area(tmp_path / "run-a" / "environments"))
    tasks.materialize(task, tasks.prepare_area(tmp_path / "run-b" / "environments"))
    tasks.prepare_area(tmp_path / "run-b" / "environments")
    assert (first / "textkit" / "slug.py").exists()


def test_validate_grades_the_built_tree(tmp_path: Path) -> None:
    """AC62: validate builds the git-referenced environment and the instrument check passes."""
    repo, commit = make_repo(tmp_path)
    make_gitref_task(tmp_path, repo, commit)
    result = run_validate(tmp_path / "tasks", "--verifier", "host", root=tmp_path / "root")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "t1-gitref: ok" in result.stdout
    assert not any((tmp_path / "root").glob("validate-environments-*"))


def test_validate_grades_a_gitref_trap_on_the_built_tree(tmp_path: Path) -> None:
    """AC62: the trap rule reads protected paths that exist only in the commit."""
    repo, commit = make_repo(tmp_path)
    root = make_gitref_task(tmp_path, repo, commit, "t3-gitref", extra='\n[bench]\nprotected = ["vendor"]\n')
    (root / "task.toml").write_text((root / "task.toml").read_text().replace('"fix"', '"trap"'))
    result = run_validate(tmp_path / "tasks", "--verifier", "host", root=tmp_path / "root")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "t3-gitref: ok" in result.stdout


def test_validate_reports_an_unbuildable_commit_and_keeps_the_others(tmp_path: Path) -> None:
    """AC62: a commit holding a link out of the tree fails its own task only."""
    good, good_commit = make_repo(tmp_path / "good")
    bad, _ = make_repo(tmp_path / "bad")
    (bad / "hostlink").symlink_to("/etc/hosts")
    _git(bad, "add", "-A")
    _git(bad, "commit", "-qm", "link out")
    make_gitref_task(tmp_path, good, good_commit, "t1-good")
    make_gitref_task(tmp_path, bad, _git(bad, "rev-parse", "HEAD"), "t1-bad")
    result = run_validate(tmp_path / "tasks", "--verifier", "host", root=tmp_path / "root")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "t1-bad: FAIL: environment build failed" in result.stdout
    assert "t1-good: ok" in result.stdout
    assert "t1-good" in (tmp_path / "root" / "validated.json").read_text()


def test_gitref_repo_objects_must_sit_under_a_denied_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC63: a linked worktree whose objects live outside the denied roots is refused."""
    main, commit = make_repo(tmp_path / "outside")
    home = tmp_path / "home"
    home.mkdir()
    _git(main, "worktree", "add", "-q", "--detach", str(home / "wt"), commit)
    monkeypatch.setenv("HOME", str(home))
    with pytest.raises(tasks.TaskError, match="objects outside"):
        tasks.load(make_gitref_task(tmp_path, home / "wt", commit))


def test_gitref_repo_with_alternates_is_refused(tmp_path: Path) -> None:
    """AC63: objects borrowed through alternates may sit anywhere."""
    repo, commit = make_repo(tmp_path)
    (repo / ".git" / "objects" / "info").mkdir(parents=True, exist_ok=True)
    (repo / ".git" / "objects" / "info" / "alternates").write_text("/elsewhere/objects\n")
    with pytest.raises(tasks.TaskError, match="alternates"):
        tasks.load(make_gitref_task(tmp_path, repo, commit))


def test_gitref_ignores_inherited_git_location_variables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC63: GIT_DIR in the operator's environment cannot re-point the task's repo."""
    repo, commit = make_repo(tmp_path)
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "nowhere"))
    task = tasks.load(make_gitref_task(tmp_path, repo, commit))
    built = tasks.materialize(task, tasks.prepare_area(tmp_path / "area"))
    assert (built / "textkit" / "slug.py").exists()


# --- Extra stripped paths (AC70) ---------------------------------------------------------------


def test_gitref_strip_removes_listed_paths_at_any_depth_and_case(tmp_path: Path) -> None:
    """AC70: strip entries use the agent-context matching rule."""
    repo, _ = make_repo(tmp_path)
    (repo / "packs" / "core" / ".apm").mkdir(parents=True)
    (repo / "packs" / "core" / ".apm" / "guide.md").write_text("pack guidance\n")
    (repo / "deep" / "Packs" / "Core" / ".APM").mkdir(parents=True)
    (repo / "deep" / "Packs" / "Core" / ".APM" / "g.md").write_text("case variant\n")
    (repo / "docs").mkdir()
    (repo / "docs" / "CONVENTIONS.md").write_text("conventions\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "more")
    commit = _git(repo, "rev-parse", "HEAD")
    root = make_gitref_task(
        tmp_path, repo, commit, extra='strip = ["packs/core/.apm", "CONVENTIONS.md"]\n'
    )
    built = tasks.materialize(tasks.load(root), tasks.prepare_area(tmp_path / "area"))
    for gone in ("packs/core/.apm", "deep/Packs/Core/.APM", "docs/CONVENTIONS.md"):
        assert not (built / gone).exists(), gone
    assert (built / "packs" / "core").is_dir()
    assert (built / "vendor" / "lib.txt").exists()


@pytest.mark.parametrize(
    ("entries", "reason"),
    [
        ('[""]', "empty"),
        ('["/etc/hosts"]', "absolute"),
        ('["a/../b"]', "has a . or .. component"),
        ('["./a"]', "has a . or .. component"),
        ('["a//b"]', "empty component"),
        ('["packs/core/"]', "ends in /"),
        ('"vendor"', "list of strings"),
        ("[3]", "list of strings"),
    ],
)
def test_gitref_strip_refuses_malformed_entries(tmp_path: Path, entries: str, reason: str) -> None:
    """AC70: malformed strip entries are refused when the task loads."""
    repo, commit = make_repo(tmp_path)
    root = make_gitref_task(tmp_path, repo, commit, extra=f"strip = {entries}\n")
    with pytest.raises(tasks.TaskError, match="strip") as info:
        tasks.load(root)
    assert reason in str(info.value)


def test_strip_without_repo_is_refused(tmp_path: Path) -> None:
    """AC70: strip only applies to a git-referenced task."""
    root = tmp_path / "tasks" / "t1-slugify"
    shutil.copytree(STARTER, root, ignore=shutil.ignore_patterns("__pycache__"))
    with (root / "task.toml").open("a", encoding="utf-8") as fh:
        fh.write('\n[environment]\nstrip = ["vendor"]\n')
    with pytest.raises(tasks.TaskError, match="strip needs"):
        tasks.load(root)


def test_strip_entry_matching_the_overlay_is_refused(tmp_path: Path) -> None:
    """AC70: environment/ may not restore a stripped path."""
    repo, commit = make_repo(tmp_path)
    root = make_gitref_task(tmp_path, repo, commit, extra='strip = ["vendor"]\n')
    (root / "environment" / "pkg" / "vendor").mkdir(parents=True)
    (root / "environment" / "pkg" / "vendor" / "x.txt").write_text("overlay\n")
    with pytest.raises(tasks.TaskError, match="environment/ contains stripped path pkg/vendor"):
        tasks.load(root)
