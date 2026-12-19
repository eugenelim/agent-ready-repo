"""Source checks for the work-loop cost-reduction guidance.

Each test pins one shipped rule by reading the source file it lives in, so
removing or contradicting the rule turns the test red.
"""

from __future__ import annotations

import re
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parents[3]
AGENTS = PACK_ROOT / ".apm/agents"
WORK_LOOP = PACK_ROOT / ".apm/skills/work-loop"


def flat(text: str) -> str:
    """Collapse whitespace so an assertion pins the sentence, not its wrap."""
    return re.sub(r"\s+", " ", text)


def read(path: Path) -> str:
    """Return a source file's text with whitespace collapsed."""
    return flat(path.read_text(encoding="utf-8"))


def test_code_review_bounds_are_named_for_every_unit() -> None:
    """The schema and the readiness docstring name every code-review bound."""
    schema = read(WORK_LOOP / "references/state-schema.md")
    assert (
        "Code-review rounds are bounded for every unit by the budget's phase limit (refusal "
        "once three rounds leave findings open), its repairs limit and its retained caps, and "
        "for unprotected units also by the supervisor's `code_review_round_cap`. A one-round "
        "owner extension lifts the phase and repairs limits" in schema
    )
    readiness = read(WORK_LOOP / "scripts/_supervisor_readiness.py")
    assert (
        "For every unit this refuses at the budget's phase limit (once three rounds leave "
        "findings open) and its repairs limit; a one-round owner extension lifts both." in readiness
    )
    assert "dispatch callers pass false and leave them to ``review-artifact.py record``" in readiness
    for text in (schema, readiness):
        assert "code_review_round_cap`` alone" not in text
        assert "`code_review_round_cap` alone" not in text


def test_adjudicator_stop_signal_keeps_both_conditions() -> None:
    """The stop signal fires for an indeterminate record or a malformed report."""
    text = read(AGENTS / "finding-adjudicator.md")
    assert (
        "Emit the indeterminate stop signal only in one of two cases: the "
        "indeterminate audit has at least one record, or the source report is "
        "too malformed to establish finding boundaries."
    ) in text
    assert "return an indeterminate stop for the malformed report" in text


def test_supervisor_names_the_route_each_cap_bounds() -> None:
    """Each review cap names the one route it bounds."""
    text = read(WORK_LOOP / "references/supervisor.md")
    assert "`code_review_round_cap` bounds supervised code review." in text
    assert (
        "`max_review_retries` bounds pre-approval, light-mode and spec-stage review"
        in text
    )
    assert "carries no code-review round limit of its own" in text


SKILL = WORK_LOOP / "SKILL.md"
SESSION_LOOP = WORK_LOOP / "references/session-loop.md"

LOOP_PROCEDURE = WORK_LOOP / "references/loop-procedure.md"
DECIDE = WORK_LOOP / "references/decide.md"
FINISH_CHECKLIST = WORK_LOOP / "references/finish-checklist.md"

# Headings that left SKILL.md, and the reference that now holds each.
MOVED_HEADINGS = {
    "## Step 0. ORIENT": LOOP_PROCEDURE,
    "## Step 1. PLAN": LOOP_PROCEDURE,
    "## Step 2. EXECUTE": LOOP_PROCEDURE,
    "## Step 3. GATES": LOOP_PROCEDURE,
    "## Step 4. REVIEW": LOOP_PROCEDURE,
    "### Finding-adjudication gateway": LOOP_PROCEDURE,
    "## Termination": LOOP_PROCEDURE,
    "## FIX": LOOP_PROCEDURE,
    "## Step 5. DECIDE": DECIDE,
    "### Cut": DECIDE,
    "### Route": DECIDE,
    "### Fix": DECIDE,
    "### Hold": DECIDE,
    "### Review verdict record": DECIDE,
    "## Finish checklist": FINISH_CHECKLIST,
}


def body_words(path: Path) -> int:
    """Count words after the YAML frontmatter."""
    text = path.read_text(encoding="utf-8")
    if text.startswith("---"):
        text = text.split("---", 2)[2]
    return len(text.split())


def slug(heading: str) -> str:
    """GitHub-style anchor for a markdown heading's text."""
    text = re.sub(r"[`*_]", "", heading.lstrip("#").strip().lower())
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def routing_rows() -> list[tuple[str, str]]:
    """Return (condition, target) for each row of the conditional-reference table."""
    text = SKILL.read_text(encoding="utf-8")
    table = text.split("## Conditional-reference routing", 1)[1]
    rows = []
    for line in table.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 2 and not set(cells[0]) <= {"-"} and cells[0] != "Predicate":
            rows.append((cells[0], cells[1]))
    return rows


