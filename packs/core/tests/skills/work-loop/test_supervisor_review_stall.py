"""The ``review-stall`` human decision: the rule, its window, its order against the cap.

Unit-level over the pure pieces and ``_cap_action``; the stall shares the cap's builder,
answer set, restrictions and finding references, so the cap's real-run tests cover the rest.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

_HELPER = Path(__file__).resolve().parent / "supervisor_harness.py"
_ALIAS = "core_work_loop_supervisor_harness"
if _ALIAS not in sys.modules:
    _spec = importlib.util.spec_from_file_location(_ALIAS, _HELPER)
    assert _spec is not None and _spec.loader is not None
    sys.modules[_ALIAS] = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(sys.modules[_ALIAS])
h: ModuleType = sys.modules[_ALIAS]
review = h.cli._supervisor("_supervisor_review.py")
readiness = h.cli._supervisor("_supervisor_readiness.py")
loop = h.cli._supervisor("_supervisor_loop.py")

SPEC = h.SPEC_DIR
OWNER = "owner:0123456789ab"
RISK_OWNER = "risk-owner:0123456789ab"
ADV = "adversarial-reviewer"
DESIGN = "design-reviewer"
WORK_LOOP = Path(__file__).resolve().parents[3] / ".apm/skills/work-loop"


def _state(head: str = "1" * 40) -> Any:
    return SimpleNamespace(run_id="run-0123456789abcdef", head=head)


@pytest.mark.parametrize(
    ("counts", "fires"),
    [
        ([3, 2, 3], True),
        ([2, 2, 2], True),
        ([3, 2, 1], False),
        ([1, 0, 1], False),
        ([5, 4, 3, 2, 3], True),  # only the newest three rounds count
        ([0, 0, 0, 1, 1, 1], True),
        ([2, 2], False),
        ([3], False),
        ([], False),
    ],
)
def test_the_stall_rule_reads_the_three_newest_round_counts(counts: list[int], fires: bool) -> None:
    """AC-0018: each of the newest three counts is at least 1 and the newest is not below
    the count two rounds before it."""
    assert readiness.stall_holds(counts) is fires


def test_a_stall_answer_starts_a_fresh_window_and_a_cap_answer_does_not() -> None:
    """AC-0019: only rounds that close after the latest stall answer are counted."""
    rounds = [(10, 3), (20, 2), (30, 3)]  # (closing position, supported count)
    assert readiness.window_counts(rounds, []) == [3, 2, 3]
    assert readiness.window_counts(rounds, [25]) == [3]
    assert readiness.stall_holds(readiness.window_counts(rounds, [25])) is False
    # Two stall answers: the latest one bounds the window.
    assert readiness.window_counts(rounds, [5, 15]) == [2, 3]
    after = [*rounds, (40, 2), (50, 3)]
    assert readiness.stall_holds(readiness.window_counts(after, [25])) is True  # 3,2,3
    assert readiness.stall_holds(readiness.window_counts(after, [45])) is False
    # A cap answer is not a stall answer: the commits that answered it never enter the list.
    steps = ["decision:decide:review-cap:abc", "decision:decide:review-stall:def", "review:x"]
    assert readiness.stall_answer_positions(steps) == [1]


def _request(reason: str, refs: list[str], **extra: Any) -> dict[str, Any]:
    return {
        "request_id": f"decide:{reason}:0", "reason": reason, "selection_key": "a" * 64,
        "open_findings": [{"cap_ref": r, "role": ADV, "evidence_sequence": 1} for r in refs],
        **extra,
    }


def _admission_ws() -> Any:
    return SimpleNamespace(policy=json.loads(h.admission._POLICY_PATH.read_text("utf-8")))


def _decide(request: dict[str, Any], decision: object) -> dict[str, Any]:
    return dict(review.admit_decision(_admission_ws(), _state(), request, {"decision": decision}))


def _answers(refs: list[str]) -> list[object]:
    return [
        {"decision": "accept-risk", "authority_ref": RISK_OWNER, "finding_ids": refs[:1]},
        {"decision": "extend-review", "authority_ref": OWNER},
        {"decision": "reselect-review", "authority_ref": OWNER, "selection_key": "a" * 64},
    ]


def test_the_stall_decision_takes_the_cap_answers_and_refusals() -> None:
    """AC-0020: the same answers, authority roles and refusals as the cap decision."""
    refs = [review.cap_ref("r1", "f"), review.cap_ref("r2", "f")]
    for answer in _answers(refs):
        stall = _decide(_request("review-stall", refs), answer)
        cap = _decide(_request("review-cap", refs), answer)
        assert {k: v for k, v in stall.items() if k != "request_id"} == {
            k: v for k, v in cap.items() if k != "request_id"
        }
    refused = [
        {"decision": "accept-risk", "authority_ref": OWNER, "finding_ids": refs[:1]},
        {"decision": "accept-risk", "authority_ref": RISK_OWNER, "finding_ids": ["nope"]},
        {"decision": "extend-review", "authority_ref": RISK_OWNER},
        {"decision": "adopt-history", "authority_ref": OWNER},
    ]
    for reason in ("review-stall", "review-cap"):
        for answer in refused:
            with pytest.raises(review.Refusal):
                _decide(_request(reason, refs), answer)
        exhausted = _request(reason, refs, budget_reason="review-budget-exhausted")
        with pytest.raises(review.Refusal) as caught:
            _decide(exhausted, _answers(refs)[0])
        assert "review-budget-exhausted" in str(caught.value)
        assert _decide(exhausted, _answers(refs)[1])["decision"] == "extend-review"


def _view(**flow_patch: Any) -> dict[str, Any]:
    flow = {
        "protection_unknown": False, "protected_classes": [], "round_count": 2, "round_cap": 2,
        "roles": [ADV, DESIGN], "answered_caps": 0, "stalled": False,
    }
    flow.update(flow_patch)
    return {
        "flow": flow,
        "review": {"open_findings": [{"role": ADV, "finding_id": "f"}]},
        "selection": {"key": "a" * 64},
    }


@pytest.fixture
def one_open(monkeypatch: pytest.MonkeyPatch) -> Any:
    """``_cap_action`` over one open finding tied to its report, with no budget action."""
    pair = {"role": ADV, "report_id": "report-1", "finding_id": "f"}
    monkeypatch.setattr(readiness, "open_finding_pairs", lambda ws, v: [pair])
    monkeypatch.setattr(readiness, "_report_positions", lambda ws: {"report-1": 4})
    monkeypatch.setattr(readiness, "review_budget_action", lambda v, retained_caps: None)
    return SimpleNamespace(spec_rel=SPEC)


def _reason(ws: Any, view: dict[str, Any]) -> str | None:
    action = readiness._cap_action(ws, _state(), view)
    return None if action is None else action.request["reason"]


def test_the_stall_opens_before_the_cap_and_only_the_cap_otherwise(one_open: Any) -> None:
    """AC-0021: both firing opens the stall; a falling sequence at the cap opens the cap."""
    assert _reason(one_open, _view(stalled=True, round_count=2, round_cap=2)) == "review-stall"
    assert _reason(one_open, _view(stalled=False, round_count=2, round_cap=2)) == "review-cap"
    # After one extend-review the cap is three; a stalling sequence still opens the stall.
    assert _reason(one_open, _view(stalled=True, round_count=2, round_cap=3)) == "review-stall"
    assert _reason(one_open, _view(stalled=False, round_count=2, round_cap=3)) is None
    # A protected unit never reaches the unit cap, but a stall still applies to it.
    protected = {"protected_classes": ["migration"]}
    assert _reason(one_open, _view(stalled=True, **protected)) == "review-stall"
    assert _reason(one_open, _view(stalled=False, **protected)) is None


def test_the_stall_decision_carries_only_references_and_falls_back_when_untied(
    one_open: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-0041 and AC-0046."""
    action = readiness._cap_action(one_open, _state(), _view(stalled=True))
    request = action.request
    assert request["request_id"].startswith("decide:review-stall:")
    assert [set(f) for f in request["open_findings"]] == [{"cap_ref", "role", "evidence_sequence"}]
    assert request["open_findings"][0]["cap_ref"] == review.cap_ref("report-1", "f")
    # A finding that cannot be tied to its report leaves the caller on review-not-eligible.
    monkeypatch.setattr(readiness, "open_finding_pairs", lambda ws, v: [])
    assert readiness._cap_action(one_open, _state(), _view(stalled=True)) is None


