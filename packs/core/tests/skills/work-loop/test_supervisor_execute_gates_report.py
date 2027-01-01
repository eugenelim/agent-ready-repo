"""``execute-gates --report`` validates first, then reports only a passed outcome."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

_HELPER_PATH = Path(__file__).resolve().parent / "supervisor_harness.py"


def _helper() -> ModuleType:
    """Load the shared supervisor harness under a pack- and skill-qualified name."""
    alias = "core_work_loop_supervisor_harness"
    if alias not in sys.modules:
        spec = importlib.util.spec_from_file_location(alias, _HELPER_PATH)
        assert spec is not None and spec.loader is not None
        sys.modules[alias] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[alias])
    return sys.modules[alias]


h = _helper()
sup = sys.modules["core_work_loop_supervisor_support"]

pytestmark = sup.INTEGRATION

SPEC = h.SPEC_DIR


def _command(code: str) -> dict[str, Any]:
    """One approved gate command running a literal Python program."""
    return {"argv": [sys.executable, "-c", code], "cwd": ".", "expected_exit": 0}


def _started(root: Path, code: str = "print('ok')") -> tuple[Path, h.Controller, dict[str, Any]]:
    """A started goal-based run with its implement-task request open."""
    root.mkdir()
    text = h.sup.SPEC.replace(
        "## Agent Rules\n",
        "## Agent Rules\n\n```gate-declaration\n" + json.dumps([_command(code)]) + "\n```\n",
    )
    plan = h.sup.plan(h.sup.task(
        "T1", "Release note is written", touches="`release.txt`", mode="goal-based",
        tests="no stub (goal-based)", done="release.txt says ready",
    ))
    repo = h.make_repo(root, plan=plan, spec=text)
    assert h.start(repo)[0] == 0
    code_, payload = h.run_cli(repo, "next", SPEC)
    assert code_ == 0, payload
    assert payload["request"]["kind"] == "implement-task"
    return repo, h.Controller(repo, root / "effects.log"), payload["request"]


def _result_file(controller: h.Controller, result: dict[str, Any]) -> Path:
    path = controller.results / "result.json"
    path.write_text(json.dumps(result), encoding="utf-8", newline="\n")
    return path


def _spy_gate_commands(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Record each gate command the supervisor observes."""
    execution = h.cli._supervisor("_supervisor_execution.py")
    calls: list[Any] = []
    real = execution._observe

    def observe(*args: Any) -> Any:
        calls.append(args)
        return real(*args)

    monkeypatch.setattr(execution, "_observe", observe)
    return calls


def _commits(repo: Path) -> list[tuple[str, list[str]]]:
    """Each commit's subject with its changed paths, oldest first."""
    log = h.git(repo, "log", "--reverse", "--name-only", "--format=@@%s")
    return [
        (block.splitlines()[0], sorted(line for line in block.splitlines()[1:] if line))
        for block in log.split("@@")[1:]
    ]


def test_a_passed_combined_call_equals_execute_gates_then_report(tmp_path: Path) -> None:
    repo, controller, request = _started(tmp_path / "a")
    twin, twin_controller, twin_request = _started(tmp_path / "b")
    assert request == twin_request
    twin_path = _result_file(twin_controller, twin_controller.work(twin_request))
    twin_code, execution = h.run_cli(
        twin, "execute-gates", SPEC, "--request", twin_request["request_id"],
    )
    assert twin_code == 0 and execution["execution"]["outcome"] == "passed", execution
    twin_report = h.run_cli(twin, "report", SPEC, str(twin_path))
    assert twin_report[0] == 0

    path = _result_file(controller, controller.work(request))
    code, combined = h.run_cli(
        repo, "execute-gates", SPEC, "--request", request["request_id"], "--report", str(path),
    )

    assert code == 0, combined
    assert set(combined) == {"execution", "display", "admitted"}, combined
    assert combined["execution"]["outcome"] == "passed"
    assert combined["admitted"] == twin_report[1]["admitted"]
    assert _commits(repo) == _commits(twin)
    assert _commits(repo)[-1][1], "the admission commit changes paths"
    assert (
        "Supervisor-Gate-Execution: " + combined["execution"]["execution_id"]
        in h.git(repo, "log", "--format=%B")
    )


def test_an_open_run_gates_request_refuses_and_runs_no_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo, controller, request = _started(tmp_path / "a")
    assert controller.report(controller.work(request))[0] == 0
    code, payload = h.run_cli(repo, "next", SPEC)
    open_request = payload["request"]
    assert open_request["kind"] == "run-gates"
    path = _result_file(controller, controller.work(open_request))
    calls = _spy_gate_commands(monkeypatch)

    code, out = h.run_cli(
        repo, "execute-gates", SPEC, "--request", open_request["request_id"],
        "--report", str(path),
    )

    assert code == 1 and "refusal" in out, out
    assert calls == []
    assert h.run_cli(repo, "next", SPEC)[1]["request"] == open_request


def test_a_mismatched_result_request_id_refuses_and_runs_no_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo, controller, request = _started(tmp_path / "a")
    result = controller.work(request)
    result["request_id"] = "req-not-the-open-one"
    path = _result_file(controller, result)
    calls = _spy_gate_commands(monkeypatch)

    code, out = h.run_cli(
        repo, "execute-gates", SPEC, "--request", request["request_id"], "--report", str(path),
    )

    assert code == 1 and "refusal" in out, out
    assert calls == []
    assert h.run_cli(repo, "next", SPEC)[1]["request"] == request


