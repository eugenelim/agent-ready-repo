"""One supervisor run through the cost-reduction verbs, end to end.

AC-0005, AC-0010, AC-0016: ``start``, a two-role review answered with ``report --next``
and one ``review-batch`` result (one ``review`` commit per role), a repair, a delta
re-review whose request names a ``delta_base``, and a terminal ``status --check``.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

_HERE = Path(__file__).resolve().parent


def _load(alias: str, path: Path) -> ModuleType:
    """Load a sibling test module by path under a pack- and skill-qualified name."""
    if alias not in sys.modules:
        spec = importlib.util.spec_from_file_location(alias, path)
        assert spec is not None and spec.loader is not None
        sys.modules[alias] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[alias])
    return sys.modules[alias]


h = _load("core_work_loop_supervisor_harness", _HERE / "supervisor_harness.py")
sup = sys.modules["core_work_loop_supervisor_support"]
# The scripted-run driver the review-obligation suite already owns.
policy = _load(
    "core_work_loop_review_obligation_policy_journey", _HERE / "test_review_obligation_policy.py"
)

pytestmark = sup.INTEGRATION

SPEC = h.SPEC_DIR


def _review_steps(repo: Path) -> list[str]:
    """The ``review:`` step trailers of every commit, oldest first."""
    log = h.git(repo, "log", "--reverse", "--format=%B%x00")
    return [
        line.split(": ", 1)[1]
        for line in log.splitlines()
        if line.startswith("Supervisor-Step: review:")
    ]


def test_a_run_goes_from_start_through_batch_repair_and_delta_to_a_clean_status(
    tmp_path: Path,
) -> None:
    repo, lab = policy.started(tmp_path)
    lab.findings[(0, policy.ADV)] = [("finding-1", True)]

    # Step 1: a two-role review is one batch request, answered with ``report --next``.
    batch = lab.until(policy.is_role_request)
    assert batch["kind"] == "review-batch"
    assert sorted(e["role"] for e in batch["roles"]) == [policy.ADV, policy.DESIGN]
    path = lab.results / "batch.json"
    path.write_text(json.dumps(lab.work(batch)), encoding="utf-8", newline="\n")
    code, out = h.run_cli(repo, "report", SPEC, str(path), "--next")
    assert code == 0, out
    assert set(out) == {"admitted", "next"}, out
    assert out["admitted"] == "review"
    assert out["next"]["request"]["kind"] == "assess-finding", out["next"]
    steps = _review_steps(repo)
    assert len(steps) == 2 and {s.split(":")[1] for s in steps} == {policy.ADV, policy.DESIGN}

    # Step 2: the supported finding gets a repair, then a delta re-review.
    lab.until(policy.is_decision("review-not-eligible"))
    reviewed = lab.issued[(lab.order[0], policy.ADV)]
    lab.add_task("Repair the answer", {"calc.py": policy._repair_text("documented")})
    repair = lab.until(lambda r: r["kind"] == "implement-task")
    assert repair["task"]["title"] == "Repair the answer"
    code, admitted = lab.report(lab.work(repair))
    assert code == 0, admitted
    delta = lab.until(policy.is_role_request)
    assert delta["kind"] == "review-role" and delta["role"] == policy.ADV
    assert delta["delta_base"] == reviewed
    assert delta["repair_finding_ids"] == ["finding-1"]

    # Step 3: the run finishes and ``status --check`` exits 0.
    assert lab.drive().get("terminal")
    code, _view = h.run_cli(repo, "status", SPEC, "--check")
    assert code == 0
