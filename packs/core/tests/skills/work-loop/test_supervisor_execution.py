"""Approved gate declarations and closed supervisor execution records."""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import json
import sys
from collections.abc import Callable, Generator, Iterable
from pathlib import Path
from types import ModuleType

import pytest

SCRIPTS = Path(__file__).resolve().parents[3] / ".apm" / "skills" / "work-loop" / "scripts"
SCRIPT_PATHS = {
    "projector": SCRIPTS / "_supervisor_projector.py",
    "execution": SCRIPTS / "_supervisor_execution.py",
    "policy": SCRIPTS / "_policy_import.py",
}


def _load(name: str) -> ModuleType:
    """Load each script under a pack- and skill-specific module name."""
    alias = "core_work_loop_execution_test_" + name
    spec = importlib.util.spec_from_file_location(alias, SCRIPT_PATHS[name])
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[alias] = module
    spec.loader.exec_module(module)
    return module


proj = _load("projector")
policy = _load("policy")


def _commands() -> list[dict]:
    """Commands retain argument boundaries, order, working directory and expected exit."""
    return [
        {"argv": ["python3", "-m", "pytest", "tests/a test.py"], "cwd": ".", "expected_exit": 0},
        {"argv": ["make", "check"], "cwd": "src", "expected_exit": 0},
    ]


def _spec(commands: object) -> str:
    """Place a declaration inside the approved Agent Rules section."""
    return "# Example\n\n## Agent Rules\n\n```gate-declaration\n" + json.dumps(commands) + "\n```\n"


def test_declaration_preserves_order_and_argument_boundaries() -> None:
    assert proj.gate_declaration(_spec(_commands())) == _commands()


def test_declaration_retains_empty_arguments_and_literal_shell_characters() -> None:
    commands = [{"argv": ["echo", "", "$(ignored); *"], "cwd": ".", "expected_exit": 0}]
    text = _spec(commands).replace("```", "~~~~").replace("\n", "\r\n")
    assert proj.gate_declaration(text) == commands


def test_declaration_edit_changes_existing_approval_digest(tmp_path: Path) -> None:
    path = tmp_path / "spec.md"
    text = _spec(_commands())
    path.write_text(text, encoding="utf-8")
    before = policy.compute_spec_digest(path)
    refs = proj.envelope_references(text, read_record=lambda p: "", list_dir=lambda p: []).refs
    changed = text.replace('"check"', '"lint"')
    path.write_text(changed, encoding="utf-8")
    assert policy.compute_spec_digest(path) != before
    assert proj.envelope_references(
        changed, read_record=lambda p: "", list_dir=lambda p: []
    ).refs["spec_policy"] != refs["spec_policy"]


@pytest.mark.parametrize("text", [
    "## Outcome\n```gate-declaration\n[]\n```\n",
    "## Agent Rules\nNo commands.\n",
    _spec(_commands()) + _spec(_commands()),
    _spec(_commands()) + "\n```gate-declaration\n[]\n```\n",
    "## Agent Rules\n```gate-declaration\n[\n",
    "## Agent Rules\n```gate-declaration\nnot json\n```\n",
    "## Agent Rules\n````markdown\n```gate-declaration\n[]\n```\n````\n",
    _spec([]),
    _spec([{"argv": "make check", "cwd": ".", "expected_exit": 0}]),
    _spec([{"argv": [], "cwd": ".", "expected_exit": 0}]),
    _spec([{"argv": ["make"], "cwd": "../outside", "expected_exit": 0}]),
    _spec([{"argv": ["make"], "cwd": "/outside", "expected_exit": 0}]),
    _spec([{"argv": ["make"], "cwd": ".", "expected_exit": True}]),
    _spec([{"argv": ["make"], "cwd": ".", "expected_exit": 0, "shell": True}]),
])
def test_invalid_or_ambiguous_declaration_refuses(text: str) -> None:
    with pytest.raises(proj.ProjectionRefused):
        proj.gate_declaration(text)


def _record() -> dict:
    """A completed execution binds all identities and records each observed command."""
    return {
        "schema_version": 1,
        "type": "gate-execution.v1",
        "execution_id": "exec-example",
        "run_id": "run-example",
        "request_id": "req-example",
        "issuance_id": "issue-example",
        "task_revision": "a" * 64,
        "candidate_tree_digest": "b" * 64,
        "gate_declaration_digest": "c" * 64,
        "commands": [{
            **_commands()[0], "exit_code": 0, "timed_out": False,
            "stdout_digest": "d" * 64, "stderr_digest": "e" * 64,
        }],
        "outcome": "passed",
    }


def test_execution_record_round_trips() -> None:
    execution = _load("execution")
    record = _record()
    assert execution.decode_execution(execution.encode_execution(record)) == record


@pytest.mark.parametrize("outcome", ["started", "failed"])
def test_nonpassing_and_run_wide_records_round_trip(outcome: str) -> None:
    execution = _load("execution")
    record = {**_record(), "outcome": outcome, "task_revision": None}
    if outcome == "started":
        record["commands"] = []
    else:
        record["commands"][0].update(exit_code=None, timed_out=True)
    assert execution.decode_execution(execution.encode_execution(record)) == record


@pytest.mark.parametrize("field", list(_record()))
def test_each_required_execution_field_refuses_when_missing(field: str) -> None:
    execution = _load("execution")
    record = _record()
    del record[field]
    with pytest.raises(execution.ExecutionRefused):
        execution.encode_execution(record)


@pytest.mark.parametrize("mutation", ["version", "missing", "extra", "nested-extra",
    "nested-missing", "boolean-version", "bad-argv", "bad-digest", "timeout-pass",
    "nonzero-pass", "empty-pass", "bad-outcome"])
def test_invalid_execution_record_refuses(mutation: str) -> None:
    execution = _load("execution")
    record = copy.deepcopy(_record())
    if mutation == "version":
        record["schema_version"] = 2
    elif mutation == "missing":
        del record["request_id"]
    elif mutation == "extra":
        record["proof"] = True
    elif mutation == "nested-extra":
        record["commands"][0]["shell"] = True
    elif mutation == "nested-missing":
        del record["commands"][0]["exit_code"]
    elif mutation == "boolean-version":
        record["schema_version"] = True
    elif mutation == "bad-argv":
        record["commands"][0]["argv"] = "python3"
    elif mutation == "bad-digest":
        record["candidate_tree_digest"] = "invalid"
    elif mutation == "timeout-pass":
        record["commands"][0]["timed_out"] = True
    elif mutation == "nonzero-pass":
        record["commands"][0]["exit_code"] = 1
    elif mutation == "empty-pass":
        record["commands"] = []
    else:
        record["outcome"] = "unknown"
    with pytest.raises(execution.ExecutionRefused):
        execution.decode_execution(json.dumps(record).encode())


@pytest.mark.parametrize("data", [b"{", b"[]", b"\xff", b'{"schema_version":1,"schema_version":1}'])
def test_unreadable_execution_refuses(data: bytes) -> None:
    execution = _load("execution")
    with pytest.raises(execution.ExecutionRefused):
        execution.decode_execution(data)


# Real Git fixtures are shared with the supervisor's other verb suites.
def _harness() -> ModuleType:
    """Load the existing Git harness without adding scripts to sys.path."""
    alias = "core_work_loop_execution_harness"
    path = Path(__file__).resolve().parent / "supervisor_harness.py"
    if alias not in sys.modules:
        spec = importlib.util.spec_from_file_location(alias, path)
        assert spec is not None and spec.loader is not None
        sys.modules[alias] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[alias])
    return sys.modules[alias]


def _execution_repo(tmp_path: Path, commands: list[dict]) -> tuple[Path, dict]:
    """Approve committed commands and issue one goal-based implementation request."""
    h = _harness()
    text = h.sup.SPEC.replace("## Agent Rules\n", "## Agent Rules\n\n```gate-declaration\n"
                              + json.dumps(commands) + "\n```\n")
    plan = h.sup.plan(h.sup.task("T1", "Write candidate", mode="goal-based", tests="no stub"))
    repo = h.make_repo(tmp_path, plan=plan, spec=text)
    code, result = h.start(repo)
    assert code == 0, result
    code, result = h.run_cli(repo, "next", h.SPEC_DIR)
    assert code == 0, result
    assert result["request"]["kind"] == "implement-task"
    return repo, result["request"]


def _command(code: str, *, cwd: str = ".") -> dict:
    """Run a literal Python program with the test interpreter."""
    return {"argv": [sys.executable, "-c", code], "cwd": cwd, "expected_exit": 0}


