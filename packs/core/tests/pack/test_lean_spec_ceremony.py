"""Content pins for proportionate spec ceremony in new-spec and adversarial-reviewer.

Each test reads only the section its rule belongs in, so a copy of the sentence
elsewhere in the file cannot satisfy it.
"""

from __future__ import annotations

import re
from pathlib import Path

CORE = Path(__file__).resolve().parents[2]
NEW_SPEC = CORE / ".apm" / "skills" / "new-spec" / "SKILL.md"
SPEC_TEMPLATE = CORE / ".apm" / "skills" / "new-spec" / "assets" / "spec.md"
REVIEWER = CORE / ".apm" / "agents" / "adversarial-reviewer.md"


def _flat(text: str) -> str:
    """Collapse whitespace so wrapped prose matches a one-line phrase."""
    return re.sub(r"\s+", " ", text)


def _section(path: Path, heading: str) -> str:
    """Return a Markdown section from `heading` to the next heading of equal or higher level."""
    text = path.read_text(encoding="utf-8")
    level = len(heading) - len(heading.lstrip("#"))
    match = re.search(rf"^{re.escape(heading)}$", text, flags=re.MULTILINE)
    assert match is not None, f"{path.name}: missing heading {heading!r}"
    bound = re.compile(rf"^#{{1,{level}}} ", flags=re.MULTILINE)
    end = bound.search(text, match.end())
    return _flat(text[match.start() : end.start() if end else len(text)])


def _step(label: str) -> str:
    """Return one top-level numbered procedure step of new-spec, e.g. '4' or '6'."""
    text = NEW_SPEC.read_text(encoding="utf-8")
    match = re.search(rf"^{re.escape(label)}\. ", text, flags=re.MULTILINE)
    assert match is not None, f"new-spec: missing step {label}"
    end = re.compile(r"^(\d+[a-z]?\. |## )", flags=re.MULTILINE).search(text, match.end())
    return _flat(text[match.start() : end.start() if end else len(text)])


def _numbered_item(section: str, number: int) -> str:
    """Return item `number` of a numbered checklist inside a flattened section."""
    match = re.search(rf"(?<!\S){number}\. \*\*.*?(?= {number + 1}\. \*\*|$)", section)
    assert match is not None, f"missing checklist item {number}"
    return match.group(0)


def test_complexity_follows_protected_risk_trigger_or_mixed_shape() -> None:
    section = _section(NEW_SPEC, "## Proportionality")
    assert (
        "A spec is **complex** when its `Risk triggers:` header names `security-boundary`, "
        "`structural-interface`, `persistent-representation`, `destructive-operation`, or "
        "`data-transformation`, or its `Shape:` is written as `mixed`; every other spec is **standard**."
    ) in section
    assert "Where you cannot tell, the spec is complex." in section
    assert "A missing `Risk triggers:` line makes a spec complex; a missing `Shape:` line does not." in section
    assert "Only these three steps depend on the class" in section
    assert "run any step 3a or 5a work you skipped, and use the three-round cap from then on" in section
    text = NEW_SPEC.read_text(encoding="utf-8")
    assert text.index("## Session authoring") < text.index("## Proportionality") < text.index("## Procedure")
    assert "Record nothing new in the spec" in section


def test_standard_spec_relaxes_steps_3a_5a_and_7() -> None:
    section = _section(NEW_SPEC, "## Proportionality")
    assert "**Step 3a.** Skip the role-by-role assessment of the candidate roles and write the single line `none — <rationale>` when no durable surface changes." in section
    assert "**Step 5a.** Run the disconfirming check only when step 3 routed a `reaches-the-contract` claim." in section
    assert "**Step 7.** Surface to the owner after two review rounds that are not clean, instead of three." in section
    step7 = _step("7")
    assert step7.index("can't reach clean in 3") < step7.index(
        "A standard spec surfaces after two unclean rounds instead; see `## Proportionality`."
    )


def test_every_criterion_traces_to_outcome() -> None:
    step = _step("4")
    assert "Every acceptance criterion traces to a behavior `Outcome` names, a protected-class property, or a shared-substrate consumer class." in step
    assert "belongs in the plan's `Tests:`, not in the criteria." in step