def test_the_stall_names_the_rounds_and_its_id_follows_the_cap_inputs() -> None:
    """The stall shares the cap builder; the reason is the only difference in its id."""
    ws = SimpleNamespace(spec_rel=SPEC)
    entry = {"cap_ref": review.cap_ref("r", "f"), "role": ADV, "evidence_sequence": 1}
    args: dict[str, Any] = {
        "round_count": 3, "selection_key": "a" * 64, "answered": 0, "open_findings": [entry],
    }
    cap = loop.review_cap_decision(ws, _state(), "Q.", **args)
    stall = loop.review_cap_decision(ws, _state(), "Q.", reason="review-stall", **args)
    assert cap["request_id"].startswith("decide:review-cap:")
    assert stall["request_id"].startswith("decide:review-stall:") and stall["reason"] == "review-stall"
    again = loop.review_cap_decision(ws, _state(), "Q.", reason="review-stall", **{**args, "answered": 1})
    assert again["request_id"] != stall["request_id"]


def test_a_stall_answer_counts_toward_the_cap_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC-0040: extend-review on a stall is read like one on the cap, so the cap rises by one."""
    lines = [
        {"run_id": "r", "request_id": "decide:review-stall:1", "decision": "extend-review",
         "authority_ref": OWNER},
        {"run_id": "r", "request_id": "decide:review-not-eligible:1", "decision": "reselect-review",
         "authority_ref": OWNER, "selection_key": "a" * 64},
    ]
    blob = "".join(json.dumps(d) + "\n" for d in lines).encode()
    monkeypatch.setattr(review, "_delivery_bytes", lambda ws, name: blob)
    assert [d["request_id"] for d in review.cap_answers(SimpleNamespace())] == [
        "decide:review-stall:1"
    ]
    assert readiness.extensions_granted(review.cap_answers(SimpleNamespace())) == 1


def test_the_supervisor_and_session_rules_state_the_same_comparison() -> None:
    """AC-0027: session-loop.md holds the rule over the ledger; supervisor.md and
    light-mode.md point at it or repeat the comparison, never a different one."""
    comparison = (
        "each of the three most recent rounds has a count of at least 1 and the newest "
        "round's count is at least the count of the round two before it"
    )
    session = " ".join((WORK_LOOP / "references/session-loop.md").read_text("utf-8").split())
    supervisor = " ".join((WORK_LOOP / "references/supervisor.md").read_text("utf-8").split())
    light = " ".join((WORK_LOOP / "references/light-mode.md").read_text("utf-8").split())
    assert comparison in session and "verification ledger" in session
    assert comparison in supervisor and "`review-stall`" in supervisor
    assert "session-loop.md#review-stall" in light and comparison not in light


class _AcceptedStore:
    """One subject whose only supported finding was later accepted as a risk."""

    def current_finding_assessments(self, fp: str) -> dict[Any, Any]:
        return {("r1", "f1"): {"assessment": {"assessment": "supported", "assessment_id": "a1"}}}

    def get_semantic_records(self, kind: str) -> list[dict[str, Any]]:
        return [{"assessment_id": "a1", "disposition": "accept-risk", "disposition_id": "d1"}]

    def disposition_closes(self, disposition_id: str, subject: Any) -> bool:
        return True


def test_a_round_count_keeps_a_finding_accepted_later() -> None:
    """AC-0018, AC-0019: a supported finding counts in its round even after an accept-risk."""
    report = {
        "role": ADV, "report_id": "r1", "lineage": {"sequence": 1},
        "subject": {"review_subject_fingerprint": "s" * 64},
        "findings": [{"finding_id": "f1", "material": True}],
    }
    assert readiness._raised(_AcceptedStore(), [report], "s" * 64) == []
    assert len(readiness._raised(_AcceptedStore(), [report], "s" * 64, include_accepted=True)) == 1
    fps = ["a" * 64, "b" * 64, "s" * 64]
    reports = [dict(report, subject={"review_subject_fingerprint": fp}) for fp in fps]
    commits = [SimpleNamespace(operation="review", step=f"review:{ADV}:{fp[-24:]}:1") for fp in fps]
    # Three closed rounds of one supported finding each: 1,1,1 stalls although all were accepted.
    assert readiness._stalled(_AcceptedStore(), reports, fps, commits) is True