def _execute(repo: Path, request: dict, *, script: Path | None = None) -> dict:
    """Drive the actual CLI process boundary and decode its one JSON result."""
    import subprocess

    result = subprocess.run(
        [sys.executable, str(script or SCRIPTS / "work-supervisor.py"), "execute-gates",
         _harness().SPEC_DIR, "--request", request["request_id"]],
        cwd=repo, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
    return json.loads(result.stdout)["execution"]


@pytest.mark.parametrize("exit_code", [0, 7])
def test_execute_gates_observes_frozen_candidate(tmp_path: Path, exit_code: int) -> None:
    """Argument boundaries, cwd, output and outcome come from a real frozen subprocess."""
    import hashlib

    command = _command(
        "import pathlib,sys; assert pathlib.Path('candidate.txt').read_text() == 'frozen'; "
        "assert not pathlib.Path('../.git').exists(); "
        "assert sys.argv[1:] == ['', '$(ignored); *']; "
        "pathlib.Path('candidate.txt').write_text('gate mutation'); "
        f"print('observed'); sys.exit({exit_code})", cwd="src",
    )
    command["argv"] += ["", "$(ignored); *"]
    repo, request = _execution_repo(tmp_path, [command])
    (repo / "src").mkdir()
    (repo / "src/candidate.txt").write_text("frozen")
    head = _harness().git(repo, "rev-parse", "HEAD")
    record = _execute(repo, request)
    assert record["outcome"] == ("passed" if exit_code == 0 else "failed")
    assert record["request_id"] == request["request_id"]
    assert record["task_revision"] == request["task"]["revision"]
    assert record["commands"][0] == {
        **command, "exit_code": exit_code, "timed_out": False,
        "stdout_digest": hashlib.sha256(b"observed\n").hexdigest(),
        "stderr_digest": hashlib.sha256(b"").hexdigest(),
    }
    assert _harness().git(repo, "rev-parse", "HEAD") == head
    ws = _harness().workspace(repo)
    store = ws.git.ensure_store(request["run_id"])
    frozen = json.loads((store / ("candidate-" + record["candidate_tree_digest"] + ".json")).read_bytes())
    (repo / "src/candidate.txt").write_text("later mutation")
    with _harness().git_identity():
        ws.git.build_commit(run_id=request["run_id"], step="fixture-admission", operation="implement",
                            base_tree=frozen["tree"])
    assert ws.git.product_tree() == record["candidate_tree_digest"]
    assert _harness().git(repo, "show", "HEAD:src/candidate.txt") == "frozen"
    assert (store / (record["execution_id"] + ".started.json")).exists()
    assert (store / (record["execution_id"] + ".completed.json")).exists()


def test_execute_gates_uses_committed_spec(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A work-tree mutation after the protected-file check cannot supply commands."""
    repo, request = _execution_repo(tmp_path, [_command("print('approved')")])
    h = _harness()
    original = h.loop._refuse_protected_change

    def change_after_check(ws: object, state: object) -> object:
        changed = original(ws, state)
        (repo / h.SPEC_DIR / "spec.md").write_text(_spec([_command("raise SystemExit(9)")]))
        return changed

    monkeypatch.setattr(h.loop, "_refuse_protected_change", change_after_check)
    code, result = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 0, result
    assert result["execution"]["commands"][0]["argv"][-1] == "print('approved')"
    assert result["execution"]["outcome"] == "passed"


def test_execute_gates_summed_budget_and_cleanup_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Accelerate the clock, not the children: separate short commands share 1200 seconds."""
    import time

    commands = [_command("import time; time.sleep(.18)") for _ in range(3)]
    repo, request = _execution_repo(tmp_path, commands)
    h = _harness()
    execution = h.cli._supervisor("_supervisor_execution.py")
    real = time.monotonic
    monkeypatch.setattr(execution, "monotonic", lambda: real() * 4000)
    offset = [0.0]
    real_observe = execution._observe
    real_cleanup = execution._cleanup
    cleanup_times: list[float] = []

    def lock_clock() -> float:
        """Include virtual command time in the lock hold, with real setup and cleanup."""
        return real() + offset[0]

    def observe(*args: object) -> object:
        start = real()
        try:
            return real_observe(*args)
        finally:
            offset[0] += (real() - start) * 3999

    def cleanup(*args: object) -> bool:
        ws = h.workspace(repo)
        lock = ws.local.lock_target.with_name(ws.local.lock_target.name + ".lock")
        assert lock.exists()
        result = real_cleanup(*args)
        assert lock.exists()
        cleanup_times.append(lock_clock())
        return result

    monkeypatch.setattr(execution, "_observe", observe)
    monkeypatch.setattr(execution, "_cleanup", cleanup)
    monkeypatch.setattr(execution, "lock_clock", lock_clock)
    before = lock_clock()
    code, result = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 0, result
    record = result["execution"]
    assert record["outcome"] == "failed"
    assert any(command["timed_out"] for command in record["commands"])
    assert len(record["commands"]) < 3
    assert 1200 <= cleanup_times[0] - before < 2400
    assert lock_clock() - before < 2400
    ws = h.workspace(repo)
    assert not ws.local.lock_target.with_name(ws.local.lock_target.name + ".lock").exists()


@pytest.mark.parametrize("size", [1048576, 1048577])
def test_execute_gates_output_limit(tmp_path: Path, size: int) -> None:
    """A successful exit cannot mint a pass after exceeding the combined byte cap."""
    import hashlib

    repo, request = _execution_repo(tmp_path, [_command(
        f"import os; os.write(1, b'x' * {size})",
    )])
    record = _execute(repo, request)
    assert record["outcome"] == ("passed" if size == 1048576 else "failed")
    assert record["commands"][0]["stdout_digest"] == hashlib.sha256(b"x" * 1048576).hexdigest()


def test_execute_gates_killed_mid_run_never_completes(tmp_path: Path) -> None:
    """Killing the CLI after started leaves no completed passing record."""
    import subprocess
    import time

    marker = tmp_path / "launched"
    repo, request = _execution_repo(tmp_path, [_command(
        f"import pathlib,time; pathlib.Path({str(marker)!r}).touch(); time.sleep(1)",
    )])
    with subprocess.Popen(
        [sys.executable, str(SCRIPTS / "work-supervisor.py"), "execute-gates",
         _harness().SPEC_DIR, "--request", request["request_id"]], cwd=repo,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as process:
        deadline = time.monotonic() + 10
        while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(.01)
        assert marker.exists()
        process.kill()
        process.communicate(timeout=5)
    store = _harness().workspace(repo).git.ensure_store(request["run_id"])
    assert len(list(store.glob("exec-*.started.json"))) == 1
    assert not list(store.glob("exec-*.completed.json"))


def test_execute_gates_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A real timed-out process leaves a completed failure, never a passing proof."""
    repo, request = _execution_repo(tmp_path, [_command("import time; time.sleep(30)")])
    h = _harness()
    execution = h.cli._supervisor("_supervisor_execution.py")
    monkeypatch.setattr(execution, "GATE_BUDGET_SECONDS", .05)
    code, result = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 0, result
    assert result["execution"]["outcome"] == "failed"
    assert result["execution"]["commands"][0]["timed_out"] is True
    store = h.workspace(repo).git.ensure_store(request["run_id"])
    records = [json.loads(path.read_bytes()) for path in store.glob("exec-*.completed.json")]
    assert len(records) == 1 and all(record["outcome"] != "passed" for record in records)


def test_execute_gates_runs_all_declared_commands_after_nonzero(tmp_path: Path) -> None:
    """A normal gate failure records later commands too and still cannot pass."""
    commands = [_command("raise SystemExit(7)"), _command("print('second')")]
    repo, request = _execution_repo(tmp_path, commands)
    record = _execute(repo, request)
    assert record["outcome"] == "failed"
    assert [command["exit_code"] for command in record["commands"]] == [7, 0]
    assert [command["argv"] for command in record["commands"]] == [c["argv"] for c in commands]


def test_execute_gates_combines_stdout_and_stderr_limit(tmp_path: Path) -> None:
    """Two individually small streams cannot evade the per-command output limit."""
    repo, request = _execution_repo(tmp_path, [_command(
        "import os; os.write(1, b'x' * 700000); os.write(2, b'y' * 700000)",
    )])
    assert _execute(repo, request)["outcome"] == "failed"


def test_execute_gates_run_wide_request(tmp_path: Path) -> None:
    """The same verb runs final gates with a null task revision."""
    repo, request = _execution_repo(tmp_path, [_command("print('final')")])
    h = _harness()
    controller = h.Controller(repo, tmp_path / "effects")
    code, result = controller.report({
        "schema_version": 1, "run_id": request["run_id"], "request_id": request["request_id"],
        "kind": "implement-task", "gate": {"passed": True},
    })
    assert code == 0, result
    code, result = h.run_cli(repo, "next", h.SPEC_DIR)
    assert code == 0, result
    assert result["request"]["kind"] == "run-gates"
    record = _execute(repo, result["request"])
    assert record["outcome"] == "passed"
    assert record["task_revision"] is None


def test_execute_gates_refuses_other_request(tmp_path: Path) -> None:
    """An execution cannot be minted for an unissued worker-supplied identity."""
    repo, request = _execution_repo(tmp_path, [_command("print('approved')")])
    h = _harness()
    code, result = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", "not-issued")
    assert code == 1 and result["refusal"]["code"] == "not-current-attempt"
    store = h.workspace(repo).git.ensure_store(request["run_id"])
    assert not list(store.glob("exec-*.json"))


def test_execute_gates_from_installed_layout(tmp_path: Path) -> None:
    """Copied runtime files load their own siblings without the source .apm hierarchy."""
    import shutil

    repo, request = _execution_repo(tmp_path, [_command("print('installed')")])
    skill = tmp_path / "installed/skills/work-loop"
    shutil.copytree(SCRIPTS.parent, skill, ignore=shutil.ignore_patterns("__pycache__"))
    record = _execute(repo, request, script=skill / "scripts" / "work-supervisor.py")
    assert record["outcome"] == "passed"


def test_execute_gates_cleanup_failure_never_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cleanup failure keeps even a successful command from minting a passing proof."""
    repo, request = _execution_repo(tmp_path, [_command("print('passed command')")])
    h = _harness()
    execution = h.cli._supervisor("_supervisor_execution.py")
    real_cleanup = execution._cleanup

    def failed_cleanup(directory: Path, budget: float) -> bool:
        real_cleanup(directory, budget)
        return False

    monkeypatch.setattr(execution, "_cleanup", failed_cleanup)
    code, result = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 0, result
    assert result["execution"]["commands"][0]["exit_code"] == 0
    assert result["execution"]["outcome"] == "failed"


def test_execute_gates_terminates_at_exact_summed_cutoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A deterministic 1199.999-to-1200 transition kills a live child at the cutoff."""
    repo, request = _execution_repo(tmp_path, [_command("import time; time.sleep(60)")])
    h = _harness()
    execution = h.cli._supervisor("_supervisor_execution.py")
    ticks = iter([0.0, 0.0, 1199.999, 1199.999, 1200.0])
    samples: list[float] = []
    stopped: list[bool] = []
    real_stop = execution._stop

    def clock() -> float:
        """The execute start, command start, two polls, cutoff, and elapsed read."""
        value = next(ticks, 1200.0)
        samples.append(value)
        return value

    def stop(process: object) -> None:
        """Assert that termination reaps the sleeping producer."""
        real_stop(process)
        stopped.append(process.poll() is not None)

    monkeypatch.setattr(execution, "monotonic", clock)
    monkeypatch.setattr(execution, "_stop", stop)
    code, out = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 0, out
    record = out["execution"]
    assert record["outcome"] == "failed"
    assert record["commands"][0]["timed_out"] is True
    assert record["commands"][0]["exit_code"] != 0
    assert 1199.999 in samples and samples[-1] == 1200.0
    assert stopped and all(stopped)


def test_execute_gates_overflow_terminates_live_producer(tmp_path: Path) -> None:
    """Overflow must end a child that would otherwise stay alive for a minute."""
    import time

    repo, request = _execution_repo(tmp_path, [_command(
        "import os,time; data=b'x' * (1024*1024+1); "
        "stream=os.fdopen(1, 'wb', buffering=0); stream.write(data); time.sleep(60)",
    )])
    start = time.monotonic()
    record = _execute(repo, request)
    assert time.monotonic() - start < 10
    assert record["outcome"] == "failed"
    assert record["commands"][0]["exit_code"] != 0
    assert record["commands"][0]["timed_out"] is False


def test_execute_gates_slow_preparation_and_cleanup_keep_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Near the stale deadline the lock covers cleanup and no late pass is stored."""
    import os
    import time

    repo, request = _execution_repo(tmp_path, [_command("print('done')")])
    h = _harness()
    execution = h.cli._supervisor("_supervisor_execution.py")
    now = [0.0]
    real_materialize, real_cleanup = execution._materialize, execution._cleanup
    stale = float(h.workspace(repo).policy["run_lock_stale_seconds"])
    lock = h.workspace(repo).local.lock_target
    lock = lock.with_name(lock.name + ".lock")
    seen: list[float] = []

    def prepare(*args: object) -> None:
        """Consume most of the lock window before executing any commands."""
        real_materialize(*args)
        now[0] = stale - 350
        assert lock.exists()

    def cleanup(directory: Path, budget: float) -> bool:
        """Drain the bounded cleanup allowance with the lock still held."""
        assert lock.exists()
        assert 0 < budget <= 50
        result = real_cleanup(directory, budget)
        now[0] += min(execution.CLEANUP_SECONDS, budget)
        assert now[0] < stale
        assert lock.exists()
        token = lock.read_bytes()
        # Make the real lock file as old as the simulated execution. A second
        # holder must time out instead of reclaiming it during cleanup.
        wall = time.time()
        os.utime(lock, (wall - now[0], wall - now[0]))
        locking = h.cli._supervisor("_supervisor_admission.py").sibling("_statelock.py")
        with pytest.raises(locking.StateLockTimeout), locking.exclusive(
            h.workspace(repo).local.lock_target, timeout=0, stale_after=stale,
        ):
            pytest.fail("a second holder reclaimed the live run lock")
        assert lock.read_bytes() == token
        seen.append(now[0])
        return result

    monkeypatch.setattr(execution, "lock_clock", lambda: now[0])
    monkeypatch.setattr(execution, "_materialize", prepare)
    monkeypatch.setattr(execution, "_cleanup", cleanup)
    code, out = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 0, out
    assert seen == [stale - 320]
    assert not lock.exists()
    assert out["execution"]["outcome"] == "passed"


@pytest.mark.parametrize("termination", ["SIGTERM", "SIGKILL", "recovery"])
def test_orphan_gate_deadline_and_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, termination: str,
) -> None:
    """A dead supervisor leaves no proof; its bounded group and scratch are reclaimed."""
    import os
    import signal
    import time

    h = _harness()
    launcher = h.cli._supervisor("_supervisor_launcher.py")
    if launcher.process_start(os.getpid()) is None:
        pytest.skip("host denies reading process start times; orphan identity cannot be checked")
    marker = tmp_path / "gate-launched.json"
    parent_kill = "os.kill(os.getppid(), signal.SIGTERM); " if termination == "SIGTERM" else ""
    command = _command(
        "import os,signal,time,json,pathlib; "
        f"pathlib.Path({str(marker)!r}).write_text(json.dumps([os.getpid(), str(pathlib.Path.cwd())])); "
        + parent_kill + "time.sleep(60)",
    )
    repo, request = _execution_repo(tmp_path, [command])
    execution = h.cli._supervisor("_supervisor_execution.py")
    # Allow real process startup; orphan death is bounded separately below.
    monkeypatch.setattr(execution, "GATE_BUDGET_SECONDS", 30 if termination == "recovery" else 2)
    child = os.fork()
    if child == 0:
        try:
            h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
        finally:
            os._exit(0)
    gate_pid = None
    try:
        deadline = time.monotonic() + 20
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(.01)
        assert marker.exists()
        gate_pid, scratch = json.loads(marker.read_text())
        gate_start = launcher.process_start(gate_pid)
        assert gate_start is not None
        if termination != "SIGTERM":
            os.kill(child, signal.SIGKILL)
        os.waitpid(child, 0)
        store = h.workspace(repo).git.ensure_store(request["run_id"])
        started, = store.glob("exec-*.started.json")
        saved = json.loads(started.read_bytes())
        assert saved["runtime"]["processes"] == [{"pgid": gate_pid, "start": gate_start}]
        assert saved["runtime"]["scratch"] == scratch
        assert not list(store.glob("exec-*.completed.json"))
        if termination != "recovery":
            deadline = time.monotonic() + 4
            while launcher.process_start(gate_pid) == gate_start and time.monotonic() < deadline:
                time.sleep(.02)
            assert launcher.process_start(gate_pid) != gate_start
        assert Path(scratch).exists()
        code, result = h.run_cli(repo, "status", h.SPEC_DIR)
        assert code == 0, result
        assert launcher.process_start(gate_pid) != gate_start
        assert not Path(scratch).exists()
        assert not list(store.glob("exec-*.completed.json"))
    finally:
        if gate_pid is not None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(gate_pid, signal.SIGKILL)
        with contextlib.suppress(ProcessLookupError):
            os.kill(child, signal.SIGKILL)
        with contextlib.suppress(ChildProcessError):
            os.waitpid(child, 0)


def test_orphan_recovery_does_not_signal_recycled_pid(tmp_path: Path) -> None:
    """A live bystander with the same pid but another start token is preserved."""
    import os
    import subprocess
    import tempfile

    h = _harness()
    launcher = h.cli._supervisor("_supervisor_launcher.py")
    if launcher.process_start(os.getpid()) is None:
        pytest.skip("host denies reading process start times; orphan identity cannot be checked")
    repo, request = _execution_repo(tmp_path, [_command("print('ok')")])
    record = _execute(repo, request)
    execution = h.cli._supervisor("_supervisor_execution.py")
    ws = h.workspace(repo)
    scratch = Path(tempfile.mkdtemp(prefix="work-supervisor-gates-")).resolve()
    with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                          start_new_session=True) as bystander:
        try:
            record.update(execution_id="exec-recycled", commands=[], outcome="started")
            record["runtime"] = {
                "scratch": str(scratch), "supervisor_pid": 99999999,
                "supervisor_start": "gone", "processes": [
                    {"pgid": bystander.pid, "start": "a-different-process-start"},
                ],
            }
            ws.attempts._put(request["run_id"], "exec-recycled.started.json",
                             execution.encode_execution(record))
            execution.recover(ws)
            assert bystander.poll() is None
            assert not scratch.exists()
        finally:
            bystander.kill()
            bystander.wait(timeout=5)


def test_watchdog_ends_descendants_after_leader_exit(tmp_path: Path) -> None:
    """A command's departed leader cannot leave its same-group child past the deadline."""
    import os
    import signal
    import subprocess
    import time

    execution = _load("execution")
    launcher = execution._launcher()
    if launcher.process_start(os.getpid()) is None:
        pytest.skip("host denies reading process start times; orphan identity cannot be checked")
    marker = tmp_path / "descendant"
    code = (
        "import sys,subprocess,pathlib; sys.stdin.buffer.read(1); "
        f"p=subprocess.Popen([{sys.executable!r}, '-c', 'import time; time.sleep(60)']); "
        f"pathlib.Path({str(marker)!r}).write_text(str(p.pid))"
    )
    with subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE,
                          start_new_session=True) as leader:
        try:
            start = launcher.process_start(leader.pid)
            assert start is not None
            assert leader.stdin is not None
            leader.stdin.write(b"x")
            leader.stdin.close()
            leader.wait(timeout=5)
            child = int(marker.read_text())
            child_start = launcher.process_start(child)
            assert child_start is not None
            subprocess.run(
                [sys.executable, "-I", str(SCRIPTS / "_supervisor_execution.py"), "--watchdog",
                 str(leader.pid), start, str(time.monotonic() + .1)],
                stdin=subprocess.DEVNULL, check=True, timeout=10,
            )
            deadline = time.monotonic() + 3
            while launcher.process_start(child) == child_start and time.monotonic() < deadline:
                time.sleep(.01)
            assert launcher.process_start(child) != child_start
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(leader.pid, signal.SIGKILL)