def test_a_failed_gate_prints_the_record_and_leaves_the_issuance_open(tmp_path: Path) -> None:
    repo, controller, request = _started(tmp_path / "a", code="raise SystemExit(1)")
    path = _result_file(controller, controller.work(request))
    before = h.git(repo, "show-ref")

    code, out = h.run_cli(
        repo, "execute-gates", SPEC, "--request", request["request_id"], "--report", str(path),
    )

    assert code == 0, out
    assert set(out) == {"execution", "display"} and out["execution"]["outcome"] == "failed", out
    assert h.git(repo, "show-ref") == before
    assert h.run_cli(repo, "next", SPEC)[1]["request"] == request


def _refused_before_any_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: Any
) -> None:
    repo, controller, request = _started(tmp_path / "a")
    result = controller.work(request)
    change(result)
    path = _result_file(controller, result)
    calls = _spy_gate_commands(monkeypatch)

    code, out = h.run_cli(
        repo, "execute-gates", SPEC, "--request", request["request_id"], "--report", str(path),
    )

    assert code == 1 and set(out) == {"refusal"}, out
    assert calls == []
    assert h.run_cli(repo, "next", SPEC)[1]["request"] == request


def test_a_wrong_result_kind_refuses_and_runs_no_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _refused_before_any_gate(tmp_path, monkeypatch, lambda r: r.update(kind="run-gates"))


def test_a_wrong_result_run_id_refuses_and_runs_no_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _refused_before_any_gate(
        tmp_path, monkeypatch, lambda r: r.update(run_id="run-not-the-current-one"),
    )


def test_a_result_with_a_refused_fact_refuses_and_runs_no_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _refused_before_any_gate(tmp_path, monkeypatch, lambda r: r.update(criteria=[]))


def _raising_once(exc: BaseException, real: Any) -> Any:
    calls: list[int] = []

    def report(*args: Any, **kwargs: Any) -> Any:
        if not calls:
            calls.append(1)
            raise exc
        return real(*args, **kwargs)

    return report


@pytest.mark.parametrize("kind", ["refusal", "lock"])
def test_a_refused_report_after_passed_gates_prints_both_and_stays_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    repo, controller, request = _started(tmp_path / "a")
    path = _result_file(controller, controller.work(request))
    statelock = h.commit_module.sibling("_statelock.py")
    exc = (
        h.admission.Refusal("fixture-refusal", "controller", "x") if kind == "refusal"
        else statelock.StateLockError("held")
    )
    code_expected = "fixture-refusal" if kind == "refusal" else "run-locked"
    with monkeypatch.context() as patch:
        patch.setattr(h.loop, "report", _raising_once(exc, h.loop.report))
        code, out = h.run_cli(
            repo, "execute-gates", SPEC, "--request", request["request_id"],
            "--report", str(path),
        )

    assert code == 1, out
    assert set(out) == {"execution", "display", "refusal"}, out
    assert out["execution"]["outcome"] == "passed"
    assert out["refusal"]["code"] == code_expected
    assert h.run_cli(repo, "next", SPEC)[1]["request"] == request
    code, admitted = h.run_cli(repo, "report", SPEC, str(path))
    assert code == 0 and "admitted" in admitted, admitted


@pytest.mark.parametrize("variant", ["limits-zero", "limits-large", "retention-raises",
                                     "display-raises"])
def test_display_and_retention_never_change_the_record_or_admission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variant: str,
) -> None:
    """The record, printed execution and admission match whatever the display does."""
    code = "import sys; print('noise\\n' * 3000); print('err', file=sys.stderr)"
    twin, twin_controller, twin_request = _started(tmp_path / "twin", code)
    twin_path = _result_file(twin_controller, twin_controller.work(twin_request))
    twin_code, baseline = h.run_cli(
        twin, "execute-gates", SPEC, "--request", twin_request["request_id"],
        "--report", str(twin_path),
    )
    assert twin_code == 0 and baseline["display"]["available"] is True, baseline

    execution = h.cli._supervisor("_supervisor_execution.py")
    if variant == "limits-zero":
        for name in ("EXCERPT_FAILED_BYTES", "EXCERPT_PASSED_BYTES", "EXCERPT_TOTAL_BYTES",
                     "RETAIN_EXECUTION_BYTES"):
            monkeypatch.setattr(execution, name, 0)
    elif variant == "limits-large":
        for name in ("EXCERPT_FAILED_BYTES", "EXCERPT_PASSED_BYTES", "EXCERPT_TOTAL_BYTES"):
            monkeypatch.setattr(execution, name, 10 ** 7)
    elif variant == "retention-raises":
        monkeypatch.setattr(execution, "retain", lambda *a: (_ for _ in ()).throw(OSError()))
    else:
        monkeypatch.setattr(execution, "present", lambda *a: (_ for _ in ()).throw(KeyError()))
    repo, controller, request = _started(tmp_path / "repo", code)
    path = _result_file(controller, controller.work(request))
    code_, out = h.run_cli(repo, "execute-gates", SPEC, "--request", request["request_id"],
                           "--report", str(path))
    assert code_ == 0, out

    def stable(record: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in record.items() if k not in ("execution_id", "runtime")}

    assert stable(out["execution"]) == stable(baseline["execution"])
    assert out["admitted"] == baseline["admitted"]
    assert _commits(repo) == _commits(twin)
    if variant == "display-raises":
        assert out["display"]["available"] is False and out["display"]["reason"] == "KeyError"
    else:
        assert out["display"]["reason"] == "passed"
