"""``review-batch``: one request and one result for several roles due on one review subject.

A batch mirrors ``run-concurrent``: one issuance, one result. Admission checks every role
before the first commit, then records each role as its own ``review`` commit with the step
and transaction a standalone report would use.
"""

from __future__ import annotations

import copy
import hashlib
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
ROLES = ("adversarial-reviewer", "security-reviewer")


def _result(request: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "request_id": request["request_id"],
        "run_id": request["run_id"],
        "kind": request["kind"],
        **fields,
    }


def _next(repo: Path) -> dict[str, Any]:
    code, payload = h.run_cli(repo, "next", SPEC)
    assert code == 0, payload
    request: dict[str, Any] = payload["request"]
    return request


def _run_to_review(
    root: Path, selected: tuple[str, ...] = ("security-reviewer",)
) -> tuple[Path, h.Controller, dict[str, Any]]:
    """A run whose reviewers are selected; returns the first review request, unreported."""
    root.mkdir()
    repo = h.make_repo(root)
    assert h.start(repo)[0] == 0
    controller = h.Controller(repo, root / "effects.log")
    for _ in range(60):
        request = _next(repo)
        if request["kind"] == "review-role" and "candidates" in request:
            chosen = h.select_none(request, selected)
            code, admitted = controller.report(_result(request, selection=chosen))
            assert code == 0, admitted
            return repo, controller, _next(repo)
        if request["kind"] == "external-effect":
            controller.handle_effect(request)
            continue
        code, admitted = controller.report(controller.work(request))
        assert code == 0, admitted
    raise AssertionError("no selection request")


def _submit(repo: Path, tmp: Path, result: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    path = tmp / "batch-result.json"
    path.write_text(json.dumps(result), encoding="utf-8", newline="\n")
    return h.run_cli(repo, "report", SPEC, str(path))


def _steps(repo: Path) -> list[str]:
    log = h.git(repo, "log", "--reverse", "--format=%B%x00")
    return [
        line.split(": ", 1)[1]
        for line in log.splitlines()
        if line.startswith("Supervisor-Step: ")
    ]


def _evidence(repo: Path) -> bytes:
    return (repo / SPEC / "delivery" / "evidence.jsonl").read_bytes()


def _batch(tmp_path: Path) -> tuple[Path, h.Controller, dict[str, Any]]:
    repo, controller, request = _run_to_review(tmp_path)
    assert request["kind"] == "review-batch", request
    return repo, controller, request


def test_two_due_roles_give_one_batch_naming_both(tmp_path: Path) -> None:
    _repo, _controller, request = _batch(tmp_path / "a")
    assert [entry["role"] for entry in request["roles"]] == list(ROLES)
    fp = request["roles"][0]["review_subject_fingerprint"]
    assert {e["review_subject_fingerprint"] for e in request["roles"]} == {fp}
    roles8 = hashlib.sha256("".join(sorted(ROLES)).encode()).hexdigest()[:8]
    assert request["request_id"] == f"review-batch:{fp[-24:]}:0:{roles8}"


def test_one_due_role_gives_a_review_role_request(tmp_path: Path) -> None:
    _repo, _controller, request = _run_to_review(tmp_path / "a", selected=())
    assert request["kind"] == "review-role" and request["role"] == "adversarial-reviewer"


def test_next_twice_with_no_state_change_returns_the_same_id(tmp_path: Path) -> None:
    repo, _controller, request = _batch(tmp_path / "a")
    assert _next(repo) == request == _next(repo)


def _review_steps(repo: Path) -> list[str]:
    return [s for s in _steps(repo) if s.startswith("review:")]


def test_a_batch_records_what_each_standalone_report_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, controller, request = _batch(tmp_path / "a")
    code, admitted = controller.report(controller.work(request))
    assert code == 0 and admitted["admitted"] == "review", admitted

    # The twin answers the same roles one request at a time: the supervisor is made to
    # issue the first due role alone, then the second follows as a plain review-role.
    twin, twin_controller, twin_request = _run_to_review(tmp_path / "b")
    readiness = h.cli._supervisor("_supervisor_readiness.py")
    first = twin_request["roles"][0]

    def alone(ws: Any, state: Any, view: dict[str, Any], due: list[str], reports: Any) -> Any:
        fp = first["review_subject_fingerprint"]
        return h.loop.make_request(
            ws, state, "review-role", readiness._review_step(reports, due[0], fp), **first
        )

    monkeypatch.setattr(readiness, "_batch_request", alone)
    while len(_review_steps(twin)) < len(ROLES):
        single = _next(twin)
        assert single["kind"] in ("review-role", "assess-finding")
        assert twin_controller.report(twin_controller.work(single))[0] == 0

    steps = _review_steps(repo)
    fp24 = first["review_subject_fingerprint"][-24:]
    assert steps == [f"review:{role}:{fp24}:1" for role in ROLES]
    assert steps == _review_steps(twin)
    # The report frames, with their transaction ids and dispositions, match byte for byte.
    assert _frames(repo, steps) == _frames(twin, steps)
    assert all(f"tx:{step}".encode() in _evidence(repo) for step in steps)


def _frames(repo: Path, steps: list[str]) -> list[bytes]:
    """The evidence lines written under each review step's transaction."""
    lines = _evidence(repo).splitlines()
    return [ln for step in steps for ln in lines if f"tx:{step}".encode() in ln]


def _refusal_leaves_nothing(
    tmp_path: Path, mutate: Any, code_expected: str | None = None
) -> None:
    repo, controller, request = _batch(tmp_path / "a")
    result = controller.work(request)
    mutate(result)
    head, evidence = h.git(repo, "rev-parse", "HEAD"), _evidence(repo)
    code, out = _submit(repo, tmp_path, result)
    assert code == 1 and "refusal" in out, out
    if code_expected is not None:
        assert out["refusal"]["code"] == code_expected, out
    assert h.git(repo, "rev-parse", "HEAD") == head
    assert _evidence(repo) == evidence
    assert _next(repo) == request  # the attempt stays open


def _drop_role(result: dict[str, Any]) -> None:
    result["reports"].pop()


def _extra_role(result: dict[str, Any]) -> None:
    result["reports"].append({**copy.deepcopy(result["reports"][0]), "role": "quality-engineer"})


def _invalid_report(result: dict[str, Any]) -> None:
    result["reports"][0]["report"]["terminal_status"] = "not-a-status"


def _store_refuses_second(result: dict[str, Any]) -> None:
    # The second report repeats the first's identity: the store refuses it only once
    # the first is in the same private log.
    result["reports"][1]["report"]["report_id"] = result["reports"][0]["report"]["report_id"]


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (_drop_role, "invalid-result"),
        (_extra_role, "invalid-result"),
        (_invalid_report, "review-record-refused"),
        (_store_refuses_second, "review-record-refused"),
    ],
    ids=["missing-role", "extra-role", "invalid-report", "second-role-store-refusal"],
)
def test_a_refused_batch_writes_no_evidence_and_no_commit(
    tmp_path: Path, mutate: Any, code: str
) -> None:
    _refusal_leaves_nothing(tmp_path, mutate, code)