@pytest.mark.parametrize("lookup", [
    "transient", "unknown", "alive-unreadable", "timeout", "read-error", "gone", "reused",
])
@pytest.mark.parametrize("verb", ["recover", "status"])
def test_recovery_requires_confirmed_supervisor_death(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lookup: str, verb: str,
) -> None:
    """An unreadable process table cannot terminate an active gate from another verb."""
    import os
    from types import SimpleNamespace

    h = _harness()
    repo, request = _execution_repo(tmp_path, [_command("pass")])
    execution = h.cli._supervisor("_supervisor_execution.py")
    ws = h.workspace(repo)
    record = _record()
    record.update(execution_id="exec-live", run_id=request["run_id"], commands=[], outcome="started")
    record["runtime"] = {
        "scratch": str(tmp_path / "must-not-clean"), "supervisor_pid": os.getpid(),
        "supervisor_start": "original", "processes": [{"pgid": 12345, "start": "gate"}],
    }
    ws.attempts._put(request["run_id"], "exec-live.started.json",
                     execution.encode_execution(record))
    real_launcher = execution._launcher()
    reads: list[int] = []
    ended: list[dict] = []

    def reader(pid: int) -> str | None:
        """Return transient failure, sustained uncertainty, absence, or PID reuse."""
        reads.append(pid)
        if lookup == "transient":
            return None if len(reads) == 1 else "original"
        if lookup == "timeout":
            import subprocess
            raise subprocess.TimeoutExpired("ps", 10)
        if lookup == "read-error":
            raise OSError("process table unreadable")
        return "replacement" if lookup == "reused" else None

    def probe(pid: int, sig: int) -> None:
        """Only ESRCH proves absence; permission failure leaves identity unknown."""
        assert pid == os.getpid() and sig == 0
        if lookup == "gone":
            raise ProcessLookupError
        if lookup == "unknown":
            raise PermissionError

    monkeypatch.setattr(execution, "_launcher", lambda: SimpleNamespace(
        process_start=reader, _supervisor=real_launcher._supervisor))
    monkeypatch.setattr(execution.os, "kill", probe)
    monkeypatch.setattr(execution, "_end_matching", ended.append)
    if lookup in ("gone", "reused"):
        # Recovery may clean only its own scratch namespace.
        import tempfile
        scratch = Path(tempfile.mkdtemp(prefix="work-supervisor-gates-")).resolve()
        record["runtime"]["scratch"] = str(scratch)
        ws.attempts._put(request["run_id"], "exec-live.started.json",
                         execution.encode_execution(record), replace=True)
    if verb == "status":
        code, payload = h.run_cli(repo, "status", h.SPEC_DIR)
        assert code == 0, payload
    else:
        execution.recover(ws)
    recovered = ws.git._store_dir(request["run_id"]) / "exec-live.recovered"
    assert ended == ([{"pgid": 12345, "start": "gate"}] if lookup in ("gone", "reused") else [])
    assert recovered.exists() == (lookup in ("gone", "reused"))
    if lookup == "transient":
        assert len(reads) >= 2


