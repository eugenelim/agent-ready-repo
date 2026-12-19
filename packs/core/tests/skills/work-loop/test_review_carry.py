"""Anchor facts for the review tiers (review-obligation-policy T4, AC-0013).

The supervisor records one ``delivery/review-anchors.jsonl`` line per anchor round.
The classifier reads the anchor result, run base, changed paths, and patch ids
from the last line only, so an adopted rebase that rewrites the run's commits
does not change what it compares against. Real throwaway Git repositories.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

_HELPER = Path(__file__).resolve().parent / "supervisor_harness.py"


def _harness() -> ModuleType:
    alias = "core_work_loop_supervisor_harness"
    if alias not in sys.modules:
        spec = importlib.util.spec_from_file_location(alias, _HELPER)
        assert spec is not None and spec.loader is not None
        sys.modules[alias] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[alias])
    return sys.modules[alias]


h = _harness()
tiers = h.cli._supervisor("_review_tiers.py")
commit_mod = h.cli._supervisor("_supervisor_commit.py")
review = h.cli._supervisor("_supervisor_review.py")
readiness = h.cli._supervisor("_supervisor_readiness.py")
RULES: dict[str, Any] = review.load_rules()
CODE = "src/app.py"
RUN = "run-0123456789abcdef"


class Repo:
    """A throwaway repository with a supervisor Git port."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "tests@example.invalid")
        self.git("config", "user.name", "tests")
        self.base = self.write({CODE: "".join(f"line{i}\n" for i in range(30))})
        self.port = commit_mod.GitPort(root, "docs/specs/calc", clock=lambda: "2026-11-05T00:00:00Z")

    def git(self, *args: str) -> str:
        done = subprocess.run(
            ["git", "-C", str(self.root), *args],
            capture_output=True,
            check=True,
            env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"},
        )
        return done.stdout.decode().strip()

    def write(self, files: dict[str, str]) -> str:
        for name, body in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "step")
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    return Repo(tmp_path / "repo")