def test_a_partial_admission_leaves_the_rest_to_a_new_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, controller, request = _batch(tmp_path / "a")
    result = controller.work(request)
    real = h.commit_module.GitPort.build_commit
    done: list[str] = []

    def stop_after_first(self: Any, **kwargs: Any) -> Any:
        if done:
            raise h.Crash("stopped between per-role commits")
        made = real(self, **kwargs)
        if kwargs["operation"] == "review":
            done.append(kwargs["step"])
        return made

    with monkeypatch.context() as patch:
        patch.setattr(h.commit_module.GitPort, "build_commit", stop_after_first)
        with pytest.raises(h.Crash):
            _submit(repo, tmp_path, result)
    assert len(done) == 1 and done[0].startswith(f"review:{ROLES[0]}:")

    rest = _next(repo)
    assert rest["kind"] == "review-role" and rest["role"] == ROLES[1]
    assert rest["request_id"] != request["request_id"]
    assert _next(repo) == rest
    code, admitted = controller.report(controller.work(rest))
    assert code == 0, admitted
    assert _review_steps(repo) == [done[0], rest["request_id"]]


def test_a_later_batch_on_the_same_subject_gets_a_new_id(tmp_path: Path) -> None:
    repo, controller, request = _batch(tmp_path / "a")
    result = controller.work(request)
    for entry in result["reports"]:
        entry["report"]["terminal_status"] = "unable"
        entry["report"]["findings"] = []
    code, admitted = _submit(repo, tmp_path, result)
    assert code == 0, admitted
    again = _next(repo)
    assert again["kind"] == "review-batch", again
    assert again["request_id"] != request["request_id"]
    assert again["request_id"].split(":")[2] == "2"
    assert _next(repo) == again


def test_an_unable_report_records_no_reviewed_result(tmp_path: Path) -> None:
    """AC-0016, AC-0017: a report that reviewed nothing gives no base, so a re-ask gets the whole change."""
    repo, controller, request = _batch(tmp_path / "a")
    result = controller.work(request)
    for entry in result["reports"]:
        entry["report"]["terminal_status"] = "unable"
        entry["report"]["findings"] = []
    code, admitted = _submit(repo, tmp_path, result)
    assert code == 0, admitted
    reviews = [c for c in h.loop.derive(h.workspace(repo)).commits if c.operation == "review"]
    assert reviews and all("Supervisor-Reviewed-Result" not in c.trailers for c in reviews)