def test_skill_body_and_session_route_fit_their_word_bars() -> None:
    """The body is at most 4,500 words and the session route at most 6,000."""
    body = body_words(SKILL)
    assert body <= 4500, body
    route = body + len(SESSION_LOOP.read_text(encoding="utf-8").split())
    assert route <= 6000, route


def test_loop_procedure_links_only_from_supervised_or_light_mode_rows() -> None:
    """The loop procedure is reached only from a supervised or light-mode condition."""
    text = SKILL.read_text(encoding="utf-8")
    table_rows = [(c, t) for c, t in routing_rows() if "loop-procedure.md" in t]
    assert table_rows
    for condition, _ in table_rows:
        assert "supervised run" in condition or "light-mode run" in condition, condition
    link = re.compile(r"\]\(references/loop-procedure\.md(?:#[^)\s]*)?\)")
    selection = text.split("## Select execution method", 1)[1].split("## Select: light", 1)[0]
    in_rows = sum(len(link.findall(target)) for _, target in routing_rows())
    assert len(link.findall(text)) == len(link.findall(selection)) + in_rows
    assert "belongs to supervised runs" in flat(selection)


def test_no_routing_row_selects_supervision_by_risk_depth() -> None:
    """Risk depth never names the supervisor route in the routing table."""
    for condition, _ in routing_rows():
        lowered = condition.lower()
        assert not lowered.startswith("full mode"), condition
        assert "full-mode run" not in lowered and "full- or" not in lowered, condition


def test_moved_headings_live_in_their_new_reference() -> None:
    """Each moved heading is gone from SKILL.md and present in its new home."""
    skill = SKILL.read_text(encoding="utf-8")
    for heading, home in MOVED_HEADINGS.items():
        assert not re.search(rf"(?m)^{re.escape(heading)}$", skill), heading
        target = home.read_text(encoding="utf-8")
        assert re.search(rf"(?m)^{re.escape(heading)}$", target), (heading, home)


def _citation_files() -> list[Path]:
    """Every text file under the pack's runtime tree that can hold a prose citation."""
    suffixes = {".md", ".py", ".json", ".toml", ".sh", ".txt", ".yaml", ".yml"}
    return [p for p in (PACK_ROOT / ".apm").rglob("*") if p.is_file() and p.suffix in suffixes]


def test_no_citation_points_at_a_moved_skill_section() -> None:
    """No link or prose citation in the pack still sends a reader to SKILL.md for moved text."""
    moved = {slug(h) for h in MOVED_HEADINGS}
    prose = re.compile(r"SKILL\.md`?\s*(?:§|step\s*\d|Step\s*\d)")
    allowed_sections = ("Select", "Capture", "Context hygiene", "The self-coverage gate")
    for path in _citation_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        for target in re.findall(r"\]\(([^)\s]*SKILL\.md)#([^)\s]+)\)", text):
            if (path.parent / target[0]).resolve() == SKILL.resolve():
                assert target[1] not in moved, (path, target)
        in_work_loop = path.resolve().is_relative_to(WORK_LOOP.resolve())
        for match in prose.finditer(text):
            before = text[max(0, match.start() - 80): match.start()]
            if not in_work_loop and "work-loop" not in before:
                continue
            tail = text[match.start(): match.start() + 60]
            assert any(name in tail for name in allowed_sections), (path, tail)


def _skill_body() -> str:
    """SKILL.md above the routing table, whose rows link their targets directly."""
    return SKILL.read_text(encoding="utf-8").split("## Conditional-reference routing", 1)[0]


def _lead_names(text: str) -> set[str]:
    """Section headings and bold paragraph leads, without a trailing parenthetical."""
    names = set(re.findall(r"(?m)^#{2,3} (?:Step \d\. )?(.+)$", text))
    names |= {
        m.rstrip(".:")
        for m in re.findall(r"(?m)^(?:\d+[a-z]?\. |- )?\*\*([^*]{4,80}?)[.:]?\*\*", text)
    }
    return {re.sub(r"\s*\(.*\)$", "", name).strip() for name in names}