def test_criteria_are_pruned_before_the_first_shaping_review() -> None:
    step = _step("6")
    prune = step.index("**Prune the criteria before the first dispatch.**")
    assert prune < step.index("Prefer an isolated `shaping-reviewer`")
    paragraph = step[prune : step.index("Prefer an isolated `shaping-reviewer`")]
    assert "fails step 4's trace" in paragraph
    assert "whose only check is that a sentence exists" in paragraph
    assert "cheap-with-an-oracle" not in paragraph


def test_review_findings_add_criteria_only_for_uncovered_behavior() -> None:
    step = _step("7")
    assert "Answer a sustained finding with a new criterion only when it shows an `Outcome` behavior, protected-class property, or shared-substrate consumer class that no existing criterion covers." in step
    assert "Otherwise tighten the criterion it cites, carry the fix in the plan's `Tests:` or `## Design (LLD)`, or take a cut or route answer from the `work-loop` DECIDE ladder." in step
    title = "a review finding adds a criterion only for an uncovered behavior"
    assert f"**{title[0].upper()}{title[1:]}.**" in step
    assert f"Step 7's rule that {title}, and its deletion pass, still bind those reviews." in _section(
        NEW_SPEC, "## Session authoring"
    )
    assert step.index("**A review finding adds a criterion only for an uncovered behavior.**") < step.index(
        "run one deletion pass"
    )


def test_agent_rules_may_defer_to_agents_md_but_never_do_stays_structural() -> None:
    step = _step("4")
    assert "`Never do` needs at least one *structural* entry" in step
    assert "write `none beyond effective AGENTS.md` rather than restating it" in step
    anti = _section(NEW_SPEC, "## Anti-patterns to refuse")
    assert "`Never do` needs at least one structural entry; `Always do` and `Ask first` may read `none beyond effective AGENTS.md`." in anti
    assert "Each of the three subsections needs at least one entry" not in anti
    template = _section(SPEC_TEMPLATE, "## Agent Rules")
    for heading in ("### Always do", "### Ask first"):
        assert "none beyond effective AGENTS.md" in _section(SPEC_TEMPLATE, heading), heading
    assert "none beyond effective AGENTS.md" not in _section(SPEC_TEMPLATE, "### Never do")
    assert "### Never do" in template


def test_reviewer_flags_over_specification_and_fixes_by_cutting() -> None:
    checks = _section(REVIEWER, "### Spec-stage checks (when a spec or plan changed in this PR)")
    item = _numbered_item(checks, 7)
    assert item.startswith("7. **Over-specification.**")
    assert "The `Fix:` cuts the criterion or moves it to the plan's `Tests:`; it never asks for another criterion." in item
    for category in (
        "traces to no behavior the spec's `Outcome` names",
        "no consumer class check 6 covers",
        "pins an internal invariant, helper, or defensive edge case no user or caller observes",
        "restates a rule the effective `AGENTS.md` already owns",
        "adds an abstraction, dependency, or scope nobody requested",
        "name that criterion in the `Fix:` rather than asking for a new one",
    ):
        assert category in item, category


def test_second_read_is_scoped_and_findings_are_never_manufactured() -> None:
    section = _section(REVIEWER, "## Rationalizations we refuse")
    assert "when the review is mixed-mode, the spec's `Risk triggers:` is not `none`, or the diff fires a `work-loop` risk trigger" in section
    assert "never manufacture a Concern or Nit to justify a second pass" in section
    assert "On any other change, one thorough pass that finds no mechanical defect is the expected result" in section
    assert "One pass is suspicious, not evidence. The first read primes your guesses; the second checks them. Read again before returning `Clean — ready to commit.` |" not in section


def test_function_level_premature_extraction_is_not_flagged() -> None:
    section = _section(REVIEWER, "## What not to flag")
    assert (
        "**Premature extraction.** Do not ask to extract a function-level helper or wrapper "
        "used at fewer than three call sites in the diff and the code it touches."
    ) in section
    assert "A structural extraction" in section


def test_drift_check_uses_follow_ons_not_new_deferrals() -> None:
    checks = _section(REVIEWER, "### Implementation-stage checks (when code changed in this PR)")
    item = _numbered_item(checks, 5)
    assert "an unchecked criterion on a shipping spec is a Blocker" in item
    assert "A `(deferred: <anchor>)` marker this PR adds is a Blocker too" in item
    assert "Each `Follow-ons` entry names an owner and a stable artifact or external evidence reference that resolves." in item
    assert "A marker in a spec already `Shipped` on the base branch stays legal and still resolves" in item
    assert "or carries an inline `(deferred: <anchor>)` marker" not in item