class Ledger:
    """A workspace whose ``delivery/`` holds only the anchor file."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.git = SimpleNamespace(delivery_rel="delivery", show=self._show)
        self.ws = SimpleNamespace(git=self.git)

    def _show(self, rel: str) -> bytes | None:
        return self.files.get(rel.split("/", 1)[1])

    def append(self, record: dict[str, Any]) -> None:
        name = review.ANCHORS_FILE
        self.files[name] = self.files.get(name, b"") + json.dumps(record).encode() + b"\n"


def _record(repo: Repo, result: str, round_number: int = 1, **over: Any) -> dict[str, Any]:
    args: dict[str, Any] = {
        "run_id": RUN,
        "round_number": round_number,
        "review_subject_fingerprint": f"subject-{round_number}",
        "review_policy_fingerprint": "review-policy-t4",
        "anchor_result": result,
        "run_base": repo.base,
        "changed_paths": [CODE],
    }
    args.update(over)
    return review.anchor_record(repo.port, **args)


def _edit(line: int, text: str) -> str:
    lines = [f"line{i}" for i in range(30)]
    lines[line] = text
    return "\n".join(lines) + "\n"


def test_ac0013_each_anchor_round_appends_one_line_and_the_reader_returns_the_last() -> None:
    ledger = Ledger()
    assert review.latest_anchor(ledger.ws) is None
    first = {"run_id": RUN, "round": 1, "review_subject_fingerprint": "s1",
             "review_policy_fingerprint": "p", "anchor_result": "a" * 40, "run_base": None,
             "changed_paths": ["a.py", "b.py"], "patch_ids": None}
    second = {**first, "round": 2, "anchor_result": "b" * 40, "run_base": "c" * 40,
              "patch_ids": {"a.py": "1", "b.py": "2"}}
    ledger.append(first)
    ledger.append(second)
    assert len(review.parse_anchors(ledger.files[review.ANCHORS_FILE])) == 2
    facts = review.latest_anchor(ledger.ws)
    assert facts == tiers.AnchorFacts(
        "b" * 40, "c" * 40, frozenset({"a.py", "b.py"}), {"a.py": "1", "b.py": "2"}
    )


def test_ac0013_the_builder_records_patch_ids_only_when_they_can_be_trusted(
    repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = repo.write({CODE: _edit(2, "LINE2")})
    record = _record(repo, result)
    assert record["patch_ids"] == {CODE: repo.port.patch_id(repo.base, result, CODE)}
    assert record["changed_paths"] == [CODE] and record["round"] == 1
    assert _record(repo, result, run_base=None)["patch_ids"] is None
    monkeypatch.setattr(repo.port, "git_version", lambda: (2, 38))
    assert _record(repo, result)["patch_ids"] is None


def test_ac0013_after_a_rebase_the_classifier_compares_against_the_recorded_facts(
    repo: Repo,
) -> None:
    anchor_result = repo.write({CODE: _edit(2, "LINE2")})
    ledger = Ledger()
    ledger.append(_record(repo, anchor_result))

    # An adopted rebase: upstream edits another line of the run's path, and the
    # run's commits are rewritten on the new base.
    repo.git("checkout", "-q", repo.base)
    new_base = repo.write({CODE: _edit(25, "UPSTREAM")})
    current = repo.write({CODE: _edit(25, "UPSTREAM").replace("line2\n", "LINE2\n")})
    rewritten = subprocess.run(
        ["git", "-C", str(repo.root), "merge-base", "--is-ancestor", anchor_result, current],
        capture_output=True,
    )
    assert rewritten.returncode != 0  # the recorded anchor is no longer in the history

    facts = review.latest_anchor(ledger.ws)
    assert facts.anchor_result == anchor_result and facts.run_base == repo.base
    tier = tiers.classify(
        repo.port, RULES, facts, current=current, changed={CODE}, run_base=new_base,
        open_findings=False, adopted_reanchor=True, spec_dir_changed=False,
        selection_changed=False, review_tier=None,
    )
    assert tier.name == "rebase"


@pytest.mark.parametrize(
    "raw",
    [
        b'{"run_id": "r"}',
        b"not json\n",
        b"[]\n",
    ],
    ids=["truncated", "not-json", "not-an-object"],
)
def test_ac0013_a_malformed_ledger_refuses_with_a_named_error(raw: bytes) -> None:
    with pytest.raises(review.Refusal) as refused:
        review.parse_anchors(raw)
    assert refused.value.code == "review-anchor-invalid"


def test_ac0013_a_line_with_an_unsorted_path_list_an_extra_field_or_bad_ids_refuses() -> None:
    good = {"run_id": RUN, "round": 1, "review_subject_fingerprint": "s",
            "review_policy_fingerprint": "p", "anchor_result": "a" * 40, "run_base": None,
            "changed_paths": ["a", "b"], "patch_ids": {"a": "1", "b": "2"}}
    assert review.parse_anchors(json.dumps(good).encode() + b"\n") == [good]
    for bad in (
        {**good, "changed_paths": ["b", "a"]},
        {**good, "extra": 1},
        {**good, "round": 0},
        {**good, "round": True},
        {**good, "patch_ids": {"a": "1"}},
        {**good, "patch_ids": {"a": "1", "b": 2}},
        {k: v for k, v in good.items() if k != "run_base"},
    ):
        with pytest.raises(review.Refusal) as refused:
            review.parse_anchors(json.dumps(bad).encode() + b"\n")
        assert refused.value.code == "review-anchor-invalid"


# ── AC-0013: an anchor line the parser would refuse is never written ────────


def test_ac0013_a_touched_then_restored_path_is_recorded_in_a_form_the_parser_accepts(
    repo: Repo,
) -> None:
    repo.write({CODE: _edit(2, "LINE2")})
    result = repo.write({CODE: "".join(f"line{i}\n" for i in range(30))})  # restored to the base
    record = _record(repo, result)
    assert record["patch_ids"] == {CODE: ""}
    parsed = review.parse_anchors(json.dumps(record).encode() + b"\n")
    assert parsed == [record]
    ledger = Ledger()
    ledger.append(record)
    facts = review.latest_anchor(ledger.ws)
    assert facts.patch_ids == {CODE: ""}
    # The classifier reads the empty patch as "no change", so an unchanged restore is a rebase.
    why = tiers._rebase_refusal(
        repo.port, facts, result, repo.base, frozenset({CODE}),
        open_findings=False, spec_dir_changed=False,
    )
    assert why is None


def test_ac0013_a_line_the_parser_refuses_is_not_returned_for_the_commit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad = {"run_id": RUN, "round": 1, "review_subject_fingerprint": "s",
           "review_policy_fingerprint": "p", "anchor_result": "a" * 40, "run_base": None,
           "changed_paths": ["b", "a"], "patch_ids": None}  # unsorted: the parser refuses it
    monkeypatch.setattr(readiness._review, "anchor_record", lambda git, **kw: bad)
    monkeypatch.setattr(readiness._review, "anchor_records", lambda ws: [])
    monkeypatch.setattr(readiness, "result_lineage", lambda ws, state: ("p", "a" * 40, "1"))
    monkeypatch.setattr(readiness, "run_base", lambda ws, state, result: None)
    reports = SimpleNamespace(get_semantic_records=lambda kind: [])
    ws = SimpleNamespace(git=SimpleNamespace(), open_evidence=lambda: reports)
    state = SimpleNamespace(run_id=RUN)
    view = {
        "flow": {"current_is_round": True, "roles": ["a"], "rounds_with_current": 1},
        "review_subject": {"review_subject_fingerprint": "s", "review_policy_fingerprint": "p"},
        "selection": {"changed_files": [{"path": "a"}, {"path": "b"}]},
    }
    line, why = readiness._anchor_line(ws, state, view, "a", {"terminal_status": "complete"})
    assert line is None
    assert "review-anchor-invalid" in why and why == why.strip() and "\n" not in why
    good = {**bad, "changed_paths": ["a", "b"]}
    monkeypatch.setattr(readiness._review, "anchor_record", lambda git, **kw: good)
    assert readiness._anchor_line(ws, state, view, "a", {"terminal_status": "complete"}) == (
        good, "",
    )


def test_one_builder_makes_the_anchor_facts_production_and_the_reader_use() -> None:
    line = {"run_id": RUN, "round": 1, "review_subject_fingerprint": "s",
            "review_policy_fingerprint": "p", "anchor_result": "a" * 40, "run_base": None,
            "changed_paths": ["a.py"], "patch_ids": None}
    ledger = Ledger()
    ledger.append(line)
    assert review.latest_anchor(ledger.ws) == review.anchor_facts(line)
    source = Path(readiness.__file__).read_text(encoding="utf-8")
    assert "AnchorFacts(" not in source and "_review.anchor_facts(line)" in source


# ── AC-0023: only the run's own repair is a round ───────────────────────────


def _fp(letter: str) -> str:
    return letter * 24


def _step(operation: str, name: str) -> SimpleNamespace:
    return SimpleNamespace(operation=operation, step=name)


def _subjects(*letters: str) -> list[dict[str, str]]:
    return [{"fp": _fp(letter), "acceptance": f"acceptance-{letter}"} for letter in letters]


def _rounds(
    monkeypatch: pytest.MonkeyPatch,
    commits: list[SimpleNamespace],
    *letters: str,
    current_reviewed: bool = True,
) -> tuple[int, bool]:
    monkeypatch.setattr(readiness, "_raised", lambda store, reports, fp: [{"role": "r"}])
    subjects = _subjects(*letters)
    reviewed = subjects if current_reviewed else subjects[:-1]
    return readiness._rounds(None, [], reviewed, subjects[-1], commits)


def test_ac0023_a_subject_changed_only_by_an_adopted_reanchor_is_not_a_round(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commits = [
        _step("implement", "implement:T1"),
        _step("review", f"review:adversarial-reviewer:{_fp('a')}:1"),
        _step("reanchor", "reanchor:upstream"),
        _step("review", f"review:adversarial-reviewer:{_fp('b')}:1"),
    ]
    assert _rounds(monkeypatch, commits, "a", "b") == (1, False)


def test_ac0023_a_subject_first_reached_after_the_runs_own_repair_is_a_round(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commits = [
        _step("implement", "implement:T1"),
        _step("review", f"review:adversarial-reviewer:{_fp('a')}:1"),
        _step("implement", "implement:T1-repair"),
        _step("reanchor", "reanchor:upstream"),
        _step("review", f"review:adversarial-reviewer:{_fp('b')}:1"),
    ]
    assert _rounds(monkeypatch, commits, "a", "b") == (2, True)


def test_ac0023_a_current_subject_with_no_review_yet_counts_its_pending_repair(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reanchor_only = [
        _step("review", f"review:adversarial-reviewer:{_fp('a')}:1"),
        _step("reanchor", "reanchor:upstream"),
    ]
    assert _rounds(monkeypatch, reanchor_only, "a", "b", current_reviewed=False) == (1, False)
    repaired = [*reanchor_only[:1], _step("implement", "implement:T1-repair")]
    assert _rounds(monkeypatch, repaired, "a", "b", current_reviewed=False) == (1, True)


def test_ac0023_a_subject_whose_commits_cannot_be_found_still_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _rounds(monkeypatch, [], "a", "b") == (2, True)


# ── QE-3: the run base names why it is undefined; one cache per workspace ──


def test_the_run_base_names_the_condition_that_left_it_undefined(repo: Repo) -> None:
    first = repo.write({CODE: _edit(2, "LINE2")})
    head = repo.write({CODE: _edit(3, "LINE3")})
    mine = SimpleNamespace(sha=first, operation="implement")
    ws = SimpleNamespace(git=repo.port)
    assert readiness.run_base_checked(ws, SimpleNamespace(commits=[]), head)[1].startswith(
        "the run has no stub or implement commit"
    )
    foreign = readiness.run_base_checked(ws, SimpleNamespace(commits=[mine]), head)
    assert foreign[0] is None and "is not the run's" in foreign[1]
    both = SimpleNamespace(sha=head, operation="implement")
    assert readiness.run_base_checked(ws, SimpleNamespace(commits=[mine, both]), head) == (
        repo.base, "",
    )
    capped = SimpleNamespace(
        resolve=repo.port.resolve,
        rev_list=lambda base, result, limit=None: repo.port.rev_list(base, result, limit=5),
    )
    limited = readiness.run_base_checked(
        SimpleNamespace(git=capped), SimpleNamespace(commits=[mine, both]), head
    )
    assert limited[0] is None and "denied-git-output-too-large" in limited[1]


def test_a_memoized_answer_is_computed_once_per_workspace_object() -> None:
    ws = SimpleNamespace()
    calls: list[int] = []
    for _ in range(3):
        readiness._memoized(ws, ("k", 1), lambda: calls.append(1) or "v")
    readiness._memoized(ws, ("k", 2), lambda: calls.append(2) or "w")
    assert calls == [1, 2]


# ── the reasons review_flow shows in status (T9) ────────────────────────────


def _flow_with(monkeypatch: pytest.MonkeyPatch, *, anchors: list[dict[str, Any]], commits: list[Any],
               reanchor: tuple[bool, bool] = (False, False),
               base: tuple[str | None, str] = (None, "")) -> dict[str, Any]:
    """Call ``review_flow`` with every collaborator stubbed except the reason assembly."""
    readiness = h.cli._supervisor("_supervisor_readiness.py")
    review_mod = h.cli._supervisor("_supervisor_review.py")
    tiers_mod = h.cli._supervisor("_review_tiers.py")
    monkeypatch.setattr(readiness, "_unit_protection", lambda rules, sel, roles: (False, [], set()))
    monkeypatch.setattr(readiness, "_report_subjects", lambda reports, run_id: [])
    monkeypatch.setattr(readiness, "_rounds", lambda *args: (0, True))
    monkeypatch.setattr(readiness, "result_lineage", lambda ws, state: ("p", "c" * 40, "1"))
    monkeypatch.setattr(readiness, "_reanchors_since", lambda state, fp: reanchor)
    monkeypatch.setattr(readiness, "run_base_checked", lambda ws, state, result: base)
    monkeypatch.setattr(review_mod, "anchor_records", lambda ws: anchors)
    monkeypatch.setattr(review_mod, "cap_answers", lambda ws: [])
    monkeypatch.setattr(
        tiers_mod, "classify", lambda git, rules, facts, **kw: tiers_mod.Tier("full", "the change earns no lower tier")
    )
    store = SimpleNamespace(get_semantic_records=lambda kind: [])
    state = SimpleNamespace(run_id="run-1", commits=commits)
    ws = SimpleNamespace(git=None)
    selection = SimpleNamespace(latest={})
    policy = {"roles": [{"role": "adversarial-reviewer", "kind": "mandatory"}]}
    review = {"review_subject_fingerprint": "review-subject-sha256:" + "b" * 64,
              "review_policy_fingerprint": "review-policy-sha256:" + "c" * 64}
    subject = {"acceptance_fingerprint": "d" * 64}
    return readiness.review_flow(ws, state, store, RULES, selection, policy, review, subject, [])


def test_ac0013_a_skipped_anchor_names_its_reason_in_the_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC-0013: a Supervisor-Anchor-Skipped trailer surfaces as the flow's reason."""
    commits = [SimpleNamespace(operation="review", trailers={"Supervisor-Anchor-Skipped": "the anchor line did not parse"})]
    flow = _flow_with(monkeypatch, anchors=[], commits=commits)
    assert flow["tier"] == "full"
    assert flow["reason"] == "no anchor facts: the anchor line did not parse"