def _cites_home(text: str, start: int, end: int, home: Path) -> bool:
    """True when the citation at text[start:end] names its own home file nearby."""
    return home.name in text[max(0, start - 120): end + 120]


def test_skill_body_cites_moved_steps_by_their_new_file() -> None:
    """A step citation left in the body names the reference that now holds that step."""
    text = _skill_body()
    step = re.compile(
        r"\b(PLAN|EXECUTE|GATES|REVIEW|DECIDE) step \d+|\bStep ([0-5])\b|\bstep 8a\b"
    )
    for match in step.finditer(text):
        to_decide = match.group(1) == "DECIDE" or match.group(2) == "5"
        home = DECIDE if to_decide else LOOP_PROCEDURE
        assert _cites_home(text, match.start(), match.end(), home), match.group(0)


def test_skill_body_cites_moved_named_sections_by_their_new_file() -> None:
    """A named section or bold-lead rule that left the body is cited with its own home file.

    Single words such as stage names are excluded: they name the state flow, not a section.
    """
    text = _skill_body()
    own = _lead_names(SKILL.read_text(encoding="utf-8"))
    checked = 0
    for home in PROCEDURE_FILES:
        for name in _lead_names(home.read_text(encoding="utf-8")) - own:
            short = "-" not in name and len(name.split()) < 3
            # A short name is a section citation only in section form, such as "§ Route".
            pattern = rf"§\s*{re.escape(name)}\b" if short else re.escape(name)
            for match in re.finditer(pattern, text, 0 if short else re.IGNORECASE):
                checked += 1
                assert _cites_home(text, match.start(), match.end(), home), (name, home.name)
    assert checked, "expected at least the EXECUTE contract-grounding gate citation"


PROCEDURE_FILES = {LOOP_PROCEDURE, DECIDE, FINISH_CHECKLIST}


BODY_SET_HINT = (
    "The procedure set changed. Update PROCEDURE_FILES here and every hand-kept body set "
    "that scans SKILL.md plus the procedure files; list them with: "
    "grep -rl finish-checklist.md packs/*/tests tests tools --include='*.py'"
)


def _holds_procedure(path: Path) -> bool:
    """True when a reference carries a heading that left SKILL.md."""
    text = path.read_text(encoding="utf-8")
    return any(re.search(rf"(?m)^{re.escape(h)}$", text) for h in MOVED_HEADINGS) or bool(
        re.search(r"(?m)^## Step \d", text)
    )


def test_procedure_reference_set_matches_the_routing_table() -> None:
    """Absence checks across the suite scan SKILL.md plus the procedure files.

    A procedure file is any reference holding a heading that left SKILL.md, whatever
    routing row reaches it. When that set or the routing table's links to it change,
    this test reds so the hand-kept body sets in the other suites change with it.
    """
    expected = {path.name for path in PROCEDURE_FILES}
    on_disk = {p.name for p in (WORK_LOOP / "references").glob("*.md") if _holds_procedure(p)}
    assert on_disk == expected, (sorted(on_disk), BODY_SET_HINT)
    routed = set()
    for _, target in routing_rows():
        routed |= {n for n in re.findall(r"\]\(references/([^)#\s]+)", target) if n in on_disk}
    assert routed == expected, (sorted(routed), BODY_SET_HINT)


def test_compaction_levers_split_agent_and_owner() -> None:
    """The agent's lever is a fresh subagent or session; /compact is the owner's."""
    hygiene = flat(SKILL.read_text(encoding="utf-8").split("## Context hygiene", 1)[1].split("## Anti-patterns", 1)[0])
    assert "Your own lever is a fresh subagent or a fresh session per task" in hygiene
    assert "`/compact` and the host's auto-compaction settings are the owner's levers" in hygiene


def test_adjudication_reference_is_read_once_per_review_unit() -> None:
    """Both the body and the routing row say once per unit, before the first dispatch."""
    text = flat(SKILL.read_text(encoding="utf-8"))
    assert (
        "Read [`references/finding-adjudication.md`](references/finding-adjudication.md) once per "
        "review unit, before its first `finding-adjudicator` dispatch" in text
    )
    rows = [c for c, t in routing_rows() if "finding-adjudication.md" in t]
    assert rows == ["Once per review unit, before its first `finding-adjudicator` dispatch"]


LIGHT_MODE = WORK_LOOP / "references/light-mode.md"


