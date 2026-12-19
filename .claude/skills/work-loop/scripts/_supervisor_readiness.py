"""_supervisor_readiness — readiness derived from durable facts.

A run is ready when the current approval pair matches the working envelope and
terminal intent, every acceptance criterion is supported by fresh admissible
evidence, and the shared review readiness says the subject is acceptance
eligible. Nothing here reads a stored verdict or readiness answer: criteria
verdicts are evaluated from receipts on every call, and review readiness is
computed from the durable review records.

Freshness is exact-subject over the product: every file outside the spec
directory in the result commit the run's authority reads (the product ref's
commit, or HEAD under the reversal setting), so a supervisor step that appends only
``delivery/`` records never stales evidence.

Standard library only. Python 3.11+.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent


def _supervisor(filename: str) -> ModuleType:
    """Load a supervisor module once per process, shared by every supervisor module.

    Registered under a name unique to this scripts directory, so two installed
    copies of the skill never share an instance.
    """
    tag = hashlib.sha256(str(_SCRIPTS_DIR).encode("utf-8")).hexdigest()[:12]
    alias = f"_work_supervisor_{tag}_" + filename.removesuffix(".py").strip("_").replace("-", "_")
    module = sys.modules.get(alias)
    if module is not None:
        return module
    path = _SCRIPTS_DIR / filename
    if not stat.S_ISREG(os.lstat(path).st_mode):
        raise ImportError(f"{path.name} is not a regular file")
    spec = importlib.util.spec_from_file_location(alias, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.modules[alias] = module
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(alias, None)
        raise
    finally:
        sys.dont_write_bytecode = previous
    return module


_loop = _supervisor("_supervisor_loop.py")
_projector = _supervisor("_supervisor_projector.py")
_review = _supervisor("_supervisor_review.py")
_admission = _supervisor("_supervisor_admission.py")
_tiers = _supervisor("_review_tiers.py")
sibling = _loop.sibling
Refusal = _loop.Refusal

__all__ = [
    "changed_files",
    "commit_carries",
    "open_finding_pairs",
    "review_flow",
    "review_budget_action",
    "run_base",
    "criteria",
    "current_selection_key",
    "delivery_subject",
    "readiness",
    "readiness_action",
    "report_readiness",
    "review_subject",
]

EVIDENCE_POLICY = "work-supervisor:criteria:v1"
GATES_RUN = "run:gates"
_CRITERION_RE = re.compile(r"^\s*[-*]\s*\[[ xX]\]\s*\*\*(AC-\d{4})\b", re.MULTILINE)


def criteria(ws: Any) -> list[str]:
    """Acceptance criterion ids in the working spec's Acceptance Criteria section."""
    sections = _projector._find_sections(ws.spec_text(), "Acceptance Criteria")
    found = _CRITERION_RE.findall(sections[0]) if sections else []
    return list(dict.fromkeys(found))


def result_lineage(ws: Any, state: Any) -> tuple[str, str, str]:
    """``(provider, result commit, projection version)`` the run's authority reads.

    Under ``protected-product-ref`` the result is the commit the run store recorded for
    the product ref, so history on ``HEAD`` the owner has not adopted changes nothing;
    a run with no recorded ref (steps committed while an attempt was open) reads ``HEAD``.
    Under ``legacy-worktree`` the result is ``HEAD``.

    The run's supervisor commits (``state.commits``, which feed the reanchor salt and the
    changed paths' first touch) are always read from ``HEAD``'s history. Every verb that acts
    refuses a diverged ``HEAD`` before it reads the subject, so only ``status`` can show a
    subject computed while foreign history sits on ``HEAD``, and it is display only.
    """
    if ws.policy["result_authority"] == "protected-product-ref":
        record = ws.git.product_record(state.run_id)
        return "protected-product-ref", (record.recorded if record else state.head), "1"
    return "work-supervisor", state.head, "1"


def delivery_subject(ws: Any, state: Any) -> dict[str, Any]:
    """The ``delivery-subject.v1`` for the product the run's authority reads."""
    prefix = ws.spec_rel + "/"
    provider, result, version = result_lineage(ws, state)
    manifest = tuple(
        sorted((p, oid) for p, oid in ws.git.tree_entries(result) if not p.startswith(prefix))
    )
    spec_fingerprint = state.latest["envelope"]["envelope_fingerprint"]
    for commit in reversed(state.commits):
        if commit.operation == "reanchor" and commit.trailers.get(
            "Supervisor-Reanchor-Changed", "none"
        ) != "none":
            # An adopted change to the product or the spec directory starts the
            # evidence over: nothing recorded before it counts.
            spec_fingerprint = hashlib.sha256(
                f"{spec_fingerprint}\0{commit.sha}".encode()
            ).hexdigest()
            break
    if state.corrections:
        spec_fingerprint = hashlib.sha256(
            f"{spec_fingerprint}\0{state.corrections[-1]['correction_id']}".encode()
        ).hexdigest()
    return sibling("_subject_projection.py").project_delivery_subject(
        subject_id=state.run_id,
        base_ref=state.base,
        result_ref=result,
        spec_path=f"{ws.spec_rel}/spec.md",
        spec_fingerprint=spec_fingerprint,
        evidence_policy_ref=EVIDENCE_POLICY,
        exclusions=(prefix,),
        provider=provider,
        projection_version=version,
        manifest_pairs=manifest,
    )


def changed_files(ws: Any, state: Any) -> list[dict[str, str]]:
    """The product paths the run's own commits changed, each with its status.

    Read from the run's ``stub`` and ``implement`` commits, so a rebase onto new
    upstream work never makes that work part of the run's review.
    """
    prefix = ws.spec_rel + "/"
    result = result_lineage(ws, state)[1]
    first_touch: dict[str, str] = {}
    for commit in state.commits:
        if commit.operation in ("stub", "implement"):
            for path in ws.git.touched_paths(commit.sha):
                if not path.startswith(prefix):
                    first_touch.setdefault(path, commit.sha)
    changes = []
    for path, sha in sorted(first_touch.items()):
        if ws.git.show(path, result) is None:
            status = "deleted"
        elif ws.git.show(path, f"{sha}^") is None:
            status = "added"
        else:
            status = "modified"
        changes.append({"path": path, "status": status})
    return changes


def current_selection_key(ws: Any, state: Any) -> str:
    """The key of the run's current reviewer selection."""
    subject = delivery_subject(ws, state)
    changes = changed_files(ws, state)
    return _review.selection_key(subject["acceptance_fingerprint"], [c["path"] for c in changes])


