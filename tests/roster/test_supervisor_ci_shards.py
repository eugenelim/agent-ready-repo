"""The supervisor CI lanes list their suites and shard them so nothing is skipped or run twice.

Roster-owned: it reads the repository's workflow files, which a pack suite may not
reach. The POSIX lane runs the crash corpus in shards chosen by test name; the Windows
lane runs three slow suites in legs that each keep every ``n``th collected test.
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
WORK_LOOP_TESTS = REPO_ROOT / "packs" / "core" / "tests" / "skills" / "work-loop"
CORPUS = WORK_LOOP_TESTS / "test_supervisor_crash_corpus.py"
WINDOWS_SUITES = {
    "product-ref": "test_supervisor_product_ref.py",
    "attempt": "test_supervisor_attempt.py",
    "pinning": "test_supervisor_pinning.py",
}


def _workflow(name: str) -> str:
    path = REPO_ROOT / ".github" / "workflows" / name
    if not path.exists():
        pytest.skip("the repository's workflows are not part of this checkout")
    return path.read_text("utf-8")


LANE_JOBS = (
    "supervisor-integration",
    "supervisor-integration-product",
    "supervisor-integration-concurrent",
    "supervisor-integration-launcher",
    "supervisor-integration-records",
    "supervisor-integration-permutations",
)
# The one integration-gated suite the lane jobs do not list: the corpus runs in its own shards
# (checked below).
NOT_IN_LANE_JOBS = {"test_supervisor_crash_corpus.py"}


def _job(text: str, name: str) -> str:
    match = re.search(rf"(?ms)^  {re.escape(name)}:\n(.*?)(?=^  [a-z0-9_-]+:\n|^  # ──|\Z)", text)
    assert match is not None, f"job {name} is missing"
    return match.group(1)


def _collect(path: Path, selector: str | None = None, shard: str | None = None) -> list[str]:
    """The test ids pytest collects for *path* as a CI leg would, after ``-k`` and sharding."""
    ids: list[str] = []

    class Collect:
        def pytest_collection_finish(self, session: Any) -> None:
            ids.extend(item.nodeid for item in session.items)

    args = [str(path), "--collect-only", "-q", "-p", "no:cacheprovider"]
    if selector is not None:
        args += ["-k", selector]
    saved = os.environ.get("WORK_SUPERVISOR_SHARD")
    if shard is None:
        os.environ.pop("WORK_SUPERVISOR_SHARD", None)
    else:
        os.environ["WORK_SUPERVISOR_SHARD"] = shard
    try:
        assert pytest.main(args, plugins=[Collect()]) in (0, 5)
    finally:
        if saved is None:
            os.environ.pop("WORK_SUPERVISOR_SHARD", None)
        else:
            os.environ["WORK_SUPERVISOR_SHARD"] = saved
    return ids


def test_the_ci_jobs_list_the_product_ref_suites() -> None:
    posix = _job(_workflow("catalogue-tooling-ci-gates.yml"), "supervisor-integration-product")
    assert "test_supervisor_product_ref.py" in posix
    assert 'WORK_SUPERVISOR_INTEGRATION: "1"' in posix and "timeout-minutes:" in posix
    windows_text = _workflow("build-check-windows.yml")
    windows = _job(windows_text, "supervisor-windows")
    for suite in WINDOWS_SUITES.values():
        assert f"python -m pytest packs/core/tests/skills/work-loop/{suite} " in windows
    assert 'WORK_SUPERVISOR_INTEGRATION: "1"' in windows and "timeout-minutes:" in windows
    assert "- supervisor-windows" in _job(windows_text, "build-check-windows")


def test_the_crash_corpus_shards_are_disjoint_nonempty_and_cover_every_test() -> None:
    job = _job(_workflow("catalogue-tooling-ci-gates.yml"), "supervisor-integration-corpus")
    selectors = re.findall(r'test_supervisor_crash_corpus\.py -k "([^"]+)"', job)
    assert len(selectors) == 3, selectors
    assert 'WORK_SUPERVISOR_INTEGRATION: "1"' in job
    everything = _collect(CORPUS)
    shards = [_collect(CORPUS, selector) for selector in selectors]
    assert all(shards), [len(shard) for shard in shards]
    flat = [item for shard in shards for item in shard]
    assert len(flat) == len(set(flat)), "two shards run the same test"
    assert sorted(flat) == sorted(everything), "a corpus test runs in no shard"


@pytest.mark.parametrize("suite", sorted(WINDOWS_SUITES))
def test_the_windows_legs_of_a_suite_are_disjoint_nonempty_and_cover_it(suite: str) -> None:
    job = _job(_workflow("build-check-windows.yml"), "supervisor-windows")
    legs = re.findall(rf'- suite: {suite}\n\s+shard: "(\d+)/(\d+)"', job)
    assert legs, f"no leg runs {suite}"
    counts = {int(count) for _, count in legs}
    assert len(counts) == 1, f"{suite} legs disagree on the shard count: {legs}"
    count = counts.pop()
    assert sorted(int(index) for index, _ in legs) == list(range(count)), legs
    path = WORK_LOOP_TESTS / WINDOWS_SUITES[suite]
    everything = _collect(path)
    parts = [_collect(path, shard=f"{index}/{count}") for index in range(count)]
    assert all(parts), [len(part) for part in parts]
    flat = [item for part in parts for item in part]
    assert len(flat) == len(set(flat)), "two legs run the same test"
    assert sorted(flat) == sorted(everything), "a test runs in no leg"


def test_the_lane_jobs_list_every_integration_suite_once_each_with_a_stated_budget() -> None:
    text = _workflow("catalogue-tooling-ci-gates.yml")
    listed: list[str] = []
    for name in LANE_JOBS:
        job = _job(text, name)
        assert 'WORK_SUPERVISOR_INTEGRATION: "1"' in job, name
        stated = re.search(r"# Budget: .*; timeout (\d+) min\.", job)
        assert stated, f"{name} states no budget"
        timeout = re.search(r"^    timeout-minutes: (\d+)$", job, flags=re.M)
        assert timeout and timeout.group(1) == stated.group(1), (
            f"{name} states a {stated.group(1)} min timeout but sets another"
        )
        paths = re.findall(r"^\s+((?:packs|tests)/\S+\.py)$", job, flags=re.M)
        assert paths, f"{name} runs no literal pytest path"
        listed.extend(paths)
    assert len(listed) == len(set(listed)), "two jobs run the same suite"
    for path in listed:
        assert (REPO_ROOT / path).is_file(), f"{path} is not a test file"
    gated = {
        f"packs/core/tests/skills/work-loop/{p.name}"
        for p in WORK_LOOP_TESTS.glob("test_supervisor_*.py")
        if "INTEGRATION" in p.read_text("utf-8") and p.name not in NOT_IN_LANE_JOBS
    }
    assert gated <= set(listed), f"integration suites run in no job: {sorted(gated - set(listed))}"


# ── Path relevance: the supervisor jobs skip only pull requests that cannot change them ──
#
# spec: docs/specs/supervisor-ci-path-relevance/spec.md. The script decides from the pull
# request's diff; both workflows read its one output line.

RELEVANCE_SCRIPT = REPO_ROOT / "tools" / "supervisor_ci_relevance.py"
LINUX_SUPERVISOR_JOBS = (*LANE_JOBS, "supervisor-integration-corpus")


def _relevance_module() -> Any:
    spec = importlib.util.spec_from_file_location("supervisor_ci_relevance", RELEVANCE_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=ci", "-c", "user.email=ci@example.invalid", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    )
    return done.stdout.strip()


def _pr_repo(tmp_path: Path, changes: dict[str, str | None], renames: dict[str, str] | None = None) -> tuple[Path, str, str]:
    """A repository with a base commit and a head commit applying *changes* and *renames*."""
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    for seed in ("web/package-lock.json", "packs/core/tests/skills/work-loop/test_x.py"):
        (repo / seed).parent.mkdir(parents=True, exist_ok=True)
        (repo / seed).write_text("seed\n", "utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    for old, new in (renames or {}).items():
        (repo / new).parent.mkdir(parents=True, exist_ok=True)
        _git(repo, "mv", old, new)
    for rel, body in changes.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body or "changed\n", "utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "head")
    return repo, base, _git(repo, "rev-parse", "HEAD")


def _run(repo: Path, event: str, base: str, head: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RELEVANCE_SCRIPT), "--event", event, "--base", base, "--head", head],
        cwd=repo, check=True, capture_output=True, text=True,
    )


def _decide(repo: Path, event: str, base: str, head: str) -> list[str]:
    """Run the script as the workflow does and return its stdout lines."""
    return _run(repo, event, base, head).stdout.splitlines()


def test_a_pull_request_outside_the_list_reads_false(tmp_path: Path) -> None:
    repo, base, head = _pr_repo(tmp_path, {"web/package-lock.json": None, "docs/specs/x/spec.md": None})
    assert _decide(repo, "pull_request", base, head) == ["supervisor=false"]


def test_the_log_names_the_decision_and_the_path_behind_it(tmp_path: Path) -> None:
    repo, base, head = _pr_repo(tmp_path, {"web/package-lock.json": None})
    assert "1 changed path(s); first relevant: None; skipping the suites" in _run(repo, "pull_request", base, head).stderr
    repo2, base2, head2 = _pr_repo(tmp_path / "two", {"contracts/delivery/x.json": None})
    assert "first relevant: 'contracts/delivery/x.json'; running the suites" in _run(repo2, "pull_request", base2, head2).stderr


@pytest.mark.parametrize("path", [
    "packs/core/.apm/skills/work-loop/scripts/work-supervisor.py",
    "packs/core/tests/skills/work-loop/test_x.py",
    "contracts/delivery/x.schema.json",
    "tests/roster/test_concurrency_records.py",
    "tools/supervisor_ci_relevance.py",
    ".github/workflows/build-check-windows.yml",
])
def test_a_pull_request_touching_the_list_reads_true(tmp_path: Path, path: str) -> None:
    repo, base, head = _pr_repo(tmp_path, {"web/package-lock.json": None, path: None})
    assert _decide(repo, "pull_request", base, head) == ["supervisor=true"]


def test_a_file_renamed_out_of_the_list_reads_true(tmp_path: Path) -> None:
    repo, base, head = _pr_repo(
        tmp_path, {}, renames={"packs/core/tests/skills/work-loop/test_x.py": "elsewhere/test_x.py"}
    )
    assert _decide(repo, "pull_request", base, head) == ["supervisor=true"]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows file names cannot hold a newline")
@pytest.mark.parametrize(("path", "expected"), [
    ("web/a\nsupervisor=false", "supervisor=false"),
    ("packs/core/tests/skills/work-loop/a\nb.py", "supervisor=true"),
])
def test_a_newline_in_a_path_leaves_one_output_line(tmp_path: Path, path: str, expected: str) -> None:
    repo, base, head = _pr_repo(tmp_path, {path: None})
    assert _decide(repo, "pull_request", base, head) == [expected]


@pytest.mark.parametrize(("event", "base", "head"), [
    ("push", "BASE", "HEAD"),
    ("workflow_dispatch", "BASE", "HEAD"),
    ("pull_request", "", "HEAD"),
    ("pull_request", "BASE", ""),
    ("pull_request", "0" * 40, "HEAD"),
])
def test_anything_but_a_readable_pull_request_diff_reads_true(tmp_path: Path, event: str, base: str, head: str) -> None:
    repo, real_base, real_head = _pr_repo(tmp_path, {"web/package-lock.json": None})
    base = real_base if base == "BASE" else base
    head = real_head if head == "HEAD" else head
    assert _decide(repo, event, base, head) == ["supervisor=true"]


def test_an_unexpected_error_reads_true(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    module = _relevance_module()

    def explode(*_args: object, **_kwargs: object) -> bool:
        raise RuntimeError("boom")

    monkeypatch.setattr(module, "decide", explode)
    assert module.main(["--event", "pull_request", "--base", "a", "--head", "b"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "supervisor=true\n"
    assert "boom" in captured.err


_NOT_PATHS = ("uses:", "name:", "pip install", "#")


def _job_paths(job: str) -> list[str]:
    """Every path-shaped token in a job's commands, with any pytest node id removed.

    Deliberately wider than the pytest arguments: a test file, a directory, a tools
    suite or a data file all count, so a new input of any shape must be on the list.
    """
    paths: list[str] = []
    for line in job.splitlines():
        stripped = line.strip().removeprefix("- ").removeprefix("run: ")
        if not stripped or stripped.startswith(_NOT_PATHS) or "pip install" in stripped:
            continue
        for token in re.findall(r"[\w.-]+(?:/[\w.-]*)+", stripped):
            if re.fullmatch(r"\d+/\d+", token):  # a shard index such as 0/6
                continue
            paths.append(token.split("::", 1)[0])
    return paths


def test_every_input_a_supervisor_job_names_is_on_the_list() -> None:
    module = _relevance_module()
    linux = _workflow("catalogue-tooling-ci-gates.yml")
    windows = _workflow("build-check-windows.yml")
    paths = [p for name in LINUX_SUPERVISOR_JOBS for p in _job_paths(_job(linux, name))]
    paths += _job_paths(_job(windows, "supervisor-windows"))
    assert "tests/roster/test_concurrency_records.py" in paths
    assert "packs/core/tests/skills/work-loop/test_supervisor_pinning.py" in paths
    assert [p for p in paths if not module.is_relevant(p)] == []


def test_every_conftest_and_config_pytest_reads_for_those_jobs_is_on_the_list() -> None:
    module = _relevance_module()
    linux = _workflow("catalogue-tooling-ci-gates.yml")
    windows = _workflow("build-check-windows.yml")
    tests = {
        p for p in [
            *(p for name in LINUX_SUPERVISOR_JOBS for p in _job_paths(_job(linux, name))),
            *_job_paths(_job(windows, "supervisor-windows")),
        ] if p.endswith(".py")
    }
    needed = {"pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg"}
    for path in tests:
        parts = Path(path).parts[:-1]
        needed |= {"/".join((*parts[:depth], "conftest.py")) for depth in range(len(parts) + 1)}
    assert sorted(p for p in needed if not module.is_relevant(p)) == []


@pytest.mark.parametrize("path", [
    "packs/core/.apm/skills/work-loop/scripts/work-supervisor.py",
    "contracts/delivery/x.schema.json",
    "packages/agentbundle/agentbundle/__init__.py",
    "packages/credbroker/credbroker/__init__.py",
    ".gitattributes",
    "tools/supervisor_ci_relevance.py",
    ".github/workflows/catalogue-tooling-ci-gates.yml",
    ".github/workflows/build-check-windows.yml",
])
def test_each_non_test_input_stays_on_the_list(path: str) -> None:
    assert _relevance_module().is_relevant(path)


SKIP_GUARD = (
    "    if: ${{ !cancelled() && (needs.supervisor-changes.result != 'success'"
    " || needs.supervisor-changes.outputs.supervisor != 'false') }}\n"
)


@pytest.mark.parametrize(("workflow", "jobs"), [
    ("catalogue-tooling-ci-gates.yml", LINUX_SUPERVISOR_JOBS),
    ("build-check-windows.yml", ("supervisor-windows",)),
])
def test_supervisor_jobs_skip_only_on_a_successful_false(workflow: str, jobs: tuple[str, ...]) -> None:
    text = _workflow(workflow)
    for name in jobs:
        job = _job(text, name)
        assert "    needs: supervisor-changes\n" in job, name
        assert SKIP_GUARD in job, name
    changes = _job(text, "supervisor-changes")
    assert "runs-on: ubuntu-latest" in changes
    assert "fetch-depth: 0" in changes and "persist-credentials: false" in changes
    assert "BASE_SHA: ${{ github.event.pull_request.base.sha }}" in changes
    assert "HEAD_SHA: ${{ github.event.pull_request.head.sha }}" in changes
    assert "EVENT_NAME: ${{ github.event_name }}" in changes
    assert "supervisor: ${{ steps.decide.outputs.supervisor }}" in changes
    run = re.search(r"(?ms)^        run: (.*?)(?=^      - |\Z)", changes)
    assert run and "${{" not in run.group(1) and "tools/supervisor_ci_relevance.py" in run.group(1)
    assert '>> "$GITHUB_OUTPUT"' in run.group(1)


def test_the_check_names_stay_the_same() -> None:
    linux = _workflow("catalogue-tooling-ci-gates.yml")
    names = {
        "supervisor-integration": "Gate A-supervisor — the core suites",
        "supervisor-integration-product": "Gate A-supervisor — the product-ref and step-loop suites",
        "supervisor-integration-concurrent": "Gate A-supervisor — the concurrent-path suites",
        "supervisor-integration-launcher": "Gate A-supervisor — the launcher and unsafe-host suites",
        "supervisor-integration-records": "Gate A-supervisor — the concurrency-records and loop-cost suites",
        "supervisor-integration-permutations": "Gate A-supervisor — the permutation corpus",
        "supervisor-integration-corpus": "Gate A-supervisor — execution supervisor crash corpus (${{ matrix.shard }})",
    }
    for job, name in names.items():
        assert f'    name: "{name}"\n' in _job(linux, job), job
    windows = _workflow("build-check-windows.yml")
    assert (
        '    name: "pytest supervisor product ref, attempt check, and pinning'
        ' (windows, ${{ matrix.suite }} ${{ matrix.shard }})"\n'
    ) in _job(windows, "supervisor-windows")
    assert "    name: make build-check (windows)\n" in _job(windows, "build-check-windows")


def _trigger(text: str, event: str) -> str:
    match = re.search(rf"(?ms)^  {event}:\n(.*?)(?=^  [a-z_]+:\n|^\S)", text)
    assert match is not None, f"no {event} trigger"
    return match.group(1)


def test_windows_pull_requests_ignore_the_javascript_site() -> None:
    pull = _trigger(_workflow("build-check-windows.yml"), "pull_request")
    assert '      - "web/**"\n' in pull and '      - "docs-site/**"\n' in pull


@pytest.mark.parametrize("workflow", ["catalogue-tooling-ci-gates.yml", "build-check-windows.yml"])
def test_a_manual_run_can_force_every_supervisor_suite(workflow: str) -> None:
    """workflow_dispatch is the documented route to run the suites when a skip is in doubt."""
    on_block = re.search(r"(?ms)^on:\n(.*?)(?=^\S)", _workflow(workflow))
    assert on_block and re.search(r"^  workflow_dispatch:", on_block.group(1), flags=re.M)


# ── Stale pull-request runs: a new commit cancels the older run of the same PR ──


@pytest.mark.parametrize(("workflow", "prefix"), [
    ("build-check-windows.yml", "build-check-windows"),
    ("catalogue-tooling-ci-gates.yml", "catalogue-tooling-ci-gates"),
    ("docs.yml", "docs"),
])
def test_a_new_pull_request_commit_cancels_only_that_pull_requests_older_run(
    workflow: str, prefix: str
) -> None:
    text = _workflow(workflow)
    assert (
        "\nconcurrency:\n"
        f"  group: {prefix}-${{{{ github.event_name == 'pull_request' && github.ref || github.run_id }}}}\n"
        "  cancel-in-progress: ${{ github.event_name == 'pull_request' }}\n"
    ) in text