def test_session_loop_saves_turns() -> None:
    """Chained gates, parallel probes, and absolute paths with inline environment."""
    text = read(SESSION_LOOP)
    assert "Run lint, typecheck and test as one chained command" in text
    assert "judge it by its exit status" in text
    assert "Run independent read-only probes" in text and "together in one parallel turn" in text
    assert "Use absolute paths and inline environment" in text
    assert "instead of separate `cd` or `export` turns" in text


def test_session_loop_owns_the_stall_rule_and_ledger_count_line() -> None:
    """The session loop states the stall comparison and the per-round ledger line."""
    text = read(SESSION_LOOP)
    assert re.search(r"(?m)^### Review stall$", SESSION_LOOP.read_text(encoding="utf-8"))
    assert "record its count as one line in the verification ledger" in text
    assert "every finding you accept as valid, whether you accept it directly or an adjudication sustains it" in text
    assert (
        "when each of the three most recent rounds has a count of at least 1 and the newest "
        "round's count is at least the count of the round two before it" in text
    )
    assert "Read the stall rule from those lines, never from memory" in text
    assert "`Review round 3 (subject abc1234): 2 supported`" in text
    assert "sustained`" not in text


def test_adjudication_reference_points_light_mode_at_the_stall_rule() -> None:
    """Light mode's divergence signal is the ledger count, not adjudication artifacts."""
    text = read(WORK_LOOP / "references/finding-adjudication.md")
    assert "[review stall rule](session-loop.md#review-stall)" in text
    lowered = text.lower()
    for phrase in ("trend across rounds", "read the trend", "from those adjudication artifacts"):
        assert phrase not in lowered, phrase


def test_light_mode_cites_the_stall_rule_and_asks_for_no_round_artifact() -> None:
    """Light mode points at the session rule and names no round-numbered file."""
    text = read(LIGHT_MODE)
    assert "[review stall rule](session-loop.md#review-stall)" in text
    for phrase in ("round-numbered", "Read the trend", "fewer and smaller", "round artifacts"):
        assert phrase not in text, phrase


def test_adjudicator_clean_sentence_excludes_a_malformed_report() -> None:
    """Exactly one output rule matches a malformed report: the stop signal, never clean."""
    text = read(AGENTS / "finding-adjudicator.md")
    assert (
        "If the source report's finding boundaries can be established and there are no "
        "sustained and no indeterminate findings, the main-loop result must be exactly the "
        "clean sentence below. A source report too malformed to establish finding "
        "boundaries never gets it:" in text
    )


def test_adjudicator_defines_malformed_one_way() -> None:
    """The stop rule, the clean rule and the self-check share one malformed definition."""
    text = read(AGENTS / "finding-adjudicator.md")
    assert text.count("too malformed to establish finding boundaries") == 3
    for loose in ("source report is malformed", "A malformed source report", "well formed"):
        assert loose not in text, loose
    assert "If there are no sustained and no indeterminate findings, the main-loop result" not in text


def test_supervisor_states_the_inspect_first_exception_for_execute_gates_report() -> None:
    """The inspect-first gate rule names its one exception."""
    text = read(WORK_LOOP / "references/supervisor.md")
    assert (
        "The controller inspects a gate execution's outcome before reporting, except "
        "through `execute-gates --report`, which reports only a passed outcome." in text
    )
    assert "`execute-gates <spec-dir> --request <id> --report <result.json>`" in text


def test_loop_procedure_directs_one_fresh_reviewer_per_batched_role() -> None:
    """A batch is answered role by role from fresh reviewers, never a continued context."""
    text = read(WORK_LOOP / "references/loop-procedure.md")
    assert (
        "Answer each role in a `review-batch` from its own freshly dispatched reviewer, "
        "never from a continued reviewer context" in text
    )
    assert "`review-batch` | Two or more roles" in read(WORK_LOOP / "references/supervisor.md")


def test_supervisor_reference_documents_every_cost_reduction_verb() -> None:
    """The supervisor reference names each verb and request the cost work added."""
    text = read(WORK_LOOP / "references/supervisor.md")
    assert "| `report <spec-dir> <result.json> --next` |" in text
    assert "`execute-gates <spec-dir> --request <id> --report <result.json>`" in text
    assert "`review-batch` | Two or more roles" in text
    assert (
        '`{"reports": [{"role": "...", "report": {...}}, ...]}`: exactly one entry per role '
        "in `roles`" in text
    )
    assert "opens a `review-stall` human decision" in text