@pytest.mark.parametrize("executable", [False, True])
def test_mode_only_candidates_keep_execution_specific_manifests(
    tmp_path: Path, executable: bool,
) -> None:
    """Each proof admits the exact executable bit its subprocess observed."""
    import hashlib

    h = _harness()
    repo, request = _execution_repo(tmp_path, [_command(
        "import pathlib; print(oct(pathlib.Path('mode.txt').stat().st_mode & 0o777))",
    )])
    target = repo / "mode.txt"
    target.write_text("same bytes")
    target.chmod(0o644)
    first = _execute(repo, request)
    target.chmod(0o755)
    second = _execute(repo, request)
    assert first["candidate_tree_digest"] == second["candidate_tree_digest"]
    ws = h.workspace(repo)
    store = ws.git.ensure_store(request["run_id"])
    manifests = [json.loads((store / ("candidate-" + record["execution_id"] + ".json")).read_bytes())
                 for record in (first, second)]
    assert manifests[0]["mode_tree_digest"] != manifests[1]["mode_tree_digest"]
    for manifest in manifests:
        assert (store / ("candidate-" + manifest["mode_tree_digest"] + ".json")).exists()
    chosen, unused = (second, first) if executable else (first, second)
    (store / (unused["execution_id"] + ".completed.json")).unlink()
    target.chmod(0o644 if executable else 0o755)
    result = {"schema_version": 1, "request_id": request["request_id"],
              "run_id": request["run_id"], "kind": "implement-task", "gate": {"passed": True}}
    path = tmp_path / "mode-result.json"
    path.write_text(json.dumps(result))
    code, out = h.run_cli(repo, "report", h.SPEC_DIR, str(path))
    assert code == 0, out
    assert h.git(repo, "ls-tree", "HEAD", "mode.txt").startswith(
        "100755" if executable else "100644")
    assert h.workspace(repo).git.product_tree() == chosen["candidate_tree_digest"]
    output = b"0o755\n" if executable else b"0o644\n"
    assert chosen["commands"][0]["stdout_digest"] == hashlib.sha256(output).hexdigest()


def test_stale_mode_manifest_is_not_reused(tmp_path: Path) -> None:
    """A colliding stored manifest cannot replace the entries frozen for this run."""
    h = _harness()
    repo, request = _execution_repo(tmp_path, [_command("pass")])
    target = repo / "mode.txt"
    target.write_text("same bytes")
    target.chmod(0o644)
    first = _execute(repo, request)
    store = h.workspace(repo).git.ensure_store(request["run_id"])
    original = json.loads((store / ("candidate-" + first["execution_id"] + ".json")).read_bytes())
    target.chmod(0o755)
    second = _execute(repo, request)
    newer = json.loads((store / ("candidate-" + second["execution_id"] + ".json")).read_bytes())
    stale = store / ("candidate-" + newer["mode_tree_digest"] + ".json")
    stale.write_text(json.dumps(original))
    code, out = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 1 and out["refusal"]["code"] == "gate-execution-invalid", out
    assert len(list(store.glob("exec-*.completed.json"))) == 2


@pytest.mark.parametrize("links", [
    {"b": "z/../leak", "z": "."},
    {"a": "b", "b": "z/../leak", "z": "."},
    {"a": "missing"},
    {"a": "b", "b": "a"},
    {"a": "/outside"},
])
def test_execute_gates_refuses_unsafe_link_graph(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, links: dict[str, str],
) -> None:
    """Validate the finished link graph before launching even the first gate."""
    marker = tmp_path / "gate-started"
    repo, request = _execution_repo(tmp_path, [_command(
        f"from pathlib import Path; Path({str(marker)!r}).write_text('started')",
    )])
    h = _harness()
    ws = h.workspace(repo)
    # Supply the frozen Git port result directly: working-tree link checks are
    # another boundary and must not mask validation of an already-frozen tree.
    with ws.git._private_index("HEAD") as env:
        for name, value in links.items():
            oid = ws.git.run("hash-object", "-w", "--stdin", stdin=value.encode()).decode().strip()
            ws.git.run("update-index", "--add", "--cacheinfo", "120000," + oid + "," + name,
                       env=env)
        tree = ws.git.text("write-tree", env=env).strip()
    execution = h.cli._supervisor("_supervisor_execution.py")
    monkeypatch.setattr(execution, "_freeze", lambda *args: (tree, ws.git.product_tree(tree)))
    code, result = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 1, result
    assert result["refusal"]["code"] == "gate-execution-invalid"
    assert not marker.exists()
    store = _harness().workspace(repo).git.ensure_store(request["run_id"])
    started, = store.glob("exec-*.started.json")
    runtime = json.loads(started.read_bytes())["runtime"]
    assert runtime["processes"] == []
    assert not Path(runtime["scratch"]).exists()
    assert not list(store.glob("exec-*.completed.json"))


def test_execute_gates_accepts_confined_link_chains(tmp_path: Path) -> None:
    """Forward chains and directory links still expose the frozen bytes to gates."""
    repo, request = _execution_repo(tmp_path, [_command(
        "from pathlib import Path; "
        "assert Path('a').read_text() == Path('alias/data').read_text() == 'frozen'",
    )])
    (repo / "data").mkdir()
    (repo / "data/value").write_text("frozen")
    (repo / "a").symlink_to("b")
    (repo / "b").symlink_to("data/value")
    (repo / "alias").mkdir()
    (repo / "alias/data").symlink_to("../b")
    (repo / "directory").symlink_to("data")
    record = _execute(repo, request)
    assert record["outcome"] == "passed"
    assert record["commands"][0]["exit_code"] == 0


def _frozen_materializer_fixture(tmp_path: Path) -> tuple[object, str, dict[str, tuple[str, bytes]]]:
    """Build one frozen tree from explicit bytes, with a deletion only in the private index."""
    from types import SimpleNamespace

    h = _harness()
    repo = tmp_path / "repo"
    repo.mkdir()
    h.git(repo, "init", "-q")
    expected = {
        "binary": ("100644", b"\x00\xff\nblob 7\n"),
        "empty": ("100644", b""),
        "duplicate-a": ("100644", b"same frozen bytes\n"),
        "duplicate-b": ("100644", b"same frozen bytes\n"),
        "run": ("100755", b"#!/bin/sh\nexit 0\n"),
        "dir/data": ("100644", b"nested\n"),
        "link": ("120000", b"dir/data"),
        "dir/link": ("120000", b"../link"),
    }
    for name, (mode, content) in expected.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if mode == "120000":
            path.symlink_to(content.decode())
        else:
            path.write_bytes(content)
            path.chmod(0o755 if mode == "100755" else 0o644)
    (repo / "deleted").write_bytes(b"absent from the frozen candidate")
    h.git(repo, "add", "-A")
    h.git(repo, "commit", "-qm", "fixture")
    commit = h.cli._supervisor("_supervisor_commit.py")
    port = commit.GitPort(repo, "docs/specs/fixture", clock=lambda: "2026-11-27T00:00:00Z")
    with h.git_identity(), port._private_index("HEAD") as env:
        port.run("update-index", "--force-remove", "deleted", env=env)
        tree = port.text("write-tree", env=env).strip()
    return SimpleNamespace(git=port), tree, expected