def review_subject(
    ws: Any,
    state: Any,
    subject: dict[str, Any],
    policy: dict[str, Any] | None = None,
    changes: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """The ``review-subject.v1`` over the changed product paths and the resolved policy.

    The policy comes from the run's selection record (``current_policy``), so it
    refuses when no valid record exists.
    """
    if changes is None:
        changes = changed_files(ws, state)
    if policy is None:
        paths = [c["path"] for c in changes]
        key = _review.selection_key(subject["acceptance_fingerprint"], paths)
        policy = _review.current_policy(ws, state, key)
    return sibling("_review_selection.py").project_review_subject(
        subject,
        changed_paths=changes,
        review_policy_fingerprint=policy["review_policy_fingerprint"],
    )


def _properties(state: Any, ids: list[str]) -> list[dict[str, Any]]:
    authority = state.latest["approval"]["approval_id"]
    return [
        {
            "schema_version": 1,
            "property_id": ac,
            "spec_ref": "spec.md",
            "authority_ref": authority,
            "subject_selector": {"paths_or_artifacts": ["."], "fingerprint_algorithm": "sha256"},
            "required_observations": [
                {
                    "term": f"criterion:{ac}",
                    "observation_type": "gate",
                    "producer_class": _loop.PRODUCER_CLASS,
                    "outcomes": ["pass"],
                }
            ],
            "freshness_scope": "exact-subject",
            "satisfaction_rule": {"expression": "any"},
            "contradiction_rule": {"expression": f"criterion-fail:{ac}"},
            "policy_version": EVIDENCE_POLICY,
        }
        for ac in ids
    ]


# ── the review flow: tier, protection, rounds, and carries ──────────────────


def run_base_checked(ws: Any, state: Any, result: str) -> tuple[str | None, str]:
    """``(run base, why)``: the parent of the run's earliest ``stub`` or ``implement`` commit.

    Defined only when every commit between that parent and *result* is a commit of this
    run, so a foreign commit in the middle of the history leaves it undefined. *why* is
    empty for a defined base and names the failed condition otherwise. The rev-list read is
    bounded by the classifier's read limit.
    """
    first = next((c for c in state.commits if c.operation in ("stub", "implement")), None)
    if first is None:
        return None, "the run has no stub or implement commit"
    try:
        base = ws.git.resolve(f"{first.sha}^")
        if not base:
            return None, "the run's first commit has no parent"
        between = ws.git.rev_list(base, result, limit=_tiers.READ_LIMIT)
    except Exception as exc:  # noqa: BLE001 - an undefined run base only lowers what a tier can save
        code = getattr(exc, "code", None)
        return None, f"the run base could not be read: {type(exc).__name__}" + (
            f" ({code})" if code else ""
        )
    mine = {c.sha for c in state.commits}
    if all(sha in mine for sha in between):
        return base, ""
    return None, "a commit that is not the run's lies between the run base and the result"


def run_base(ws: Any, state: Any, result: str) -> str | None:
    """The run base, or ``None`` when it is undefined (see ``run_base_checked``)."""
    return run_base_checked(ws, state, result)[0]


def _memoized(ws: Any, key: tuple[Any, ...], make: Callable[[], Any]) -> Any:
    """One classifier input or answer per key for the life of the workspace object.

    Every key names commits by id, so a cached answer never goes stale.
    """
    memo = ws.__dict__.setdefault("_review_memo", {})
    if key not in memo:
        memo[key] = make()
    return memo[key]


def _reanchors_since(state: Any, subject_fingerprint: str) -> tuple[bool, bool]:
    """Whether a reanchor changed the product, and the spec directory, since a reviewed subject.

    The subject's last review or carry step is the last commit whose step id names it; with
    no such step the answer is ``(False, False)``, so no rebase is called. The flow asks about
    the subject reviewed just before the current one: a reanchor that an earlier subject
    already carried through review does not make a later repair a reanchor subject.
    """
    span = _subject_span(state.commits, subject_fingerprint)
    if span is None:
        return False, False
    product = spec = False
    for commit in state.commits[span[1] + 1 :]:
        if commit.operation == "reanchor":
            changed = commit.trailers.get("Supervisor-Reanchor-Changed", "none")
            product = product or "product" in changed
            spec = spec or "spec" in changed
    return product, spec


def _report_subjects(reports: list[dict[str, Any]], run_id: str) -> list[dict[str, str]]:
    """The review subjects of this run that hold a report, in order of their first report."""
    found: dict[str, dict[str, str]] = {}
    for report in reports:
        subject = report.get("subject", {})
        ref = subject.get("delivery_subject_ref", {})
        fp = subject.get("review_subject_fingerprint")
        if fp and ref.get("subject_id") == run_id and fp not in found:
            found[fp] = {"fp": fp, "acceptance": str(ref.get("acceptance_fingerprint", ""))}
    return list(found.values())


def _raised(
    store: Any, reports: list[dict[str, Any]], fp: str, *, include_accepted: bool = False
) -> list[dict[str, str]]:
    """Supported material findings in each role's tip report on subject *fp*, not accepted.

    With *include_accepted*, a finding later accepted as a risk is kept: a closed round's
    stall count is every supported finding, and a later acceptance must not lower it.

    A finding a later fresh report closes with ``fixed-by`` is still listed: the tier a
    subject earns must not change as the reports on that subject arrive.
    """
    tips: dict[str, dict[str, Any]] = {}
    for report in reports:
        if report["subject"]["review_subject_fingerprint"] != fp:
            continue
        held = tips.get(report["role"])
        if held is None or report["lineage"]["sequence"] >= held["lineage"]["sequence"]:
            tips[report["role"]] = report
    if not tips:
        return []
    current = store.current_finding_assessments(fp)
    dispositions = store.get_semantic_records("finding-disposition.v1")
    raised = []
    for role, tip in sorted(tips.items()):
        for finding in tip["findings"]:
            entry = current.get((tip["report_id"], finding["finding_id"]))
            if not finding.get("material", False) or entry is None:
                continue
            assessment = entry["assessment"]
            if assessment["assessment"] != "supported":
                continue
            if not include_accepted and any(
                d["assessment_id"] == assessment["assessment_id"]
                and d["disposition"] == "accept-risk"
                and store.disposition_closes(d["disposition_id"], tip["subject"])
                for d in dispositions
            ):
                continue
            raised.append(
                {"role": role, "report_id": tip["report_id"], "finding_id": finding["finding_id"]}
            )
    return raised


def _subject_span(commits: list[Any], fp: str) -> tuple[int, int] | None:
    """The first and last position of a commit that records review work on subject *fp*."""
    tag = f":{fp[-24:]}:"
    marks = [
        number
        for number, commit in enumerate(commits)
        if commit.operation == "review"
        and commit.step.startswith(("review:", "carry:"))
        and tag in commit.step
    ]
    return (marks[0], marks[-1]) if marks else None


def _implemented_between(commits: list[Any], earlier: str, later: str | None) -> bool:
    """Whether the run's own implement or stub commits changed the product between two subjects.

    A reanchor adopts upstream history and is not the run's own change. A subject whose commits
    cannot be located counts as changed, so the cap errs towards asking.
    """
    before = _subject_span(commits, earlier)
    after = _subject_span(commits, later) if later is not None else (len(commits), len(commits))
    if before is None or after is None:
        return True
    return any(
        commit.operation in ("stub", "implement") for commit in commits[before[1] + 1 : after[0]]
    )


def _round_subjects(
    store: Any,
    reports: list[dict[str, Any]],
    subjects: list[dict[str, str]],
    current: dict[str, str],
    commits: list[Any],
) -> tuple[list[str], bool]:
    """``(fingerprints of the reviewed subjects that are rounds, whether the current one is)``.

    A subject is a round when it is the unit's first, or the run's own implement step changed
    the product after a subject whose supported findings were not accepted. A selection alone
    changes the review subject and not the product, a rebase or a wording-only subject follows
    no such findings, and a product change that only a reanchor adopted is not the run's own
    repair, so none of them is a round.
    """
    reviewed = {s["fp"] for s in subjects}
    ordered = subjects if current["fp"] in reviewed else [*subjects, current]
    rounds: list[str] = []
    is_round = False
    previous: dict[str, str] | None = None
    for subject in ordered:
        counts = previous is None or (
            subject["acceptance"] != previous["acceptance"]
            and bool(_raised(store, reports, previous["fp"]))
            and _implemented_between(
                commits, previous["fp"], subject["fp"] if subject["fp"] in reviewed else None
            )
        )
        if subject["fp"] == current["fp"]:
            is_round = counts
        if counts and subject["fp"] in reviewed:
            rounds.append(subject["fp"])
        previous = subject
    return rounds, is_round


def _rounds(
    store: Any,
    reports: list[dict[str, Any]],
    subjects: list[dict[str, str]],
    current: dict[str, str],
    commits: list[Any],
) -> tuple[int, bool]:
    """``(rounds among the reviewed subjects, whether the current subject is a round)``."""
    rounds, is_round = _round_subjects(store, reports, subjects, current, commits)
    return len(rounds), is_round


def stall_holds(counts: list[int]) -> bool:
    """Whether a review has stalled, from its per-round supported-finding counts, oldest first.

    Each of the three newest rounds has a count of at least 1 and the newest count is at
    least the count of the round two before it. The same comparison the session route reads
    from the verification ledger (`session-loop.md`).
    """
    if len(counts) < 3:
        return False
    first, _, last = counts[-3:]
    return min(counts[-3:]) >= 1 and last >= first


def stall_answer_positions(steps: list[str]) -> list[int]:
    """The positions in *steps* (commit steps, oldest first) of each ``review-stall`` answer."""
    prefix = "decision:decide:review-stall:"
    return [i for i, step in enumerate(steps) if step.startswith(prefix)]


def window_counts(rounds: list[tuple[int, int]], answers: list[int]) -> list[int]:
    """The counts of the rounds that closed after the latest stall answer, oldest first.

    *rounds* is ``(position of the round's last report commit, supported count)`` and
    *answers* the positions of the ``review-stall`` answers. A ``review-cap`` answer is not
    in *answers*, so it never narrows the window.
    """
    cutoff = max(answers, default=-1)
    return [count for closed, count in rounds if closed > cutoff]


def extensions_granted(answers: list[dict[str, Any]]) -> int:
    """How many cap or stall answers granted one more round."""
    return sum(1 for d in answers if d["decision"] == "extend-review")


def _stalled(
    store: Any, reports: list[dict[str, Any]], round_fps: list[str], commits: list[Any]
) -> bool:
    """Whether the rounds closed since the latest stall answer show the stall."""
    if len(round_fps) < 3:
        return False
    steps = [c.step for c in commits]
    closed: list[tuple[int, int]] = []
    for fp in round_fps:
        tag = f":{fp[-24:]}:"
        positions = [
            i for i, c in enumerate(commits)
            if c.operation == "review" and c.step.startswith("review:") and tag in c.step
        ]
        if positions:
            closed.append(
                (positions[-1], len(_raised(store, reports, fp, include_accepted=True)))
            )
    return stall_holds(window_counts(closed, stall_answer_positions(steps)))


def _unit_protection(
    rules: dict[str, Any], selection: Any, roles: set[str]
) -> tuple[bool, list[str], frozenset[str]]:
    """``(protection unknown, declared classes, protected roles)`` over the unit's selections."""
    unknown = False
    classes: set[str] = set()
    protected: set[str] = set()
    for record in selection.unit:
        found = _review.protection(rules, record)
        if found.unknown:
            unknown = True
            continue
        classes |= set(found.classes or ())
        protected |= found.roles
    return unknown, sorted(classes), frozenset(protected & roles)


def review_flow(
    ws: Any,
    state: Any,
    store: Any,
    rules: dict[str, Any],
    selection: Any,
    policy: dict[str, Any],
    review: dict[str, Any],
    subject: dict[str, Any],
    changes: list[dict[str, str]],
) -> dict[str, Any]:
    """The tier the current review subject earns, who is asked, who is carried, the rounds.

    Pure over the committed records and Git reads. Protected roles are never excused, and
    a unit that reads a selection with no ``protected_classes`` is protected and ``full``.
    """
    fp = review["review_subject_fingerprint"]
    roles = [r["role"] for r in policy["roles"]]
    unknown, classes, protected = _unit_protection(rules, selection, set(roles))
    reports = store.get_semantic_records("review-report.v1")
    subjects = _report_subjects(reports, state.run_id)
    previous = next((s for s in reversed(subjects) if s["fp"] != fp), None)
    raised = _raised(store, reports, previous["fp"]) if previous else []
    anchors = _review.anchor_records(ws)
    answers = _review.cap_answers(ws)
    line = anchors[-1] if anchors else None
    result = result_lineage(ws, state)[1]
    changed = [c["path"] for c in changes]
    tier_name, reason, code = _tiers.FULL, "no anchor facts", ""
    if unknown:
        reason = "protection is unknown for a selection that predates protected classes"
    elif line is not None and line["review_subject_fingerprint"] == fp:
        reason = "the subject is the anchor round"
    elif line is not None:
        product, spec = _reanchors_since(
            state, previous["fp"] if previous else line["review_subject_fingerprint"]
        )
        facts = _review.anchor_facts(line)
        base, base_why = (
            _memoized(
                ws,
                ("run-base", result, len(state.commits)),
                lambda: run_base_checked(ws, state, result),
            )
            if product
            else (None, "")
        )
        inputs = {
            "current": result,
            "changed": changed,
            "run_base": base,
            "open_findings": bool(raised),
            "adopted_reanchor": product,
            "spec_dir_changed": spec,
            "selection_changed": line["review_policy_fingerprint"]
            != review["review_policy_fingerprint"],
            "review_tier": selection.latest.get("review_tier"),
        }
        key = (
            "tier",
            rules["rules_version"],
            json.dumps(line, sort_keys=True),
            result,
            base,
            tuple(sorted(changed)),
            bool(raised),
            product,
            spec,
            inputs["selection_changed"],
            inputs["review_tier"],
        )
        found = _memoized(
            ws, key, lambda: _tiers.classify(ws.git, rules, facts, **inputs)
        )
        tier_name, reason, code = found.name, found.reason, found.code
        if base_why and tier_name == _tiers.FULL:
            reason = f"{reason} ({base_why})"
    if line is None and reason == "no anchor facts":
        skipped = next(
            (
                c.trailers["Supervisor-Anchor-Skipped"]
                for c in reversed(state.commits)
                if "Supervisor-Anchor-Skipped" in c.trailers
            ),
            None,
        )
        if skipped:
            reason = f"no anchor facts: {skipped}"
    tier_name, reason, code = corrected_tier(
        state.commits, line["anchor_result"] if line is not None else None,
        (tier_name, reason, code),
    )
    plain = [r for r in roles if r not in protected]
    if tier_name == _tiers.WORDING_ONLY:
        asked: list[str] = []
    elif tier_name == _tiers.REBASE:
        asked = [r for r in plain if r == "adversarial-reviewer"]
    elif tier_name == _tiers.MINOR_FIX:
        asked = [r for r in plain if any(f["role"] == r for f in raised)]
    else:
        asked = list(plain)
    delta, delta_bases = role_deltas(
        tier_name,
        code,
        line["anchor_result"] if line is not None else "",
        asked,
        raised,
        lambda r: reviewed_result(ws, state, r, result),
    )
    digest = None
    if line is not None:
        body = _admission.canonical_line(line)
        digest = hashlib.sha256(
            body + b"\0" + subject["acceptance_fingerprint"].encode() + b"\0"
            + rules["rules_version"].encode()
        ).hexdigest()
    current = {"fp": fp, "acceptance": subject["acceptance_fingerprint"]}
    round_fps, is_round = _round_subjects(store, reports, subjects, current, state.commits)
    count = len(round_fps)
    reported = fp in {s["fp"] for s in subjects}
    extensions = extensions_granted(answers)
    return {
        "tier": tier_name,
        "reason": reason,
        "roles": roles,
        "protection_unknown": unknown,
        "protected_classes": classes,
        "protected_roles": sorted(protected),
        "asked_roles": asked,
        "excused_roles": [] if tier_name == _tiers.FULL else [r for r in plain if r not in asked],
        "delta": delta,
        "delta_bases": delta_bases,
        "delta_base": line["anchor_result"] if line is not None else None,
        "anchor_round": line["round"] if line is not None else None,
        "classifier_digest": digest,
        "round_count": count,
        "rounds_with_current": count + (0 if reported or not is_round else 1),
        "current_is_round": is_round,
        "round_cap": int(rules["code_review_round_cap"]) + extensions,
        "answered_caps": len(answers),
        "stalled": _stalled(store, reports, round_fps, state.commits),
    }


def corrected_tier(
    commits: list[Any], anchor_result: str | None, tier: tuple[str, str, str]
) -> tuple[str, str, str]:
    """*tier* as ``(name, reason, code)``, or ``full`` with no failed-predicate code when an
    owner correction follows the anchor.

    Clearing the code is what stops a correction from leaving a per-role delta in place.
    """
    correction = max((i for i, c in enumerate(commits)
                      if c.operation == "correction"), default=-1)
    anchor = next((i for i, c in enumerate(commits)
                   if anchor_result is not None and c.sha == anchor_result), -1)
    if correction > anchor:
        return _tiers.FULL, "an owner correction invalidated earlier review", ""
    return tier


REVIEWED_TRAILER = "Supervisor-Reviewed-Result"
_COMMIT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def reviewed_result(ws: Any, state: Any, role: str, result: str) -> str | None:
    """The result commit *role*'s latest admitted report reviewed, or ``None``.

    The supervisor writes it as a trailer on the report's own ``review`` commit, read from
    the result lineage before any commit of the admission moved it. A role with no report, a
    report with no recorded result (an ``unable`` or ``indeterminate`` report records none),
    a malformed record, a base equal to *result* (an empty range), or a result that does not
    descend from it has no derivable base, so the role is asked for the whole change.
    """
    prefix = f"review:{role}:"
    latest = next(
        (
            c
            for c in reversed(state.commits)
            if c.operation == "review" and c.step.startswith(prefix)
        ),
        None,
    )
    base = latest.trailers.get(REVIEWED_TRAILER) if latest is not None else None
    if base is None or not _COMMIT_ID.fullmatch(base) or base == result:
        return None
    try:
        return base if ws.git.is_ancestor(base, result) else None
    except Exception:  # noqa: BLE001 - a Git doubt is the whole change, never a guessed base
        return None


def role_deltas(
    tier: str,
    code: str,
    anchor_result: str,
    asked: list[str],
    raised: list[dict[str, Any]],
    reviewed: Callable[[str], str | None],
) -> tuple[dict[str, list[str]], dict[str, str]]:
    """``(finding ids, base)`` per asked role that takes a delta pass.

    ``rebase`` keeps the anchor result and no finding ids. ``minor-fix``, and ``full`` when
    the line ceiling or the anchor-path set alone failed, take each role's own reviewed
    result. Every other tier and reason, and any role with no derivable base, asks for the
    whole change.
    """
    if tier == _tiers.REBASE:
        return {r: [] for r in asked}, dict.fromkeys(asked, anchor_result)
    if tier != _tiers.MINOR_FIX and not (tier == _tiers.FULL and code in _tiers.DELTA_CODES):
        return {}, {}
    bases = {r: b for r in asked if (b := reviewed(r)) is not None}
    ids = {r: sorted(f["finding_id"] for f in raised if f["role"] == r) for r in bases}
    return ids, bases


def open_finding_pairs(ws: Any, view: dict[str, Any]) -> list[dict[str, str]]:
    """The open findings of the current subject as ``role``, ``report_id``, ``finding_id`` rows."""
    review = view["review_subject"]
    if review is None:
        return []
    store = ws.open_evidence()
    reports = store.get_semantic_records("review-report.v1")
    open_keys = {(f["role"], f["finding_id"]) for f in view["review"]["open_findings"]}
    return [
        row
        for row in _raised(store, reports, review["review_subject_fingerprint"])
        if (row["role"], row["finding_id"]) in open_keys
    ]


def _report_positions(ws: Any) -> dict[str, int]:
    """Each report's position (frame number) in the evidence log, derived by the supervisor."""
    es = sibling("_evidence_store.py")
    raw = ws.evidence_bytes()
    replay = es.replay_admitted_frames(raw[: raw.rfind(b"\n") + 1])
    found: dict[str, int] = {}
    for number, (_tx, records) in enumerate(replay["frames"]):
        for record in records:
            if isinstance(record, dict) and "report_id" in record and "findings" in record:
                found.setdefault(str(record["report_id"]), number)
    return found


def _build_carry(
    role: str,
    *,
    flow: dict[str, Any],
    review: dict[str, Any],
    policy: dict[str, Any],
    reports: list[dict[str, Any]],
    carries: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """The ``review-carry.v1`` that stands in for *role*'s latest report, or ``None``.

    Tries a carry of the role's latest report, then of its latest carry, and keeps the
    first one the carry resolver would count; with neither, the role is asked instead.
    """
    contracts = sibling("_review_contracts.py")
    selection = sibling("_review_selection.py")
    fp = review["review_subject_fingerprint"]
    earlier = [
        c
        for c in carries
        if contracts.validate_review_carry_dict(c)[0]
        and c["role"] == role
        and c["review_subject_fingerprint"] != fp
    ]
    held = [
        r
        for r in reports
        if r.get("role") == role and r["subject"]["review_subject_fingerprint"] != fp
    ]
    if not held:
        return None
    sources = [{"from_report_id": held[-1]["report_id"]}]
    if earlier:
        sources.append({"from_carry_id": earlier[-1]["carry_id"]})
    for source in sources:
        record: dict[str, Any] = {
            "schema_version": 1,
            "role": role,
            "review_subject_fingerprint": fp,
            "review_policy_fingerprint": review["review_policy_fingerprint"],
            "tier": flow["tier"],
            "anchor_round": flow["anchor_round"],
            **source,
            "classifier_digest": flow["classifier_digest"],
        }
        record["carry_id"] = contracts.carry_id_of(record)
        carried, _why = selection.resolve_carried_report(
            role,
            review_subject=review,
            policy=policy,
            reports=reports,
            carries=[*carries, record],
            expected_tier=flow["tier"],
            expected_classifier_digest=flow["classifier_digest"],
            protected_roles=frozenset(flow["protected_roles"]),
        )
        if carried is not None:
            return record
    return None


def _carries_to_write(ws: Any, state: Any, view: dict[str, Any]) -> list[dict[str, Any]]:
    """The carries the current subject still needs: one per excused role with no carry yet."""
    flow, review = view["flow"], view["review_subject"]
    if flow is None or review is None or not flow["excused_roles"] or flow["anchor_round"] is None:
        return []
    store = ws.open_evidence()
    reports = store.get_semantic_records("review-report.v1")
    carries = store.get_semantic_records("review-carry.v1")
    policy = _review.current_policy(ws, state, view["selection"]["key"])
    fp = review["review_subject_fingerprint"]
    have = {c["role"] for c in carries if c.get("review_subject_fingerprint") == fp}
    pending = {
        d["role"]
        for d in view["review"]["obligations"]
        if d["decision"] == "mandatory-report-unsatisfied"
    }
    records = []
    for role in flow["excused_roles"]:
        if role not in pending or role in have or role in flow["protected_roles"]:
            continue
        record = _build_carry(
            role, flow=flow, review=review, policy=policy, reports=reports, carries=carries
        )
        if record is not None:
            records.append(record)
    return records


def commit_carries(ws: Any, state: Any) -> None:
    """Write one ``review-carry.v1`` per excused role as one supervisor ``review`` step."""
    view = readiness(ws, state)
    records = _carries_to_write(ws, state, view)
    if not records:
        raise Refusal("no-progress", "skill maintainer", "no review carry is due")
    review = view["review_subject"]
    fingerprint = review["delivery_subject_ref"]["acceptance_fingerprint"]
    ids = hashlib.sha256("\0".join(sorted(r["carry_id"] for r in records)).encode()).hexdigest()
    step = f"carry:{review['review_subject_fingerprint'][-24:]}:{ids[:16]}"

    def write(store: Any, issuer: Any, grant: Any, sink: Any) -> None:
        for record in records:
            store.append_semantic_records(
                [record],
                transaction_id=f"tx:{step}:{record['role']}",
                acceptance_fingerprint=fingerprint,
                issuer=issuer,
                grant=grant,
                audit_sink=sink,
            )

    try:
        evidence = ws.evidence_append(writer=write)
    except Exception as exc:  # noqa: BLE001 - every review-record refusal names its own code
        code = getattr(exc, "denial_code", None) or type(exc).__name__
        raise Refusal("review-record-refused", "controller", str(code)) from exc
    ws.git.build_commit(
        run_id=state.run_id,
        step=step,
        operation="review",
        appends={"evidence.jsonl": evidence},
        summary="record review carries",
        known_steps=state.steps,
    )


def readiness(ws: Any, state: Any) -> dict[str, Any]:
    """Readiness from the approval pair, criteria verdicts, and review readiness."""
    subject = delivery_subject(ws, state)
    fingerprint = subject["acceptance_fingerprint"]
    ids = criteria(ws)
    store = ws.open_evidence()
    verdicts = store.evaluate_verdicts(
        _properties(state, ids), fingerprint, sibling("_acceptance.py")
    )
    by_criterion = {ac: v["verdict"] for ac, v in zip(ids, verdicts, strict=True)}
    gated = any(
        r["acceptance_fingerprint"] == fingerprint and r["observation"]["type"] == "gate"
        for r in state.receipts
    )
    gates_failed = any(
        r["acceptance_fingerprint"] == fingerprint and r["lineage"]["criterion_ref"] == GATES_RUN
        for r in state.receipts
    )
    changes = changed_files(ws, state)
    rules = _review.load_rules()
    selection = _review.selection_status(
        ws,
        rules,
        _review.selection_key(subject["acceptance_fingerprint"], [c["path"] for c in changes]),
    )
    review: dict[str, Any] | None
    flow: dict[str, Any] | None = None
    if selection.required:
        # No usable record: nothing is eligible until the controller selects.
        review = None
        review_state: dict[str, Any] = {
            "acceptance_eligible": False,
            "obligations": [],
            "open_findings": [],
        }
    else:
        policy = _review.resolve_policy(rules, selection.latest)
        review = review_subject(ws, state, subject, policy, changes)
        flow = review_flow(ws, state, store, rules, selection, policy, review, subject, changes)
        carrying = bool(flow["excused_roles"]) and flow["classifier_digest"] is not None
        review_state = sibling("_review_disposition.py").review_readiness(
            store,
            review_subject=review,
            review_policy=policy,
            carry_tier=flow["tier"] if carrying else None,
            classifier_digest=flow["classifier_digest"] if carrying else None,
            protected_roles=frozenset(flow["protected_roles"]),
        )
    supported = all(v == "supported" for v in by_criterion.values())
    return {
        "review_budget": state.review_budget,
        "ready": supported and not gates_failed and bool(review_state["acceptance_eligible"]),
        "gates_failed": gates_failed,
        "acceptance_fingerprint": fingerprint,
        "criteria": by_criterion,
        "gates_ran_for_subject": gated,
        "review_subject": review,
        "review": review_state,
        "flow": flow,
        "selection": {
            "key": selection.key,
            "required": selection.required,
            "sequence": selection.sequence,
            "candidates": _review.candidates(rules),
            "changed_files": changes,
        },
    }


def review_budget_action(view: dict[str, Any], *, retained_caps: bool = True) -> Any:
    """Refuse dispatch against the cumulative budget supplied by the run store.

    The owning loop carries the pre-admission review identity into this view.
    For every unit this refuses at the budget's phase limit (once three rounds
    leave findings open) and its repairs limit; a one-round owner extension
    lifts both. The retained caps apply here only when ``retained_caps`` is
    true: the supervisor's dispatch callers pass false and leave them to
    ``review-artifact.py record``. The supervisor's ``code_review_round_cap``
    additionally bounds unprotected units.
    """
    if "review_budget" not in view:
        return None
    artifact = _supervisor("review-artifact.py")
    try:
        budget = copy.deepcopy(view["review_budget"])
        artifact.validate_review_budget(budget)
        refusal = artifact.review_budget_refusal(
            budget, phase="implementation", retained_caps=retained_caps,
        )
    except artifact.ArtifactError as exc:
        return _loop.Action("refusal", refusal=Refusal(exc.code, "controller", exc.code))
    if refusal is None:
        return None
    # The readiness evaluator owns the current open set, including findings
    # raised on earlier subjects which a later report has not closed.
    refusal["open_findings"] = view["review"]["open_findings"]
    return _loop.Action(
        "refusal", refusal=Refusal(
            "review-budget-exhausted", "owner", json.dumps(refusal, sort_keys=True),
        ),
    )


def readiness_action(ws: Any, state: Any) -> Any:
    """Evidence, review, or repair work while the run is not ready; None when ready."""
    view = readiness(ws, state)
    if view["ready"]:
        return None
    fingerprint = view["acceptance_fingerprint"]
    if view["gates_failed"]:
        return _loop.Action(
            "request",
            _loop.human_decision(
                ws,
                state,
                "gates-failed",
                "Gates failed on this product without naming a criterion. Replan repair work.",
                key=fingerprint,
            ),
        )
    unsupported = sorted(ac for ac, v in view["criteria"].items() if v != "supported")
    if unsupported:
        if not view["gates_ran_for_subject"]:
            return _loop.Action(
                "request",
                _loop.make_request(
                    ws,
                    state,
                    "run-gates",
                    f"gates:{fingerprint[:24]}",
                    acceptance_fingerprint=fingerprint,
                    criteria=list(view["criteria"]),
                ),
            )
        return _loop.Action(
            "request",
            _loop.human_decision(
                ws,
                state,
                "criteria-unsupported",
                "Gates ran on this product and these criteria are not supported: "
                + ", ".join(unsupported)
                + ". Replan repair work or amend the spec.",
                key=fingerprint,
            ),
        )
    selection = view["selection"]
    if selection["required"]:
        return _loop.Action("request", _selection_request(ws, state, view))
    review = view["review_subject"]
    subject_fp = review["review_subject_fingerprint"]
    reports = ws.open_evidence().get_semantic_records("review-report.v1")
    flow = view["flow"]
    if _carries_to_write(ws, state, view):
        # The supervisor writes the carries itself before it asks anyone for anything.
        return _loop.Action("review-carry")
    due = [
        d["role"]
        for d in view["review"]["obligations"]
        if d["decision"] == "mandatory-report-unsatisfied"
    ]
    for decision in view["review"]["obligations"]:
        role = decision["role"]
        if decision["decision"] == "mandatory-report-unsatisfied":
            # Budget exhaustion must offer the owner a decision even when
            # a protected repair has not received its replacement report yet.
            budget_action = review_budget_action(view, retained_caps=False)
            if budget_action is not None:
                capped = _cap_action(ws, state, view) if flow is not None else None
                return capped if capped is not None else budget_action
            if len(due) > 1:
                # Roles due together on one subject are asked in one request, so one
                # dispatch round answers them all.
                return _loop.Action("request", _batch_request(ws, state, view, due, reports))
            return _loop.Action(
                "request",
                _loop.make_request(
                    ws,
                    state,
                    "review-role",
                    _review_step(reports, role, subject_fp),
                    role=role,
                    review_subject_fingerprint=subject_fp,
                    review_subject=review,
                    **_delta(flow, role),
                ),
            )
        if decision["decision"] == "finding-assessment-required" and not due:
            # Assessments follow recording: a role still owed a report is asked first.
            assessed = {
                (a["report_id"], a["finding_id"])
                for a in ws.open_evidence().get_semantic_records("finding-assessment.v1")
                if a["assessment"] != "indeterminate"
            }
            current = _current_report(reports, role, subject_fp)
            for finding in current["findings"] if current else []:
                if (current["report_id"], finding["finding_id"]) not in assessed:
                    return _loop.Action(
                        "request",
                        _loop.make_request(
                            ws,
                            state,
                            "assess-finding",
                            f"assess:{current['report_id']}:{finding['finding_id']}",
                            role=role,
                            review_subject_fingerprint=subject_fp,
                            report_id=current["report_id"],
                            finding_id=finding["finding_id"],
                        ),
                    )
    capped = _cap_action(ws, state, view)
    if capped is not None:
        return capped
    open_ids = sorted({f["finding_id"] for f in view["review"]["open_findings"]})
    return _loop.Action(
        "request",
        _loop.human_decision(
            ws,
            state,
            "review-not-eligible",
            "Review readiness is not acceptance eligible: a supported finding is open or an "
            "obligation cannot be decided"
            + (f" (open findings: {', '.join(open_ids)})" if open_ids else "")
            + ". Replan repair work, answer accept-risk with a risk-owner authority "
            "reference and the finding ids to accept, or answer reselect-review with an "
            "owner authority reference to choose the reviewers again.",
            key=subject_fp,
            selection_key=selection["key"],
        ),
    )


def _review_step(reports: list[dict[str, Any]], role: str, subject_fp: str) -> str:
    """The step a role's next report on the subject commits under: ``review:<role>:<fp24>:<n>``."""
    sequence = 1 + sum(
        1
        for r in reports
        if r["role"] == role and r["subject"]["review_subject_fingerprint"] == subject_fp
    )
    return f"review:{role}:{subject_fp[-24:]}:{sequence}"


def _delta(flow: dict[str, Any], role: str) -> dict[str, Any]:
    """A delta pass names the role's base and open findings; a protected role and every
    role without a derived base is asked for the whole change."""
    if role in flow["delta_bases"] and role not in flow["protected_roles"]:
        return {"delta_base": flow["delta_bases"][role], "repair_finding_ids": flow["delta"][role]}
    return {}


def batch_request_id(state: Any, subject_fp: str, roles: list[str]) -> str:
    """``review-batch:<fp24>:<n>:<roles8>``.

    *n* counts the ``review:`` commits already recorded on the subject, so a partial
    admission or a later batch gets a new id; an unchanged state yields the same one.
    """
    tag = f":{subject_fp[-24:]}:"
    recorded = sum(
        1
        for c in state.commits
        if c.operation == "review" and c.step.startswith("review:") and tag in c.step
    )
    roles8 = hashlib.sha256("".join(sorted(roles)).encode()).hexdigest()[:8]
    return f"review-batch:{subject_fp[-24:]}:{recorded}:{roles8}"


def _batch_request(
    ws: Any, state: Any, view: dict[str, Any], due: list[str], reports: list[dict[str, Any]]
) -> dict[str, Any]:
    """One ``review-batch`` request naming each due role, in roster order."""
    review = view["review_subject"]
    subject_fp = review["review_subject_fingerprint"]
    return _loop.make_request(
        ws,
        state,
        "review-batch",
        batch_request_id(state, subject_fp, due),
        roles=[
            {
                "role": role,
                "review_subject_fingerprint": subject_fp,
                "review_subject": review,
                **_delta(view["flow"], role),
            }
            for role in due
        ],
    )


def _cap_action(ws: Any, state: Any, view: dict[str, Any]) -> Any:
    """The ``review-stall`` or ``review-cap`` decision, or ``None`` when neither applies.

    The stall is checked first, so a unit that would raise both opens the stall. It applies
    on any unit once the rounds since its latest stall answer stall. The cap applies when
    the cumulative budget is exhausted, including protected units, or an unprotected unit
    reaches its round cap with a supported finding open.
    Findings show only as supervisor-derived references; when two share one,
    or one cannot be tied to its report, nothing is shown and the caller
    issues ``review-not-eligible`` with every finding left open.
    """
    flow = view["flow"]
    budget_action = review_budget_action(view, retained_caps=False)
    budget_limit = None
    if budget_action is not None:
        if budget_action.refusal.code != "review-budget-exhausted":
            return budget_action
        budget_limit = json.loads(budget_action.refusal.detail)["limit"]
    stalled = bool(flow.get("stalled"))
    if budget_limit is None and not stalled:
        if flow["protection_unknown"] or flow["protected_classes"]:
            return None
        if flow["round_count"] < flow["round_cap"]:
            return None
    if not view["review"]["open_findings"] and budget_limit is None:
        return None
    pairs = open_finding_pairs(ws, view)
    refs = [_review.cap_ref(p["report_id"], p["finding_id"]) for p in pairs]
    if (
        (not pairs and budget_limit is None)
        or len(pairs) < len(view["review"]["open_findings"])
        or len(set(refs)) != len(refs)
        or any(p["role"] not in flow["roles"] for p in pairs)
    ):
        return None
    positions = _report_positions(ws)
    entries = [
        {"cap_ref": ref, "role": p["role"], "evidence_sequence": positions[p["report_id"]]}
        for ref, p in zip(refs, pairs, strict=True)
    ]
    if budget_limit is not None:
        limit_description = f"The review budget reached its {budget_limit} limit, "
    elif stalled:
        limit_description = (
            f"The review has stalled after {flow['round_count']} rounds: the newest three "
            "rounds each kept a supported finding and the newest did not fall below the one "
            "before the last, "
        )
    else:
        limit_description = (
            f"The review ran {flow['round_count']} rounds and the cap is {flow['round_cap']}, "
        )
    answers = (
        "Answer extend-review with an owner authority reference to allow one more round, "
        "or reselect-review with an owner authority reference and the selection key "
        "to choose the reviewers again."
    )
    if budget_limit is None:
        answers += (
            " Or answer accept-risk with a risk-owner authority reference "
            "and the references to accept."
        )
    question = (
        limit_description
        + f"with {len(entries)} supported material findings still open; open_findings lists "
        "each by its reference, role, and evidence-log position. " + answers
    )
    return _loop.Action(
        "request",
        _loop.review_cap_decision(
            ws,
            state,
            question,
            round_count=flow["round_count"],
            selection_key=view["selection"]["key"],
            answered=flow["answered_caps"],
            open_findings=entries,
            budget_limit=budget_limit,
            reason="review-stall" if stalled else "review-cap",
        ),
    )


def _trailer_text(text: str) -> str:
    """*text* as one safe trailer value: printable ASCII, no leading space, bounded."""
    return re.sub(r"[^\x20-\x7e]", "?", text).strip()[:200]


def _anchor_line(
    ws: Any, state: Any, view: dict[str, Any], role: str, report: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    """``(anchor-facts line, why none)`` for the line this report completes.

    An anchor round is a round on whose subject every selected role has returned a report.
    A line is returned only when ``parse_anchors`` accepts it, so a line the parser would
    refuse never reaches the ledger. A failure to build or validate the facts records no
    line, so the next subject classifies ``full``, and *why* names the failure; the caller
    carries it as a trailer for ``status`` to show. A round that is not an anchor round
    returns an empty *why*.
    """
    flow, review = view["flow"], view["review_subject"]
    fp = review["review_subject_fingerprint"]
    unusable = ("unable", "indeterminate")
    if flow is None or not flow["current_is_round"] or report.get("terminal_status") in unusable:
        return None, ""
    if any(a["review_subject_fingerprint"] == fp for a in _review.anchor_records(ws)):
        return None, ""
    reported = {
        r["role"]
        for r in ws.open_evidence().get_semantic_records("review-report.v1")
        if r["subject"]["review_subject_fingerprint"] == fp
        and r.get("terminal_status") not in unusable
    } | {role}
    if not set(flow["roles"]) <= reported:
        return None, ""
    result = result_lineage(ws, state)[1]
    try:
        line = _review.anchor_record(
            ws.git,
            run_id=state.run_id,
            round_number=flow["rounds_with_current"],
            review_subject_fingerprint=fp,
            review_policy_fingerprint=review["review_policy_fingerprint"],
            anchor_result=result,
            run_base=run_base(ws, state, result),
            changed_paths=[c["path"] for c in view["selection"]["changed_files"]],
        )
        _review.parse_anchors(_admission.canonical_line(line))
    except Exception as exc:  # noqa: BLE001 - no anchor line only lowers what a later tier can save
        code = getattr(exc, "code", None) or getattr(exc, "detail", None)
        note = f" ({code})" if code else ""
        return None, _trailer_text(f"the anchor line was not recorded: {type(exc).__name__}{note}")
    return line, ""


def _selection_request(ws: Any, state: Any, view: dict[str, Any]) -> dict[str, Any]:
    """The ``review-role`` request asking the controller to select reviewers."""
    selection = view["selection"]
    # The subject lists the changed paths the controller selects from; its policy
    # fingerprint is a placeholder until a selection resolves one.
    pending = sibling("_review_selection.py").project_review_subject(
        delivery_subject(ws, state),
        changed_paths=selection["changed_files"],
        review_policy_fingerprint="review-selection-pending",
    )
    return _loop.make_request(
        ws,
        state,
        "review-role",
        f"select:{selection['key'][:24]}:{selection['sequence']}",
        candidates=selection["candidates"],
        selection_key=selection["key"],
        review_subject_fingerprint=pending["review_subject_fingerprint"],
        review_subject=pending,
    )


def _current_report(
    reports: list[dict[str, Any]], role: str, subject_fp: str
) -> dict[str, Any] | None:
    matching = [
        r
        for r in reports
        if r["role"] == role and r["subject"]["review_subject_fingerprint"] == subject_fp
    ]
    return max(matching, key=lambda r: r["lineage"]["sequence"]) if matching else None


def report_readiness(ws: Any, state: Any, request: dict[str, Any], result: dict[str, Any]) -> str:
    """Admit a run-gates, review-role, review-batch, or assess-finding result."""
    step = request["request_id"]
    view = readiness(ws, state)
    fingerprint = view["acceptance_fingerprint"]
    if request["kind"] == "run-gates":
        gate = result.get("gate")
        rows = result.get("criteria")
        if (
            not isinstance(gate, dict)
            or not isinstance(gate.get("passed"), bool)
            or not isinstance(rows, list)
        ):
            raise Refusal(
                "invalid-result", "controller", "a run-gates result needs gate and criteria"
            )
        _supervisor("_supervisor_tdd.py").validate_gate_claim(ws, state, gate)
        unattributed = not gate["passed"] and all(
            isinstance(row, dict) and row.get("outcome") == "pass" for row in rows
        )
        wanted = set(request["criteria"])
        receipts = []
        for row in rows:
            if (
                not isinstance(row, dict)
                or row.get("criterion_ref") not in wanted
                or row.get("outcome") not in ("pass", "fail")
            ):
                raise Refusal("invalid-result", "controller", "a criterion row is malformed")
            ac, outcome = row["criterion_ref"], row["outcome"]
            term = f"criterion:{ac}" if outcome == "pass" else f"criterion-fail:{ac}"
            receipts.append(
                _loop.receipt(
                    state,
                    step,
                    criterion=ac,
                    term=term,
                    observation="gate",
                    outcome=outcome,
                    fingerprint=fingerprint,
                )
            )
        if unattributed:
            # Gates failed without naming a criterion (a lint or typecheck, say):
            # recorded for the run so readiness asks for repair work.
            receipts.append(
                _loop.receipt(
                    state,
                    step,
                    criterion=GATES_RUN,
                    term="gates-failed",
                    observation="gate",
                    outcome="fail",
                    fingerprint=fingerprint,
                )
            )
        if not receipts:
            raise Refusal("invalid-result", "controller", "a run-gates result names no criterion")
        proof = (
            _supervisor("_supervisor_tdd.py").gate_proof(ws, state, request)
            if gate["passed"] else {}
        )
        evidence = ws.evidence_append(receipts)
        ws.git.build_commit(
            run_id=state.run_id,
            step=step,
            operation="evidence",
            **proof,
            appends={"evidence.jsonl": evidence},
            summary="record gate evidence",
            known_steps=state.steps,
        )
        return "evidence"
    if request["kind"] == "review-role" and "candidates" in request:
        return _report_selection(ws, state, request, result, view)
    bridge = sibling("_review_bridge.py")
    if request["kind"] == "review-batch":
        return _report_batch(ws, state, request, result)
    if request["kind"] == "review-role":
        if "selection" in result:
            raise Refusal(
                "invalid-result", "controller", "this request takes a report, not a selection"
            )
        report = result.get("report")
        if not isinstance(report, dict) or report.get("role") != request["role"]:
            raise Refusal(
                "invalid-result", "controller", "the report is not for the requested role"
            )
        return _record_report(
            ws, state, view, step, request["role"], report, result_lineage(ws, state)[1]
        )
    assessment = result.get("assessment")
    if (
        not isinstance(assessment, dict)
        or assessment.get("report_id") != request["report_id"]
        or assessment.get("finding_id") != request["finding_id"]
    ):
        raise Refusal("invalid-result", "controller", "the assessment is not for the request")
    denial = sibling("_review_assessment.py").check_proof_by_run(
        assessment, result_lineage(ws, state)[1]
    )
    if denial is not None:
        raise Refusal("review-record-refused", "controller", denial)
    reports = ws.open_evidence().get_semantic_records("review-report.v1")
    source = next(r for r in reports if r["report_id"] == request["report_id"])
    finding = next(f for f in source["findings"] if f["finding_id"] == request["finding_id"])

    def write_assessment(store: Any, issuer: Any, grant: Any, sink: Any) -> None:
        bridge.append_finding_assessment_bridge(
            store,
            assessment,
            report_id=request["report_id"],
            finding=finding,
            affected_criteria=list(finding.get("affected_acceptance_criteria", [])),
            transaction_id=f"tx:{step}",
            acceptance_fingerprint=fingerprint,
            issuer=issuer,
            grant=grant,
            audit_sink=sink,
        )
        _review.record_dispositions(
            ws, state, store, issuer, sink, subject=view["review_subject"], step=step
        )

    evidence = _append_evidence(ws, write_assessment)
    ws.git.build_commit(
        run_id=state.run_id,
        step=step,
        operation="review",
        appends={"evidence.jsonl": evidence},
        summary=f"record {request['kind']}",
        known_steps=state.steps,
    )
    return "review"


def _report_writer(
    ws: Any, state: Any, view: dict[str, Any], step: str, report: dict[str, Any]
) -> Callable[[Any, Any, Any, Any], None]:
    """The evidence writer for one role's report: the report, then the dispositions it owes."""
    persistence = sibling("_review_persistence.py")

    def write_report(store: Any, issuer: Any, grant: Any, sink: Any) -> None:
        persistence.append_current_review_report(
            store,
            report,
            transaction_id=f"tx:{step}",
            expected_subject=view["review_subject"],
            issuer=issuer,
            grant=grant,
            audit_sink=sink,
        )
        _review.record_dispositions(
            ws, state, store, issuer, sink, subject=view["review_subject"], step=step
        )

    return write_report


def _append_evidence(
    ws: Any, writer: Callable[[Any, Any, Any, Any], None]
) -> bytes:
    """The frames *writer* appends, with every review-record refusal named by its own code."""
    try:
        return ws.evidence_append(writer=writer)
    except Exception as exc:  # noqa: BLE001 - every review-record refusal names its own code
        code = getattr(exc, "denial_code", None) or type(exc).__name__
        raise Refusal("review-record-refused", "controller", str(code)) from exc


def _record_report(
    ws: Any,
    state: Any,
    view: dict[str, Any],
    step: str,
    role: str,
    report: dict[str, Any],
    reviewed: str,
) -> str:
    """Commit one role's report as one ``review`` step, with the anchor line it completes.

    *reviewed* is the result commit the request was issued against, read before any commit
    of this admission moved the result; the commit records it as a trailer.
    """
    evidence = _append_evidence(ws, _report_writer(ws, state, view, step, report))
    appends = {"evidence.jsonl": evidence}
    # A report that reviewed nothing records no reviewed result, so a re-ask is a whole change.
    reviewed_nothing = report.get("terminal_status") in {"unable", "indeterminate"}
    trailers: dict[str, str] = {} if reviewed_nothing else {REVIEWED_TRAILER: reviewed}
    line, skipped = _anchor_line(ws, state, view, role, report)
    if line is not None:
        appends[_review.ANCHORS_FILE] = _admission.canonical_line(line)
    elif skipped:
        trailers["Supervisor-Anchor-Skipped"] = skipped
    ws.git.build_commit(
        run_id=state.run_id,
        step=step,
        operation="review",
        trailers=trailers or None,
        appends=appends,
        summary="record review-role",
        known_steps=state.steps,
    )
    return "review"


def _report_batch(ws: Any, state: Any, request: dict[str, Any], result: dict[str, Any]) -> str:
    """Admit a ``review-batch`` result: every role checked, then one ``review`` commit per role.

    Nothing is written until every role's report has passed the checks the writer makes
    (envelope, subject, policy, evidence-store authority, content safety, transaction reuse),
    so a refusal leaves no evidence line and no commit. The roles then commit in roster
    order, each under the step and transaction its standalone report would use.
    """
    roles = [entry["role"] for entry in request["roles"]]
    entries = result.get("reports")
    given = (
        {e["role"]: e.get("report") for e in entries
         if isinstance(e, dict) and isinstance(e.get("role"), str)}
        if isinstance(entries, list) else {}
    )
    if (
        not isinstance(entries, list)
        or len(entries) != len(given)
        or sorted(given) != sorted(roles)
        or any(not isinstance(r, dict) or r.get("role") != role for role, r in given.items())
    ):
        raise Refusal(
            "invalid-result", "controller", "a review-batch result needs one report per role"
        )
    fingerprint = request["roles"][0]["review_subject_fingerprint"]
    view = readiness(ws, state)
    if view["review_subject"]["review_subject_fingerprint"] != fingerprint:
        raise Refusal("not-current-attempt", "controller", "the review subject changed")
    prior = ws.open_evidence().get_semantic_records("review-report.v1")
    steps = {role: _review_step(prior, role, fingerprint) for role in roles}

    def check_all(store: Any, issuer: Any, grant: Any, sink: Any) -> None:
        for role in roles:
            _report_writer(ws, state, view, steps[role], given[role])(store, issuer, grant, sink)

    _append_evidence(ws, check_all)  # a dry run on a private copy: the bytes are dropped
    reviewed = result_lineage(ws, state)[1]  # one issue-time result for every role in the batch
    for number, role in enumerate(roles):
        if number:
            state = _loop.derive(ws)
            view = readiness(ws, state)
        _record_report(ws, state, view, steps[role], role, given[role], reviewed)
    return "review"


def _report_selection(
    ws: Any, state: Any, request: dict[str, Any], result: dict[str, Any], view: dict[str, Any]
) -> str:
    """Admit a selection result as one ``review`` step appending ``review-selections.jsonl``."""
    if "report" in result or not isinstance(result.get("selection"), dict):
        raise Refusal("invalid-result", "controller", "a selection request takes a selection")
    rules = _review.load_rules()
    status = _review.selection_status(ws, rules, request["selection_key"])
    record = _review.admit_selection(rules, status, result["selection"])
    ws.git.build_commit(
        run_id=state.run_id,
        step=request["request_id"],
        operation="review",
        appends={_review.SELECTIONS_FILE: _admission.canonical_line(record)},
        summary="record review selection",
        known_steps=state.steps,
    )
    return "review"