def test_ac0002_an_undefined_run_base_names_its_reason_in_the_flow(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC-0002: under an adopted reanchor, a full tier carries why the run base is undefined."""
    line = {"review_subject_fingerprint": "review-subject-sha256:" + "a" * 64,
            "review_policy_fingerprint": "review-policy-sha256:" + "c" * 64,
            "anchor_result": "e" * 40, "run_base": None, "changed_paths": ["src/app.py"],
            "patch_ids": None, "round": 1, "run_id": "run-1"}
    flow = _flow_with(monkeypatch, anchors=[line], commits=[], reanchor=(True, False),
                      base=(None, "a foreign commit sits between the run base and the result"))
    assert flow["tier"] == "full"
    assert flow["reason"].endswith("(a foreign commit sits between the run base and the result)")


# Review budgets count recorded rounds, independently of the tier carry counter.
@pytest.fixture(scope="module")
def budget_module() -> ModuleType:
    """Load the source artifact tool under the pack's unique module name."""
    path = Path(__file__).resolve().parents[3] / ".apm/skills/work-loop/scripts/review-artifact.py"
    spec = importlib.util.spec_from_file_location("core_work_loop_budget_artifact", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _budget_finding(letter: str = "a", rule: str | None = None) -> dict[str, Any]:
    """One sustained finding, with an optional shared rule class."""
    return {"fingerprint": letter * 64, "rule_ref": rule}


def _budget_round(module: ModuleType, budget: dict[str, Any], subject: str = "a",
                  findings: list[dict[str, Any]] | None = None,
                  phase: str = "spec-stage", **kwargs: Any) -> dict[str, Any]:
    """Record a completed round through the budget boundary."""
    return module.record_review_round(
        budget, phase=phase, subject=subject,
        findings=[_budget_finding()] if findings is None else findings, **kwargs,
    )


def test_budget_counts_phases_repairs_classes_and_active_time(budget_module: ModuleType) -> None:
    """Only a changed subject after an open round is a repair, once per class."""
    m = budget_module
    budget = m.new_review_budget("review-1")
    findings = [_budget_finding("a", "validation"), _budget_finding("b", "validation")]
    budget = _budget_round(m, budget, findings=findings, active_seconds=1800)
    budget = _budget_round(m, budget, findings=findings, active_seconds=900)
    budget = _budget_round(m, budget, subject="b", findings=[], active_seconds=900)
    budget = _budget_round(m, budget, phase="implementation", subject="c")
    assert budget["rounds"] == {"spec-stage": 3, "implementation": 1}
    assert budget["repairs"] == {"validation": 1}
    assert budget["active_hours"] == 1
    assert budget["retries"] == 3
    assert budget["review_run_id"] == "review-1"


@pytest.mark.parametrize("same_rule", [False, True])
def test_budget_repairs_use_rule_else_exact_fingerprint(budget_module: ModuleType, same_rule: bool) -> None:
    """Distinct fingerprints are distinct classes unless their rule ties them."""
    m = budget_module
    budget = m.new_review_budget("review-1")
    for subject, letter in [("a", "a"), ("b", "b"), ("c", "c")]:
        budget = _budget_round(m, budget, subject, [_budget_finding(letter, "rule" if same_rule else None)])
    assert budget["repairs"] == ({"rule": 2} if same_rule else {"a" * 64: 1, "b" * 64: 1})


@pytest.mark.parametrize("limit", ["rounds", "repairs", "both"])
def test_budget_exhaustion_and_one_owner_round(budget_module: ModuleType, limit: str) -> None:
    """An extension permits one round even when both new limits are exhausted."""
    m = budget_module
    budget = m.new_review_budget("review-1")
    budget = _budget_round(m, budget)
    budget = _budget_round(m, budget, "b" if limit != "rounds" else "a")
    budget = _budget_round(m, budget, "c" if limit != "rounds" else "a")
    if limit == "repairs":
        # The repair counter is shared across phases; the phase round cap is not.
        phase = "implementation"
        budget = _budget_round(m, m.extend_review_budget(budget, phase=phase, authority_ref="owner"), phase=phase)
        # The extension is spent; only this phase's first round has been recorded.
    else:
        phase = "spec-stage"
    refusal = m.review_budget_refusal(budget, phase=phase)
    assert refusal["code"] == "review-budget-exhausted"
    assert refusal["limit"] == ("repairs" if limit == "repairs" else "rounds")
    assert refusal["open_findings"] == [_budget_finding()]
    before = json.dumps(budget, sort_keys=True)
    with pytest.raises(m.ArtifactError, match="review-budget-exhausted"):
        _budget_round(m, budget, findings=[], phase=phase)
    assert json.dumps(budget, sort_keys=True) == before
    extended = m.extend_review_budget(budget, phase=phase, authority_ref="owner:0123456789ab")
    after = _budget_round(m, extended, phase=phase)
    assert m.review_budget_refusal(after, phase=phase)["code"] == "review-budget-exhausted"


@pytest.mark.parametrize("authority", [None, "risk-owner", "owner:no"])
def test_budget_extension_needs_owner(budget_module: ModuleType, authority: str | None) -> None:
    """An attribution reference must name the owner role."""
    with pytest.raises(budget_module.ArtifactError, match="authority-refused"):
        budget_module.extend_review_budget(
            budget_module.new_review_budget("review-1"), phase="spec-stage", authority_ref=authority,
        )


@pytest.mark.parametrize("limit", ["finding-records", "failed-task-gates"])
def test_budget_extension_preserves_other_caps(budget_module: ModuleType, limit: str) -> None:
    """Retained run-scope caps still refuse after a phase extension."""
    m = budget_module
    budget = m.new_review_budget("review-1")
    budget["finding_records"] = 5 if limit == "finding-records" else 0
    budget["failed_task_gates"] = 5 if limit == "failed-task-gates" else 0
    budget["code_review_rounds"] = {"unit-1": 2}
    budget["phases"]["implementation"] = {"subject": "a", "open_findings": [_budget_finding()]}
    budget = m.extend_review_budget(budget, phase="implementation", authority_ref="owner")
    refusal = m.review_budget_refusal(budget, phase="implementation")
    assert refusal["limit"] == limit


@pytest.mark.parametrize("rounds", [0, 2, 3, 50])
@pytest.mark.parametrize("extended", [False, True])
def test_budget_raises_no_code_review_round_limit(
    budget_module: ModuleType, rounds: int, extended: bool,
) -> None:
    """The supervisor's code_review_round_cap owns code-review rounds; the budget never refuses on them."""
    m = budget_module
    budget = m.new_review_budget("review-1")
    budget["code_review_rounds"] = {"unit-1": rounds}
    budget["phases"]["implementation"] = {"subject": "a", "open_findings": [_budget_finding()]}
    if extended:
        budget = m.extend_review_budget(budget, phase="implementation", authority_ref="owner")
    assert m.review_budget_refusal(budget, phase="implementation", retained_caps=True) is None


@pytest.mark.parametrize("limit", ["rounds", "repairs", "finding-records", "failed-task-gates"])
def test_budget_keeps_every_other_refusal_kind(budget_module: ModuleType, limit: str) -> None:
    """Each refusal kind other than the removed round limit still fires on its own input."""
    m = budget_module
    budget = m.new_review_budget("review-1")
    budget["code_review_rounds"] = {"unit-1": 9}
    phase = "implementation"
    if limit == "rounds":
        for _ in range(3):
            budget = _budget_round(m, budget, phase=phase)
    else:
        budget["phases"][phase] = {"subject": "a", "open_findings": [_budget_finding()]}
        if limit == "repairs":
            budget["repairs"] = {"rule": 2}
        elif limit == "finding-records":
            budget["finding_records"] = 5
        else:
            budget["failed_task_gates"] = 5
    refusal = m.review_budget_refusal(budget, phase=phase, retained_caps=True)
    assert refusal is not None and refusal["code"] == "review-budget-exhausted"
    assert refusal["limit"] == limit


def test_budget_phase_limit_precedes_five_record_limit(budget_module: ModuleType) -> None:
    """Simultaneous exhaustion names the phase cap first."""
    m = budget_module
    budget = m.new_review_budget("review-1")
    for _ in range(3):
        budget = _budget_round(m, budget)
    budget["finding_records"] = 5
    assert m.review_budget_refusal(budget, phase="spec-stage")["limit"] == "rounds"
    budget = m.extend_review_budget(budget, phase="spec-stage", authority_ref="owner")
    assert m.review_budget_refusal(budget, phase="spec-stage")["limit"] == "finding-records"


def test_budget_record_cli_rejects_clean_after_exhaustion_and_format_adds_no_round(
    budget_module: ModuleType, tmp_path: Path, capfd: pytest.CaptureFixture[str],
) -> None:
    """Numbered files persist the budget; invalid replacement attempts write nothing."""
    m = budget_module
    run = "55555555-5555-4555-8555-555555555555"
    argv = ["record", "--root", str(tmp_path), "--run-id", run]
    for _ in range(3):
        assert m.main([*argv, "--fingerprint", "a" * 64]) == 0
    directory = tmp_path / ".context/reviews" / run
    records = sorted(directory.glob("*-record.md"))
    assert len(records) == 3
    budget = m.load_review_budget(tmp_path, run)
    assert budget["rounds"]["spec-stage"] == 3
    invalid = tmp_path / "invalid.md"
    invalid.write_text("not a review", encoding="utf-8")
    assert m.main([*argv, "--report", str(invalid), "--adjudication"]) == 3
    assert m.load_review_budget(tmp_path, run) == budget
    clean = tmp_path / "clean.md"
    clean.write_text(m.CLEAN_SUBSTRING, encoding="utf-8")
    assert m.main([*argv, "--direct-clean-file", str(clean)]) == 3
    captured = capfd.readouterr()
    assert "INVALID review-budget-exhausted" in captured.out
    assert "a" * 64 in captured.err
    assert sorted(directory.glob("*-record.md")) == records
    assert m.main([*argv, "--direct-clean-file", str(clean), "--extend-review", "--authority-ref", "owner"]) == 0
    assert m.load_review_budget(tmp_path, run)["rounds"]["spec-stage"] == 4


@pytest.mark.parametrize("mutation", ["version", "unknown", "negative", "nan"])
def test_budget_snapshot_is_closed_and_fails_shut(
    budget_module: ModuleType, mutation: str,
) -> None:
    """No unknown schema or malformed persisted counter can mint more budget."""
    m = budget_module
    budget = m.new_review_budget("review-1")
    if mutation == "version":
        budget["schema_version"] = 2
    elif mutation == "unknown":
        budget["extra"] = 0
    elif mutation == "negative":
        budget["rounds"]["spec-stage"] = -1
    else:
        budget["active_hours"] = float("nan")
    with pytest.raises(m.ArtifactError, match="invalid-review-budget"):
        m.review_budget_refusal(budget, phase="spec-stage")


def test_budget_cli_preserves_five_findings_cap_across_phases(
    budget_module: ModuleType, tmp_path: Path, capfd: pytest.CaptureFixture[str],
) -> None:
    """The fifth record is reachable across phases; neither owner flag lifts it."""
    m = budget_module
    run = "55555555-5555-4555-8555-555555555555"
    argv = ["record", "--root", str(tmp_path), "--run-id", run, "--fingerprint", "a" * 64]
    for phase in ["spec-stage"] * 3 + ["implementation"] * 2:
        assert m.main([*argv, "--phase", phase]) == 0
    before = m.load_review_budget(tmp_path, run)
    assert before["finding_records"] == 5
    for flag in ["--extend-review", "--allow-retry-cap-override"]:
        assert m.main([*argv, "--phase", "implementation", flag, "--authority-ref", "owner"]) == 3
        assert m.load_review_budget(tmp_path, run) == before
    assert "finding-records" in capfd.readouterr().err


def test_budget_format_replacement_and_replay_do_not_add_a_round(
    budget_module: ModuleType, tmp_path: Path,
) -> None:
    """A format rejection followed by its valid replacement spends exactly one round."""
    m = budget_module
    run = "55555555-5555-4555-8555-555555555555"
    argv = ["record", "--root", str(tmp_path), "--run-id", run, "--operation-id", run + ":1"]
    bad = tmp_path / "bad.md"
    bad.write_text("bad format", encoding="utf-8")
    assert m.main([*argv, "--report", str(bad), "--adjudication"]) == 3
    assert m.load_review_budget(tmp_path, run)["rounds"]["spec-stage"] == 0
    flags = ["--fingerprint", "a" * 64, "--subject", "subject-a", "--finding-rule", "a" * 64 + "=rule"]
    assert m.main([*argv, *flags]) == 0
    budget = m.load_review_budget(tmp_path, run)
    assert m.main([*argv, *flags]) == 0
    assert m.load_review_budget(tmp_path, run) == budget
    assert m.main([*argv, *flags, "--phase", "implementation"]) == 3
    assert m.load_review_budget(tmp_path, run) == budget


def test_budget_cli_tracks_subject_repairs_and_rejects_corrupt_snapshot(
    budget_module: ModuleType, tmp_path: Path,
) -> None:
    """Persisted rule classes survive reloads and corrupted snapshots refuse further writes."""
    m = budget_module
    run = "55555555-5555-4555-8555-555555555555"
    argv = ["record", "--root", str(tmp_path), "--run-id", run]
    for subject, letter in [("subject-a", "a"), ("subject-b", "b"), ("subject-c", "c")]:
        assert m.main([*argv, "--fingerprint", letter * 64, "--subject", subject,
                       "--finding-rule", letter * 64 + "=rule"]) == 0
    budget = m.load_review_budget(tmp_path, run)
    assert budget["repairs"] == {"rule": 2}
    assert m.main([*argv, "--fingerprint", "c" * 64, "--extend-review", "--authority-ref", "owner"]) == 0
    assert m.main([*argv, "--fingerprint", "c" * 64]) == 3
    path = tmp_path / ".context/reviews" / run / "4-record.md"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["review_budget"]["repairs"] = {}
    path.write_text(json.dumps(record), encoding="utf-8")
    assert m.main([*argv, "--fingerprint", "c" * 64]) == 3
    assert not (path.parent / "5-record.md").exists()


def test_budget_readiness_leaves_code_review_rounds_to_the_supervisor_cap(
    budget_module: ModuleType,
) -> None:
    """Readiness never turns a unit's code-review round count into a budget refusal."""
    budget = budget_module.new_review_budget("review-1")
    budget = budget_module.extend_review_budget(budget, phase="implementation", authority_ref="owner")
    view = {
        "review_budget": budget,
        "flow": {"round_count": 2, "protection_unknown": False,
                 "protected_classes": []},
        "selection": {"key": "unit-1"},
        "review": {"open_findings": [{"finding_id": "open-concern"}]},
    }
    assert readiness.review_budget_action(view) is None
    assert budget["code_review_rounds"] == {}


def test_budget_readiness_refuses_before_any_review_dispatch(
    budget_module: ModuleType, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An exhausted supplied budget never creates another reviewer request."""
    budget = budget_module.new_review_budget("review-1")
    for _ in range(3):
        budget = _budget_round(budget_module, budget, phase="implementation")
    view = {
        "ready": False, "gates_failed": False, "acceptance_fingerprint": "a" * 64,
        "criteria": {}, "selection": {"required": False}, "review_subject": {
            "review_subject_fingerprint": "subject-1",
        }, "review_budget": budget,
        "review": {"open_findings": [{"finding_id": "open-blocker"}], "obligations": [
            {"role": "adversarial-reviewer", "decision": "mandatory-report-unsatisfied"},
        ]}, "flow": None,
    }
    monkeypatch.setattr(readiness, "readiness", lambda *args: view)
    monkeypatch.setattr(readiness, "_carries_to_write", lambda *args: [])
    store = SimpleNamespace(get_semantic_records=lambda kind: [])
    action = readiness.readiness_action(SimpleNamespace(open_evidence=lambda: store), None)
    assert action.kind == "refusal"
    assert action.refusal.code == "review-budget-exhausted"
    assert "open-blocker" in action.refusal.detail


def test_budget_readiness_refuses_unknown_record_version(budget_module: ModuleType) -> None:
    """Malformed run-store budget records cannot admit a dispatch."""
    budget = budget_module.new_review_budget("review-1")
    budget["schema_version"] = 2
    action = readiness.review_budget_action({"review_budget": budget})
    assert action.kind == "refusal"
    assert action.refusal.code == "invalid-review-budget"


def test_budget_functions_load_under_supervisor_output_capture() -> None:
    """The supervisor captures JSON with StringIO before it lazily loads budget code."""
    path = Path(__file__).resolve().parents[3] / ".apm/skills/work-loop/scripts/review-artifact.py"
    spec = importlib.util.spec_from_file_location("core_work_loop_captured_budget", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            spec.loader.exec_module(module)
            assert module.new_review_budget("review-1")["rounds"]["spec-stage"] == 0
    finally:
        sys.modules.pop(spec.name, None)
    assert out.getvalue() == err.getvalue() == ""


def test_budget_repairs_follow_the_previous_record_across_phases(budget_module: ModuleType) -> None:
    """Repair classes are cumulative; changing phase does not hide the previous open round."""
    m = budget_module
    budget = _budget_round(m, m.new_review_budget("review-1"), subject="spec-a")
    budget = _budget_round(m, budget, subject="product-b", phase="implementation")
    assert budget["rounds"] == {"spec-stage": 1, "implementation": 1}
    assert budget["repairs"] == {"a" * 64: 1}


@pytest.mark.parametrize("limit", ["rounds", "repairs", "retained"])
def test_recorder_consumes_supervisor_grant_once(
    budget_module: ModuleType, repo: Repo, limit: str,
) -> None:
    """A saved owner grant crosses into numbered records with all caps intact."""
    m = budget_module
    run = "55555555-5555-4555-8555-555555555555"
    argv = ["record", "--root", str(repo.root), "--run-id", run,
            "--phase", "implementation", "--fingerprint", "a" * 64]
    for _ in range(3 if limit == "rounds" else 1):
        assert m.main(argv) == 0
    budget = m.load_review_budget(repo.root, run)
    if limit == "repairs":
        budget["repairs"]["shared-rule"] = 2
    if limit == "retained":
        budget["finding_records"] = 5
    saved = m.extend_review_budget(budget, phase="implementation", authority_ref="owner")
    store = repo.port.ensure_store(RUN)
    (store / "review-budget.json").write_text(json.dumps(saved), encoding="utf-8")
    if limit == "retained":
        assert m.main(argv) == 3
        assert m.load_review_budget(repo.root, run)["finding_records"] == 1
        return
    assert m.main(argv) == 0
    recorded = m.load_review_budget(repo.root, run)
    assert recorded["extension"] == saved["extension"]
    assert recorded["repairs"] == budget["repairs"]
    assert recorded["rounds"]["implementation"] == budget["rounds"]["implementation"] + 1
    assert m.main(argv) == 3
    assert m.load_review_budget(repo.root, run) == recorded


def test_budget_loads_empty_where_the_descriptor_walk_is_unsupported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A platform without the no-follow walk holds no numbered records, so the budget is empty."""
    module = h.cli._supervisor("review-artifact.py")
    monkeypatch.setattr(module, "_descriptor_walk_supported", lambda: False)
    run_id = "00000000-0000-4000-8000-000000000000"
    assert module.load_review_budget(tmp_path, run_id) == module.new_review_budget(run_id)