def test_materialize_preserves_independent_frozen_map_and_public_git_state(tmp_path: Path) -> None:
    """Bytes, modes, links and deletion match a literal oracle; every file has its own inode."""
    import os

    ws, tree, expected = _frozen_materializer_fixture(tmp_path)
    h = _harness()
    repo = ws.git.root
    index = (repo / ".git/index").read_bytes()
    refs = h.git(repo, "show-ref", "--head")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    # Frozen Git objects must win even when source files change after capture.
    (repo / "binary").write_bytes(b"later checkout content")
    with h.git_identity():
        _load("execution")._materialize(ws, tree, scratch, float("inf"))
    actual = {}
    inodes = set()
    for path in scratch.rglob("*"):
        if path.is_symlink():
            value = ("120000", os.fsencode(os.readlink(path)))
        elif path.is_file():
            info = path.stat()
            value = ("100755" if info.st_mode & 0o111 else "100644", path.read_bytes())
            inodes.add((info.st_dev, info.st_ino))
            assert info.st_nlink == 1
            assert not path.samefile(repo / path.relative_to(scratch))
        else:
            continue
        actual[path.relative_to(scratch).as_posix()] = value
    assert actual == expected
    assert len(inodes) == 6
    assert (scratch / "dir/link").read_bytes() == b"nested\n"
    assert (repo / "deleted").exists() and not (scratch / "deleted").exists()
    assert (repo / ".git/index").read_bytes() == index
    assert h.git(repo, "show-ref", "--head") == refs


