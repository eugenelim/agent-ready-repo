"""``report --next`` admits a report and prints the following request in one call.

The combined verb composes ``report`` and ``next``: its ``next`` part equals what a
separate ``next`` call prints on a twin run, its exit status follows that part, and a
refused report prints the refusal and changes nothing.
"""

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


def _started(root: Path) -> tuple[Path, h.Controller, dict[str, Any]]:
    """A started run with its first request open: (repo, controller, request)."""
    root.mkdir()
    repo = h.make_repo(root)
    code, out = h.start(repo)
    assert code == 0, out
    code, payload = h.run_cli(repo, "next", SPEC)
    assert code == 0, payload
    return repo, h.Controller(repo, root / "effects.log"), payload["request"]


def _result_file(controller: h.Controller, result: dict[str, Any]) -> Path:
    path = controller.results / "result.json"
    path.write_text(json.dumps(result), encoding="utf-8", newline="\n")
    return path


def _attempt_bytes(repo: Path, run_id: str) -> dict[str, bytes]:
    store = h.workspace(repo).git._store_dir(run_id) / "attempts"
    return {p.name: p.read_bytes() for p in sorted(store.iterdir()) if p.is_file()}


def test_an_admitted_report_prints_the_next_a_separate_call_prints(tmp_path: Path) -> None:
    repo, controller, request = _started(tmp_path / "a")
    twin, twin_controller, twin_request = _started(tmp_path / "b")
    assert request == twin_request
    path = _result_file(controller, controller.work(request))
    code, combined = h.run_cli(repo, "report", SPEC, str(path), "--next")

    twin_path = _result_file(twin_controller, twin_controller.work(twin_request))
    assert h.run_cli(twin, "report", SPEC, str(twin_path))[0] == 0
    twin_code, separate = h.run_cli(twin, "next", SPEC)

    assert set(combined) == {"admitted", "next"}, combined
    assert combined["next"] == separate
    assert combined["next"]["route"] == h.cli._ROUTE_NEXT_REQUEST, combined
    assert code == twin_code == 0


def _raising(exc: BaseException) -> Any:
    def raiser(*_args: Any, **_kwargs: Any) -> Any:
        raise exc

    return raiser


def test_a_refusing_next_keeps_admitted_and_prints_what_a_separate_next_prints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, controller, request = _started(tmp_path / "a")
    refusal = h.admission.Refusal("fixture-refusal", "controller", "x")
    monkeypatch.setattr(h.loop, "next_request", _raising(refusal))
    path = _result_file(controller, controller.work(request))
    code, combined = h.run_cli(repo, "report", SPEC, str(path), "--next")
    separate_code, separate = h.run_cli(repo, "next", SPEC)

    assert set(combined) == {"admitted", "next"}, combined
    assert combined["next"] == separate
    assert combined["next"]["refusal"]["code"] == "fixture-refusal"
    assert combined["next"]["route"] == h.cli._ROUTE_REFUSED.format(
        code="fixture-refusal", owner="controller")
    assert code == separate_code == 1


def test_a_lock_error_in_next_keeps_admitted_and_exits_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, controller, request = _started(tmp_path / "a")
    statelock = h.commit_module.sibling("_statelock.py")
    with monkeypatch.context() as patch:
        patch.setattr(h.loop, "next_request", _raising(statelock.StateLockError("held")))
        path = _result_file(controller, controller.work(request))
        code, out = h.run_cli(repo, "report", SPEC, str(path), "--next")

    assert code == 1
    assert set(out) == {"admitted", "next"}, out
    assert out["next"]["refusal"]["code"] == "run-locked", out
    assert out["next"]["route"].startswith("Refused (run-locked, "), out
    # The report was admitted: a plain ``next`` now issues the following request.
    code, payload = h.run_cli(repo, "next", SPEC)
    assert code == 0 and payload["request"]["request_id"] != request["request_id"], payload


def test_a_refused_report_prints_the_refusal_and_changes_nothing(tmp_path: Path) -> None:
    repo, controller, request = _started(tmp_path / "a")
    result = controller.work(request)
    result["request_id"] = "req-not-the-open-one"
    path = _result_file(controller, result)
    before = _attempt_bytes(repo, request["run_id"])
    assert before

    code, out = h.run_cli(repo, "report", SPEC, str(path), "--next")

    assert code == 1
    assert "refusal" in out and "next" not in out and "admitted" not in out, out
    assert "route" not in out, out
    assert _attempt_bytes(repo, request["run_id"]) == before
    # The open request is still the one issued.
    assert h.run_cli(repo, "next", SPEC)[1]["request"] == request