def test_materialize_reads_frozen_blobs_in_bounded_batches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One small frozen tree needs one metadata and one payload process."""
    ws, tree, expected = _frozen_materializer_fixture(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    calls: list[tuple[str, ...]] = []
    real = ws.git.hardened.run

    def record(*args: str, **kwargs: object) -> bytes:
        """Observe real transport calls rather than a replacement materializer."""
        if args[0] == "cat-file":
            calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(ws.git.hardened, "run", record)
    with _harness().git_identity():
        _load("execution")._materialize(ws, tree, scratch, float("inf"))
    assert (scratch / "binary").read_bytes() == expected["binary"][1]
    assert calls == [("cat-file", "--batch-check"), ("cat-file", "--batch")]


@pytest.mark.parametrize("failure", ["missing", "extra", "write", "final-budget"])
def test_materialize_exhausts_and_closes_blob_iterator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    """Short/long iterators, failed writes and final budget expiry cannot pass or retain a packet."""
    from types import SimpleNamespace

    execution = _load("execution")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    if failure == "write":
        (scratch / "file").write_bytes(b"existing")
    closed: list[bool] = []
    now = 0.0
    monkeypatch.setattr(execution, "lock_clock", lambda: now)

    def blobs(
        oids: Iterable[str], *, check_budget: Callable[[], None], limit: int,
    ) -> Generator[bytes, None, None]:
        """Model a transport that needs closure or a final resumption to release its packet."""
        nonlocal now
        assert list(oids) == ["blob"]
        try:
            if failure != "missing":
                yield b"frozen"
            if failure == "extra":
                yield b"unexpected"
            if failure == "final-budget":
                now = 1.0
                check_budget()
        finally:
            closed.append(True)

    ws = SimpleNamespace(git=SimpleNamespace(
        tree_modes=lambda tree: {"file": ("100644", "blob")}, iter_blobs=blobs,
    ))
    with pytest.raises(execution.ExecutionRefused):
        execution._materialize(ws, "tree", scratch, 1.0)
    assert closed == [True]
    if failure == "write":
        assert (scratch / "file").read_bytes() == b"existing"


@pytest.mark.parametrize("failure", ["protocol", "deadline", "overflow", "timeout", "interrupt"])
def test_execute_gates_batch_failure_never_passes_and_reaps_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    """Refused batch preparation cannot start a gate or mint a completed passing record."""
    import subprocess

    marker = tmp_path / "gate-started"
    repo, request = _execution_repo(tmp_path, [_command(
        f"from pathlib import Path; Path({str(marker)!r}).touch()",
    )])
    h = _harness()
    execution = h.cli._supervisor("_supervisor_execution.py")
    git = h.cli._supervisor("_supervisor_git.py")
    real_materialize, real_launch = execution._materialize, git._launch_bounded
    real_popen, real_join, real_clock = git.subprocess.Popen, git.threading.Thread.join, execution.lock_clock
    children: list[subprocess.Popen[bytes]] = []
    inside = expired = interrupted = False

    def materialize(*args: object) -> None:
        """Keep the fault local to candidate preparation, after capture and record setup."""
        nonlocal inside
        inside = True
        try:
            real_materialize(*args)
        finally:
            inside = False

    def popen(*args: object, **kwargs: object) -> subprocess.Popen[bytes]:
        """Retain the exact batch child handle for the cleanup assertion."""
        child = real_popen(*args, **kwargs)
        children.append(child)
        return child

    def join(thread: object, timeout: float | None = None) -> None:
        """Interrupt only once the runner owns a real child and its drain threads."""
        nonlocal interrupted
        if failure == "interrupt" and not interrupted:
            interrupted = True
            raise KeyboardInterrupt
        real_join(thread, timeout)

    def launch(argv: list[str], **kwargs: object) -> object:
        """Use the production bounded runner even when its child is a failure fixture."""
        nonlocal expired
        if not inside or "--batch" not in argv:
            return real_launch(argv, **kwargs)
        if failure in ("overflow", "timeout", "interrupt"):
            script = ("import sys; sys.stdout.buffer.write(b'x' * 1000000)"
                      if failure == "overflow" else "import time; time.sleep(120)")
            argv = [sys.executable, "-c", script]
        with monkeypatch.context() as scoped:
            scoped.setattr(git.subprocess, "Popen", popen)
            scoped.setattr(git.threading.Thread, "join", join)
            done = real_launch(argv, **kwargs)
        if failure == "protocol":
            done.stdout = b"invalid batch response\n"
        if failure == "deadline":
            expired = True
        return done

    monkeypatch.setattr(execution, "_materialize", materialize)
    monkeypatch.setattr(execution, "lock_clock", lambda: real_clock() + (100000 if expired else 0))
    monkeypatch.setattr(git, "_launch_bounded", launch)
    monkeypatch.setattr(git, "GIT_TIMEOUT_S", .5)
    if failure == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    else:
        code, result = h.run_cli(repo, "execute-gates", h.SPEC_DIR,
                                 "--request", request["request_id"])
        assert code == 1 and result["refusal"]["code"] == "gate-execution-invalid", result
    assert not marker.exists()
    assert len(children) == 1 and all(child.poll() is not None for child in children)
    store = h.workspace(repo).git.ensure_store(request["run_id"])
    started, = store.glob("exec-*.started.json")
    runtime = json.loads(started.read_bytes())["runtime"]
    assert runtime["processes"] == []
    assert not list(store.glob("exec-*.completed.json"))
    scratch = Path(runtime["scratch"])
    if failure == "deadline":
        # Existing cleanup refuses an exhausted budget; recovery owns this orphan.
        assert scratch.exists()
        assert execution._cleanup(scratch, execution.CLEANUP_SECONDS)
    assert not scratch.exists()


@pytest.mark.parametrize("entries", [
    {"b": ("120000", b"z/../leak"), "z": ("120000", b".")},
    {"a": ("120000", b"missing")},
    {"a": ("120000", b"b"), "b": ("120000", b"a")},
    {"a": ("120000", b"")},
    {"a": ("120000", b"bad\0target")},
    {"a": ("120000", b"/outside")},
    {"a": ("160000", b"not a blob")},
    {"a": ("010644", b"not a regular file")},
    {".git/config": ("100644", b"bad")},
    {".GIT/config": ("100644", b"bad")},
    {"A/one": ("100644", b"one"), "a/two": ("100644", b"two")},
    {"a": ("100644", b"one"), "A": ("100755", b"two")},
    {"caf\u00e9/one": ("100644", b"one"), "cafe\u0301/two": ("100644", b"two")},
    {"a/../leak": ("100644", b"bad")},
    {"/outside": ("100644", b"bad")},
    {"a//b": ("100644", b"bad")},
    {"a\\b": ("100644", b"bad")},
    {"a:b": ("100644", b"bad")},
    {"a./b": ("100644", b"bad")},
    {"a /b": ("100644", b"bad")},
    {("d/" * 65) + "file": ("100644", b"bad")},
    {"a": ("120000", b"."), "a/file": ("100644", b"bad")},
    {"a/file": ("100644", b"bad"), "a": ("120000", b".")},
])
def test_materialize_refuses_unsafe_entries(
    tmp_path: Path, entries: dict[str, tuple[str, bytes]],
) -> None:
    """Malformed trees and host-dependent aliases fail with a closed refusal."""
    from types import SimpleNamespace

    execution = _load("execution")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    outside = tmp_path / "leak"
    outside.write_bytes(b"untouched")
    ws = SimpleNamespace(git=SimpleNamespace(
        tree_modes=lambda tree: {p: (mode, p) for p, (mode, _) in entries.items()},
        iter_blobs=lambda oids, **kwargs: (entries[oid][1] for oid in oids),
    ))
    with pytest.raises(execution.ExecutionRefused) as error:
        execution._materialize(ws, "tree", scratch, float("inf"))
    assert error.value.code == "gate-execution-invalid"
    assert outside.read_bytes() == b"untouched"


@pytest.mark.parametrize("obstacle", ["parent-link", "file-link", "hardlink", "fifo"])
def test_materialize_never_writes_through_existing_entries(
    tmp_path: Path, obstacle: str,
) -> None:
    """Even a planted entry cannot redirect a materialization write outside scratch."""
    import os
    from types import SimpleNamespace

    execution = _load("execution")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    victim = outside / "file"
    victim.write_bytes(b"untouched")
    if obstacle == "parent-link":
        (scratch / "parent").symlink_to(outside, target_is_directory=True)
    else:
        (scratch / "parent").mkdir()
        target = scratch / "parent/file"
        if obstacle == "file-link":
            target.symlink_to(victim)
        elif obstacle == "hardlink":
            os.link(victim, target)
        else:
            os.mkfifo(target)
    ws = SimpleNamespace(git=SimpleNamespace(
        tree_modes=lambda tree: {"parent/file": ("100644", "blob")},
        iter_blobs=lambda oids, **kwargs: (b"overwritten" for _ in oids),
    ))
    # Refusal must precede opening a FIFO, which would otherwise block the test.
    if obstacle == "fifo":
        monkey = pytest.MonkeyPatch()
        original = Path.write_bytes

        def bounded_write(path: Path, data: bytes) -> int:
            """Turn the old blocking FIFO write into a deterministic failure."""
            assert path != target, "materialization attempted to open a FIFO"
            return original(path, data)

        monkey.setattr(Path, "write_bytes", bounded_write)
    try:
        with pytest.raises(execution.ExecutionRefused):
            execution._materialize(ws, "tree", scratch, float("inf"))
    finally:
        if obstacle == "fifo":
            monkey.undo()
    assert victim.read_bytes() == b"untouched"


def test_materialize_neutralizes_source_hardlinks(tmp_path: Path) -> None:
    """Git blobs are copied to independent inodes rather than sharing source links."""
    import os
    from types import SimpleNamespace

    source = tmp_path / "source"
    source.write_bytes(b"source")
    os.link(source, tmp_path / "hardlink")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    ws = SimpleNamespace(git=SimpleNamespace(
        tree_modes=lambda tree: {"file": ("100644", "blob")},
        iter_blobs=lambda oids, **kwargs: (source.read_bytes() for _ in oids),
    ))
    _load("execution")._materialize(ws, "tree", scratch, float("inf"))
    assert (scratch / "file").stat().st_nlink == 1
    (scratch / "file").write_bytes(b"gate mutation")
    assert source.read_bytes() == b"source"


def test_materialize_refuses_absolute_target_inside_scratch(tmp_path: Path) -> None:
    """An absolute target is host-bound even when its current spelling is inside."""
    import os
    from types import SimpleNamespace

    scratch = tmp_path / "scratch"
    scratch.mkdir()
    blobs = {"file": b"frozen", "link": os.fsencode(scratch / "file")}
    ws = SimpleNamespace(git=SimpleNamespace(
        tree_modes=lambda tree: {"file": ("100644", "file"), "link": ("120000", "link")},
        iter_blobs=lambda oids, **kwargs: (blobs[oid] for oid in oids),
    ))
    execution = _load("execution")
    with pytest.raises(execution.ExecutionRefused):
        execution._materialize(ws, "tree", scratch, float("inf"))


@pytest.mark.parametrize("exit_code", [0, 7])
@pytest.mark.parametrize("expected_exit", [0, 7])
def test_observer_pass_requires_zero_independent_of_declaration(
    tmp_path: Path, exit_code: int, expected_exit: int,
) -> None:
    """Even a bypassed declaration cannot turn a nonzero process exit into a pass."""
    execution = _load("execution")
    command = {**_command(f"raise SystemExit({exit_code})"), "expected_exit": expected_exit}
    observed, passed = execution._observe(command, tmp_path, 10)
    assert observed["exit_code"] == exit_code
    assert passed is (exit_code == 0)


def test_execution_record_refuses_matching_nonzero_exit() -> None:
    """A forged expected exit never validates a nonzero passing record."""
    execution = _load("execution")
    record = _record()
    record["commands"][0].update(expected_exit=7, exit_code=7)
    with pytest.raises(execution.ExecutionRefused):
        execution.decode_execution(json.dumps(record).encode())


def test_execute_gates_refuses_nonzero_expected_exit(tmp_path: Path) -> None:
    """The real execute-gates CLI refuses the declaration before running commands."""
    command = {**_command("raise SystemExit(7)"), "expected_exit": 7}
    repo, request = _execution_repo(tmp_path, [command])
    h = _harness()
    code, result = h.run_cli(repo, "execute-gates", h.SPEC_DIR,
                             "--request", request["request_id"])
    assert code == 1, result
    assert result["refusal"]["code"] == "invalid-gate-declaration"
    assert "expected_exit must be the integer 0" in str(result["refusal"])
    store = h.workspace(repo).git.ensure_store(request["run_id"])
    assert not list(store.glob("*.completed.json"))


def test_execute_gates_materializes_tracked_files_over_the_review_read_limit(tmp_path: Path) -> None:
    """A tracked file larger than the review read limit reaches the scratch copy intact."""
    size = 1536 * 1024
    command = _command(
        "import hashlib,pathlib; data = pathlib.Path('big.bin').read_bytes(); "
        f"assert len(data) == {size}; print(hashlib.sha256(data).hexdigest())",
    )
    repo, request = _execution_repo(tmp_path, [command])
    (repo / "big.bin").write_bytes(bytes(range(256)) * (size // 256))
    record = _execute(repo, request)
    assert record["outcome"] == "passed", record


# ── compact display and retained output ──────────────────────────────────────

execution_module = _load("execution")


def _run(repo: Path, request: dict) -> dict:
    """Run execute-gates in process so patched limits apply; return the whole result."""
    h = _harness()
    code, result = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 0, result
    return result


def _live_execution() -> ModuleType:
    return _harness().cli._supervisor("_supervisor_execution.py")


def _gate_output(repo: Path, request: dict) -> dict:
    store = _harness().workspace(repo).git.ensure_store(request["run_id"])
    return json.loads((store / "gate-output.json").read_bytes())


def test_display_for_a_noisy_pass_and_a_stderr_failure(tmp_path: Path) -> None:
    commands = [_command("print('\\n'.join(f'line {n}' for n in range(5000)))"),
                _command("import sys; print('boom ' * 2000, file=sys.stderr); sys.exit(3)")]
    repo, request = _execution_repo(tmp_path, commands)
    result = _run(repo, request)
    display = result["display"]
    assert display["available"] is True and display["reason"] == "failed"
    first, second = display["commands"]
    assert first["status"] == "passed" and first["exit_code"] == 0
    assert first["stdout_bytes"] > 20000 and first["stderr_bytes"] == 0
    text = first["excerpt"]["stdout"]["text"]
    assert len(text.encode()) <= 512 and text.count("\n") <= 5 and text.endswith("line 4999\n")
    assert first["excerpt"]["stdout"]["total_lines"] == 5000
    more = first["excerpt"]["stdout"]["more"]
    assert more[:2] == ["gate-output", _harness().SPEC_DIR] and "--execution" in more
    assert second["status"] == "failed" and second["exit_code"] == 3
    cut = second["excerpt"]["stderr"]["text"]
    assert len(cut.encode()) <= 4096 and "[cut: " in cut
    assert len(json.dumps(display).encode()) < 8192 + 2048
    assert result["execution"]["outcome"] == "failed"


@pytest.mark.parametrize("code,status", [
    ("import os; os.write(1, b'x' * 1048577)", "output-overflow"),
    ("import os, signal; os.kill(os.getpid(), signal.SIGKILL)", "signalled"),
])
def test_display_statuses(tmp_path: Path, code: str, status: str) -> None:
    repo, request = _execution_repo(tmp_path, [_command(code), _command("print(1)")])
    display = _run(repo, request)["display"]
    assert display["commands"][0]["status"] == status
    assert display["reason"] == status


def test_display_timeout_and_not_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo, request = _execution_repo(tmp_path, [_command("import time; time.sleep(30)"),
                                               _command("print('never')")])
    monkeypatch.setattr(_live_execution(), "GATE_BUDGET_SECONDS", .5)
    display = _run(repo, request)["display"]
    assert [c["status"] for c in display["commands"]] == ["timed-out", "not-run"]
    assert display["reason"] == "timed-out"


def test_display_reason_cleanup_failed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo, request = _execution_repo(tmp_path, [_command("print('ok')")])
    execution = _live_execution()
    real = execution._cleanup
    monkeypatch.setattr(execution, "_cleanup", lambda d, b: real(d, b) and False)
    display = _run(repo, request)["display"]
    assert display["commands"][0]["status"] == "passed"
    assert display["reason"] == "cleanup-failed"


def test_display_reason_lock_deadline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo, request = _execution_repo(tmp_path, [_command("print('ok')")])
    execution = _live_execution()
    real = execution._cleanup
    clock = execution.lock_clock

    def late_cleanup(directory: Path, budget: float) -> bool:
        ok = real(directory, budget)
        monkeypatch.setattr(execution, "lock_clock", lambda: clock() + 10 ** 6)
        return ok

    monkeypatch.setattr(execution, "_cleanup", late_cleanup)
    display = _run(repo, request)["display"]
    assert display["reason"] == "lock-deadline"


def test_secrets_are_masked_in_excerpts_and_retained_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "s3cr3t-value-0123456789"
    monkeypatch.setenv("DEPLOY_API_TOKEN", secret)
    pem = ("-----BEGIN " + "RSA PRIVATE KEY-----\\n" + "\\n".join(["QUJD" * 16] * 40)
           + "\\n-----END RSA PRIVATE KEY-----")
    code = ("import os\n"
            f"print('padding\\n' * 200)\nprint({pem!r})\n"
            "print('env is', os.environ['DEPLOY_API_TOKEN'])\n"
            "print('token=' + 'Z' * 6000)\nraise SystemExit(1)\n")
    repo, request = _execution_repo(tmp_path, [_command(code)])
    execution = _live_execution()
    monkeypatch.setattr(execution, "RETAIN_EXECUTION_BYTES", 3000)
    result = _run(repo, request)
    excerpt = json.dumps(result["display"])
    stored = json.dumps(_gate_output(repo, request))
    for text in (excerpt, stored):
        assert secret not in text
        assert "QUJDQUJD" not in text
        assert "ZZZZ" not in text
    assert "[masked]" in excerpt


@pytest.mark.parametrize("name,value", [
    ("env", "prefix OTHER_SECRET_VALUE_1 suffix"),
    ("pem", "-----BEGIN " + "PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----"),
    ("pem-open", "x\n-----BEGIN " + "EC PRIVATE KEY-----\nabc\ndef"),
    ("b64", "A" * 39 + "+\n" + "B" * 40 + "/"),
    ("ghp", "ghp_abcdefABCDEF0123"), ("aws", "AKIA" + "ABCDEFGHIJKLMNOP"),
    ("slack", "xoxb-1234-abcd"), ("sk", "key sk-abcdef12345"),
    ("bearer", "Authorization: Bearer abc.def.ghi"),
    ("assign", "PASSWORD = hunter2"), ("colon", "api_key: abc123"),
])
def test_mask_patterns(name: str, value: str) -> None:
    masked = execution_module.mask_stream(value.encode(), {"OTHER_SECRET": "OTHER_SECRET_VALUE_1",
                                                          "SHORT_TOKEN": "abc"})
    assert "[masked]" in masked, (name, masked)
    for fragment in ("OTHER_SECRET_VALUE_1", "abc\ndef", "hunter2", "abc123", "abc.def",
                     "ABCDEF0123", "ABCDEFGHIJ", "1234-abcd", "abcdef12345", "BBBB"):
        assert fragment not in masked, (name, masked)


def test_hex_runs_and_short_values_are_kept() -> None:
    hexes = "\n".join(["0123456789abcdef" * 3] * 3)
    assert execution_module.mask_stream(hexes.encode(), {"A_TOKEN": "abc"}) == hexes
    assert execution_module.mask_stream(b"abc stays", {"A_TOKEN": "abc"}) == "abc stays"


def test_masking_failure_gives_no_excerpt_and_no_retention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo, request = _execution_repo(tmp_path, [_command("print('hello')")])
    execution = _live_execution()
    monkeypatch.setattr(execution, "mask_stream",
                        lambda *a: (_ for _ in ()).throw(MemoryError()))
    result = _run(repo, request)
    row = result["display"]["commands"][0]
    assert row["excerpt"] == "unavailable" and "MemoryError" in row["excerpt_reason"]
    store = _harness().workspace(repo).git.ensure_store(request["run_id"])
    assert not (store / "gate-output.json").exists()
    assert result["execution"]["outcome"] == "passed"


def test_excerpts_survive_retention_failure_and_zero_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo, request = _execution_repo(tmp_path, [_command("print('visible')")])
    execution = _live_execution()
    monkeypatch.setattr(execution, "retain", lambda *a: (_ for _ in ()).throw(OSError()))
    display = _run(repo, request)["display"]
    assert display["commands"][0]["excerpt"]["stdout"]["text"] == "visible\n"
    assert display["retention"].startswith("failed: OSError")
    monkeypatch.setattr(execution, "RETAIN_EXECUTION_BYTES", 0)
    display = _run(repo, request)["display"]
    assert display["commands"][0]["excerpt"]["stdout"]["text"] == "visible\n"
    assert display["retention"] == "off"


def test_retained_output_window_mode_and_bounds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import stat as stat_module

    repo, request = _execution_repo(tmp_path, [_command(
        "import os; os.write(1, b'\\x01' * 20000 + b'\\n' + b'y' * 30000)")])
    execution = _live_execution()
    monkeypatch.setattr(execution, "RETAIN_EXECUTION_BYTES", 8192)
    ids = [_run(repo, request)["execution"]["execution_id"] for _ in range(4)]
    store = _harness().workspace(repo).git.ensure_store(request["run_id"])
    path = store / "gate-output.json"
    assert stat_module.S_IMODE(path.stat().st_mode) == 0o600
    stored = json.loads(path.read_bytes())
    assert [e["execution_id"] for e in stored["executions"]] == ids[1:]
    for entry in stored["executions"]:
        assert len(json.dumps(entry, separators=(",", ":")).encode()) <= 8192
        stream = entry["commands"][0]["streams"]["stdout"]
        assert stream["text"].startswith("[cut: ") and stream["whole"] is False
        assert stream["digest_check"] == "not-checkable"
        assert stream["total_bytes"] == 50001


def test_whole_stream_digest_matches(tmp_path: Path) -> None:
    repo, request = _execution_repo(tmp_path, [_command("print('a'); print('b')")])
    _run(repo, request)
    stream = _gate_output(repo, request)["executions"][0]["commands"][0]["streams"]["stdout"]
    assert stream == {"text": "a\nb\n", "total_bytes": 4, "whole": True, "total_lines": 2,
                      "digest_check": "match"}


@pytest.mark.parametrize("current", [b"{not json", b"x" * (2 * 1024 * 1024 + 1)])
def test_corrupt_or_oversize_current_file_is_replaced(tmp_path: Path, current: bytes) -> None:
    repo, request = _execution_repo(tmp_path, [_command("print('fresh')")])
    store = _harness().workspace(repo).git.ensure_store(request["run_id"])
    (store / "gate-output.json").write_bytes(current)
    result = _run(repo, request)
    assert result["execution"]["outcome"] == "passed"
    stored = _gate_output(repo, request)
    assert [e["execution_id"] for e in stored["executions"]] == [
        result["execution"]["execution_id"]]


# ── gate-output ──────────────────────────────────────────────────────────────


def _slice(repo: Path, *args: str) -> tuple[int, dict]:
    h = _harness()
    return h.run_cli(repo, "gate-output", h.SPEC_DIR, *args)


def test_gate_output_slices_pages_and_whole_stream(tmp_path: Path) -> None:
    repo, request = _execution_repo(tmp_path, [_command(
        "import sys; print('\\n'.join(f'out {n}' for n in range(1, 301))); "
        "print('err line', file=sys.stderr)")])
    result = _run(repo, request)
    exec_id = result["execution"]["execution_id"]
    code, tail = _slice(repo, "--execution", exec_id, "--command", "1", "--stream", "stdout",
                        "--tail", "3")
    assert code == 0 and tail["lines"] == ["298:out 298", "299:out 299", "300:out 300"]
    assert tail["state"] == "retained" and tail["total_lines"] == 300
    assert tail["digest_check"] == "match" and tail["whole"] is False
    argv = ["--execution", exec_id, "--command", "1", "--stream", "stdout",
            "--lines", "1-", "--max-bytes", "2048"]
    seen: list[str] = []
    for _ in range(50):
        code, page = _slice(repo, *argv)
        assert code == 0 and len(json.dumps(page, indent=2, sort_keys=True).encode()) < 2048
        seen += page["lines"]
        if "next" not in page:
            break
        argv = page["next"][2:]
    assert seen == [f"{n}:out {n}" for n in range(1, 301)]
    code, whole = _slice(repo, "--execution", exec_id, "--command", "1", "--stream", "stderr",
                         "--lines", "1-")
    assert whole["whole"] is True and whole["lines"] == ["1:err line"]
    more = result["display"]["commands"][0]["excerpt"]["stdout"]["more"]
    code, followed = _harness().run_cli(repo, *more)
    assert code == 0 and followed["lines"][0] == "1:out 1"


def test_gate_output_refusals_and_states(tmp_path: Path,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    repo, request = _execution_repo(tmp_path, [_command("print('only stdout')")])
    exec_id = _run(repo, request)["execution"]["execution_id"]
    code, out = _slice(repo, "--execution", "exec-XYZ", "--command", "1", "--stream", "stdout")
    assert code == 2, out
    code, out = _slice(repo, "--execution", exec_id, "--command", "2", "--stream", "stdout")
    assert code == 1 and "no command 2" in out["refusal"]["detail"]
    code, out = _slice(repo, "--execution", exec_id, "--command", "1", "--stream", "stderr")
    assert code == 1 and "no retained stderr" in out["refusal"]["detail"]
    code, out = _slice(repo, "--execution", "exec-" + "0" * 32, "--command", "1",
                       "--stream", "stdout")
    assert code == 1 and "no such execution" in out["refusal"]["detail"]
    store = _harness().workspace(repo).git.ensure_store(request["run_id"])
    (store / "gate-output.json").unlink()
    code, out = _slice(repo, "--execution", exec_id, "--command", "1", "--stream", "stdout")
    assert code == 0 and out == {"execution_id": exec_id, "state": "not-retained"}
    completed = store / (exec_id + ".completed.json")
    completed.rename(store / "moved.json")
    monkeypatch.setattr(_live_execution(), "_process_start", lambda pid: None)
    code, out = _slice(repo, "--execution", exec_id, "--command", "1", "--stream", "stdout")
    assert code == 0 and out["state"] == "interrupted"


def test_gate_output_reports_running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo, request = _execution_repo(tmp_path, [_command("print('x')")])
    exec_id = _run(repo, request)["execution"]["execution_id"]
    store = _harness().workspace(repo).git.ensure_store(request["run_id"])
    (store / (exec_id + ".completed.json")).unlink()
    execution = _live_execution()
    started = json.loads((store / (exec_id + ".started.json")).read_bytes())
    monkeypatch.setattr(execution, "_process_start",
                        lambda pid: started["runtime"]["supervisor_start"])
    code, out = _slice(repo, "--execution", exec_id, "--command", "1", "--stream", "stdout")
    assert code == 0 and out["state"] == "running"


def test_gate_output_slice_inside_a_pem_block_shows_no_key(tmp_path: Path) -> None:
    pem = ("-----BEGIN " + "PRIVATE KEY-----\\n" + "\\n".join(["S2V5Ym9keQ" * 5] * 20)
           + "\\n-----END PRIVATE KEY-----")
    repo, request = _execution_repo(tmp_path, [_command(f"print('a\\nb'); print({pem!r})")])
    exec_id = _run(repo, request)["execution"]["execution_id"]
    code, out = _slice(repo, "--execution", exec_id, "--command", "1", "--stream", "stdout",
                       "--lines", "3-")
    assert code == 0
    assert not any("S2V5Ym9keQ" in line for line in out["lines"])


def test_gate_output_budget_counts_the_printed_form(tmp_path: Path) -> None:
    repo, request = _execution_repo(tmp_path, [_command(
        "print('\\n'.join('\u00e9\u4e2d' * 30 for _ in range(400)))")])
    exec_id = _run(repo, request)["execution"]["execution_id"]
    code, page = _slice(repo, "--execution", exec_id, "--command", "1", "--stream", "stdout",
                        "--lines", "1-", "--max-bytes", "4000")
    assert code == 0 and page["lines"] and "next" in page
    assert len(json.dumps(page, indent=2, sort_keys=True).encode()) < 4000


def test_gate_output_line_larger_than_the_page_is_cut_and_paging_moves_on(tmp_path: Path) -> None:
    repo, request = _execution_repo(tmp_path, [_command(
        "print('w' * 9000); print('after')")])
    exec_id = _run(repo, request)["execution"]["execution_id"]
    code, page = _slice(repo, "--execution", exec_id, "--command", "1", "--stream", "stdout",
                        "--lines", "1-", "--max-bytes", "4000")
    assert code == 0 and len(page["lines"]) == 1
    assert page["lines"][0].startswith("1:www") and page["lines"][0].endswith(" bytes]")
    assert page["next"][page["next"].index("--lines") + 1] == "2-2"
    assert page["whole"] is False


def test_gate_output_cut_single_line_stream_is_not_whole(tmp_path: Path) -> None:
    repo, request = _execution_repo(tmp_path, [_command("print('w' * 9000)")])
    exec_id = _run(repo, request)["execution"]["execution_id"]
    code, page = _slice(repo, "--execution", exec_id, "--command", "1", "--stream", "stdout",
                        "--tail", "50", "--max-bytes", "4000")
    assert code == 0 and page["total_lines"] == 1 and "next" not in page
    assert page["lines"][0].endswith(" bytes]") and page["whole"] is False
    assert len(json.dumps(page, indent=2, sort_keys=True).encode()) < 4000


# ── pure display layout and masking (no supervisor run) ──────────────────────


@pytest.mark.parametrize("row", ["1:" + "w" * 9000, "1:" + "\u00e9" * 5000, "1:" + "\x01" * 5000])
def test_cut_row_fits_its_room_and_names_the_cut_bytes(row: str) -> None:
    cut = execution_module._cut_row(row, 1000)
    assert len(json.dumps(cut).encode()) + 8 <= 1000
    kept = cut[:cut.rindex(" [cut: ")]
    assert row.startswith(kept)
    assert cut.endswith(f" [cut: {len(row.encode()) - len(kept.encode())} bytes]")


_EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def _observed(exit_code: int | None, *, timed_out: bool = False) -> dict:
    return {"argv": ["x"], "cwd": ".", "expected_exit": 0, "exit_code": exit_code,
            "timed_out": timed_out, "stdout_digest": _EMPTY, "stderr_digest": _EMPTY}


def _layout(commands: list[tuple[int | None, bytes]], *, declared: int | None = None,
            outcome: str = "failed", retained: bool = True) -> dict:
    record = {"execution_id": "exec-" + "a" * 32, "outcome": outcome,
              "commands": [_observed(code) for code, _ in commands]}
    details = [{"seconds": 0.1, "stdout": out, "stderr": b""} for _, out in commands]
    masked = [{"stdout": execution_module.mask_stream(d["stdout"], {}), "stderr": ""}
              for d in details]
    flags = {"cleanup_ok": True, "gate_budget_exhausted": False, "lock_deadline_passed": False}
    return execution_module.build_display(
        record, [{}] * (declared or len(commands)), details, masked, flags,
        spec_rel="docs/specs/x", retained=retained, retention="kept")


def test_display_total_excerpt_bytes_stay_within_the_display_cap() -> None:
    noisy = b"".join(b"failure line %d " % n + b"z" * 60 + b"\n" for n in range(500))
    display = _layout([(1, noisy)] * 4)
    texts = [c["excerpt"]["stdout"]["text"] for c in display["commands"]]
    assert all(len(t.encode()) <= 4096 for t in texts)
    assert sum(len(t.encode()) for t in texts) <= 8192
    assert texts[3] == ""  # the display cap is spent before the fourth command
    assert display["commands"][3]["excerpt"]["stdout"]["total_lines"] == 500


def test_display_layout_statuses_reason_and_more() -> None:
    display = _layout([(0, b"one\ntwo\n" * 10), (2, b"bad\n")], declared=3)
    first, second, third = display["commands"]
    assert first["status"] == "passed" and first["excerpt"]["stdout"]["text"].count("\n") == 5
    assert first["excerpt"]["stdout"]["more"][-1] == "1-15"
    assert second["status"] == "failed" and "more" not in second["excerpt"]["stdout"]
    assert third == {"index": 3, "status": "not-run"}
    assert display["reason"] == "failed"
    assert "more" not in _layout([(0, b"a\n" * 50)], retained=False)[
        "commands"][0]["excerpt"]["stdout"]


def test_masking_runs_before_any_window_so_no_key_line_leaks() -> None:
    body = ["S2V5Ym9keS1saW5lLXRoYXQtaXMtbG9uZy1lbm91Z2gtdG8tbWF0Y2g" + str(n) for n in range(30)]
    raw = ("start\n-----BEGIN " + "PRIVATE KEY-----\n" + "\n".join(body)
           + "\n-----END PRIVATE KEY-----\ntail\n").encode()
    masked = execution_module.mask_stream(raw, {})
    assert masked.count("\n") == raw.count(b"\n")  # line numbers match the raw stream
    for limit in (200, 600, 1500):
        text, _, _ = execution_module.tail_excerpt(masked, limit)
        window, _ = execution_module._window(masked, limit)
        for part in (text, window):
            assert "S2V5Ym9keS1saW5l" not in part


def test_a_secret_cut_by_the_output_cap_leaves_no_prefix() -> None:
    secret = "Zq8-rT2v" + "Lm9xWp4sKd7yNb3c"
    masked = execution_module.mask_stream(b"log line\nkey is " + secret[:17].encode(),
                                          {"CLOUD_SECRET_ACCESS": secret})
    assert secret[:6] not in masked and masked.endswith("[masked]")


@pytest.mark.parametrize("value,leak", [
    ("token eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJl", "eyJzdWIi"),
    ("clone https://deploy:hunter22@git.example.invalid/x", "hunter22"),
    ("key sk_" + "live_abcdef0123456789", "abcdef0123"),
    ("glpat-AbCdEf0123456789", "AbCdEf0123"),
    ('password="two words here"', "words"),
])
def test_more_credential_shapes_are_masked(value: str, leak: str) -> None:
    assert leak not in execution_module.mask_stream(value.encode(), {})


def test_execution_id_pattern_matches_the_cli_check() -> None:
    import re as re_module

    text = (SCRIPTS / "work-supervisor.py").read_text(encoding="utf-8")
    assert f'r"{execution_module.EXECUTION_ID.pattern}"' in text
    assert re_module.fullmatch(execution_module.EXECUTION_ID, "exec-" + "0" * 32)


def test_present_masks_before_windowing_a_key_that_straddles_both_windows(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """A key block starting before both the excerpt and retention windows leaks no line."""
    import types
    # Short body lines that only the key-block rule masks: a window starting
    # after the BEGIN line would leak them unless the whole stream is masked first.
    body = "".join(f"KeyBody{n:06d}\n" for n in range(60_000))
    stdout = ("-----BEGIN " + "PRIVATE KEY-----\n" + body + "-----END PRIVATE KEY-----\n").encode()
    assert len(stdout) > execution_module.RETAIN_EXECUTION_BYTES
    kept: list[dict] = []
    monkeypatch.setattr(execution_module, "retain",
                        lambda ws, record, entry: kept.append(entry) or "kept")
    record = {"execution_id": "exec-" + "a" * 32, "outcome": "failed",
              "commands": [_observed(1)]}
    flags = {"cleanup_ok": True, "gate_budget_exhausted": False, "lock_deadline_passed": False}
    display = execution_module.present(
        types.SimpleNamespace(spec_rel="docs/specs/x"), record, [{}],
        [{"seconds": 0.1, "stdout": stdout, "stderr": b""}], flags)
    excerpt = display["commands"][0]["excerpt"]["stdout"]["text"]
    assert excerpt and "KeyBody" not in excerpt
    assert kept and "KeyBody" not in json.dumps(kept)
