#!/usr/bin/env python3
"""Posture test for `.github/workflows/build-check.yml`'s job graph.

# STUB: AC13 — planned before code, then materialized during CODE-IMPLEMENTATION.

Pure stdlib, matching `tools/test-build-check-windows-workflow.py`.
(`tools/test-ci-security-workflow.py` is wired too, but imports PyYAML — tolerable
there because it runs only as a `tools/repo/build_gate_chain.py` chain step, not
inside the aggregator job.) Staying stdlib is load-bearing *here*: this runs inside
the aggregator job that wears the sole required status check, and a test that can
fail on a missing import is a test someone import-guards under pressure.

## Controls are matched as shell COMMAND WORDS, never as substrings

`docs/knowledge/observations/antipattern/2026-08.jsonl`: *"A test that pins a
security control by substring-matching the source cannot detect that control's
removal... it names where the control is CALLED, not what it DOES... an unmutated
assertion is an unverified one."*

Two earlier drafts of this file broke that rule and were each demonstrated to print
`✓ posture OK` against a workflow that verified nothing:

- draft 1 — every required token supplied by whole-line YAML comments;
- draft 2 — `run: echo "make build-check … SAST_DELEGATED=1 -- disabled"` (no comment
  needed at all), plus trailing `#` comments, `set +e`, un-`pipefail`'d pipelines,
  and `[ "$X" != "success" ] || echo ok` — a comparison with no consequent, which
  lets the aggregator report success with every gate failed.

So: comments are stripped to the first *unquoted* `#`; a control must be the
**command word** of a shell statement (after `!` and any leading `VAR=val`), not a
token anywhere in it; guard statements are checked for their **consequent**, not
just their condition; `set +e` and bare pipelines are rejected on guarded bodies;
and `--self-test` runs a mutation matrix whose id set is derived from the
fully-populated baseline, so the coverage claim is not computed from an empty input.

## Controls are pinned by STATEMENT EQUALITY, not by token containment

The deeper form of the same lesson, and the one that took longest to learn. Four
review rounds hardened `_invocation` by enumerating what must not appear in a
statement's argv — dry-run flags, redirect flags, command substitutions — and each
round found a way to reach `make` that is not an argv token at all:

- a shell assignment prefix — `MAKEFLAGS=-n make build-check …` (measured: exit 0,
  recipe printed, never run) and `PYTEST_ADDOPTS=--co python -m pytest …` (exit 0
  against a FAILING suite, and no `SKIPPED` lines, so the skip grep passes too);
- make flags that fake success rather than print — `-i` (`Error 1 (ignored)`) and
  `-t` (`Nothing to be done`), neither of which a dry-run denylist contained;
- expansions that are not `$(…)` — `${UNSET:--n}` (exempt from `set -u`, so it works
  unconditionally) and `$'\055n'`;
- YAML scalar folding — a plain multi-line or `>`-folded `run:` hands bash a trailing
  `-n` on a line the audit counted as a separate statement.

Every one of those is invisible to a check that asks "do the args contain X?" and
none survives a check that asks "is this statement, whitespace-normalised, exactly
the pinned text?". So each load-bearing invocation is pinned by **equality** via
`_pinned` — the technique the `comparison[*]` checks already used, which is why the
comparison loop was the one control none of these vectors defeated. `_invocation`
survives only for statements that legitimately vary (a `pip install "$pin"` whose
argument is read from the requirements file), and it now also rejects an assignment
prefix and the `${`/`$'` expansion forms.

The trade is deliberate: an equality pin fails when the workflow is edited, and the
implementer must update this file in the same commit. That is the intended coupling —
these five statements ARE the gate, and a change to one should not be silent.

## The ladder: each round pinned the innermost thing and left the next layer out free

Five review rounds each hardened this file correctly and each left a sibling dimension
unconstrained, so the next round found it. Read as a list, the rounds are one mistake:

| Pinned | Left free | The bypass |
| --- | --- | --- |
| the command word | argv tokens | `make -n build-check` |
| argv tokens | the whole statement | `MAKEFLAGS=-n make …` |
| the statement | the working directory | `working-directory: tools` |
| command words in a body | what a statement reads/writes | `echo "raise SystemExit(0)" > <this file>` |
| the action's ref | the action's inputs | `ref: main` — gates `main`, not the PR |

The next layers out are the runner image (`runs-on`, pinned here by equality) and the
Makefile targets themselves, which are beyond this file and are covered by
`tools/repo/build_gate_chain.py` and `tools/assert-sast-chain-reachable.py`. **A reader
adding an assertion should start by asking which layer is now outermost-unpinned**, not by
hardening the innermost one again.

The escape from the ladder is not a better denylist. It is to ask whether the thing being
constrained is **finitely enumerable**, and if so pin the whole set: the two aggregator
bodies, each checkout's `with:` mapping, the set of action refs. Set-equality needs no
enumeration of the tricks it excludes. Where the set genuinely varies — the
export-boundary body, a `pip install` whose argument is read from a requirements file —
the allowlist stays, and that is the honest limit of the technique.

## Any script claiming a payload was blocked MUST assert the payload applied

`_MUTATIONS` enforces this (`transform was a no-op — proves nothing`). Ad-hoc verification
scripts do not, and during this work two replace-strings silently failed to match the real
workflow — comment lines sat between the keys they targeted — after which one printed
"GREEN — regression" for a case that was in fact blocked. A transform that did not apply
produces the same output as a control that passed. This is the `_check_skip_integrity`
lesson in a different tool: **a verification that cannot produce a negative is not a
verification.**

## Deliberately NOT asserted, with the reason each is safe

Recorded so a later reviewer does not re-derive it, and so nobody "hardens" a
non-problem. Every entry that CAN be expressed as a mutation now is one — a prose
claim of "probed and safe" drifts from the code silently, and one entry here was
already wrong: folded scalars (`>-`) were recorded as probed-and-blocked when they
were in fact a live bypass. A recorded-as-verified negative is load-bearing exactly
because the next reviewer will not re-derive it, so a wrong entry costs more than a
missing one. What remains are the claims no mutation can express:

- `pytest -k nothing` / `--deselect` everything → pytest exits **5** (no tests
  collected), and that propagates through `| tee` under `pipefail`. Executed.
- `python -c pass`, `echo x > /dev/null` as extra guard statements → allowlisted,
  exit 0, and the comparisons still follow. No effect.
- `timeout-minutes: 0` → on a WORK job the job is cancelled, so `needs.<job>.result` is
  not `success` and the guard fires; on the AGGREGATOR the mechanism is different — the
  required check itself reports `cancelled`, which blocks the merge rather than allowing
  it. Fail-closed either way, but by two different routes, and the value of this block is
  that the next reviewer can trust the reason as written.
- `strategy.matrix` with an empty list → the job produces no instances and never
  reports; once AC2 requires it by name the PR hangs rather than merging. The
  sibling `gate-catalogue-tests` is the deliberate exception: it is OUTSIDE branch
  protection (the aggregator is the required check), so an empty or
  never-instantiated matrix yields `needs.gate-catalogue-tests.result` ≠ success
  and the aggregator's guard reddens the required check — fail-closed by a
  different route. On top of that, `sibling-matrix-shards` pins ≥ 2 entries, so
  the posture test itself reddens before any run reports anything.
- `uses: actions/checkout@main` → scanner-owned. zizmor ranks `unpinned-uses` HIGH
  and `.github/zizmor.yml` suppresses nothing, so do not add an assertion here.
- Backslash continuations in the GUARD body → the comparison becomes an argument to
  the previous command and the trailing `&& exit 1` then runs unconditionally: red,
  never green. (This is NOT true of the anchor, where the same trick hid a `-n` —
  which is why `_run_lines` joins continuations before splitting.)

Exit codes: 0 = pass, 1 = violations (or a self-test failure).
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from typing import TypedDict

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "build-check.yml"
PARITY_LINTER = REPO_ROOT / "tools" / "lint-ci-parity.py"


def _load_step_phases() -> dict[str, tuple]:
    """Load the roster without adding a module-scope third-party import."""
    spec = importlib.util.spec_from_file_location("_ci_parity_roster", PARITY_LINTER)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load roster from {PARITY_LINTER}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    phases: dict[str, tuple] = {}
    for name, entry in module.STEP_DISPOSITION.items():
        if (len(entry) == 2 and isinstance(entry[0], tuple)
                and isinstance(entry[1], tuple)):
            phases[name] = entry[1]
    return phases


STEP_PHASES = _load_step_phases()
GATE_MAIN_CHECKS = frozenset(
    name
    for name, phase in STEP_PHASES.items()
    if phase[0] == "CHECK" and phase[1][:1] == ("python",)
)
# Every PROVISIONING entry this file does NOT audit — all of them in a job
# other than gate-main — named one by one.
#
# A name-shape filter is what exempted them before, and a filter is silent: a
# gate-main provisioning step added later whose name happened to match one
# would drop out of the audited set with nothing failing. That is the
# "no weakening a guard to make a step pass" line in the spec's Agent Rules,
# arriving through the guard's own domain rather than through an assertion.
# Enumerated instead, so `provisioning-domain` below can fail when a named
# exclusion stops matching a step the workflow still has.
_PROVISIONING_NOT_AUDITED = frozenset({
    "<unnamed step in gate-sast>",
    "<unnamed step in gate-export-boundary>",
    "<unnamed step in gate-credbroker>",
    "<unnamed step in build-check>",        # aggregator checkout
    "Set up Python (gate-sast)",
    "Set up Python (gate-export-boundary)",
    "Set up Python (gate-credbroker)",
    "Set up Python (aggregator)",
    "Install tools dependencies (gate-export-boundary)",
    "Install agentbundle (editable) + pytest (gate-export-boundary)",
    "Install credbroker (editable, with crypto extra) (gate-export-boundary)",
    "Install credbroker (editable, with crypto extra) + pytest (gate-credbroker)",
    "Install SAST/SCA tools",
    "<unnamed step in gate-css-tokens>",
    "Set up Node (gate-css-tokens)",
    "Install web dependencies (gate-css-tokens)",
    # The sharded sibling's provisioning (spec ci-gate-main-carve-out-sibling).
    # Unconditional by design — the sibling follows test-corpus.yml's job shape,
    # not gate-main's `if:`-gated phase pattern, so none of these carries the
    # condition the gate-main phase audit below would demand.
    "<unnamed step in gate-catalogue-tests>",
    "Set up Python (gate-catalogue-tests)",
    "Install Python dependencies (gate-catalogue-tests)",
    "Materialize catalogue projections (gate-catalogue-tests)",
    "Probe provisioning (gate-catalogue-tests, fail closed, not skip)",
})
_ALL_PROVISIONING = frozenset(
    name for name, phase in STEP_PHASES.items() if phase[0] == "PROVISIONING"
)
_STALE_EXCLUSIONS = sorted(_PROVISIONING_NOT_AUDITED - _ALL_PROVISIONING)
if _STALE_EXCLUSIONS:
    raise SystemExit(
        "test-build-check-workflow: these PROVISIONING exclusions name no roster "
        "entry, so each covers nothing while still reading as deliberate — "
        "remove them or fix the name: " + ", ".join(_STALE_EXCLUSIONS)
    )
GATE_MAIN_PROVISIONING = _ALL_PROVISIONING - _PROVISIONING_NOT_AUDITED
GATE_MAIN_PHASE_NAMES = GATE_MAIN_CHECKS | GATE_MAIN_PROVISIONING


# The grant guard: a check that runs on one event only (its admitted condition ends with
# the clause below) and that sits right after checkout, before any step that runs the
# change's code. It declares no `python` dependency, so it is outside GATE_MAIN_CHECKS.
GUARD_STEP = "work-loop guard (run-grant AC-0019)"
_EVENT_CLAUSES = {
    GUARD_STEP: " && github.event_name == 'pull_request'",
}


def _derived_condition(phase: tuple, name: str = "") -> str:
    """Return the only admitted condition for one roster phase entry."""
    if phase[0] == "PROVISIONING":
        return "!cancelled()"
    if phase[0] == "CHECK":
        return "!cancelled()" + "".join(
            f" && steps.{step_id}.conclusion == 'success'"
            for step_id in phase[1]
        ) + _EVENT_CLAUSES.get(name, "")
    raise ValueError(f"unknown phase {phase[0]!r}")


def _yaml_scalar(value: str) -> str:
    """Remove one matching YAML quote pair without normalising the value."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def _on_block(text: str) -> str:
    """The `on:` mapping body — up to the next top-level key."""
    m = re.search(r"^on:\s*$", text, re.M)
    if not m:
        return ""
    nxt = re.search(r"^[A-Za-z]", text[m.end():], re.M)
    return text[m.end():m.end() + nxt.start()] if nxt else text[m.end():]


SELF_NAME = "tools/test-build-check-workflow.py"

AGGREGATOR_JOB_ID = "build-check"
AGGREGATOR_NAME = "make build-check"
# Exactly these, so no third run step can be added to the job that wears the required
# check. Two rather than one, so each carries an honest lint-ci-parity disposition.
AGGREGATOR_RUN_STEPS = (
    "Run the build-check.yml posture test",
    "Require every gate",
)
# APPENDED, not inserted: `_GUARD_BASE` is built from this tuple in list order and
# spliced into the fixture by exact text, so this order must match the fixture's
# guard-body comparison order or `_differential_failures` reports itself blind.
REQUIRED_WORK_JOBS = ("gate-main", "gate-sast", "gate-export-boundary",
                      "gate-credbroker", "gate-css-tokens", "gate-catalogue-tests")
EXPECTED_JOB_NAMES = {
    "gate-main": "gate-main",
    "gate-sast": "gate-sast",
    "gate-export-boundary": "gate-export-boundary",
    "gate-credbroker": "gate-credbroker",
    "gate-css-tokens": "gate-css-tokens",
    "gate-catalogue-tests": "gate-catalogue-tests",
    "build-check": "make build-check",
}
GATE_MAIN_PHASE_HEADER = (
    "    # gate-main has two ordered phases: provisioning first, then checks.\n"
    "    # A check runs only when every provisioning dependency it declares "
    "succeeded,\n"
    "    # so a broken install skips its dependents rather than reddening them.\n"
)

# spec/site-ci-contract-closure AC2. The seven site/catalogue modules that
# spec/build-check-coverage-gaps AC1 moved into gate-main. Enumerated HERE rather
# than derived from the Makefile on purpose: a roster read out of the thing being
# checked is circular — deleting a module from both Makefile and workflow would
# then pass. This list is the independent pin; Make/CI agreement is a separate
# concern owned by tools/lint-ci-parity.py's coverage layer.
SITE_TEST_MODULES = (
    "tools/test_validate_guides.py",
    "tools/test_check_guide_index.py",
    "tools/test_catalogue_navigation.py",
    "tools/test_documentation_entry_links.py",
    "tools/test_build_site_link_rewrites.py",
    "tools/test_check_rendered_site_links.py",
    "tools/test_build_site_routing.py",
)
# spec/site-ci-contract-closure AC4. The docs-palette contrast gate: the checker
# and its own suite. Registered so removing either from gate-main fails here.
CONTRAST_SCRIPTS = (
    "tools/check-docs-contrast.py",
    "tools/test_check_docs_contrast.py",
)

EXPECTED_PYTHON = '"3.11"'
# The runner is the outermost layer this file can reach: it decides what every
# pinned statement executes ON. A self-hosted value hands that to whoever runs the
# runner, so it is compared for equality and required to appear exactly once.
EXPECTED_RUNNER = "ubuntu-latest"
EXPECTED_CONCURRENCY_GROUP = (
    "build-check-${{ github.event_name == 'pull_request' "
    "&& github.ref || github.run_id }}"
)
# AC14(2): assert ZERO skips rather than matching skip REASONS. The three
# tree-shape guards in tools/test_check_artifact_contents.py say
# reason="engine package not present", which matches none of the reason tokens an
# earlier draft grepped for — so that draft's "standing signal" was blind to the
# exact skip it was written to catch. `^SKIPPED` in pytest's -rs summary is
# reason-agnostic and cannot be wrong about a reason nobody anticipated.
SKIP_ASSERT_PATTERN = "^SKIPPED"
_STRICT_SHELL = "set -euo pipefail"
# A control whose exit status is discarded gates nothing. Applied uniformly inside
# _invocation so every assertion inherits it — patching assertions one at a time
# is how three consecutive drafts each left a different one neuterable.
_DISCARDING_TAIL = re.compile(r"\|\||;\s*(true|:)\s*$|&\s*$")
# `_invocation` now reaches ONLY the bandit step's `pip install "$pin"` and its registry
# probe, so this set is scoped to what pip can actually receive. Make's fake-success
# flags (`-t`, `-i`, `-o`, `-W`) were briefly listed here and are removed: they are
# unreachable — no surviving call site invokes make — and worse, `-t` is pip's `--target`
# and `-i` its `--index-url`, so listing them would fail an ordinary mirror-URL edit.
# That is the same ambiguity that kept `-q` out (quiet to pip, "question" to make), and
# it applies identically. Make's flags are `_pinned`'s domain now, where equality needs
# no enumeration.
_NEUTERING_FLAGS = frozenset({"-n", "--dry-run"})
# Expansion forms that can reintroduce a flag no argv token equals. `$(`/backtick were
# the enumerated pair; `${UNSET:--n}` and `$'\055n'` are the two the enumeration
# missed, and `${…:-…}` is exempt from `set -u` so it needs no cooperating variable.
_EXPANSION_FORMS = ("$(", "`", "${", "$'")
# A guard body is a STRAIGHT LINE of allowlisted commands. This is deliberately an
# allowlist and not a denylist: three review rounds enumerated short-circuit forms
# (`exit 0`, `set +e`, `if false`, `exec`, `trap`) and each round found a sibling the
# last one missed — `exit` with no argument, `exit 00`, `while false; do`,
# `until true; do`, `for _ in ""; do`, `case x in`, `{ … } &`, `( … ) || true`. An
# allowlist makes the NEXT unenumerated form fail closed by default.
_GUARD_COMMANDS = frozenset({"[", "test", "echo", "python", "python3", "grep", "pytest"})
_BLOCK_WORDS = frozenset({
    "if", "then", "elif", "else", "fi", "while", "until", "for", "do", "done",
    "case", "esac", "select", "function", "{", "}", "(", ")", "exec", "trap",
    "eval", "source", ".", "return", "continue", "break",
})
_REDIRECT_FLAGS = frozenset({"-C", "--directory", "-f", "--file"})


def _key_re(key: str, indent: str = r"\s*") -> re.Pattern[str]:
    """A YAML key matcher that survives quoting and spacing.

    `'env':`, `"env":` and `env :` are the SAME key to YAML, to Actions, and to
    actionlint. Four separate regexes in this file matched only the bare spelling, so
    one quoted key defeated all of them — after the identical hole had already been
    found and fixed in `_has_if`, whose comment says "one edit would otherwise disable
    every if-check in this file". The fix stopped at that function. Every key
    assertion now shares this matcher so the CLASS is closed, not a spelling.
    """
    return re.compile(rf"^{indent}['\"]?{re.escape(key)}['\"]?\s*:", re.M)


# `paths:`/`paths-ignore:` anywhere inside the `on:` block, at ANY indent and in any
# quoting. An earlier draft hard-coded `[ ]{4}` and the bare spelling — the only key
# matcher in this file not going through `_key_re` — so `'paths':`, `"paths-ignore":`,
# a 6-space indent, and the `on.push` trigger each slipped past while the audit stayed
# green. Indent is deliberately unconstrained: the block is already scoped to `on:`,
# so any depth within it is a trigger option.
# Unanchored on purpose. `_key_re` pins a key to line start, so
# `pull_request: {branches: [main], paths: ['x']}` hid the filter mid-line while the
# bare block spelling above it kept `trigger-pull-request` satisfied. Matching after
# any whitespace, `{` or `,` sees the flow form too.
# Explicit-key (`? k` / `: v`) and escape-encoded (`"p\x61ths":`) key syntax, in
# either block or flow position. Both resolve to a normal key that every
# spelling-based matcher in this file misses.
_UNMODELLED_KEY_RE = re.compile(r'(?:^|[{,])[ \t]*\?[ \t]|"[^"\n]*\\[^"\n]*"\s*:', re.M)

_TRIGGER_PATHS_RES = (
    re.compile(r"(?:^|[\s{,])['\"]?paths['\"]?\s*:", re.M),
    re.compile(r"(?:^|[\s{,])['\"]?paths-ignore['\"]?\s*:", re.M),
)


# Step-level `env:` stays legal — the detect step and the guard need it — but its KEYS
# are pinned. `MAKEFLAGS: '-n'` on the anchor turns the whole chain into a recipe
# printer; `PYTHON: 'true'` wins over the Makefile's `PYTHON ?=` and substitutes the
# interpreter; `PYTHONOPTIMIZE: '1'` compiles out the inline asserts a step exists to
# guarantee. Allowlisted, so a new key fails closed.
_ALLOWED_STEP_ENV = frozenset({
    "PYTHONDONTWRITEBYTECODE", "PYTHONUTF8", "PYTHONIOENCODING",
    "BASE_SHA", "HEAD_SHA",
    "GATE_MAIN_RESULT", "GATE_SAST_RESULT", "GATE_EXPORT_BOUNDARY_RESULT",
    "GATE_CREDBROKER_RESULT", "GATE_CSS_TOKENS_RESULT",
    "GATE_CATALOGUE_TESTS_RESULT",
    # The sibling's dispatch step reads its shard through step env rather than a
    # `${{ }}` interpolation in the run body (which `no-interpolation-in-run`
    # forbids), so `CATALOGUE_SHARD` is the one matrix→shell channel the design admits.
    "CATALOGUE_SHARD",
})


# The five statements that ARE the gate, pinned verbatim. See the module docstring's
# STATEMENT EQUALITY section for why containment checks cannot hold this line.
PINNED_ANCHOR = "make build-check PACKS_DIR=packs SAST_DELEGATED=1"
PINNED_SAST = "make sast"
# A TUPLE of accepted spellings, not one string. `python -m pip` is the form this same
# workflow uses in three other steps, and pinning only the bare `pip` spelling would
# route an ordinary hygiene edit through a puzzling gate failure. Each alternative has
# to be equally safe, which is why the list stays short and is not padded with
# spellings nobody uses.
PINNED_SAST_INSTALL = (
    "pip install -r tools/requirements-sast.txt",
    "python -m pip install -r tools/requirements-sast.txt",
)
PINNED_TREE_PROBE = "test -d packages/agentbundle"
PINNED_EXPORT_PYTEST = (
    "python -m pytest tools/test_check_artifact_contents.py -q -rs 2>&1 "
    '| tee "$RUNNER_TEMP/out.txt"'
)
PINNED_POSTURE = f"python3 {SELF_NAME}"
# spec/site-ci-contract-closure AC2. These four statements are FIXED, and are held by
# WHOLE-BODY equality in the `*-body-exact` checks — not by `_pinned`, whose four
# statement-equality conjuncts were removed as non-independent (see the removal note
# at the checks). Argv membership alone accepted
# `python -m pytest --collect-only <modules>` and `… -q -k nope`, which collect or
# select nothing while every module name stayed present and the audit stayed clean.
PINNED_SITE_GUIDES_PYTEST = (
    "python -m pytest tools/test_validate_guides.py tools/test_check_guide_index.py "
    "tools/test_catalogue_navigation.py tools/test_documentation_entry_links.py"
)
PINNED_SITE_BUILD_PYTEST = (
    "python -m pytest tools/test_build_site_link_rewrites.py "
    "tools/test_check_rendered_site_links.py tools/test_build_site_routing.py "
    # spec/site-browser-quality-gate AC10/AC11. The browser gate itself lives in
    # pages.yml, which is not a required merge context; its construction test —
    # the spec allowlist, the matrix's route/width/theme contract, and the
    # DOCS_BASE agreement — runs HERE so the wiring is proven in a required one.
    # That module has since become the home for the site manifests' other
    # must-stay-in-relation pairs too, which are here for the same reason and not
    # for a browser-gate one: the `@astrojs/markdown-remark` version that
    # docs-site's manifest, its lockfile and astro's optional peer must agree on.
    "tools/test_browser_gate_subset.py"
)
PINNED_CONTRAST_CHECKER = "python3 tools/check-docs-contrast.py"
PINNED_CONTRAST_SUITE = "python -m pytest tools/test_check_docs_contrast.py -q"
PINNED_PAGES_CONCURRENCY = "python3 tools/test-pages-concurrency.py"
# The GENERIC form of the five pins above, keyed by job id, for work jobs whose
# gate is a whole step body rather than one statement. `gate-main`, `gate-sast` and
# `gate-export-boundary` carry the bespoke constants above; a job added later gets
# an entry here instead of a new assertion, which is why the emitted label is
# parameterised — `_family` collapses `job-statements-pinned[*]` to one family, so
# covering a fourth, fifth or tenth job costs no additional mutation.
#
# It pins the body as an ORDERED, EXACT list and the step's `working-directory`
# together, because the three ways this gate was measured to be defeatable are all
# invisible to a check on any one of them:
#   - deleting both controls (the import probe and the ^SKIPPED assertion) left the
#     step running the suite with nothing proving the [crypto] extra landed;
#   - deleting `working-directory` silently changed WHICH suite runs;
#   - `-k "not vault"` DESELECTS rather than skips, so it emits no SKIPPED line and
#     exits 0 — 32 tests gone, every gate green.
# All three audited clean before this pin existed.
# Functional-syntax TypedDict because `working-directory` is hyphenated and so
# cannot be a class-based field name. Annotating the map ends the mypy join of
# `str` and `tuple[str, ...]` values into `Sequence[str]`, which made
# `_want["step"]` fail `_step_named`'s `str` parameter.
_PinnedJob = TypedDict(
    "_PinnedJob", {"step": str, "working-directory": str,
                   "statements": tuple[str, ...]})
PINNED_JOB_STATEMENTS: dict[str, _PinnedJob] = {
    "gate-credbroker": {
        "step": "pytest credbroker (RFC-0023 Phase 1)",
        "working-directory": "packages/credbroker",
        "statements": (
            _STRICT_SHELL,
            'python -c "import cryptography, argon2"',
            'python -m pytest -rs 2>&1 | tee "$RUNNER_TEMP/credbroker-out.txt"',
            '! grep -Eq "^SKIPPED" "$RUNNER_TEMP/credbroker-out.txt"',
        ),
    },
}

# ── The sharded sibling (spec ci-gate-main-carve-out-sibling) ─────────────────
SIBLING_JOB_ID = "gate-catalogue-tests"
SIBLING_DISPATCH_STEP = "dispatch catalogue-test shard"
SIBLING_PROBE_STEP = "Probe provisioning (gate-catalogue-tests, fail closed, not skip)"
SIBLING_MATERIALIZE_STEP = "Materialize catalogue projections (gate-catalogue-tests)"
SIBLING_INSTALL_STEP = "Install Python dependencies (gate-catalogue-tests)"
# The two gate-main steps the carve-out moved. AC-0004's presence half is the
# dispatch-body pin below — the invocation set lives there, so a missing or
# extra invocation reddens `sibling-dispatch-body-exact` directly.
MOVED_STEP_NAMES = (
    "pytest catalogue-test carve-out destinations (RFC-0082)",
    "pytest shared-test dedup guard (pr-gate-suite-disposition)",
)
# The dispatch body, pinned by equality like the aggregator statements: the
# invocation set IS the moved gate, and set-equality over statements is the
# form no argv-level check can hold (see the STATEMENT EQUALITY section).
# Continuations are JOINED by `_run_lines`, so the 27-file tools group pins as
# ONE statement — the ADR-0101 one-pytest-process-per-invocation rail, held by
# the same pin that holds the invocation set.
PINNED_DISPATCH_BODY = (
    "case \"$CATALOGUE_SHARD\" in",
    "shard-1)",
    "python tools/lint-conformance-portability.py --root .",
    "python tools/lint-direct-code-table.py --root .",
    "python -m pytest tests/ -q",
    "python -c \"import httpx\"",
    ";;",
    "shard-2)",
    "python -m pytest packs/architect/tests/pack/ -q",
    "python -m pytest packs/platform-engineering/tests/skills/generate-iac/ -q",
    "python -m pytest packs/platform-engineering/tests/skills/release-loop/ -q",
    "python -m pytest packs/platform-engineering/tests/skills/prepare-release-handoff/ -q",
    "python -m pytest packs/platform-engineering/tests/skills/shared-environment/ -q",
    "python -m pytest packs/architect/tests/skills/architect-assess/ -q",
    "python -m pytest packs/architect/tests/skills/architect-design/ -q",
    "python -m pytest packs/core/tests/pack/ -q",
    "python -m pytest packs/core/tests/skills/workspace-status/ -q",
    "python -m pytest packs/credential-brokers/tests/pack/ -q",
    "python -m pytest tools/test_lint_agents_md_diataxis_block.py tools/test_lint_agents_md_legacy_block.py tools/test_lint_agents_md_risk_block.py tools/test_lint_agents_md_frontmatter_scope.py tools/test_precheck.py tools/test_lint_agents_md_local_gate.py tools/test_catalogue_curation_guard.py tools/test_contract_parity.py tools/test_marketplace_envelope_parity.py tools/test_guide_authoring_standard.py tools/test_guide_ledger_integrity.py tools/test_release_check.py tools/test_check_release_impact.py tools/test_scaffold_projection.py tools/test_conformance_portability.py tools/test_lint_direct_code_table.py tools/test_lint_guides_no_repo_only_refs.py tools/test_okf_pre_pr.py tools/test_pack_test_compatibility.py tools/test_check_distribution_route_decisions.py tools/test_route_branch_guard.py tools/test_gate_enumeration.py tools/test_rewrite_member_ids.py tools/test_check_spec_version.py tools/test_check_release_immutability.py tools/test_check_deployed_release_parity.py tools/test_check_release_gate.py tools/test_stuck_runs_watchdog.py -q",
    ";;",
    "shard-3)",
    "python -m pytest packs/atlassian/tests/pack/ -q",
    "python -m pytest packs/atlassian/tests/skills/flow-metrics/ -q",
    "python -m pytest packs/atlassian/tests/skills/jira-epic-outcome-view/ -q",
    "python -m pytest packs/atlassian/tests/skills/jira-delivery/ -q",
    "python -m pytest packs/atlassian/tests/skills/ai-adoption-report/ -q",
    "python -c \"import credbroker, httpx\"",
    "python -m pytest packs/atlassian/tests/skills/jira/test_preserve_write.py packs/atlassian/tests/skills/jira/test_preserve_write_client.py packs/atlassian/tests/skills/jira/test_preserve_write_cli.py -q",
    "python -m pytest packs/atlassian/tests/skills/jira-align/test_align_preserve_client.py packs/atlassian/tests/skills/jira-align/test_align_preserve_cli.py packs/atlassian/tests/skills/jira-align/test_preserve_write_parity.py -q",
    "python -m pytest packs/atlassian/tests/skills/write-back-flow/ -q",
    "python -m pytest packs/product-engineering/tests/pack/ -q",
    "python -m pytest packs/linear/tests/skills/linear/ -q",
    "python -m pytest tools/test_local_ci_shared_test_deduplication.py -q",
    ";;",
    "*)",
    "echo \"::error::unknown shard: $CATALOGUE_SHARD\" >&2",
    "exit 1",
    ";;",
    "esac",
)
# The sibling's dependency install, pinned by equality like the materialize
# and probe bodies (review finding SEC-R4-002's repair). The probe verifies
# AVAILABILITY of the discovered modules, not the PROVENANCE of what installed
# them: without this pin, a prepended fetch line or a re-pointed requirements
# source feeds the moved gate a dependency set nothing pinned — the addition
# and re-point directions are silent where the removal direction fails closed
# at runtime via the probe.
PINNED_INSTALL_BODY = (
    "python -m pip install --upgrade pip",
    "python -m pip install pytest -r tools/requirements.txt",
    "python -m pip install -e ./packages/agentbundle",
)
# The sibling's entire strategy section, pinned by equality (review findings
# SEC-R5-001, SEC-R5-002, SEC-R6-001): ONE pin replaces the regex matrix-key
# model three review rounds broke in a row (quoted key spellings, duplicate
# blocks, blank-line truncation) — the ladder doctrine applied late: pin the
# whole set, because set-equality needs no enumeration of the tricks it
# excludes. Comment-stripped and blank-line-free (see `_strategy_block`), so
# a comment edit does not redden; every structural edit inside the block
# does. Duplicate bindings OUTSIDE the extracted block are the exactly-one
# count checks' job (`sibling-strategy-single`, `sibling-matrix-single`):
# this extractor reads only the first `strategy:` block.
PINNED_STRATEGY_BODY = (
    "    strategy:\n"
    "      fail-fast: false\n"
    "      matrix:\n"
    "        shard: [shard-1, shard-2, shard-3]\n"
)
# The catalogue projection, materialized by an unconditional sibling step
# before the probe. Inside gate-main the projected-variant cases in
# tests/roster/test_credential_user_scope_invocation.py ran after
# `make build-check` had built dist/ (its catalogue-build leg); dist/ is
# gitignored, so a fresh sibling checkout has none and those cases SKIP
# silently. The sibling reproduces gate-main's precondition directly — the
# same invocation gate-main's chain runs (tools/repo/build_gate_chain.py's
# catalogue-build leg). Pinned by equality like the probe: a present-but-
# redirected or emptied step satisfies a name check while converting nothing.
PINNED_MATERIALIZE_BODY = (
    "python -m agentbundle catalogue build --root . --output dist",
)
# The provisioning probe, pinned by equality. The module and executable lists
# are the discovered set (spec Assumptions' skip-aware procedure): every member
# is a dependency whose absence a moved suite meets as a SKIP, not a failure.
# Scope, stated as honestly as test-corpus.yml's own probe: this asserts the
# discovered availability conditions, not every condition that could ever
# cause a skip. `dist/apm/` is checked because the materialization step above
# is what makes the projected variants run — before the repair it was
# deliberately absent on the false belief that gate-main skipped those cases
# too; inside gate-main `make build-check` had materialized dist/ first, so
# the sibling must reproduce that precondition and verify it fail-closed.
PINNED_PROBE_BODY = (
    "set -euo pipefail",
    "for mod in yaml jsonschema tomlkit httpx; do",
    "python -c \"import $mod\" || { echo \"::error::provisioning incomplete: python module '$mod' missing — suites depending on it would SKIP, not fail\"; exit 1; }",
    "done",
    "for exe in git sh make node cat grep; do",
    "command -v \"$exe\" >/dev/null 2>&1 || { echo \"::error::provisioning incomplete: executable '$exe' missing — suites depending on it would SKIP, not fail\"; exit 1; }",
    "done",
    "test -d dist/apm || { echo \"::error::provisioning incomplete: dist/apm/ missing — the projected-variant cases would SKIP, not fail\"; exit 1; }",
    "echo \"provisioning probe: all measured availability conditions present\"",
)
# `working-directory:` decides WHERE a pinned statement runs, so it is the YAML sibling
# of the `-C`/`-f` ban in `_REDIRECT_FLAGS` — and it was unasserted. Measured:
# `working-directory: tools` on the anchor leaves the pinned text untouched, audits
# clean, and with any `tools/Makefile` defining a no-op `build-check` the command exits
# 0 while the entire ~50-step chain, every lint and the local posture test go unrun.
# Scoped to the pinned steps only: ~28 other gate-main steps use it legitimately.
_NO_CWD_STEPS = (
    ("gate-main", "Run make build-check"),
    ("gate-sast", "Run make sast"),
    ("gate-sast", "Install SAST/SCA tools"),
    ("gate-export-boundary", "pytest export-boundary gate"),
    # spec/site-ci-contract-closure AC2. Same reasoning as the anchor: a redirected
    # cwd leaves every pinned module name byte-identical while pytest collects from
    # a different tree, so the roster assertion passes and nothing it names runs.
    ("gate-main", "pytest guides + catalogue navigation"),
    ("gate-main", "pytest site build + link rewriting"),
    ("gate-main", "docs palette contrast gate"),
    ("gate-main", "pages.yml concurrency posture"),
    # spec/ci-gate-main-carve-out-sibling, review finding R3-001's repair: the
    # sibling's three pinned steps (install-channel, materialize, probe,
    # dispatch) hold repo-relative statements, so a redirected cwd re-points
    # what every one of them resolves against while the pinned text stays
    # byte-identical — the same measured bypass the anchor's entry records.
    ("gate-catalogue-tests", SIBLING_INSTALL_STEP),
    ("gate-catalogue-tests", SIBLING_MATERIALIZE_STEP),
    ("gate-catalogue-tests", SIBLING_PROBE_STEP),
    ("gate-catalogue-tests", SIBLING_DISPATCH_STEP),
)
# Non-run steps permitted in the aggregator, compared as the `uses:` VALUE for equality.
# A substring test over the step chunk — the previous shape — accepted
# `attacker/repo/actions/setup-python@main`, which is a valid
# `{owner}/{repo}/{path}@{ref}` reference that CONTAINS `actions/setup-python@`; it also
# accepted an arbitrary action whose `with:` block merely mentioned the allowed string,
# since the match was not tied to the `uses:` key at all. An arbitrary action in the job
# that wears the required check is code this file cannot read, positioned before the
# auditor. The refs are SHA-pinned, so a version bump is a deliberate edit here — the
# same coupling the PINNED_* statements carry, for the same reason.
PINNED_USES = (
    "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
    "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0",
    # gate-css-tokens is the only Node job here.
    "actions/setup-node@949feb2413d6458794dcd2491c4babbbce0c15c1",
)
# An action's INPUTS decide what the pinned statements run against, and were the next
# free dimension after its ref. Each of these is one line, audits clean with every pinned
# statement byte-identical, and none is reachable by a check on the statement:
#   ref: main              → gate-main gates `main`, not the PR. The whole chain runs
#                            green against a tree that does not contain the change.
#   repository: attacker/x → the aggregator runs the ATTACKER's copy of this very file,
#                            still as the exact `PINNED_POSTURE` statement.
#   token: ${{ secrets.… }}→ escapes the `permissions: contents: read` bound entirely,
#                            since that only scopes GITHUB_TOKEN.
# Set-equality over the whole mapping closes those plus `path`, `submodules` and
# `sparse-checkout` without naming any of them, and subsumes the old `fetch-depth`/
# `persist-credentials`/`python-version` substring checks — which are deleted rather than
# kept, since none can now fail independently.
PINNED_CHECKOUT_WITH = {
    "gate-main": {"fetch-depth": "0", "persist-credentials": "false"},
    "gate-sast": {"fetch-depth": "0", "persist-credentials": "false"},
    "gate-export-boundary": {"fetch-depth": "0", "persist-credentials": "false"},
    # TWO jobs are exempt from fetch-depth, for the same reason — they touch no
    # history. The aggregator runs one stdlib script over one workflow file;
    # gate-credbroker runs a suite that invokes git nowhere. Set-equality means the
    # exemption is decided here rather than hardened later: re-adding fetch-depth to
    # either fails `checkout-with[<job>]`.
    "gate-credbroker": {"persist-credentials": "false"},
    # A THIRD fetch-depth exemption, same reason: gate-css-tokens runs stylelint
    # over the working tree and invokes git nowhere.
    "gate-css-tokens": {"persist-credentials": "false"},
    # The sharded sibling (spec ci-gate-main-carve-out-sibling) runs `pytest
    # tests/`, whose roster cases read pinned commits and merge bases, so it
    # needs the same full history as gate-main.
    "gate-catalogue-tests": {"fetch-depth": "0", "persist-credentials": "false"},
    AGGREGATOR_JOB_ID: {"persist-credentials": "false"},
}
PINNED_SETUP_PYTHON_WITH = {"python-version": EXPECTED_PYTHON}
# Jobs that run no Python at all, named one by one. gate-css-tokens runs
# stylelint through npm and nothing else; requiring a setup-python step there
# would provision an interpreter no step uses, purely to satisfy a guard.
_PYTHON_FREE_JOBS = frozenset({"gate-css-tokens"})
# Steps sit at 6 spaces, so a step's own keys sit at 8. Derived from the grammar rather
# than inferred from the file: computing it as `min()` over the chunk's lines let a flow
# mapping with a shallower continuation line drag the base below 8, after which every real
# key was skipped and a duplicate `run:` went unseen.
_STEP_KEY_INDENT = 8


def _step_env_keys(step: str) -> list[str]:
    """Keys nested under a step's `env:`, and nothing else.

    Scoped by indent: a flat 8-space scan also caught the step's SIBLING keys
    (`id`, `run`, `env` itself), which made the allowlist check fail on a clean
    baseline for the wrong reason.
    """
    out: list[str] = []
    lines = step.splitlines()
    for index, line in enumerate(lines):
        if not _key_re("env").match(line):
            continue
        base = len(line) - len(line.lstrip())
        for follow in lines[index + 1:]:
            if not follow.strip():
                continue
            indent = len(follow) - len(follow.lstrip())
            if indent <= base:
                break
            match = re.match(r"\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?\s*:", follow)
            if match:
                out.append(match.group(1))
    return out


def _step_key_values(step: str, key: str) -> list[str]:
    """Values bound to `key` among a step's OWN keys — not inside its run body.

    `_key_values` at `\\s*` indent also matched keys written INSIDE a block scalar, so a
    body that legitimately emits YAML (`cat > w.yml <<EOF` / `name: x` / `run: y`) tripped
    the duplicate-key check. Fail-closed, but it reads as a broken test to whoever writes
    that body. `_step_env_keys` already had the right primitive — scope by indent — and
    this is its mirror: the step's own keys sit at the shallowest indent in the chunk
    (plus line 0, whose `- ` prefix `_steps` has already stripped), and everything nested
    under them is deeper.
    """
    lines = step.splitlines()
    if not lines:
        return []
    out: list[str] = []
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        indent = _STEP_KEY_INDENT if index == 0 else len(line) - len(line.lstrip())
        if indent != _STEP_KEY_INDENT:
            continue
        match = re.match(
            rf"\s*['\"]?{re.escape(key)}['\"]?\s*:[ \t]*(.*?)\s*$", line)
        if match:
            out.append(match.group(1).strip())
    return out


def _step_indent_modelled(step: str) -> bool:
    """Does every line of this step sit at or below the step-key indent?

    A line SHALLOWER than `_STEP_KEY_INDENT` means an indent shape this file does not
    model — a flow mapping continued onto a less-indented line was the live instance:

        env: {
       PYTHONUTF8: "1" }
        run: make build-check …
        run: make -n build-check

    PyYAML parses that and resolves `run` to the second value. Fail closed on the shape
    rather than guess at it, the way `_split_line` returns UNPARSEABLE on an unbalanced
    quote — an unmodelled shape must not silently vacuum a check.
    """
    lines = step.splitlines()
    return all(len(ln) - len(ln.lstrip()) >= _STEP_KEY_INDENT
               for ln in lines[1:] if ln.strip())


def _sub_mapping(step: str, key: str) -> dict[str, str]:
    """The mapping nested directly under `key`, as {name: value}.

    Indent-scoped to exactly one level below the key, so nested structures and run-body
    text cannot contribute entries. Blank lines are skipped because `_strip_comments`
    turns a comment inside a `with:` block into one — all four shipped checkouts have
    such a comment, so a scan that stopped at the first blank line would read an empty
    mapping and pass vacuously.
    """
    lines = step.splitlines()
    out: dict[str, str] = {}
    for index, line in enumerate(lines):
        if not _key_re(key).match(line):
            continue
        base = len(line) - len(line.lstrip())
        for follow in lines[index + 1:]:
            if not follow.strip():
                continue
            indent = len(follow) - len(follow.lstrip())
            if indent <= base:
                break
            match = re.match(
                r"\s*['\"]?([A-Za-z_][A-Za-z0-9_-]*)['\"]?\s*:[ \t]*(.*?)\s*$", follow)
            if match and indent == base + 2:
                out[match.group(1)] = match.group(2).strip()
        break
    return out


def _strip_inline_comment(line: str) -> str:
    """Truncate at the first `#` that is outside single or double quotes."""
    out, quote = [], None
    for ch in line:
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
            out.append(ch)
        elif ch == "#":
            break
        else:
            out.append(ch)
    return "".join(out).rstrip()


def _strip_comments(text: str) -> str:
    return "\n".join(_strip_inline_comment(ln) for ln in text.splitlines())


def _result_var(job_id: str) -> str:
    """AC3's transform. `<J_UPPER>_RESULT` written literally for a hyphenated id
    gives `$GATE-MAIN_RESULT`, which is POSIX default-value syntax, not the
    variable intended — so the comparison never matches and the job is always red.
    """
    return job_id.upper().replace("-", "_") + "_RESULT"


GUARD_FINAL_ECHO = 'echo "every gate passed"'


def _comparison_line(job_id: str) -> str:
    """The one legal shape of a gate comparison, derived from the job id.

    Derived rather than listed so that adding a work job forces adding its comparison.
    The `::error::` annotation is part of the pinned text: it is what an operator reads
    first in the run summary, and leaving it free would let the body keep its structure
    while reporting nothing useful.
    """
    var = _result_var(job_id)
    return (f'[ "${var}" != "success" ] && '
            f'echo "::error::{job_id} reported ${var}" && exit 1')


def _strategy_block(block: str) -> str:
    """The job's `strategy:` section, comment-stripped and blank-line-free.

    From the section's key line to the first line indented no deeper than a
    job-level key, with whitespace-only lines dropped (a comment line strips
    to one, and it carries no mapping semantics). Feeds the equality pin:
    set-equality needs no enumeration of the spellings it excludes.
    """
    m = re.search(r"^ {4}strategy:\n", block, re.M)
    if not m:
        return ""
    out = ["    strategy:\n"]
    for ln in block[m.end():].splitlines(keepends=True):
        if ln.strip() and not ln.startswith("     "):
            break
        if ln.strip():
            out.append(ln if ln.endswith("\n") else ln + "\n")
    return "".join(out)


def _strip_run_bodies(text: str) -> str:
    """The workflow with `run:` scalar content removed.

    Block scalars (`|`, `>`, with any indicator suffixes) are literal text,
    not YAML nodes, so anchor/alias/merge matching must not see them — a
    body legitimately echoing `- *word:` would read as a broken check to
    whoever writes that body (the same lesson `no-duplicate-step-keys`
    records). A block scalar's content continues past blank lines: it ends
    only at a line indented no deeper than the `run:` key. Plain and quoted
    inline values (`run: echo *x`) are body text too — the key line is kept
    with its value blanked, and the scalar may CONTINUE on deeper-indented
    following lines (QE-R9-001, review round 9: a value on the key line does
    not end the scalar — YAML folds `run: grep --` plus a deeper `*.md` line
    into one string), so stripping starts at the key's indent and runs until
    a line indented no deeper. A valueless `run:` key with a deeper-indented
    plain multi-line scalar is the same body.
    """
    out: list[str] = []
    skipping = False
    indent = 0
    for ln in text.splitlines(keepends=True):
        m = re.match(r"^(\s*)run:\s*(\S.*)$", ln)
        if m and not m.group(2).startswith("|") and not m.group(2).startswith(">"):
            # A plain or quoted inline value: keep the key, drop the value.
            # The scalar can continue on deeper-indented lines, so stripping
            # runs until a line indented no deeper than the key.
            out.append(f"{m.group(1)}run:\n")
            skipping, indent = True, len(m.group(1))
            continue
        m = re.match(r"^(\s*)run:\s*[|>]", ln)
        if m:
            skipping, indent = True, len(m.group(1))
            out.append(ln)
            continue
        m = re.match(r"^(\s*)run:\s*$", ln)
        if m:
            # A valueless key: a deeper-indented plain multi-line scalar
            # follows (or nothing does); strip until a line indented no
            # deeper than the key.
            skipping, indent = True, len(m.group(1))
            out.append(ln)
            continue
        if skipping:
            if not ln.strip() or (len(ln) - len(ln.lstrip())) > indent:
                continue
            skipping = False
        out.append(ln)
    return "".join(out)


def _matrix_shards(block: str) -> list[str]:
    """The `strategy.matrix.shard` entries, flow-style only: `[a, b, c]`.

    The sibling's matrix is authored in flow style (test-corpus.yml's shape),
    so one anchored pattern reads it. A block-style matrix returns [], which
    `sibling-matrix-shards` fails — the author then either restores the flow
    style or extends this reader; silence is not an option.
    """
    m = re.search(r"^\s*shard:\s*\[([^\]]*)\]\s*$", block, re.M)
    if not m:
        return []
    return [entry.strip() for entry in m.group(1).split(",") if entry.strip()]


def _case_branches(run_lines: list[str]) -> list[str]:
    """The `case` dispatch's shard-branch labels, minus the `*)` fallback.

    Branch labels are the lines that end with `)` and are not the wildcard
    default; no moved invocation ends with `)` (verified against the pinned
    body), so the shape cannot misread a command as a label.
    """
    return [ln[:-1] for ln in run_lines
            if ln.endswith(")") and ln != "*)" and not ln.startswith("case ")]


def _job_ids(text: str) -> list[str]:
    lines = text.splitlines()
    try:
        start = next(i for i, ln in enumerate(lines) if ln.rstrip() == "jobs:")
    except StopIteration:
        return []
    ids = []
    for line in lines[start + 1:]:
        if line.strip() and not line.startswith(" "):
            break
        m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if m:
            ids.append(m.group(1))
    return ids


def _job_ids_modelled(text: str) -> bool:
    """Can the strict enumerator see every job the document declares?

    `_job_ids` matches `^  ([A-Za-z0-9_-]+):$`, so a QUOTED id (`  "gate-extra":`) is
    invisible and that job never enters `work_jobs` or any per-job loop. It happens to
    fail closed today — `_job_block`'s terminator is equally strict, so the unseen job's
    text is absorbed into the preceding job's block and trips its `runs-on` exactly-one
    check — but it fails closed BY COINCIDENCE and reports the violation against the
    WRONG job. That is the same misattribution `_step_named`'s ambiguity rule and
    `steps-parsed[*]` were added to prevent. Enumerate permissively, then require the
    strict pattern to account for every one, mirroring `step-indent-modelled`.
    """
    lines = text.splitlines()
    try:
        start = next(i for i, ln in enumerate(lines) if ln.rstrip() == "jobs:")
    except StopIteration:
        return False
    permissive = 0
    for line in lines[start + 1:]:
        if line.strip() and not line.startswith(" "):
            break
        if re.match(r"^  \S.*:\s*$", line):
            permissive += 1
    return permissive == len(_job_ids(text))


def _job_block(text: str, job_id: str) -> str:
    m = re.search(
        rf"^  {re.escape(job_id)}:\s*$(.*?)(?=^  [A-Za-z0-9_-]+:\s*$|\Z)",
        text, re.M | re.S,
    )
    return m.group(1) if m else ""


def _steps(block: str) -> list[tuple[str, str]]:
    """(name, text) per step, parsed ONLY from under the `steps:` key.

    `needs:` entries live at the same 6-space indent as steps, so scanning the whole
    job block returned them as pseudo-steps — and the chunk for the final one ran on
    to swallow `runs-on`, `timeout-minutes` and the job-level `if:`, which made an
    if-check report against a dependency name.
    """
    marker = re.search(r"^    steps:\s*$", block, re.M)
    if not marker:
        return []
    block = block[marker.end():]
    out = []
    # Every block-sequence entry at the step indent, whatever follows the dash:
    # `- text`, a bare `-`, `- ` with trailing space, or `- # comment`. The old
    # pattern required `- ` plus content, so the other spellings dropped out of
    # the enumeration and left their keys unaccounted for.
    for chunk in re.findall(
            r"(?:^|\n)      -(?=[ \t]|\n|\Z)[ \t]?(.*?)(?=\n      -(?:[ \t]|\n|\Z)|\Z)",
            block, re.S):
        first, _, rest = chunk.partition("\n")
        if not first.strip() or first.lstrip().startswith("#"):
            # No content on the dash line: the step's keys start on the next
            # line, an indent shape this file does not model. Plant a
            # shallow marker line so `step-indent-modelled` fails closed.
            chunk = f"{first}\n# unmodelled: dash line carries no content\n{rest}"
        nm = re.search(r"^\s*name:\s*(.+)$", chunk, re.M)
        out.append((nm.group(1).strip().strip("\"'") if nm else "", chunk))
    return out


def _step_named(block: str, needle: str) -> str:
    """The single step whose name contains `needle`; "" if none OR MORE THAN ONE.

    Ambiguity must fail closed. Per-job suffixes mean a step can be named
    `Set up Python (gate-export-boundary)`, which contains the needle
    `export-boundary` — "first match wins" then audits the wrong step and every
    assertion about the real one fails for the wrong reason.
    """
    hits = [chunk for name, chunk in _steps(block) if needle in name]
    return hits[0] if len(hits) == 1 else ""


def _checkout_steps(block: str) -> list[str]:
    """Steps whose `uses:` VALUE is the pinned checkout ref.

    A chunk substring also matched `attacker/repo/actions/checkout@main` — and worse, a
    step that merely mentioned the string in a `with:` value — so the hardening assertions
    below could be satisfied by a step that is not this action at all.
    """
    return [c for _, c in _steps(block)
            if any(v.startswith("actions/checkout@")
                   for v in _step_key_values(c, "uses"))]


def _run_body(step: str) -> str:
    """A step's `run:` body with YAML SCALAR FOLDING applied.

    Three scalar styles reach bash, and only one of them is line-per-line:

    - `run: |` LITERAL — newlines preserved. One YAML line is one shell statement.
    - `run: >` FOLDED — newlines become SPACES. Two YAML lines are ONE shell
      statement.
    - `run: <text>` PLAIN — a plain scalar continues onto any more-indented following
      line, also folded with a space.

    An earlier version read only the first line of a plain scalar and treated a
    folded scalar as if it were literal. Both were live green bypasses on the anchor:

        run: make build-check PACKS_DIR=packs SAST_DELEGATED=1
          -n

    is one statement ending in `-n` to bash and two statements to that reader, so
    every argv-level check inspected a clean `make …` line while the recipe was only
    printed. The `>-` form is the same defect. This is also the entry the previous
    "Deliberately NOT asserted" block wrongly recorded as probed-and-safe.
    """
    lines = step.splitlines()
    for index, line in enumerate(lines):
        head = re.match(r"^(\s*)['\"]?run['\"]?\s*:[ \t]*(.*)$", line)
        if not head:
            continue
        indent = len(head.group(1))
        first = head.group(2).strip()
        block: list[str] = []
        for follow in lines[index + 1:]:
            if not follow.strip():
                continue
            if len(follow) - len(follow.lstrip()) <= indent:
                break
            block.append(follow.strip())
        style = first[:1]
        if style == "|":
            return "\n".join(block)
        if style == ">":
            return " ".join(block)
        return " ".join([first] + block)
    return ""


def _all_run_bodies(text: str) -> str:
    """Every `run:` body in `text`, concatenated.

    `_run_body` returns only the FIRST run: it finds, so calling it on a whole job
    block made `gate-main-bandit` and the aggregator guard checks inspect one step —
    they passed only because of where the run steps sat in the fixture, and would
    have gone red for the wrong reason against the real ~40-step job.
    """
    steps = _steps(text)
    if steps:
        return "\n".join(_run_body(chunk) for _, chunk in steps)
    return _run_body(text)


def _run_lines(step: str) -> list[str]:
    """Run-body lines with backslash continuations JOINED first.

    bash joins a continued `make ...` line with the next into one statement; an earlier version of this
    function did not, so a flag on the continued line was invisible to argv checks
    while bash saw it. The old note claiming that divergence was "fail-closed" was
    true only of the guard body's comparisons, not of the anchor — where it was a
    green bypass.
    """
    joined: list[str] = []
    for raw in _all_run_bodies(step).splitlines():
        text = raw.strip()
        if not text:
            continue
        if joined and joined[-1].endswith("\\"):
            joined[-1] = joined[-1][:-1].rstrip() + " " + text
        else:
            joined.append(text)
    return [ln for ln in joined if ln]


UNPARSEABLE = "\x00unparseable"


def _split_line(line: str) -> list[str]:
    """Split on `;`, `&&`, `||` OUTSIDE quotes.

    A quote-unaware split is how draft 3 was defeated:
    `echo "off && make build-check … SAST_DELEGATED=1"` handed
    `make build-check … SAST_DELEGATED=1"` to the command-word matcher. Returns
    [UNPARSEABLE] on an unbalanced quote so the caller fails CLOSED rather than
    treating the remainder of the line as code.
    """
    out: list[str] = []
    cur: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
            i += 1
        elif ch in "'\"":
            quote = ch
            cur.append(ch)
            i += 1
        elif ch == ";":
            out.append("".join(cur))
            cur = []
            i += 1
        elif line.startswith(("&&", "||"), i):
            out.append("".join(cur))
            cur = []
            i += 2
        else:
            cur.append(ch)
            i += 1
    if quote is not None:
        return [UNPARSEABLE]
    out.append("".join(cur))
    return [seg.strip() for seg in out if seg.strip()]


def _statements(step: str) -> list[tuple[str, str]]:
    """(statement, source line) for every shell statement in a step's run body."""
    out = []
    for line in _run_lines(step):
        for stmt in _split_line(line):
            out.append((stmt, line))
    return out


def _load_bearing(line: str) -> bool:
    """False when the statement's exit status is discarded, so it gates nothing.

    Checked inside _invocation so EVERY assertion inherits it. Three consecutive
    drafts each hardened one assertion and left the others neuterable by `|| true`,
    a trailing `&` (the step never waits), or `; true`.
    """
    return not _DISCARDING_TAIL.search(line)


def _key_values(text: str, key: str, indent: str = r"\s*") -> list[str]:
    """Every value bound to `key` at `indent`, quoting-tolerant — as a LIST.

    Returning a list is the point. A duplicate mapping key is valid YAML *text*, and
    PyYAML resolves it last-key-wins, so `re.search`/`findall` on a bare spelling
    reports the FIRST binding while the parser uses the SECOND:

        GATE_SAST_RESULT: ${{ needs.gate-sast.result }}
        GATE_SAST_RESULT: success

    Existence checks passed that unchanged — the key is allowlisted and the first line
    still matches the binding regex — so the guard would compare a forged literal. The
    same shape adds a second `if:` after a pinned one. Callers require EXACTLY ONE
    value, which makes an ADDED key fail as loudly as a SUBSTITUTED one.
    """
    return [m.group(1).strip() for m in re.finditer(
        rf"^{indent}['\"]?{re.escape(key)}['\"]?\s*:[ \t]*(.*?)\s*$", text, re.M)]


def _command(stmt: str) -> tuple[str, list[str]]:
    """(command word, args) after stripping `!` and leading VAR=val assignments."""
    toks = stmt.split()
    i = 0
    if toks and toks[0] == "!":
        i = 1
    while i < len(toks) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[i]):
        i += 1
    return (toks[i], toks[i + 1:]) if i < len(toks) else ("", [])


def _assignment_prefixed(stmt: str) -> bool:
    """Does this statement set an environment variable FOR a command?

    `MAKEFLAGS=-n make build-check …` and `PYTEST_ADDOPTS=--co python -m pytest …` are
    the whole reason `_pinned` exists: `_command` strips the assignment to find the
    command word, so the neutering never appeared in the argv it inspected, and being
    shell rather than YAML it never met `_ALLOWED_STEP_ENV` either. No statement in
    this workflow legitimately has this shape — the bare assignments it does contain
    (`pin="$(grep …)"`) have no command word after them.
    """
    toks = stmt.split()
    i = 1 if toks[:1] == ["!"] else 0
    seen = False
    while i < len(toks) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[i]):
        seen, i = True, i + 1
    return seen and i < len(toks)


def _note_miss(expected: str, got: str) -> None:
    """Record a pin miss so the failure explains itself. Shared with `_pinned`."""
    _pin_misses.append((expected, got))


def _pinned(step: str, expected: str | tuple[str, ...]) -> str:
    """The load-bearing statement EQUAL to `expected` (or any of them) after whitespace
    collapse.

    The primitive the rest of this file's argv checks should have been from the start.
    Equality admits no assignment prefix, no extra flag, no expansion and no reordering,
    so it needs no enumeration of what those could be — which is what four rounds of
    denylist patching kept getting wrong. Whitespace is normalised so reflowing a long
    line stays legal; nothing else is.

    A pin is deliberately coupled to the workflow: editing one of these statements means
    editing this file in the same commit. That coupling is only tolerable if the failure
    EXPLAINS itself, so misses are recorded with the expected and nearest text — see
    `_pin_misses`. An implementer's first encounter with the coupling should not be a
    bare label.
    """
    wants = (expected,) if isinstance(expected, str) else expected
    normalised = [" ".join(w.split()) for w in wants]
    nearest = ""
    for stmt, line in _statements(step):
        if stmt == UNPARSEABLE or not _load_bearing(line):
            continue
        flat = " ".join(stmt.split())
        if flat in normalised:
            return stmt
        # Nearest = shares the command word, so the diagnostic points at the statement
        # the author probably edited rather than at the first line of the body.
        if not nearest and flat.split()[:1] == normalised[0].split()[:1]:
            nearest = flat
    _note_miss(normalised[0], nearest or "(no statement with that command)")
    return ""


# Collected per `audit()` call via a contextvar-free indirection: `audit` swaps in the
# caller's list and restores the previous one, so the diagnostic is scoped to one audit
# and `audit` stays free of module-level side effects. Every caller of `_pinned` is a
# one-line `check(...)`, which is why this is not threaded through as a return value.
_pin_misses: list[tuple[str, str]] = []


def _invocation(step_or_block: str, command: str, *required_args: str,
                allow_negation: bool = False) -> str:
    """The load-bearing statement whose COMMAND WORD is `command` and whose ARG
    TOKENS include every `required_args` entry.

    Retained ONLY for statements that legitimately vary — `pip install "$pin"`, whose
    argument is read out of the requirements file rather than restated. Everything
    load-bearing and fixed goes through `_pinned` instead; prefer that for anything new.

    Rejects, uniformly: a discarded exit status (`|| true`, trailing `&`, `; true`); a
    neutering flag; a redirected target (`-C`, `-f`) which runs something other than
    what is pinned; an assignment prefix; any expansion form; and — unless allowed — a
    negated form, since `! test -d x` succeeds exactly when the tree is missing.
    """
    for stmt, line in _statements(step_or_block):
        if stmt == UNPARSEABLE:
            continue
        if not _load_bearing(line):
            continue
        if not allow_negation and stmt.split()[:1] == ["!"]:
            continue
        if _assignment_prefixed(stmt):
            continue
        cmd, args = _command(stmt)
        if cmd != command:
            continue
        if _NEUTERING_FLAGS & set(args) or _REDIRECT_FLAGS & set(args):
            continue
        if any(form in stmt for form in _EXPANSION_FORMS):
            continue
        if all(any(a == tok or a in tok for tok in args) for a in required_args):
            return stmt
    return ""


PINNED_SAST_IF = "if: steps.changes.outputs.skip_sast != 'true'"

# SEC-R10-002 (review round 9): the guard's run body pinned WHOLE, by equality.
# The three substring checks this replaces (archives-base-scripts,
# isolated-interpreter, fallback-reads-base-tree) each held only their own
# fragment — a prepended short-circuit kept every substring present while the
# guard never ran. One equality pin holds every byte.
PINNED_GUARD_BODY = (
    "scripts=packs/core/.apm/skills/work-loop/scripts\n"
    "mkdir -p \"$RUNNER_TEMP/guard-base\"\n"
    "git archive \"$BASE_SHA\" \"$scripts\" | tar -x -C \"$RUNNER_TEMP/guard-base\"\n"
    "copy=\"$RUNNER_TEMP/guard-base/$scripts\"\n"
    "note=\"\"\n"
    "if git show \"$BASE_SHA:$scripts/brief-runner.py\" > \"$RUNNER_TEMP/base-runner.py\" && grep -qxF 'GUARD_VERB = \"guard\"' \"$RUNNER_TEMP/base-runner.py\"; then\n"
    ":\n"
    "else\n"
    "copy=\"$GITHUB_WORKSPACE/$scripts\"\n"
    "note=\"base has no guard verb; judged by the head copy\"\n"
    "fi\n"
    "status=0\n"
    "python3 -I \"$copy/brief-runner.py\" guard --from \"$BASE_SHA\" --to \"$HEAD_SHA\" --root \"$GITHUB_WORKSPACE\" > \"$RUNNER_TEMP/guard.json\" || status=$?\n"
    "{\n"
    "echo \"### work-loop guard\"\n"
    "if [ -n \"$note\" ]; then echo \"$note\"; fi\n"
    "echo '```json'\n"
    "cat \"$RUNNER_TEMP/guard.json\"\n"
    "echo '```'\n"
    "} >> \"$GITHUB_STEP_SUMMARY\"\n"
    "exit \"$status\""
)

# SEC-R10-001 (review round 9): the SAST detect step's run body pinned WHOLE,
# by equality. It is the sole producer of the skip_sast output the pinned
# `Run make sast` condition consumes; nothing else asserted its body, so a
# prepended skip line (or a deleted config loop) skipped SAST with every
# check green. The constant is the body after `_strip_comments` — the audit
# compares stripped text, and shell `#` comment lines are inert, so every
# executable byte is pinned while comments are free.
PINNED_SAST_DETECT_BODY = (
    "base=\"$BASE_SHA\"\n"
    "head=\"$HEAD_SHA\"\n"
    "dirs=$(make -s print-sast-dirs) || {\n"
    "echo \"::warning::Could not read SAST_DIRS from Makefile — running SAST (fail-closed).\"\n"
    "echo \"skip_sast=false\" >> \"$GITHUB_OUTPUT\"; exit 0; }\n"
    "cfg=$(make -s print-sast-config) || {\n"
    "echo \"::warning::Could not read SAST_CONFIG from Makefile — running SAST (fail-closed).\"\n"
    "echo \"skip_sast=false\" >> \"$GITHUB_OUTPUT\"; exit 0; }\n"
    "changed=$(git diff --name-only \"$base\"...\"$head\") || {\n"
    "echo \"::warning::Could not compute changed files — running SAST (fail-closed).\"\n"
    "echo \"skip_sast=false\" >> \"$GITHUB_OUTPUT\"; exit 0; }\n"
    "dir_pat=\"^($(echo \"$dirs\" | tr ' ' '|'))/\"\n"
    "run=false\n"
    "if printf '%s\\n' \"$changed\" | grep -qE \"$dir_pat\"; then run=true; fi\n"
    "for c in $cfg; do\n"
    "if printf '%s\\n' \"$changed\" | grep -qxF \"$c\"; then run=true; fi\n"
    "done\n"
    "if [ \"$run\" = true ]; then\n"
    "echo \"skip_sast=false\" >> \"$GITHUB_OUTPUT\"\n"
    "else\n"
    "echo \"skip_sast=true\" >> \"$GITHUB_OUTPUT\"\n"
    "echo \"::notice::No SAST-relevant files changed (dirs: [$dirs]; config: [$cfg]) — skipping SAST/SCA gate.\"\n"
    "fi"
)


def _has_if(step: str) -> bool:
    """Does this step carry ANY step-level `if:`?

    Callers that permit a condition compare its value separately by equality;
    presence alone cannot distinguish a sanctioned expression from a falsy one.
    """
    # `'if': ${{ false }}` is valid YAML with identical semantics and defeats a bare
    # `^\s*if:` — one edit would otherwise disable every if-check in this file.
    return _key_re("if").search(step) is not None


def _body_is_straight_line(step: str) -> bool:
    """Is this body `set -euo pipefail` followed only by allowlisted plain commands?

    Rejects: any control-flow opener, any backgrounded statement, any `set` after the
    first line, any `exit` whose argument is not exactly `1`, and any command word
    outside `_GUARD_COMMANDS`. A body that cannot short-circuit cannot leave its
    comparisons unevaluated.
    """
    lines = _run_lines(step)
    if not lines or lines[0] != _STRICT_SHELL:
        return False
    for index, (stmt, line) in enumerate(_statements(step)):
        if stmt == UNPARSEABLE:
            return False
        stripped = line.rstrip()
        if stripped.endswith("&") and not stripped.endswith("&&"):
            return False  # backgrounded: the parent runs on regardless
        cmd, args = _command(stmt)
        if index == 0:
            if stmt != _STRICT_SHELL:
                return False
            continue
        if cmd == "set":
            return False  # only the mandatory first line may touch shell options
        if cmd == "exit":
            if args != ["1"]:
                return False  # `exit`, `exit 0`, `exit 00` all short-circuit green
            continue
        if cmd in _BLOCK_WORDS or cmd not in _GUARD_COMMANDS:
            return False
    return True


def audit(text: str, evaluated: list[str] | None = None,
          misses: list[tuple[str, str]] | None = None) -> list[str]:
    global _pin_misses
    _outer_misses, _pin_misses = _pin_misses, (misses if misses is not None else [])
    try:
        return _audit(text, evaluated)
    finally:
        _pin_misses = _outer_misses


_NON_YAML_LINE_BREAKS = frozenset("\u000B\u000C\u001C\u001D\u001E\u0085\u2028\u2029")


def _audit(text: str, evaluated: list[str] | None) -> list[str]:
    bad: list[str] = []

    def check(label: str, ok: bool) -> None:
        if evaluated is not None:
            evaluated.append(label)
        if not ok:
            bad.append(label)

    # Line breaks YAML 1.2 does not recognise (U+000B, U+000C, U+001C, U+001D, U+001E,
    # U+0085, U+2028, U+2029) are split
    # on by `str.splitlines`, which this file's models use, so the models and a
    # YAML parser could disagree about where a line ends. Fail closed, on the raw
    # text, before comments are stripped.
    check("no-non-yaml-line-breaks", not _NON_YAML_LINE_BREAKS & set(text))
    check(
        "gate-main-phase-header",
        GATE_MAIN_PHASE_HEADER in _job_block(text, "gate-main"),
    )
    text = _strip_comments(text)
    job_ids = _job_ids(text)
    check("jobs-parsed", bool(job_ids))
    # Before any per-job loop: a job the enumerator cannot see is a job no loop checks.
    check("job-ids-modelled", _job_ids_modelled(text))
    # PRESENCE of the five branch-protection jobs, not exclusivity. These
    # criteria exist to stop a required job being split, removed or renamed out
    # from under branch protection; a job outside the set does not threaten
    # that, and forbidding one made every added job a contract amendment.
    # A MISSING required job still fails here, which is the direction that
    # matters — see AC-0016.
    _missing_jobs = sorted(set(EXPECTED_JOB_NAMES) - set(job_ids))
    check(f"job-id-set[{','.join(_missing_jobs) or 'complete'}]", not _missing_jobs)
    for expected_job_id, expected_name in EXPECTED_JOB_NAMES.items():
        check(
            f"job-name-written[{expected_job_id}]",
            _key_values(_job_block(text, expected_job_id), "name", "    ")
            == [expected_name],
        )
    work_jobs = [j for j in job_ids if j != AGGREGATOR_JOB_ID]

    # AC13: derived set-equality (catches a job ADDED unwired) + a literal floor
    # (catches a job DELETED entirely, which derivation alone cannot see).
    check("work-jobs-floor", all(j in work_jobs for j in REQUIRED_WORK_JOBS))
    check("aggregator-present", AGGREGATOR_JOB_ID in job_ids)

    agg = _job_block(text, AGGREGATOR_JOB_ID)
    # Quote-tolerant like every other key matcher: `'name': make build-check` on a
    # second job put the sole required status-check name on a job of the author's
    # choosing while a bare-spelling count still returned 1.
    _name_re = (rf"^\s*['\"]?name['\"]?\s*:\s*['\"]?"
                rf"{re.escape(AGGREGATOR_NAME)}['\"]?\s*$")
    check("one-required-name", len(re.findall(_name_re, text, re.M)) == 1)
    # ...and it must be THIS job's name. Otherwise renaming the aggregator and
    # putting the required-check name on a trivial `noop` job — wired into needs:,
    # env: and a comparison so every derived check still passes — makes the sole
    # required check a job whose only step is `echo ok`.
    check("required-name-is-aggregator", re.search(_name_re, agg, re.M) is not None)
    check("aggregator-always", _key_values(agg, "if", "    ") == ["${{ always() }}"])
    # A job-level `if:` skips the whole job. On a work job that surfaces as
    # `skipped`, which the aggregator's != "success" catches — but a second `if:` on
    # the aggregator itself is a duplicate YAML key whose winner is parser-dependent,
    # so require exactly one and require it to be always().

    # AC13: the guard must RUN here — not appear as a filename in an echo, a needs:
    # entry or a with: value.
    #
    # PINNED BY EQUALITY, like the other four, and it was the last load-bearing
    # statement that was not. A command-word check saw `python3` and `SELF_NAME` in the
    # argv of
    #     python3 -c "import sys" tools/test-build-check-workflow.py
    # which exits 0 having never executed this file, and it was the ONE argv checker
    # that never consulted `_assignment_prefixed`, so
    # `PYTHONPATH=/tmp/x python3 tools/…` passed too — and with the posture step's body
    # unconstrained, an earlier line in it could write `/tmp/x/sitecustomize.py`
    # containing `os._exit(0)`, after which every python invocation on the box exits 0
    # before running anything. That composes with a neutered anchor: gate-main's
    # in-chain copy of this audit also never runs, because the chain that would run it
    # is a dry run. This is the only auditor inside the job that wears the required
    # check, so it gets the strongest available control and its body is held to the same
    # straight-line rule as the guard's.
    # Both aggregator steps must be unconditional: `if: ${{ false }}` on them merges
    # a PR with every gate red, since the aggregator is the required check.
    # Indexed labels, so an UNNAMED step still gets checked — dropping a step's name
    # previously made it invisible to this loop AND emitted no label to notice.
    for _i, (_nm, _st) in enumerate(_steps(agg)):
        check(f"aggregator-step-no-if[{_nm or f'#{_i}'}]", not _has_if(_st))
    check("aggregator-steps-all-named",
          all(nm for nm, st in _steps(agg) if "run:" in st))
    # The guard body must reach its comparisons. Present-and-load-bearing is not
    # enough: a prepended `exit 0`, a `set +e`, or wrapping them in `if false; then`
    # leaves every comparison intact and never evaluates one. Same shape as
    # export-boundary-strict-shell / -no-set-relax, applied here because this body
    # decides the required check.
    # The STRUCTURAL control on env-file forgery: the aggregator may host exactly the
    # two run steps below, so there is no third step to write GATE_*_RESULT into
    # $GITHUB_ENV from. The substring check that follows is the weaker of the pair and
    # kept only because it can still fail independently — writing the env file from
    # INSIDE one of the two pinned steps satisfies this check and not that one. On its
    # own the substring check was near-decorative: the name need not be written
    # literally (`os.environ['GITHUB_'+'ENV']` defeats it), and the real mitigation is
    # that the bindings live on the guard step, where step-level `env:` outranks
    # anything an earlier step exported.
    check("aggregator-run-steps-pinned",
          {nm for nm, st in _steps(agg) if _run_body(st)} == set(AGGREGATOR_RUN_STEPS))
    # ...and the NON-run steps are known too. The check above reads `_run_body`, which is
    # empty for a `uses:` step, so `- uses: actions/github-script@v7` with
    # `script: core.exportVariable('GATE_MAIN_RESULT','success')` sat outside both it and
    # the env-file check. The forgery still failed — step-level `env:` on the guard
    # outranks an exported value — but the comment above claimed there was "no third
    # step", and that was false as written. Now it is true.
    check("aggregator-action-steps-known", all(
        nm in AGGREGATOR_RUN_STEPS
        # Exactly one `uses:`, equal to one allowed ref — not a substring of the chunk.
        or _step_key_values(st, "uses") in [[u] for u in PINNED_USES]
        for nm, st in _steps(agg)))
    check("no-env-file-writes-in-aggregator", not any(
        "GITHUB_ENV" in ln or "GITHUB_OUTPUT" in ln
        for _n, st in _steps(agg) for ln in _run_lines(st)))
    guard_step = _step_named(agg, "Require every gate")
    guard_lines = _run_lines(guard_step)
    check("guard-strict-shell", bool(guard_lines) and guard_lines[0] == _STRICT_SHELL)
    check("guard-straight-line", bool(guard_step) and _body_is_straight_line(guard_step))
    posture_step = _step_named(agg, "posture test")
    check("guard-runs-in-aggregator", bool(_pinned(posture_step, PINNED_POSTURE)))
    # The two aggregator bodies are pinned as ORDERED STATEMENT SETS, not as allowlisted
    # command words.
    #
    # `_body_is_straight_line` validates the command WORD of each statement and leaves
    # everything else about it free — so with `echo` and `python3` both allowlisted, the
    # posture body could rewrite this file before running it:
    #     echo "raise SystemExit(0)" > tools/test-build-check-workflow.py
    #     python3 tools/test-build-check-workflow.py     # ← still the pinned statement
    # and equivalently `python3 -c "open(SELF,'w').write('pass')"`. That is the third
    # occurrence of one shape: an allowlist over one dimension with a second dimension
    # left free. Enumerating the second dimension (redirections, `-c`, heredocs, …) is
    # the move that failed the previous four times.
    #
    # Both bodies are fully enumerable, so set-equality closes the class without naming
    # a single trick. `no-env-file-writes-in-aggregator` is retained as the ad-hoc
    # instance of it, and still fails independently.
    _actual_posture = _run_lines(posture_step)
    if _actual_posture != [_STRICT_SHELL, PINNED_POSTURE]:
        _note_miss(f"{_STRICT_SHELL}\n              {PINNED_POSTURE}",
                   "\n              ".join(_actual_posture) or "(empty body)")
    check("posture-body-exact", _actual_posture == [_STRICT_SHELL, PINNED_POSTURE])
    # DERIVED, not literal: the expected guard body is built from `work_jobs`, so adding a
    # fourth work job still requires adding its comparison — the property a verbatim pin
    # would have destroyed.
    # Positional where position matters (strict shell FIRST, the summary echo LAST) and a
    # SET in between. Comparison order is not a security property — each line is an
    # independent `&& exit 1` — so requiring file order would have made swapping two job
    # definitions, a cosmetic edit, fail a security assertion with a bare label.
    _actual_guard = _run_lines(guard_step)
    _want_cmp = sorted(_comparison_line(j) for j in work_jobs)
    _guard_ok = (len(_actual_guard) == len(work_jobs) + 2
                 and _actual_guard[:1] == [_STRICT_SHELL]
                 and _actual_guard[-1:] == [GUARD_FINAL_ECHO]
                 and sorted(_actual_guard[1:-1]) == _want_cmp)
    if not _guard_ok:
        _note_miss("\n              ".join([_STRICT_SHELL] + _want_cmp + [GUARD_FINAL_ECHO]),
                   "\n              ".join(_actual_guard) or "(empty body)")
    check("guard-body-exact", _guard_ok)

    # AC3: three-way binding, and each comparison's CONSEQUENT.
    # `[ "$X" != "success" ] || echo ok` carries the comparison and gates nothing.
    agg_flat = _strip_comments(agg)
    for job_id in work_jobs:
        var = _result_var(job_id)
        # Branch protection requires a check by NAME, and a work job's `name:` was
        # never asserted to equal its id. Renaming `gate-credbroker`'s name to
        # anything else passes every other assertion family, all the mutations, and
        # lint-ci-parity — while the required check never reports and every PR pends
        # forever. It fails LOUD (PRs visibly hang) rather than silently green, which
        # is why this is availability rather than a security bypass.
        # `[]` is accepted alongside `[job_id]`: with no `name:` key GitHub displays
        # the job id, so an absent key is already correct. Exactly-one-value semantics
        # otherwise, per `_key_values` — a DUPLICATE `name:` must fail too.
        # The aggregator is the deliberate exception (id `build-check`, name
        # `make build-check`); it is excluded because `work_jobs` excludes it, and
        # `one-required-name` + `required-name-is-aggregator` already pin it.
        check(f"job-name-is-id[{job_id}]",
              _key_values(_job_block(text, job_id), "name", "    ") in ([job_id], []))
        check(f"needs[{job_id}]",
              re.search(rf"^\s*- {re.escape(job_id)}\s*$", agg_flat, re.M) is not None)
        # On the GUARD step, not merely somewhere in the job: moving the bindings to
        # an earlier step lets that step's body write GATE_*_RESULT=success into
        # $GITHUB_ENV, and the guard then reads forged values while every assertion
        # about its body still holds.
        # EXACTLY ONE binding, compared for equality. `re.search` reported the first of
        # two duplicate keys while YAML resolves the last, so appending
        # `GATE_SAST_RESULT: success` forged the result with every check still green.
        check(f"env-binding[{job_id}]",
              _key_values(_step_named(agg, "Require every gate"), var)
              == [f"${{{{ needs.{job_id}.result }}}}"])
        # Command-word model, not a block regex: an earlier draft's whole-block
        # search was satisfied by `echo '[ "$X" != "success" ] && exit 1'`, which
        # greens the required check with every gate failed. The consequent must sit
        # on the same source line as the test.
        # EQUALITY against the pinned form, and the rest of the line may only be
        # `&& echo …` segments terminating in `&& exit 1`. Existence was not enough:
        # `[ "$X" != "success" -a -f /nonexistent ]` satisfies "contains the var and
        # !=" while never being true, and a trailing `&& exit 1` elsewhere on the line
        # satisfied a line-wide search without being that test's consequent.
        pinned = f'[ "${var}" != "success" ]'
        found = ""
        for stmt, line in _statements(agg):
            if stmt == UNPARSEABLE or not _load_bearing(line):
                continue
            if " ".join(stmt.split()) != pinned:
                continue
            segments = [seg.strip() for seg in re.split(r"&&", line) if seg.strip()]
            if segments[-1].split()[:2] != ["exit", "1"]:
                continue
            if " ".join(segments[0].split()) != pinned:
                continue
            # Between the test and `exit 1`, only diagnostics. A second `[` here is
            # how an always-false test chains in and the exit becomes unreachable.
            if any(_command(seg)[0] != "echo" for seg in segments[1:-1]):
                continue
            found = stmt
            break
        check(f"comparison[{job_id}]", bool(found))

    # A one-line total bypass: greens a job with its chain failed, or greens the
    # required check regardless of every needs.*.result.
    check("no-continue-on-error", "continue-on-error" not in text)
    # `env: MAKEFLAGS: '-n'` turns gate-main's ~40-gate chain AND gate-sast's
    # `make sast` into recipe printers that exit 0. `env: PYTHON: 'true'` substitutes
    # the interpreter for the whole chain, because the Makefile uses `PYTHON ?=`.
    # `env: PYTHONOPTIMIZE: '1'` compiles out inline asserts. All three are one line,
    # invisible to argv-level checks, and report success.
    check("no-workflow-env", _key_re("env", "").search(text) is None)
    # `shell: 'true {0}'` on a step — or `defaults: run: shell:` at workflow level —
    # runs `true <script>` and leaves the body untouched. actionlint accepts any
    # value containing `{0}`; zizmor has no rule for it.
    check("no-defaults-block", _key_re("defaults", "").search(text) is None)
    # Job-level `defaults:` re-points every run step's resolution root (its
    # `run: working-directory:`) without any step-level key the
    # `_NO_CWD_STEPS` pins can see (review finding SEC-R6-002's repair).
    # Reject the key at job indent in every job; the workflow-level block
    # stays covered above.
    check("no-job-defaults-block",
          all(_key_values(_job_block(text, jid), "defaults", "    ") == []
              for jid in job_ids))
    # YAML merge-key delivery (review finding R5-001's repair, broadened per
    # round-6 findings R6-001, QE-R6-001, QE-R6-002): an `&anchor`
    # definition, a `*alias` reference, or a `<<:` merge key can carry a live
    # mapping into any job or step without any spelled key the checks above
    # read — PyYAML (the parser lint-ci-parity itself uses) resolves `<<:`
    # merges, so a merge-carried `shell:` or `defaults:` would neuter every
    # run body while every pin stays green. Declared-canonical-subset
    # doctrine: reject the syntax class, do not model its semantics. The
    # matchers are separator- and charset-agnostic (any whitespace after
    # the `:`/`-`, any name characters, digit-initial included) and see
    # merge keys at line start, in sequence position, and in flow
    # position — and they run against a run-body-free view of the
    # workflow, because block scalars are literal shell text, not YAML
    # nodes: a body echoing `- *word:` must not redden the check.
    # BOUNDARY (review findings QE-R8-005, R8-001, SEC-R9-002): these regex
    # arms model only the canonical spellings — quoted keys (`"<<":`),
    # quoted env keys, and next-line flow mappings are invisible to them,
    # and no regex enumeration can close that class. The class owner is the
    # parse layer: `yaml_indirection_violations` (anchor/alias/merge) and
    # the pinned env-key allowlist in `tools/lint-ci-parity.py`, which reads
    # the parsed document where spelling and placement dissolve. These arms
    # stay as defense-in-depth for the canonical spellings only.
    _structure = _strip_run_bodies(text)
    check("no-anchor-alias-merge", not any([
        re.search(r"(?:^|[\s,\[{])<<\s*:", _structure, re.M),
        re.search(r"[:\-]\s+\*[^\s,:\]}]+", _structure),
        re.search(r"[:\-]\s+&[^\s,:\]}]+", _structure),
    ]))
    # Never do: no ${{ }} interpolation in a run: body this change writes or moves.
    check("no-interpolation-in-run", not any(
        "${{" in ln for jid in job_ids for _, st in _steps(_job_block(text, jid))
        for ln in _run_lines(st)))
    # A parse miss must be reported AS a parse miss: otherwise every negative
    # assertion below passes vacuously and the violation list understates the gap.
    for jid in job_ids:
        blk = _job_block(text, jid)
        check(f"steps-parsed[{jid}]", bool(_steps(blk)))
        check(f"shell-parseable[{jid}]",
              not any(st == UNPARSEABLE for st, _ in _statements(blk)))
        check(f"step-indent-modelled[{jid}]",
              all(_step_indent_modelled(st) for _n, st in _steps(blk)))
        # Duplicate mapping keys, retired as a CLASS rather than key by key. `if` and
        # `GATE_*_RESULT` were closed by requiring exactly one value; that left the key
        # that carries the command open — a second `run:` on a step is valid YAML text,
        # resolves last-key-wins, and `_run_body` returns at the FIRST one, so
        # `run: echo bypassed` after the real body audited clean. Closing three of N keys
        # was arbitrary. This closes every key that decides what a step does, and it does
        # not depend on an inference about GitHub's parser either way.
        # Indent-scoped via `_step_key_values`: at `\s*` this also matched keys written
        # inside a block scalar, so a body emitting a YAML fragment tripped it. `with` is
        # in the tuple because a duplicate `with:` leaves `persist-credentials[job]`
        # satisfied by the first binding while YAML resolves the second.
        check(f"no-duplicate-step-keys[{jid}]", all(
            len(_step_key_values(st, key)) <= 1
            for _n, st in _steps(blk)
            for key in ("run", "uses", "working-directory", "name", "env", "with")))
    # The generic whole-body pin. Ordered equality over the statements PLUS the
    # step's working-directory, in one assertion: they are the same control, and
    # splitting them would produce two checks neither of which can fail on the
    # bypass the other covers.
    for _jid, _want in PINNED_JOB_STATEMENTS.items():
        _blk = _job_block(text, _jid)
        _st = _step_named(_blk, _want["step"])
        _actual = _run_lines(_st)
        _cwd = _step_key_values(_st, "working-directory") if _st else []
        _ok = (bool(_st)
               and _actual == list(_want["statements"])
               and _cwd == [_want["working-directory"]])
        if not _ok:
            _note_miss(
                "\n              ".join(_want["statements"])
                + f"\n            (working-directory: {_want['working-directory']})",
                "\n              ".join(_actual) or "(step not found or empty body)")
        check(f"job-statements-pinned[{_jid}]", _ok)

    # Blocker: `working-directory:` on a pinned step runs the pinned text somewhere else.
    for _jid, _stepname in _NO_CWD_STEPS:
        _st = _step_named(_job_block(text, _jid), _stepname)
        check(f"no-working-directory[{_jid}/{_stepname}]",
              bool(_st) and _key_re("working-directory").search(_st) is None)

    # AC12
    check("top-permissions", re.search(
        r"^permissions:\s*\n  contents: read\s*\n(?=\S|\Z)", text, re.M) is not None)
    check("no-pull-request-target", "pull_request_target" not in text)
    check("trigger-pull-request",
          re.search(r"^  pull_request:\s*$", text, re.M) is not None)
    check("trigger-push-main",
          re.search(r"^  push:\s*\n    branches: \[main\]\s*$", text, re.M) is not None)
    # spec/remote-gate-dispatch AC1. Asserted here rather than as a new conjunct on
    # an existing family: the trigger can be removed independently of the other two,
    # so it needs a family that can fail on its own.
    check("trigger-workflow-dispatch",
          re.search(r"^  workflow_dispatch:\s*$", text, re.M) is not None)
    # The last instance of the ladder's shape, found by applying its own prediction rather
    # than by waiting for a reviewer: a POSITIVE substring check over a block is satisfied
    # by that text appearing ANYWHERE in the block — including inside a `run:` body. So
    # `runs-on: [self-hosted, attacker]` plus `echo "runs-on: ubuntu-latest"` in a body
    # passed, which hands the attacker the machine every pinned statement executes on —
    # strictly worse than every bypass found before it. A duplicate key (last-wins) passed
    # for the same reason. Both are now exactly-one key-value comparisons.
    check("concurrency-block", _sub_mapping(text, "concurrency") == {
        "group": EXPECTED_CONCURRENCY_GROUP,
        "cancel-in-progress": "${{ github.event_name == 'pull_request' }}",
    })
    check("one-top-permissions", len(_key_values(text, "permissions", "")) == 1)
    # A flow-style `env: {KEY: value}` mapping on the key line itself is the
    # same env to Actions, but the indent-based key reader below sees zero
    # keys — so the allowlist passes vacuously (review finding SEC-R9-001's
    # repair). Fail closed: any `env:` line with a non-empty inline value
    # reddens regardless of job; the block style remains the only accepted
    # form.
    check("no-flow-style-env",
          re.search(r"^\s+env:[ \t]*[^\s#]", text, re.M) is None)
    for job_id in job_ids:
        blk = _job_block(text, job_id)
        # Exactly one, at job level, equal to the expected value — see the concurrency
        # comment above for why a substring over the block was not enough.
        check(f"timeout[{job_id}]", len(_key_values(blk, "timeout-minutes", "    ")) == 1)
        check(f"runs-on[{job_id}]",
              _key_values(blk, "runs-on", "    ") == [EXPECTED_RUNNER])
        # Same class as runs-on: an environment substitution the gates then execute
        # inside. A container missing make/python fails closed, but the substitution
        # itself is unreviewed by anything else in this repo.
        check(f"no-container[{job_id}]",
              _key_re("container", "    ").search(blk) is None
              and _key_re("services", "    ").search(blk) is None)
        # A job-level concurrency group can SERIALISE these jobs — green, but the
        # whole point of the split undone, and AC11's measurement is post-merge so
        # nothing else would notice.
        check(f"no-job-concurrency[{job_id}]",
              _key_re("concurrency", "    ").search(blk) is None)
        # Every action ref, everywhere — not just in the aggregator. A lookalike like
        # `attacker/repo/actions/checkout@main` would otherwise be treated as a checkout
        # by `_checkout_steps` and satisfy its hardening assertions.
        check(f"uses-pinned[{job_id}]", all(
            _step_key_values(st, "uses") in [[u] for u in PINNED_USES]
            for _n, st in _steps(blk) if _step_key_values(st, "uses")))
        _setups = [st for _n, st in _steps(blk) if "setup-python" in st]
        # TWO claims in one assertion, and they fail on different things. Every
        # setup-python step's inputs are pinned by set equality -- that half
        # holds for every job, including one with no such step. The other half,
        # that the job HAS a Python toolchain, held trivially until a job
        # arrived that legitimately needs none. It is enumerated rather than
        # filtered, the same shape as _PROVISIONING_NOT_AUDITED above: a name
        # that stops matching is reported by `python-free-job-is-python-free`
        # below, where a shape filter would have gone silent.
        check(f"setup-python-with[{job_id}]",
              (bool(_setups) or job_id in _PYTHON_FREE_JOBS)
              and all(_sub_mapping(st, "with") == PINNED_SETUP_PYTHON_WITH
                      for st in _setups))
        # The exemption must stay earned. A job that gains a setup-python step
        # while still named here would otherwise keep an exemption it no longer
        # needs, and the pinning half above would be the only thing left holding
        # it -- which is the weaker claim.
        if job_id in _PYTHON_FREE_JOBS:
            check(f"python-free-job-is-python-free[{job_id}]", not _setups)
        check(f"no-job-permissions[{job_id}]", _key_re("permissions").search(blk) is None)
        # Job-level env: only (4 spaces). Step-level env: at 8 is legitimate and used.
        check(f"no-job-env[{job_id}]", _key_re("env", "    ").search(blk) is None)
        check(f"no-step-shell[{job_id}]", _key_re("shell").search(blk) is None)
        # Step-level env: is legal, its KEYS are not free-form (see _ALLOWED_STEP_ENV).
        _env_keys = [k for _n, st in _steps(blk) for k in _step_env_keys(st)]
        check(f"step-env-keys-allowlisted[{job_id}]",
              all(k in _ALLOWED_STEP_ENV for k in _env_keys))
        checkouts = _checkout_steps(blk)
        check(f"checkout-present[{job_id}]", bool(checkouts))
        # Per CHECKOUT, not per job: a second unhardened checkout otherwise passes. And by
        # set-equality over the whole `with:` mapping, not by substring on two of its keys.
        # `.get`, not `[]`: a renamed job is a graph change that other assertions report,
        # and this one must fail closed rather than raise — a crash inside audit() would
        # take down the whole posture test, turning one violation into no report at all.
        _want_with = PINNED_CHECKOUT_WITH.get(job_id)
        check(f"checkout-with[{job_id}]",
              _want_with is not None and bool(checkouts)
              and all(_sub_mapping(c, "with") == _want_with for c in checkouts))
        if job_id != AGGREGATOR_JOB_ID:
            check(f"no-job-if[{job_id}]", _key_re("if", "    ").search(blk) is None)
            check(f"no-needs[{job_id}]", _key_re("needs", r"\s+").search(blk) is None)

    # ── gate-catalogue-tests: the sharded sibling (spec ci-gate-main-carve-out-sibling) ──
    # Every check below fails closed on an absent job or step: `_job_block`
    # returns "" for a missing job, `_step_named` returns "" for a missing or
    # ambiguous step, and the equality and positional comparisons then fail
    # rather than raise — the same fail-closed rule `_pinned` follows.
    sib = _job_block(text, SIBLING_JOB_ID)
    sib_steps = _steps(sib)
    _matrix = _matrix_shards(sib)
    check("sibling-matrix-shards", len(_matrix) >= 2)
    check("sibling-fail-fast",
          _key_values(sib, "fail-fast", "      ") == ["false"])
    _dispatch = _step_named(sib, SIBLING_DISPATCH_STEP)
    _probe = _step_named(sib, SIBLING_PROBE_STEP)
    _materialize = _step_named(sib, SIBLING_MATERIALIZE_STEP)
    _actual_dispatch = _run_lines(_dispatch)
    if _actual_dispatch != list(PINNED_DISPATCH_BODY):
        _note_miss("\n              ".join(PINNED_DISPATCH_BODY),
                   "\n              ".join(_actual_dispatch)
                   or "(step not found or empty body)")
    check("sibling-dispatch-body-exact",
          _actual_dispatch == list(PINNED_DISPATCH_BODY))
    _actual_probe = _run_lines(_probe)
    if _actual_probe != list(PINNED_PROBE_BODY):
        _note_miss("\n              ".join(PINNED_PROBE_BODY),
                   "\n              ".join(_actual_probe) or "(step not found or empty body)")
    check("sibling-probe-body-exact", _actual_probe == list(PINNED_PROBE_BODY))
    _actual_materialize = _run_lines(_materialize)
    if _actual_materialize != list(PINNED_MATERIALIZE_BODY):
        _note_miss("\n              ".join(PINNED_MATERIALIZE_BODY),
                   "\n              ".join(_actual_materialize)
                   or "(step not found or empty body)")
    check("sibling-materialize-body-exact",
          _actual_materialize == list(PINNED_MATERIALIZE_BODY))
    # Order is load-bearing: a probe that runs after the dispatch step cannot
    # stop a skip the suites already took. Index comparison, not text order,
    # so the check survives comment placement between the steps.
    _probe_idx = next(
        (i for i, (nm, _) in enumerate(sib_steps) if nm == SIBLING_PROBE_STEP), None)
    _dispatch_idx = next(
        (i for i, (nm, _) in enumerate(sib_steps) if nm == SIBLING_DISPATCH_STEP), None)
    check("sibling-probe-before-dispatch",
          _probe_idx is not None and _dispatch_idx is not None
          and _probe_idx < _dispatch_idx)
    # The probe's dist/apm/ check can only be honest after the step that
    # builds dist/ has run: a materialization placed after the probe (or the
    # dispatch) leaves the probe checking a directory nothing produced yet.
    _materialize_idx = next(
        (i for i, (nm, _) in enumerate(sib_steps) if nm == SIBLING_MATERIALIZE_STEP), None)
    check("sibling-materialize-before-probe",
          _materialize_idx is not None and _probe_idx is not None
          and _materialize_idx < _probe_idx)
    # The dispatch step's env mapping is the sole channel routing each matrix
    # replica to its case branch: the body pin cannot see it (the value never
    # appears in the run body) and the key allowlist admits any value. A
    # constant or conditional value silently runs ONE branch's invocations in
    # every replica while every pinned body stays green — so the mapping is
    # pinned by equality (review finding SEC-R3-001's repair).
    check("sibling-dispatch-env-value-exact",
          _sub_mapping(_dispatch, "env") == {"CATALOGUE_SHARD": "${{ matrix.shard }}"})
    # The root Makefile routes `make test` on `$(origin SHARD)` (environment
    # counts), so a step env key named SHARD/SHARDS leaks into the catalogue
    # suite's recursive `make test` and breaks it. The channel is CATALOGUE_SHARD.
    check("sibling-dispatch-env-no-makefile-shard-name",
          not any(k in ("SHARD", "SHARDS")
                  for _n, _st in sib_steps for k in _step_env_keys(_st)))
    # No step in the sibling may carry a step-level `if:` — the spec's Never-do.
    # The probe is the load-bearing case: Actions marks a skipped step's job
    # green, so a conditional probe converts every provisioning gap the probe
    # exists to redden back into a silent skip (review finding SEC-R3-002's
    # repair). The sibling's steps are exempt from the gate-main phase audit,
    # so this is the only machine check of that Never-do.
    check("sibling-no-step-if",
          all(not _step_key_values(st, "if") for _nm, st in sib_steps))
    # The install body, pinned by equality (review finding SEC-R4-002's
    # repair): the probe verifies availability, not provenance, so the
    # dependency channel itself needs the same pin the materialize and probe
    # bodies carry.
    _install = _step_named(sib, SIBLING_INSTALL_STEP)
    _actual_install = _run_lines(_install)
    if _actual_install != list(PINNED_INSTALL_BODY):
        _note_miss("\n              ".join(PINNED_INSTALL_BODY),
                   "\n              ".join(_actual_install)
                   or "(step not found or empty body)")
    check("sibling-install-body-exact",
          _actual_install == list(PINNED_INSTALL_BODY))
    # The strategy block, pinned whole (review findings SEC-R5-001, SEC-R5-002,
    # SEC-R6-001): one equality pin replaces the regex matrix-key model three
    # review rounds broke in a row. The exactly-one key counts below close the
    # duplicate-key class directly — PyYAML resolves a duplicate mapping key
    # last-wins, so a second `matrix:`/`strategy:` binding must redden on its
    # own, not only through the text diff.
    check("sibling-strategy-body-exact",
          _strategy_block(sib) == PINNED_STRATEGY_BODY)
    check("sibling-strategy-single",
          _key_values(sib, "strategy", "    ") == [""])
    check("sibling-matrix-single",
          _key_values(sib, "matrix", "      ") == [""])
    # The matrix↔case cross-pin, both directions (the test-corpus matrix↔SHARDS
    # discipline). A shrunken matrix silently un-runs a branch's suites while
    # every gate stays green; an extra matrix entry hits the `*)` fallback and
    # fails loudly. Either direction of drift is a graph change this must
    # catch — one-direction containment would catch only one of the two.
    _branches = _case_branches(_actual_dispatch)
    check("sibling-matrix-covers-case-branches", set(_branches) <= set(_matrix))
    check("sibling-case-branches-cover-matrix", set(_matrix) <= set(_branches))
    # The sibling's step set is closed, the way the aggregator's is (review finding
    # SEC-R11-001's repair): exactly the five known named steps plus the one unnamed
    # checkout. The body pins above each read ONE named step, so a sixth step — a
    # `run` that appends a pytest option to $GITHUB_ENV before the dispatch step, or
    # an extra `uses:` — passed every one of them while changing what the dispatch
    # step runs. Named or unnamed, run or uses, any extra step reddens this check.
    _known_sibling_steps = sorted(
        ["", SIBLING_INSTALL_STEP, SIBLING_MATERIALIZE_STEP, SIBLING_PROBE_STEP,
         SIBLING_DISPATCH_STEP, "Set up Python (gate-catalogue-tests)"])
    check("sibling-step-set-closed",
          sorted(nm for nm, _ in sib_steps) == _known_sibling_steps
          and all(_step_key_values(st, "uses") in ([], *[[u] for u in PINNED_USES])
                  for _nm, st in sib_steps))
    # AC-0004's absence half: neither moved step name remains in gate-main.
    # The presence half is the dispatch-body pin above — the invocation set
    # lives in the pinned body, so a reintroduced invocation reddens there.
    _main_step_names = {nm for nm, _ in _steps(_job_block(text, "gate-main"))}
    check("moved-steps-left-gate-main",
          not any(name in _main_step_names for name in MOVED_STEP_NAMES))

    # AC4/AC5b: delegation must be a make ARGUMENT. As an env prefix, $(origin) is
    # `environment`, so AC5c runs the SAST leg in gate-main too — silent double scan.
    main_blk = _job_block(text, "gate-main")
    _main_steps = _steps(main_blk)
    modelled_steps = []
    for _name in sorted(GATE_MAIN_PHASE_NAMES):
        _matches = [
            (index, step)
            for index, (actual_name, step) in enumerate(_main_steps)
            if actual_name == _name
        ]
        _phase = STEP_PHASES[_name]
        _step = _matches[0][1] if len(_matches) == 1 else ""
        _conditions = [_yaml_scalar(value) for value in _step_key_values(_step, "if")]
        check(
            f"phase-condition[{_name}]",
            _conditions == [_derived_condition(_phase, _name)],
        )
        if _phase[0] == "PROVISIONING":
            check(
                f"provisioning-id[{_name}]",
                _step_key_values(_step, "id") == [_phase[1]],
            )
        if len(_matches) == 1:
            modelled_steps.append((_matches[0][0], _name, _step, _phase))

    modelled_steps.sort(key=lambda item: item[0])
    _provisioning = [item for item in modelled_steps if item[3][0] == "PROVISIONING"]
    _checks = [item for item in modelled_steps if item[3][0] == "CHECK"]
    _late = next(
        (provision for provision in _provisioning
         if _checks and provision[0] > _checks[0][0]),
        None,
    )
    if _late is not None:
        _order_names = f"{_late[1]} after {_checks[0][1]}"
    elif _provisioning and _checks:
        _order_names = f"{_provisioning[-1][1]} before {_checks[0][1]}"
    else:
        _order_names = "missing provisioning or check phase"
    check(f"provisioning-before-checks[{_order_names}]", _late is None
          and bool(_provisioning) and bool(_checks))

    # AC-0019: the grant guard runs the BASE revision's scripts, isolated, on pull
    # requests only, and falls back to the head copy by reading the base tree.
    _guard = next((st for n, st in _main_steps if n == GUARD_STEP), "")
    _guard_run = _run_body(_guard)
    check("guard-phase-condition[work-loop guard]",
          [_yaml_scalar(v) for v in _step_key_values(_guard, "if")]
          == [_derived_condition(STEP_PHASES[GUARD_STEP], GUARD_STEP)])
    # The guard judges before any code from the change runs in this job: it is the step
    # right after the first checkout, ahead of setup-python, every install and every check.
    _main_names = [n for n, _ in _main_steps]
    check("guard-right-after-checkout[work-loop guard]",
          len(_main_steps) > 1 and _main_names[1:2] == [GUARD_STEP]
          and _main_steps[0][1] in _checkout_steps(main_blk)
          and _main_names.count(GUARD_STEP) == 1)
    check("guard-pull-request-only[work-loop guard]",
          _step_key_values(_guard, "if")[-1:] != []
          and _yaml_scalar(_step_key_values(_guard, "if")[0]).endswith(
              " && github.event_name == 'pull_request'"))
    # SEC-R10-002 (review round 9): the three substring checks that were here
    # (archives-base-scripts, isolated-interpreter) folded with
    # fallback-reads-base-tree below into one whole-body equality pin — a
    # prepended short-circuit kept every substring present while the guard
    # never ran.
    check("guard-body-exact[work-loop guard]",
          _guard_run == PINNED_GUARD_BODY)
    check("guard-shas-through-env[work-loop guard]",
          "${{" not in _guard_run
          and {"BASE_SHA", "HEAD_SHA"} <= set(_step_env_keys(_guard)))

    anchor = _step_named(main_blk, "Run make build-check")
    # EQUALITY, not containment. This single pin replaces four separate argv checks and
    # closes what all four missed: `MAKEFLAGS=-n make build-check …` (prefix), `make -i`
    # / `make -t` (fake success), `${UNSET:--n}` (expansion), and a trailing `-n` folded
    # in from the next YAML line.
    #
    # It also subsumes the separate delegation-is-argument and delegation-not-prefix
    # checks, which are GONE rather than kept alongside it: neither could fail without
    # this one failing too, and this file's own history says a conjunct that cannot fail
    # independently inflates the matrix without adding a proof. The classes they named
    # are now several MUTATIONS against this one assertion, which is the right shape —
    # `SAST_DELEGATED=1 make build-check PACKS_DIR=packs` is simply not equal to the
    # pinned text, so it fails here with the ADR-0086 reasoning above it.
    check("anchor-step", bool(_pinned(anchor, PINNED_ANCHOR)))
    # AC14(1): lint-nosec-form sets a caveat and exits 0 without bandit, so the
    # install must be in THIS job — it runs inside make build-check's chain, and the
    # split moved the SAST provisioning to gate-sast.
    #
    # This asserts PLACEMENT, not efficacy. #986 landed the install independently
    # with a pinned version plus a runtime probe that bandit's registry resolves as
    # lint-nosec-form's id_checker() expects; that probe is the real guarantee and
    # is stronger than anything a text matcher can claim. What the split can break —
    # and all this needs to catch — is the step ending up in the wrong job.
    # _step_named fails closed on ambiguity; the previous first-match lookup let an
    # earlier step merely MENTIONING bandit satisfy this while the real install was
    # deleted. Also require the pinned-version read and the registry probe, which are
    # what make the install load-bearing rather than nominal.
    bandit_step = _step_named(main_blk, "bandit")
    check("gate-main-bandit", bool(bandit_step)
          and bool(_invocation(bandit_step, "pip", "install"))
          and "requirements-sast.txt" in bandit_step
          and bool(_invocation(bandit_step, "python") or "extension_loader" in bandit_step))

    # spec/site-ci-contract-closure AC2. Each site module must be an ARGUMENT of a
    # pytest statement inside gate-main — not merely a token somewhere in the file.
    # `_invocation` enforces command-word + argv membership, so a module named only
    # in a comment, in an `echo`, or in another job does not satisfy this.
    #
    # Placement is asserted against gate-main by job id, not "the required job":
    # branch protection requires four contexts, and the aggregator is one of them
    # but runs no pytest. Its two run steps are pinned by AGGREGATOR_RUN_STEPS, so
    # a module smuggled there would fail that pin instead.
    for _mod in SITE_TEST_MODULES:
        check(f"site-module[{_mod}]",
              bool(_invocation(main_blk, "python", "-m", "pytest", _mod))
              or bool(_invocation(main_blk, "python3", "-m", "pytest", _mod))
              or bool(_invocation(main_blk, "pytest", _mod)))

    # AC4: the contrast gate runs in gate-main, checker and suite both.
    for _script in CONTRAST_SCRIPTS:
        if _script.endswith("test_check_docs_contrast.py"):
            ok = (bool(_invocation(main_blk, "python", "-m", "pytest", _script))
                  or bool(_invocation(main_blk, "python3", "-m", "pytest", _script))
                  or bool(_invocation(main_blk, "pytest", _script)))
        else:
            ok = (bool(_invocation(main_blk, "python", _script))
                  or bool(_invocation(main_blk, "python3", _script)))
        check(f"contrast-gate[{_script}]", ok)

    # The `*-body-exact` checks below subsume statement-equality pins on these four
    # statements: `_run_lines(step) == [P]` implies `_pinned(step, P)` unconditionally
    # (same source, and none of the pinned texts contains `;`, `&&`, `||` or a
    # trailing `&`). Four such conjuncts were written here and removed rather than
    # kept — this file's own history deletes conjuncts that cannot fail independently,
    # because they inflate the family and mutation counts without adding a proof. The
    # `site-module[*]` / `contrast-gate[*]` membership checks DO stay: they compare an
    # independent roster against the pinned strings, so a coordinated edit to both the
    # workflow and a `PINNED_*` constant still fails there.

    # Whole-body equality, not statement presence. `_pinned` finds a statement
    # wherever it sits, so a prepended `exit 0` left every pin satisfied while the
    # step ran nothing — measured green. These three bodies are finitely enumerable
    # (one, one, and two statements), which is this file's own stated escape from the
    # neutering ladder: pin the whole set rather than enumerate what may not precede it.
    check("site-guides-body-exact",
          _run_lines(_step_named(main_blk, "pytest guides + catalogue navigation"))
          == [PINNED_SITE_GUIDES_PYTEST])
    check("site-build-body-exact",
          _run_lines(_step_named(main_blk, "pytest site build + link rewriting"))
          == [PINNED_SITE_BUILD_PYTEST])
    check("contrast-body-exact",
          _run_lines(_step_named(main_blk, "docs palette contrast gate"))
          == [PINNED_CONTRAST_CHECKER, PINNED_CONTRAST_SUITE])
    check("pages-concurrency-body-exact",
          _run_lines(_step_named(main_blk, "pages.yml concurrency posture"))
          == [PINNED_PAGES_CONCURRENCY])

    # AC5. build-check.yml must carry NO paths: filter. Its jobs are required
    # contexts by name, so a filtered trigger means a PR touching none of the
    # filtered paths never runs the workflow, the required checks never report,
    # and the PR is permanently unmergeable — Expected, not skipped-as-success.
    # `_on_block` returns "" when the top-level key is not the bare `on:` it anchors
    # on, and `search("")` is trivially falsy — so requiring the span be NON-EMPTY is
    # what keeps this fail-closed. Without that, quoting the key as `'on':` (a
    # yamllint-truthy-friendly spelling nothing else here pins) made the whole
    # assertion vacuous and a paths: filter passed undetected.
    # Every key assertion in this file matches a SPELLING (`k:`, `'k':`, `k :`). Two
    # standard YAML forms resolve to the same key and match none of them: an
    # escape-encoded key (`"i\x66":` → `if`) and explicit-key syntax (`? if` /
    # `: value`). Rather than teach every matcher two more spellings, refuse the
    # syntax outright — neither appears in this workflow or the fixture, and neither
    # has a legitimate use here.
    #
    # Matched in KEY POSITION, not at line start. An earlier draft anchored both
    # alternatives to `^`, which closed the spelling only where it had been found:
    # `pull_request: {branches: [main], "p\x61ths": ['tools/**']}` audited clean
    # while resolving to a live `paths` filter. Line-anchoring also false-positived
    # on any line beginning with a quoted string containing a backslash — the shape
    # a backslash-continued command already produces twice in this workflow.
    _unmodelled = _UNMODELLED_KEY_RE.search(text)
    if _unmodelled:
        _note_miss("no `? key` or escape-encoded key syntax",
                   _unmodelled.group(0).strip())
    check("no-unmodelled-key-syntax", _unmodelled is None)
    # Exactly one top-level `on:`. Every other key in this file closes the
    # duplicate-key class; `on:` was the one left open, and it is the key deciding
    # whether the required contexts report at all. A second `on:` also truncates
    # `_on_block`, so the mapping YAML actually resolves would go unscanned.
    check("one-on-key", len(_key_values(text, "on", "")) == 1)
    _on = _on_block(text)
    check("no-path-filter",
          bool(_on) and not any(r.search(_on) for r in _TRIGGER_PATHS_RES))

    # AC4: the predicate has exactly one consumer.
    sast_blk = _job_block(text, "gate-sast")
    sast_step = _step_named(sast_blk, "make sast")
    check("sast-step-present", bool(_pinned(sast_step, PINNED_SAST)))
    # EQUALITY, and exactly one binding: `… != 'true' && false` satisfies a substring
    # test while `make sast` never runs, and a SECOND `if:` appended after the pinned one
    # wins under last-key-wins while findall still reported only the first.
    check("sast-step-condition",
          _key_values(sast_step, "if") == [PINNED_SAST_IF.split("if: ", 1)[1]])
    # SEC-R10-001 (review round 9): the detect step that PRODUCES skip_sast is
    # pinned whole — the if-condition pin below holds the consumer, but the
    # producer's body was unpinned, so a prepended skip line skipped SAST with
    # every check green.
    _sast_detect = _step_named(sast_blk, "Detect whether SAST-relevant files changed")
    check("sast-detect-body-exact", _run_body(_sast_detect) == PINNED_SAST_DETECT_BODY)
    install = _step_named(sast_blk, "SAST/SCA tools")
    # Pinned too: `pip install --dry-run -r …` exits 0 and installs nothing, and
    # `--dry-run` was in the flag denylist only for make.
    check("sast-install-present", bool(_pinned(install, PINNED_SAST_INSTALL)))
    check("sast-install-unconditional", bool(install) and not _has_if(install))

    # AC14(2): the export-boundary suite's silent tree-shape skip.
    exp_blk = _job_block(text, "gate-export-boundary")
    exp_step = _step_named(exp_blk, "pytest export-boundary gate")
    check("export-boundary-full-checkout", "sparse-checkout" not in exp_blk)
    check("export-boundary-no-if", bool(exp_step) and not _has_if(exp_step))
    exp_lines = _run_lines(exp_step)
    check("export-boundary-strict-shell",
          bool(exp_lines) and exp_lines[0] == _STRICT_SHELL)
    check("export-boundary-straight-line",
          bool(exp_step) and _body_is_straight_line(exp_step))
    check("export-boundary-tree-probe", bool(_pinned(exp_step, PINNED_TREE_PROBE)))
    check("export-boundary-probe-not-negated", not any(
        st.split()[:1] == ["!"] and "packages/agentbundle" in st
        for st, _ in _statements(exp_step)))
    # The pipeline pinned whole, `| tee` included. Containment let
    # `PYTEST_ADDOPTS=--co python -m pytest …` through — exit 0 against a FAILING suite,
    # and because nothing ran there were no `SKIPPED` lines either, so the skip grep
    # below passed as well. Two controls, one bypass. Equality ends the class, and
    # subsumes the separate --collect-only check, which is deleted rather than kept as a
    # conjunct that can no longer fail on its own.
    pytest_stmt = _pinned(exp_step, PINNED_EXPORT_PYTEST)
    check("export-boundary-skip-flag", bool(pytest_stmt))
    # (An earlier draft had an "export-boundary-no-bare-pipe" check here. Its second
    # conjunct was loop-invariant, so it could never fail independently of
    # export-boundary-strict-shell and its mutation passed only for that co-fired
    # reason — it inflated the matrix without adding a proof. Pipeline safety is now
    # covered by requiring `set -euo pipefail` as the FIRST statement.)
    # The grep must read the file `tee` wrote. Untied, pointing it at a path nothing
    # creates passes: grep exits 2 on a missing file and `!` inverts that to 0, so
    # every skip becomes invisible.
    # Compared as UNQUOTED EQUALITY of the last argument, not by substring: dropping the
    # quotes and appending a suffix (`… "$RUNNER_TEMP/out.txt"` written, then
    # `grep … $RUNNER_TEMP/out.txt.bak` read) satisfies `target in stmt` while grepping a
    # file nothing creates — grep exits 2, `!` inverts it to 0, and every skip is
    # invisible again.

    def _unquote(tok: str) -> str:
        return tok.strip().strip("\"'")

    _tee_target = ""
    for _st, _ in _statements(exp_step):
        _toks = _st.split()
        if "tee" in _toks:
            _idx = _toks.index("tee")
            if _idx + 1 < len(_toks):
                _tee_target = _unquote(_toks[_idx + 1])
            break
    grep_stmt = next((st for st, ln in _statements(exp_step)
                      if st != UNPARSEABLE and _command(st)[0] == "grep"
                      and SKIP_ASSERT_PATTERN in st and _load_bearing(ln)
                      and _tee_target
                      and _unquote(st.split()[-1]) == _tee_target), "")
    check("export-boundary-skip-check", bool(grep_stmt))
    # The grep must be negated: `grep -q` exits 0 when it FINDS a skip, so a bare
    # `grep … && exit 1` as the last line is red on healthy runs and green on skips.
    check("export-boundary-skip-negated", bool(grep_stmt) and any(
        ln.lstrip().startswith("!") and "grep" in ln for ln in _run_lines(exp_step)))

    return bad


# ── Self-test ────────────────────────────────────────────────────────────────

_FIXTURE = REPO_ROOT / "tools" / "fixtures" / "build-check-good.yml"


def _baseline() -> str:
    """The clean five-job baseline every proof runs against.

    It must be SHAPE-REPRESENTATIVE of the real workflow, not merely valid: an
    earlier fixture had four single-line steps per job and no `push:` trigger, which
    hid two defects (a job-block/step-block confusion, and the unasserted push run
    that AC12 calls load-bearing) and mutation-proved the file against a workflow
    with that mitigation already absent.
    """
    if _FIXTURE.is_file():
        text = _FIXTURE.read_text(encoding="utf-8")
        gate_main_runner = "  gate-main:\n    runs-on: ubuntu-latest\n"
        if gate_main_runner not in text:
            raise SystemExit("baseline fixture lost gate-main runner")
        text = text.replace(
            gate_main_runner,
            gate_main_runner + GATE_MAIN_PHASE_HEADER,
            1,
        )
        setup_uses = (
            "      - uses: actions/setup-python@"
            "6d4fd22b20465ccc0f7354476588e8df7c9ca0e0\n"
        )
        setup_step = (
            "      - name: Set up Python\n"
            "        id: python\n"
            "        if: '!cancelled()'\n"
            "        uses: actions/setup-python@"
            "6d4fd22b20465ccc0f7354476588e8df7c9ca0e0\n"
        )
        if setup_uses not in text:
            raise SystemExit("baseline fixture lost gate-main setup-python")
        # The guard step is audited for its body and its place: it carries the live step,
        # right after checkout and before setup-python.
        _live = dict(_steps(_job_block(WORKFLOW.read_text(encoding="utf-8"), "gate-main")))
        text = text.replace(setup_uses, f"      - {_live[GUARD_STEP]}\n" + setup_step, 1)
        # SEC-R10-001: the SAST detect step is body-pinned, so the baseline
        # carries the live body rather than the fixture's one-line stub.
        _live_sast = dict(
            _steps(_job_block(WORKFLOW.read_text(encoding="utf-8"), "gate-sast"))
        )
        _stub_sast = dict(_steps(_job_block(text, "gate-sast")))[
            "Detect whether SAST-relevant files changed"
        ]
        text = text.replace(
            f"      - {_stub_sast}\n",
            f"      - {_live_sast['Detect whether SAST-relevant files changed']}\n",
            1,
        )

        fixture_modelled_steps = (
            "Install tools dependencies",
            "Install bandit unconditionally (lint-nosec-form's ID registry)",
            "Run make build-check",
            "pytest guides + catalogue navigation",
            "pytest site build + link rewriting",
            "docs palette contrast gate",
            "pages.yml concurrency posture",
        )
        for name in fixture_modelled_steps:
            phase = STEP_PHASES[name]
            condition = _derived_condition(phase, name)
            quoted = f"'{condition}'" if phase[0] == "PROVISIONING" else f'"{condition}"'
            original = f"      - name: {name}\n"
            additions = original
            if phase[0] == "PROVISIONING":
                additions += f"        id: {phase[1]}\n"
            additions += f"        if: {quoted}\n"
            if original not in text:
                raise SystemExit(f"baseline fixture lost modelled step {name!r}")
            text = text.replace(original, additions, 1)

        present_names = {
            name for name, _step in _steps(_job_block(text, "gate-main"))
        }
        missing_provisioning = sorted(GATE_MAIN_PROVISIONING - present_names)
        provisioning_steps = "".join(
            f"      - name: {name}\n"
            f"        id: {STEP_PHASES[name][1]}\n"
            "        if: '!cancelled()'\n"
            "        run: true\n"
            for name in missing_provisioning
        )
        bandit_marker = (
            "      - name: Install bandit unconditionally "
            "(lint-nosec-form's ID registry)\n"
        )
        text = text.replace(bandit_marker, provisioning_steps + bandit_marker, 1)

        present_names = {
            name for name, _step in _steps(_job_block(text, "gate-main"))
        }
        missing_checks = sorted(GATE_MAIN_CHECKS - present_names)
        check_steps = "".join(
            f"      - name: {name}\n"
            f"        if: \"{_derived_condition(STEP_PHASES[name], name)}\"\n"
            "        run: true\n"
            for name in missing_checks
        )
        first_fixture_check = "      - name: ruff lint\n"
        return text.replace(first_fixture_check, check_steps + first_fixture_check, 1)
    raise SystemExit(
        f"missing baseline fixture {_FIXTURE.relative_to(REPO_ROOT)} — "
        "the self-test cannot prove anything without it"
    )


def _job_span(text: str, job_id: str) -> tuple[int, int]:
    m = re.search(rf"^  {re.escape(job_id)}:\s*$", text, re.M)
    if not m:
        return (-1, -1)
    nxt = re.search(r"^  [A-Za-z0-9_-]+:\s*$", text[m.end():], re.M)
    return (m.end(), m.end() + nxt.start() if nxt else len(text))


def _reindent_job_steps(text: str, job_id: str) -> str:
    """Reindent every step in one job to 4 spaces — still valid YAML, but the
    6-space step scan finds nothing, which must be reported as a parse miss rather
    than silently vacuuming every negative assertion in that job."""
    lo, hi = _job_span(text, job_id)
    if lo < 0:
        return text
    return text[:lo] + text[lo:hi].replace("\n      - ", "\n    - ") + text[hi:]


def _first_step_dash(text: str, dash: str) -> str:
    """Rewrite the sibling's first step so its dash line carries no content."""
    lo, hi = _job_span(text, SIBLING_JOB_ID)
    if lo < 0:
        return text
    return text[:lo] + re.sub(
        r"^(    steps:\n)      - ([^\n]+)\n",
        lambda m: f"{m.group(1)}      {dash}\n        {m.group(2)}\n",
        text[lo:hi], count=1, flags=re.M) + text[hi:]


def _sub_in_job(text: str, job_id: str, old: str, new: str) -> str:
    lo, hi = _job_span(text, job_id)
    if lo < 0:
        return text
    return text[:lo] + text[lo:hi].replace(old, new, 1) + text[hi:]


def _move_named_step_after(text: str, source: str, target: str,
                           job: str = "gate-main") -> str:
    """Move one named step of *job* after another for an ordering mutation."""
    lo, hi = _job_span(text, job)
    block = text[lo:hi]
    source_match = re.search(
        rf"^      - name: {re.escape(source)}\n.*?(?=^      - |\Z)",
        block,
        re.M | re.S,
    )
    if source_match is None:
        return text
    source_step = source_match.group(0)
    block = block[:source_match.start()] + block[source_match.end():]
    target_match = re.search(
        rf"^      - name: {re.escape(target)}\n.*?(?=^      - |\Z)",
        block,
        re.M | re.S,
    )
    if target_match is None:
        return text
    insertion = target_match.end()
    block = block[:insertion] + source_step + block[insertion:]
    return text[:lo] + block + text[hi:]


def _move_guard_after_python(text: str) -> str:
    """*text* with the gate-main guard step moved to just before `Install tools dependencies`."""
    lo, hi = _job_span(text, "gate-main")
    block = text[lo:hi]
    start = block.index(f"      - name: {GUARD_STEP}\n")
    end = block.index("\n      - ", start + 1) + 1
    step, rest = block[start:end], block[:start] + block[end:]
    at = rest.index("      - name: Install tools dependencies\n")
    return text[:lo] + rest[:at] + step + rest[at:] + text[hi:]


MIN_MUTATIONS = 180
MIN_ASSERTION_FAMILIES = 80


_MUTATIONS: list[tuple[str, str, object]] = [
    # -- run-grant AC-0019: the guard step -----------------------------------------
    ("guard-runs-on-every-event", "guard-pull-request-only[work-loop guard]",
     lambda t: t.replace(" && github.event_name == 'pull_request'\"", "\"")),
    ("guard-drop-base-archive", "guard-body-exact[work-loop guard]",
     lambda t: t.replace('git archive "$BASE_SHA" "$scripts"', 'git archive "$HEAD_SHA" "$scripts"')),
    ("guard-no-isolated-interpreter", "guard-body-exact[work-loop guard]",
     lambda t: t.replace('python3 -I "$copy/brief-runner.py"', 'python3 "$copy/brief-runner.py"')),
    ("guard-splices-sha-into-run", "guard-shas-through-env[work-loop guard]",
     lambda t: t.replace('--from "$BASE_SHA"', '--from ${{ github.event.pull_request.base.sha }}')),
    ("guard-moved-after-setup-python", "guard-right-after-checkout[work-loop guard]",
     lambda t: _move_guard_after_python(t)),
    ("guard-waits-on-setup-python", "guard-phase-condition[work-loop guard]",
     lambda t: t.replace("!cancelled() && github.event_name == 'pull_request'",
                         "!cancelled() && steps.python.conclusion == 'success' && github.event_name == 'pull_request'")),
    ("guard-fallback-from-exit-code", "guard-body-exact[work-loop guard]",
     lambda t: t.replace("grep -qxF 'GUARD_VERB = \"guard\"'", "grep -qxF 'x'")),
    ("guard-exit-0-prefix", "guard-body-exact[work-loop guard]",
     lambda t: t.replace("          scripts=packs/core/.apm/skills/work-loop/scripts\n",
                         "          exit 0\n          scripts=packs/core/.apm/skills/work-loop/scripts\n", 1)),
    ("sast-detect-skip-prefix", "sast-detect-body-exact",
     lambda t: t.replace("          base=\"$BASE_SHA\"\n",
                         "          echo \"skip_sast=true\" >> \"$GITHUB_OUTPUT\"\n          exit 0\n          base=\"$BASE_SHA\"\n", 1)),
    ("sast-detect-config-loop-dropped", "sast-detect-body-exact",
     lambda t: t.replace(
         "          for c in $cfg; do\n"
         "            if printf '%s\\n' \"$changed\" | grep -qxF \"$c\"; then run=true; fi\n"
         "          done\n",
         "", 1)),
    # -- spec/site-ci-contract-closure AC2/AC4/AC5 -------------------------------
    # Removal is the mode a bare presence assertion cannot see, so each family is
    # proved by deleting the thing it pins rather than by asserting it is there.
    # One deletion mutation PER module. `_family` collapses `site-module[<mod>]` to
    # `site-module[*]`, so a single member would satisfy the coverage claim while the
    # other six sat unmutated — the exact asserted-but-unproven posture this file
    # exists to reject. Generated, so adding a module to SITE_TEST_MODULES cannot
    # silently ship without its proof.
    *[(f"drop-site-module[{_m}]", f"site-module[{_m}]",
       (lambda mod: (lambda t: t.replace(f"          {mod}\n", "")))(_m))
      for _m in SITE_TEST_MODULES],
    # Misspelling, the mode a substring match over the file would still pass.
    ("misspell-site-module", "site-module[tools/test_build_site_routing.py]",
     lambda t: t.replace("tools/test_build_site_routing.py",
                         "tools/test_build_site_routeing.py")),
    # Present in the file, but MOVED to a job whose name branch protection requires
    # for a different purpose and which runs no site tests. A plain deletion would
    # prove only what drop-site-module already proves; this makes job PLACEMENT the
    # thing that fails, which is what AC2 actually claims to detect.
    ("site-module-wrong-job", "site-module[tools/test_catalogue_navigation.py]",
     lambda t: _sub_in_job(
         _sub_in_job(t, "gate-main",
                     "          tools/test_catalogue_navigation.py\n", ""),
         "gate-sast", "      - name: Run make sast\n",
         "      - name: pytest moved\n        run: >-\n          python -m pytest\n"
         "          tools/test_catalogue_navigation.py\n"
         "      - name: Run make sast\n")),
    # Named only inside an echo — the command-word rule must reject it.
    ("echo-wrap-site-modules", "site-module[tools/test_check_guide_index.py]",
     lambda t: t.replace("          python -m pytest\n"
                         "          tools/test_validate_guides.py\n"
                         "          tools/test_check_guide_index.py\n",
                         "          echo python -m pytest\n"
                         "          tools/test_validate_guides.py\n"
                         "          tools/test_check_guide_index.py\n")),
    ("drop-contrast-checker", "contrast-gate[tools/check-docs-contrast.py]",
     lambda t: t.replace("          python3 tools/check-docs-contrast.py\n", "")),
    ("drop-contrast-suite", "contrast-gate[tools/test_check_docs_contrast.py]",
     lambda t: t.replace(
         "          python -m pytest tools/test_check_docs_contrast.py -q\n", "")),
    ("drop-pages-concurrency-posture", "pages-concurrency-body-exact",
     lambda t: t.replace("        run: python3 tools/test-pages-concurrency.py\n", "", 1)),
    ("if-false-on-contrast-step", "phase-condition[docs palette contrast gate]",
     lambda t: t.replace("      - name: docs palette contrast gate\n",
                         "      - name: docs palette contrast gate\n        if: ${{ false }}\n")),
    ("if-false-on-site-step",
     "phase-condition[pytest guides + catalogue navigation]",
     lambda t: t.replace("      - name: pytest guides + catalogue navigation\n",
                         "      - name: pytest guides + catalogue navigation\n        if: ${{ false }}\n")),
    ("cwd-redirect-contrast-step", "no-working-directory[gate-main/docs palette contrast gate]",
     lambda t: t.replace("      - name: docs palette contrast gate\n",
                         "      - name: docs palette contrast gate\n        working-directory: tools\n")),
    # The vacuity guard: quoting the top-level key must not silently disable the
    # assertion above it.
    ("collect-only-site-guides", "site-guides-body-exact",
     lambda t: t.replace("          python -m pytest\n          tools/test_validate_guides.py",
                         "          python -m pytest --collect-only\n          tools/test_validate_guides.py")),
    ("k-filter-site-build", "site-build-body-exact",
     lambda t: t.replace("          tools/test_build_site_routing.py\n",
                         "          tools/test_build_site_routing.py -k nope\n")),
    ("k-filter-contrast-suite", "contrast-body-exact",
     lambda t: t.replace("python -m pytest tools/test_check_docs_contrast.py -q",
                         "python -m pytest tools/test_check_docs_contrast.py -q -k nope")),
    ("dry-run-contrast-checker", "contrast-body-exact",
     lambda t: t.replace("python3 tools/check-docs-contrast.py",
                         "python3 tools/check-docs-contrast.py --dry-run")),
    ("flow-escaped-paths-key", "no-unmodelled-key-syntax",
     lambda t: t.replace("  pull_request:\n    branches: [main]\n",
                         "  pull_request:\n    branches: [main]\n"
                         "  pull_request: {branches: [main], \"p\\x61ths\": ['tools/**']}\n", 1)),
    ("escaped-key-syntax", "no-unmodelled-key-syntax",
     lambda t: t.replace('      - name: docs palette contrast gate\n',
                         '      - name: docs palette contrast gate\n        "i\\x66": ${{ false }}\n')),
    ("explicit-key-syntax", "no-unmodelled-key-syntax",
     lambda t: t.replace('      - name: docs palette contrast gate\n',
                         '      - name: docs palette contrast gate\n        ? if\n        : ${{ false }}\n')),
    ("duplicate-on-key", "one-on-key",
     lambda t: t.rstrip() + "\non:\n  pull_request:\n    paths: ['x']\n"),
    ("flow-style-trigger-paths", "no-path-filter",
     lambda t: t.replace("  pull_request:\n    branches: [main]\n",
                         "  pull_request:\n    branches: [main]\n"
                         "  pull_request: {branches: [main], paths: ['tools/**']}\n", 1)),
    ("exit-0-prefix-in-contrast-step", "contrast-body-exact",
     lambda t: t.replace("          python3 tools/check-docs-contrast.py\n",
                         "          exit 0\n          python3 tools/check-docs-contrast.py\n")),
    ("exit-0-prefix-in-site-step", "site-guides-body-exact",
     lambda t: t.replace("          python -m pytest\n          tools/test_validate_guides.py",
                         "          exit 0\n          python -m pytest\n          tools/test_validate_guides.py")),
    ("exit-0-prefix-in-site-build-step", "site-build-body-exact",
     lambda t: t.replace("          python -m pytest\n          tools/test_build_site_link_rewrites.py",
                         "          exit 0\n          python -m pytest\n          tools/test_build_site_link_rewrites.py")),
    ("quote-paths-key", "no-path-filter",
     lambda t: t.replace("  pull_request:\n    branches: [main]\n",
                         "  pull_request:\n    branches: [main]\n    'paths':\n      - 'tools/**'\n", 1)),
    ("paths-ignore-key", "no-path-filter",
     lambda t: t.replace("  pull_request:\n    branches: [main]\n",
                         "  pull_request:\n    branches: [main]\n    paths-ignore:\n      - 'docs/**'\n", 1)),
    ("deep-indent-paths", "no-path-filter",
     lambda t: t.replace("  pull_request:\n    branches: [main]\n",
                         "  pull_request:\n      branches: [main]\n      paths:\n        - 'tools/**'\n", 1)),
    # Vacuity guard: respelling the top-level `on:` key must not silently disable
    # `no-path-filter` by emptying the span it searches.
    ("quote-on-key", "no-path-filter",
     lambda t: t.replace("on:\n", "'on':\n", 1)),
    # A paths: filter on a workflow whose jobs are required contexts leaves every
    # non-matching PR permanently unmergeable.
    ("add-path-filter", "no-path-filter",
     lambda t: t.replace("  pull_request:\n    branches: [main]\n",
                         "  pull_request:\n    branches: [main]\n"
                         "    paths:\n      - 'tools/**'\n")),
    # -- the neutering class, applied to EVERY control (round-8 blocker 1) --------
    ("or-true-anchor", "anchor-step",
     lambda t: t.replace("make build-check PACKS_DIR=packs SAST_DELEGATED=1",
                         "make build-check PACKS_DIR=packs SAST_DELEGATED=1 || true")),
    ("background-anchor", "anchor-step",
     lambda t: t.replace("make build-check PACKS_DIR=packs SAST_DELEGATED=1",
                         "make build-check PACKS_DIR=packs SAST_DELEGATED=1 &")),
    ("dry-run-anchor", "anchor-step",
     lambda t: t.replace("make build-check PACKS_DIR=packs SAST_DELEGATED=1",
                         "make -n build-check PACKS_DIR=packs SAST_DELEGATED=1")),
    ("redirect-anchor", "anchor-step",
     lambda t: t.replace("make build-check PACKS_DIR=packs SAST_DELEGATED=1",
                         "make -C /tmp build-check PACKS_DIR=packs SAST_DELEGATED=1")),
    ("or-true-sast", "sast-step-present",
     lambda t: t.replace("make sast", "make sast || true")),
    ("or-true-guard", "guard-runs-in-aggregator",
     lambda t: t.replace(f"python3 {SELF_NAME}\n", f"python3 {SELF_NAME} || true\n")),
    ("or-true-tree-probe", "export-boundary-tree-probe",
     lambda t: t.replace("test -d packages/agentbundle", "test -d packages/agentbundle || true")),
    ("or-true-grep", "export-boundary-skip-check",
     lambda t: t.replace('! grep -Eq "^SKIPPED" "$RUNNER_TEMP/out.txt"',
                         'grep -Eq "^SKIPPED" "$RUNNER_TEMP/out.txt" || true')),
    # -- quoted-separator smuggling (round-8 blocker 2) --------------------------
    ("quoted-and-anchor", "anchor-step",
     lambda t: t.replace("run: make build-check PACKS_DIR=packs SAST_DELEGATED=1",
                         'run: echo "off && make build-check PACKS_DIR=packs SAST_DELEGATED=1"')),
    ("quoted-semi-tree-probe", "export-boundary-tree-probe",
     lambda t: t.replace("          test -d packages/agentbundle",
                         '          echo "x; test -d packages/agentbundle"')),
    ("unbalanced-quote", "shell-parseable[gate-main]",
     lambda t: t.replace("run: make build-check PACKS_DIR=packs SAST_DELEGATED=1",
                         'run: echo "unterminated')),
    # -- echo-spoofing (rounds 7-8) ---------------------------------------------
    ("echo-wrap-anchor", "anchor-step",
     lambda t: t.replace("run: make build-check PACKS_DIR=packs SAST_DELEGATED=1",
                         'run: echo "make build-check PACKS_DIR=packs SAST_DELEGATED=1"')),
    ("echo-wrap-comparisons", "comparison[gate-main]",
     lambda t: t.replace('[ "$GATE_MAIN_RESULT" != "success" ] && echo "::error::gate-main reported $GATE_MAIN_RESULT" && exit 1',
                         "echo " + repr('[ "$GATE_MAIN_RESULT" != "success" ] && echo "::error::gate-main reported $GATE_MAIN_RESULT" && exit 1'))),
    ("echo-wrap-guard", "guard-runs-in-aggregator",
     lambda t: t.replace(f"          python3 {SELF_NAME}\n",
                         f'          echo "python3 {SELF_NAME}"\n')),
    ("echo-wrap-bandit", "gate-main-bandit",
     lambda t: t.replace('          pip install "$pin"', '          echo "pip install $pin"')),
    ("drop-bandit-pin-read", "gate-main-bandit",
     lambda t: t.replace("tools/requirements-sast.txt", "elsewhere.txt", 1)),
    ("echo-wrap-sast-install", "sast-install-present",
     lambda t: t.replace("pip install -r tools/requirements-sast.txt",
                         'echo "pip install -r tools/requirements-sast.txt"')),
    # -- consequents and negation ------------------------------------------------
    ("drop-consequent", "comparison[gate-sast]",
     lambda t: t.replace('[ "$GATE_SAST_RESULT" != "success" ] && echo "::error::gate-sast reported $GATE_SAST_RESULT" && exit 1',
                         '[ "$GATE_SAST_RESULT" != "success" ] && echo "::error::gate-sast reported $GATE_SAST_RESULT" || echo ok')),
    ("negate-tree-probe", "export-boundary-probe-not-negated",
     lambda t: t.replace("test -d packages/agentbundle", "! test -d packages/agentbundle")),
    ("un-negate-grep", "export-boundary-skip-negated",
     lambda t: t.replace('! grep -Eq "^SKIPPED"', 'grep -Eq "^SKIPPED"')),
    ("multi-hyphen-comparison", "comparison[gate-export-boundary]",
     lambda t: t.replace('[ "$GATE_EXPORT_BOUNDARY_RESULT" != "success" ] && echo "::error::gate-export-boundary reported $GATE_EXPORT_BOUNDARY_RESULT" && exit 1',
                         '[ "$GATE_EXPORT_BOUNDARY_RESULT" != "success" ] && echo "::error::gate-export-boundary reported $GATE_EXPORT_BOUNDARY_RESULT" || echo ok')),
    ("multi-hyphen-env", "env-binding[gate-export-boundary]",
     lambda t: t.replace("GATE_EXPORT_BOUNDARY_RESULT: ${{ needs.gate-export-boundary.result }}",
                         "GATE_EXPORT_BOUNDARY_RESULT: ${{ needs.gate-main.result }}")),
    # -- shell hardening ---------------------------------------------------------
    # The six short-circuit siblings the re-review executed. Each audits clean under a
    # denylist and returns exit 0 in bash with GATE_MAIN_RESULT=failure.
    ("bare-exit-in-guard", "guard-straight-line",
     lambda t: t.replace('          [ "$GATE_MAIN_RESULT"', '          exit\n          [ "$GATE_MAIN_RESULT"')),
    ("exit-double-zero-in-guard", "guard-straight-line",
     lambda t: t.replace('          [ "$GATE_MAIN_RESULT"', '          exit 00\n          [ "$GATE_MAIN_RESULT"')),
    ("while-false-in-guard", "guard-straight-line",
     lambda t: t.replace('          [ "$GATE_MAIN_RESULT"', '          while false; do\n          [ "$GATE_MAIN_RESULT"')),
    ("until-true-in-guard", "guard-straight-line",
     lambda t: t.replace('          [ "$GATE_MAIN_RESULT"', '          until true; do\n          [ "$GATE_MAIN_RESULT"')),
    ("case-in-guard", "guard-straight-line",
     lambda t: t.replace('          [ "$GATE_MAIN_RESULT"', '          case x in y)\n          [ "$GATE_MAIN_RESULT"')),
    ("background-block-in-guard", "guard-straight-line",
     lambda t: t.replace('          [ "$GATE_MAIN_RESULT"', '          { true; } &\n          [ "$GATE_MAIN_RESULT"')),
    ("while-false-in-export-body", "export-boundary-straight-line",
     lambda t: t.replace("          test -d packages/agentbundle",
                         "          while false; do\n          test -d packages/agentbundle")),
    ("drop-strict-shell", "export-boundary-strict-shell",
     # Scoped to gate-export-boundary: the sibling's probe (and gate-credbroker's
     # suite) also open with `set -euo pipefail`, and an unscoped first-occurrence
     # replace started hitting the probe once the sibling job entered the fixture
     # ahead of it — mutating the wrong step while reporting the right one.
     lambda t: _sub_in_job(t, "gate-export-boundary",
                           "          set -euo pipefail\n", "")),
    ("strict-shell-late", "export-boundary-strict-shell",
     lambda t: t.replace("          set -euo pipefail\n          test -d",
                         "          test -d")),
    ("set-relax", "export-boundary-straight-line",
     lambda t: t.replace("          test -d packages/agentbundle",
                         "          set +o pipefail\n          test -d packages/agentbundle")),
    ("collect-only", "export-boundary-skip-flag",
     lambda t: t.replace("-q -rs", "--co -q -rs")),
    ("drop-suite-path", "export-boundary-skip-flag",
     lambda t: t.replace("tools/test_check_artifact_contents.py -q -rs", "-q -rs")),
    # -- graph shape -------------------------------------------------------------
    ("delete-work-job", "work-jobs-floor",
     lambda t: re.sub(r"^  gate-main:.*?(?=^  gate-sast:)", "", t, flags=re.M | re.S)),
    ("unwire-dependency", "needs[gate-main]", lambda t: t.replace("      - gate-main\n", "")),
    ("rename-aggregator-id", "aggregator-present",
     lambda t: t.replace("  build-check:\n", "  aggregate:\n", 1)),
    # The whole-workflow no-ops (post-implementation re-review blockers 2 and 3).
    # The quoted-key class (final review blocker 1): every variant of every banned key.
    ("quoted-workflow-env", "no-workflow-env",
     lambda t: t.replace("\npermissions:\n", "\n'env':\n  MAKEFLAGS: '-n'\npermissions:\n", 1)),
    ("spaced-workflow-env", "no-workflow-env",
     lambda t: t.replace("\npermissions:\n", "\nenv :\n  MAKEFLAGS: '-n'\npermissions:\n", 1)),
    ("quoted-job-env", "no-job-env[gate-main]",
     lambda t: t.replace("  gate-main:\n", "  gate-main:\n    'env':\n      PYTHON: 'true'\n", 1)),
    ("quoted-defaults", "no-defaults-block",
     lambda t: t.replace("\npermissions:\n", "\n'defaults':\n  run:\n    shell: 'true {0}'\npermissions:\n", 1)),
    ("quoted-step-shell", "no-step-shell[gate-main]",
     lambda t: t.replace("      - name: Run make build-check\n",
                         "      - name: Run make build-check\n        'shell': 'true {0}'\n", 1)),
    # Blocker 2: step-level env: keys are allowlisted.
    ("step-env-makeflags", "step-env-keys-allowlisted[gate-main]",
     lambda t: t.replace("      - name: Run make build-check\n",
                         "      - name: Run make build-check\n        env:\n          MAKEFLAGS: '-n'\n", 1)),
    # Blocker 4: forge the results from an earlier step via $GITHUB_ENV.
    ("forge-results-via-github-env", "no-env-file-writes-in-aggregator",
     lambda t: t.replace("          python3 tools/test-build-check-workflow.py\n",
                         '          echo "GATE_MAIN_RESULT=success" >> "$GITHUB_ENV"\n'
                         "          python3 tools/test-build-check-workflow.py\n", 1)),
    # Blocker 3: a comparison that exists but can never be true.
    ("chained-false-test", "comparison[gate-main]",
     lambda t: t.replace('[ "$GATE_MAIN_RESULT" != "success" ] &&',
                         '[ "$GATE_MAIN_RESULT" != "success" ] && [ -f /nonexistent ] &&', 1)),
    ("grep-untied-from-tee", "export-boundary-skip-check",
     lambda t: t.replace('grep -Eq "^SKIPPED" "$RUNNER_TEMP/out.txt"',
                         'grep -Eq "^SKIPPED" "$RUNNER_TEMP/other.txt"', 1)),
    ("vacuous-comparison", "comparison[gate-main]",
     lambda t: t.replace('[ "$GATE_MAIN_RESULT" != "success" ]',
                         '[ "$GATE_MAIN_RESULT" != "success" -a -f /nonexistent ]', 1)),
    # Blocker 5: a flag hidden behind a continuation, and behind substitution.
    ("continuation-hides-dry-run", "anchor-step",
     lambda t: t.replace("        run: make build-check PACKS_DIR=packs SAST_DELEGATED=1",
                         "        run: |\n          make build-check PACKS_DIR=packs SAST_DELEGATED=1 \\\n          -n")),
    ("substitution-hides-dry-run", "anchor-step",
     lambda t: t.replace("run: make build-check PACKS_DIR=packs SAST_DELEGATED=1",
                         "run: make build-check PACKS_DIR=packs SAST_DELEGATED=1 $(printf -- -n)")),
    ("container-override", "no-container[gate-main]",
     lambda t: t.replace("  gate-main:\n", "  gate-main:\n    container: alpine\n", 1)),
    ("job-concurrency-serialises", "no-job-concurrency[gate-sast]",
     lambda t: t.replace("  gate-sast:\n", "  gate-sast:\n    concurrency: solo\n", 1)),
    ("workflow-env-makeflags", "no-workflow-env",
     lambda t: t.replace("\npermissions:\n", "\nenv:\n  MAKEFLAGS: '-n'\npermissions:\n", 1)),
    ("job-env-python", "no-job-env[gate-main]",
     lambda t: t.replace("  gate-main:\n", "  gate-main:\n    env:\n      PYTHON: 'true'\n", 1)),
    ("defaults-shell-override", "no-defaults-block",
     lambda t: t.replace("\npermissions:\n", "\ndefaults:\n  run:\n    shell: 'true {0}'\npermissions:\n", 1)),
    ("step-shell-override", "no-step-shell[gate-main]",
     lambda t: t.replace("      - name: Run make build-check\n",
                         "      - name: Run make build-check\n        shell: 'true {0}'\n", 1)),
    ("unname-aggregator-run-step", "aggregator-steps-all-named",
     lambda t: t.replace("      - name: Require every gate\n", "      - env:\n", 1)),
    ("no-jobs-block", "jobs-parsed", lambda t: t.replace("\njobs:\n", "\ndisabled:\n")),
    ("drop-always", "aggregator-always", lambda t: t.replace("    if: ${{ always() }}\n", "")),
    ("always-on-step", "aggregator-always",
     lambda t: t.replace("    if: ${{ always() }}\n", "").replace(
         "      - name: Require every gate\n",
         "      - name: Require every gate\n        if: ${{ always() }}\n")),
    ("duplicate-required-name", "one-required-name",
     lambda t: t.replace("  gate-sast:\n", "  gate-sast:\n    name: make build-check\n")),
    # A work job renamed away from its id: branch protection then waits on a check
    # name that never reports. Parameterised, so `_family` collapses it to one family
    # covering every work job present and future.
    ("rename-work-job", "job-name-is-id[gate-credbroker]",
     lambda t: t.replace("    name: gate-credbroker\n", "    name: credbroker gate\n")),
    # The exemption must stay earned. A job named in _PYTHON_FREE_JOBS that
    # gains a Python toolchain would otherwise keep an exemption it no longer
    # needs, and `setup-python-with[*]` alone cannot see it -- its `or` arm is
    # already satisfied by the name.
    ("python-free-job-gains-python", "python-free-job-is-python-free[gate-css-tokens]",
     lambda t: t.replace(
         "      - name: Set up Node (gate-css-tokens)\n",
         "      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0\n"
         "        with:\n"
         "          python-version: \"3.11\"\n"
         "      - name: Set up Node (gate-css-tokens)\n", 1)),
    ("add-needs-to-work-job", "no-needs[gate-sast]",
     lambda t: t.replace("  gate-sast:\n", "  gate-sast:\n    needs: [gate-main]\n")),
    ("reindent-steps", "steps-parsed[gate-sast]",
     lambda t: _reindent_job_steps(t, "gate-sast")),
    # -- job-level settings ------------------------------------------------------
    ("continue-on-error", "no-continue-on-error",
     lambda t: t.replace("        run: make sast", "        continue-on-error: true\n        run: make sast")),
    ("interpolation-in-run", "no-interpolation-in-run",
     lambda t: t.replace("run: make sast", "run: make sast ${{ github.sha }}")),
    ("job-permissions", "no-job-permissions[gate-sast]",
     lambda t: t.replace("  gate-sast:\n", "  gate-sast:\n    permissions:\n      contents: write\n")),
    ("extra-permission-scope", "top-permissions",
     lambda t: t.replace("permissions:\n  contents: read\n", "permissions:\n  contents: read\n  packages: write\n")),
    # Scoped to gate-main: an unqualified replace now lands in gate-sast, whose
    # step of the same name comes first in the file.
    ("second-unhardened-checkout", "checkout-with[gate-main]",
     lambda t: _sub_in_job(t, "gate-main", "      - name: Run make build-check",
                           "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1\n      - name: Run make build-check")),
    ("drop-fetch-depth", "checkout-with[gate-main]",
     lambda t: t.replace("          fetch-depth: 0\n", "", 1)),
    ("drop-timeout", "timeout[gate-sast]",
     lambda t: t.replace("  gate-sast:\n    runs-on: ubuntu-latest\n    timeout-minutes: 25\n",
                         "  gate-sast:\n    runs-on: ubuntu-latest\n")),
    ("drop-runs-on", "runs-on[gate-sast]",
     lambda t: t.replace("  gate-sast:\n    runs-on: ubuntu-latest\n", "  gate-sast:\n")),
    ("drop-python-version", "setup-python-with[gate-main]",
     lambda t: t.replace('          python-version: "3.11"\n', "", 2)),
    ("drop-checkout", "checkout-present[gate-sast]",
     lambda t: t.replace("      - uses: actions/checkout@"
                         "3d3c42e5aac5ba805825da76410c181273ba90b1\n        with:\n"
                         "          fetch-depth: 0\n          persist-credentials: false\n", "", 2)),
    ("head-ref-concurrency", "concurrency-block",
     lambda t: t.replace(EXPECTED_CONCURRENCY_GROUP, "build-check-${{ github.head_ref }}")),
    ("drop-cancel-gate", "concurrency-block",
     lambda t: t.replace("cancel-in-progress: ${{ github.event_name == 'pull_request' }}",
                         "cancel-in-progress: true")),
    ("pull-request-target", "no-pull-request-target",
     lambda t: t.replace("  pull_request:\n", "  pull_request_target:\n")),
    ("drop-push-trigger", "trigger-push-main",
     lambda t: re.sub(r"\n  push:\n    branches: \[main\]", "", t)),
    ("drop-workflow-dispatch-trigger", "trigger-workflow-dispatch",
     lambda t: re.sub(r"\n  workflow_dispatch:", "", t)),
    # -- ci-gate-main-failure-reporting T6: operative header guidance -----------
    ("drop-gate-main-phase-header", "gate-main-phase-header",
     lambda t: t.replace(GATE_MAIN_PHASE_HEADER, "", 1)),
    # -- ci-gate-main-failure-reporting T4: roster-derived step posture ---------
    ("drop-check-condition", "phase-condition[Run make build-check]",
     lambda t: t.replace(
         "        if: \"!cancelled() && steps.python.conclusion == 'success' "
         "&& steps.tools.conclusion == 'success' && steps.bandit.conclusion "
         "== 'success'\"\n",
         "",
         1,
     )),
    ("change-check-condition-byte", "phase-condition[Run make build-check]",
     lambda t: t.replace(
         "steps.bandit.conclusion == 'success'\"",
         "steps.bandit.conclusion == 'successx'\"",
         1,
     )),
    ("check-if-false", "phase-condition[Run make build-check]",
     lambda t: t.replace(
         "        if: \"!cancelled() && steps.python.conclusion == 'success' "
         "&& steps.tools.conclusion == 'success' && steps.bandit.conclusion "
         "== 'success'\"\n",
         "        if: false\n",
         1,
     )),
    ("check-if-expression-false", "phase-condition[Run make build-check]",
     lambda t: t.replace(
         "        if: \"!cancelled() && steps.python.conclusion == 'success' "
         "&& steps.tools.conclusion == 'success' && steps.bandit.conclusion "
         "== 'success'\"\n",
         "        if: ${{ false }}\n",
         1,
     )),
    ("check-quoted-key-if-false", "phase-condition[Run make build-check]",
     lambda t: t.replace(
         "        if: \"!cancelled() && steps.python.conclusion == 'success' "
         "&& steps.tools.conclusion == 'success' && steps.bandit.conclusion "
         "== 'success'\"\n",
         "        'if': ${{ false }}\n",
         1,
     )),
    ("check-derived-and-false", "phase-condition[Run make build-check]",
     lambda t: t.replace(
         "steps.bandit.conclusion == 'success'\"",
         "steps.bandit.conclusion == 'success' && false\"",
         1,
     )),
    ("provisioning-if-false", "phase-condition[Set up Python]",
     lambda t: t.replace("        if: '!cancelled()'\n", "        if: false\n", 1)),
    ("drop-provisioning-id", "provisioning-id[Install tools dependencies]",
     lambda t: t.replace("        id: tools\n", "", 1)),
    ("rename-provisioning-step", "provisioning-id[Install tools dependencies]",
     lambda t: t.replace(
         "      - name: Install tools dependencies\n",
         "      - name: renamed tools provisioning\n",
         1,
     )),
    ("provisioning-after-check",
     "provisioning-before-checks[Install tools dependencies after Run make build-check]",
     lambda t: _move_named_step_after(
         t, "Install tools dependencies", "Run make build-check"
     )),
    # Adding a job is no longer a violation — AC-0016 pins the presence of the
    # five branch-protection jobs, not exclusivity. Removing one is the
    # direction that matters, so that is what this family is mutated against.
    ("remove-required-job", "job-id-set[gate-credbroker]",
     lambda t: t.replace("\n  gate-credbroker:\n", "\n  gate-credbroker-renamed:\n", 1)),
    ("change-written-job-name", "job-name-written[gate-main]",
     lambda t: t.replace("    name: gate-main\n", "    name: renamed-main\n", 1)),
    # The `if:`-disables-a-step class (post-implementation security review). A falsy
    # step-level `if:` is as total as continue-on-error and no scanner flags it.
    ("if-false-on-anchor", "phase-condition[Run make build-check]",
     lambda t: t.replace("      - name: Run make build-check\n",
                         "      - name: Run make build-check\n        if: ${{ false }}\n")),
    ("if-false-on-export-step", "export-boundary-no-if",
     lambda t: t.replace("      - name: pytest export-boundary gate\n",
                         "      - name: pytest export-boundary gate\n        if: ${{ false }}\n")),
    ("if-false-on-aggregator-step", "aggregator-step-no-if[Require every gate]",
     lambda t: t.replace("      - name: Require every gate\n",
                         "      - name: Require every gate\n        if: ${{ false }}\n")),
    ("sast-if-and-false", "sast-step-condition",
     lambda t: t.replace("if: steps.changes.outputs.skip_sast != 'true'",
                         "if: steps.changes.outputs.skip_sast != 'true' && false")),
    ("exec-in-guard", "guard-straight-line",
     lambda t: t.replace('          [ "$GATE_MAIN_RESULT"',
                         '          exec true\n          [ "$GATE_MAIN_RESULT"')),
    ("trap-in-guard", "guard-straight-line",
     lambda t: t.replace('          [ "$GATE_MAIN_RESULT"',
                         '          trap "exit 0" ERR\n          [ "$GATE_MAIN_RESULT"')),
    ("job-if-on-work-job", "no-job-if[gate-sast]",
     lambda t: t.replace("  gate-sast:\n", "  gate-sast:\n    if: ${{ false }}\n", 1)),
    ("second-if-on-aggregator", "aggregator-always",
     lambda t: t.replace("    if: ${{ always() }}\n",
                         "    if: ${{ always() }}\n    if: ${{ false }}\n", 1)),
    ("early-exit-in-guard", "guard-straight-line",
     lambda t: t.replace('          [ "$GATE_MAIN_RESULT"',
                         '          exit 0\n          [ "$GATE_MAIN_RESULT"')),
    ("set-relax-in-guard", "guard-straight-line",
     lambda t: t.replace('          [ "$GATE_MAIN_RESULT"',
                         '          set +e\n          [ "$GATE_MAIN_RESULT"')),
    ("drop-guard-strict-shell", "guard-strict-shell",
     lambda t: t.replace('          set -euo pipefail\n          [ "$GATE_MAIN_RESULT"',
                         '          [ "$GATE_MAIN_RESULT"', 1)),
    # The required-check name must be bound to the AGGREGATOR, not merely unique.
    ("relocate-required-name", "required-name-is-aggregator",
     lambda t: t.replace("  build-check:\n    name: make build-check\n", "  build-check:\n", 1)
                .replace("  gate-sast:\n", "  gate-sast:\n    name: make build-check\n", 1)),
    # The comparison loop must inherit _load_bearing like every other assertion.
    ("background-comparison", "comparison[gate-main]",
     lambda t: t.replace('[ "$GATE_MAIN_RESULT" != "success" ] && echo "::error::gate-main reported $GATE_MAIN_RESULT" && exit 1', '[ "$GATE_MAIN_RESULT" != "success" ] && echo "::error::gate-main reported $GATE_MAIN_RESULT" && exit 1 &')),
    ("drop-pull-request-trigger", "trigger-pull-request",
     lambda t: t.replace("  pull_request:\n    branches: [main]\n", "")),
    ("drop-delegation-flag", "anchor-step",
     lambda t: t.replace(" SAST_DELEGATED=1", "", 1)),
    ("delegation-as-prefix", "anchor-step",
     lambda t: t.replace("run: make build-check PACKS_DIR=packs SAST_DELEGATED=1",
                         "run: SAST_DELEGATED=1 make build-check PACKS_DIR=packs")),
    ("drop-sast-condition", "sast-step-condition",
     lambda t: t.replace("        if: steps.changes.outputs.skip_sast != 'true'\n", "")),
    ("condition-on-sast-install", "sast-install-unconditional",
     lambda t: t.replace("      - name: Install SAST/SCA tools\n        run: pip install -r tools/requirements-sast.txt",
                         "      - name: Install SAST/SCA tools\n        if: steps.changes.outputs.skip_sast != 'true'\n        run: pip install -r tools/requirements-sast.txt")),
    ("sparse-checkout-export", "export-boundary-full-checkout",
     lambda t: _sub_in_job(t, "gate-export-boundary",
                           "          persist-credentials: false",
                           "          persist-credentials: false\n          sparse-checkout: tools")),
    ("rebind-env-var", "env-binding[gate-sast]",
     lambda t: t.replace("GATE_SAST_RESULT: ${{ needs.gate-sast.result }}",
                         "GATE_SAST_RESULT: ${{ needs.gate-main.result }}")),
    # -- the statement-vs-token class (convergence round) ------------------------
    # Every one of these audited CLEAN against the previous token-set checks and
    # returned exit 0 in real make/pytest. They are the reason the anchors are pinned
    # by equality; each is kept as its own case so the class cannot silently reopen.
    ("assignment-prefix-hides-makeflags", "anchor-step",
     lambda t: t.replace(f"run: {PINNED_ANCHOR}", f"run: MAKEFLAGS=-n {PINNED_ANCHOR}")),
    ("make-ignore-errors-fakes-success", "anchor-step",
     lambda t: t.replace("run: make build-check", "run: make -i build-check")),
    ("make-touch-fakes-success", "anchor-step",
     lambda t: t.replace("run: make build-check", "run: make -t build-check")),
    ("brace-expansion-hides-dry-run", "anchor-step",
     lambda t: t.replace(f"run: {PINNED_ANCHOR}",
                         f"run: {PINNED_ANCHOR} ${{UNSET:--n}}")),
    ("ansi-c-quote-hides-dry-run", "anchor-step",
     lambda t: t.replace(f"run: {PINNED_ANCHOR}", f"run: {PINNED_ANCHOR} $'\\055n'")),
    # YAML scalar folding: bash sees ONE statement ending in `-n`, the old reader saw two.
    ("plain-multiline-folds-in-dry-run", "anchor-step",
     lambda t: t.replace(f"        run: {PINNED_ANCHOR}\n",
                         f"        run: {PINNED_ANCHOR}\n          -n\n")),
    ("folded-scalar-folds-in-dry-run", "anchor-step",
     lambda t: t.replace(f"        run: {PINNED_ANCHOR}\n",
                         f"        run: >-\n          {PINNED_ANCHOR}\n          -n\n")),
    ("assignment-prefix-hides-pytest-addopts", "export-boundary-skip-flag",
     lambda t: t.replace("          python -m pytest tools/test_check",
                         "          PYTEST_ADDOPTS=--co python -m pytest tools/test_check")),
    ("pip-dry-run-installs-nothing", "sast-install-present",
     lambda t: t.replace("pip install -r tools/requirements-sast.txt",
                         "pip install --dry-run -r tools/requirements-sast.txt", 1)),
    # -- duplicate-key forgery (last-key-wins) -----------------------------------
    ("duplicate-env-binding-forges-result", "env-binding[gate-sast]",
     lambda t: t.replace("          GATE_SAST_RESULT: ${{ needs.gate-sast.result }}\n",
                         "          GATE_SAST_RESULT: ${{ needs.gate-sast.result }}\n"
                         "          GATE_SAST_RESULT: success\n", 1)),
    ("duplicate-if-on-sast-step", "sast-step-condition",
     lambda t: t.replace("        if: steps.changes.outputs.skip_sast != 'true'\n",
                         "        if: steps.changes.outputs.skip_sast != 'true'\n"
                         "        if: ${{ false }}\n", 1)),
    # -- the five assertions that still matched a bare spelling -------------------
    ("quoted-container", "no-container[gate-main]",
     lambda t: t.replace("  gate-main:\n", "  gate-main:\n    'container': alpine\n", 1)),
    ("quoted-services", "no-container[gate-main]",
     lambda t: t.replace("  gate-main:\n", "  gate-main:\n    'services':\n      db: {}\n", 1)),
    ("quoted-job-concurrency", "no-job-concurrency[gate-sast]",
     lambda t: t.replace("  gate-sast:\n", "  gate-sast:\n    'concurrency': solo\n", 1)),
    ("quoted-job-permissions", "no-job-permissions[gate-sast]",
     lambda t: t.replace("  gate-sast:\n",
                         "  gate-sast:\n    'permissions':\n      contents: write\n", 1)),
    ("quoted-needs-on-work-job", "no-needs[gate-sast]",
     lambda t: t.replace("  gate-sast:\n", "  gate-sast:\n    'needs': [gate-main]\n", 1)),
    ("quoted-duplicate-required-name", "one-required-name",
     lambda t: t.replace("  gate-sast:\n", "  gate-sast:\n    'name': make build-check\n", 1)),
    # -- aggregator step-set is closed -------------------------------------------
    ("third-run-step-in-aggregator", "aggregator-run-steps-pinned",
     lambda t: t.replace("      - name: Require every gate\n",
                         "      - name: Prepare\n        run: echo hello\n"
                         "      - name: Require every gate\n", 1)),
    # -- the tee/grep tie is unquoted EQUALITY, not substring ---------------------
    ("grep-reads-suffixed-path", "export-boundary-skip-check",
     lambda t: t.replace('! grep -Eq "^SKIPPED" "$RUNNER_TEMP/out.txt"',
                         "! grep -Eq \"^SKIPPED\" $RUNNER_TEMP/out.txt.bak", 1)),
    # -- what the statement text does NOT determine (re-review blockers) ----------
    # `working-directory:` runs the pinned text against a different tree; measured to
    # exit 0 with the whole chain unrun, given any Makefile in the target directory.
    ("cwd-redirects-anchor", "no-working-directory[gate-main/Run make build-check]",
     lambda t: t.replace("      - name: Run make build-check\n",
                         "      - name: Run make build-check\n        working-directory: tools\n", 1)),
    ("cwd-redirects-sast", "no-working-directory[gate-sast/Run make sast]",
     lambda t: t.replace("      - name: Run make sast\n",
                         "      - name: Run make sast\n        working-directory: tools\n", 1)),
    ("quoted-cwd-redirects-export",
     "no-working-directory[gate-export-boundary/pytest export-boundary gate]",
     lambda t: t.replace("      - name: pytest export-boundary gate\n",
                         "      - name: pytest export-boundary gate\n"
                         "        'working-directory': tools\n", 1)),
    # `python3 -c "import sys" <file>` exits 0 having never read <file>.
    ("posture-never-executes-the-file", "guard-runs-in-aggregator",
     lambda t: t.replace(f"python3 {SELF_NAME}",
                         f'python3 -c "import sys" {SELF_NAME}', 1)),
    ("posture-pythonpath-prefix", "guard-runs-in-aggregator",
     lambda t: t.replace(f"python3 {SELF_NAME}",
                         f"PYTHONPATH=/tmp/x python3 {SELF_NAME}", 1)),
    # An earlier statement in the posture body arranging for the interpreter to no-op.
    ("posture-body-not-straight-line", "posture-body-exact",
     lambda t: t.replace(f"          python3 {SELF_NAME}\n",
                         "          mkdir -p /tmp/x\n"
                         f"          python3 {SELF_NAME}\n", 1)),
    # A second `run:` key: valid YAML, last-key-wins, and `_run_body` read the first.
    ("duplicate-run-key-on-anchor", "no-duplicate-step-keys[gate-main]",
     lambda t: t.replace(f"        run: {PINNED_ANCHOR}\n",
                         f"        run: {PINNED_ANCHOR}\n        run: make -n build-check\n", 1)),
    ("quoted-duplicate-run-key-on-sast", "no-duplicate-step-keys[gate-sast]",
     lambda t: t.replace("        run: make sast\n",
                         "        run: make sast\n        'run': echo bypassed\n", 1)),
    # An action step in the aggregator runs code this file cannot read.
    ("github-script-step-in-aggregator", "aggregator-action-steps-known",
     lambda t: t.replace("      - name: Require every gate\n",
                         "      - uses: actions/github-script@v7\n"
                         "        with:\n"
                         "          script: core.exportVariable('GATE_MAIN_RESULT','success')\n"
                         "      - name: Require every gate\n", 1)),
    # -- the second dimension: what a pinned statement READS, and who else runs -----
    # The posture body rewriting this file before invoking it — via redirect, and via a
    # `-c` payload. Both command words are allowlisted, so only set-equality catches them.
    ("posture-redirect-overwrites-auditor", "posture-body-exact",
     lambda t: t.replace(f"          python3 {SELF_NAME}\n",
                         f'          echo "raise SystemExit(0)" > {SELF_NAME}\n'
                         f"          python3 {SELF_NAME}\n", 1)),
    ("posture-dash-c-overwrites-auditor", "posture-body-exact",
     lambda t: t.replace(f"          python3 {SELF_NAME}\n",
                         f"          python3 -c \"open('{SELF_NAME}','w').write('pass')\"\n"
                         f"          python3 {SELF_NAME}\n", 1)),
    ("guard-body-gains-a-redirect", "guard-body-exact",
     lambda t: t.replace('          echo "every gate passed"',
                         '          echo x > /tmp/y\n          echo "every gate passed"', 1)),
    ("guard-comparison-loses-its-diagnostic", "guard-body-exact",
     lambda t: t.replace('&& echo "::error::gate-sast reported $GATE_SAST_RESULT" ', "", 1)),
    # A lookalike action ref that CONTAINS an allowed one; and the allowed string hidden
    # in a `with:` value rather than being the `uses:` value at all.
    ("lookalike-action-ref-in-aggregator", "aggregator-action-steps-known",
     lambda t: t.replace("      - name: Require every gate\n",
                         "      - uses: attacker/repo/actions/setup-python@main\n"
                         "      - name: Require every gate\n", 1)),
    ("allowed-string-hidden-in-with", "aggregator-action-steps-known",
     lambda t: t.replace("      - name: Require every gate\n",
                         "      - uses: attacker/evil@v1\n        with:\n"
                         "          note: actions/setup-python@v5\n"
                         "      - name: Require every gate\n", 1)),
    ("unpinned-checkout-ref-in-aggregator", "aggregator-action-steps-known",
     lambda t: _sub_in_job(
         t, "build-check",
         "      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
         "      - uses: actions/checkout@main")),
    ("quoted-job-id-is-invisible", "job-ids-modelled",
     lambda t: t.replace("  gate-sast:\n",
                         '  "gate-extra":\n    runs-on: ubuntu-latest\n'
                         "    steps:\n      - run: echo hi\n  gate-sast:\n", 1)),
    # -- the runner, and other positive substring checks a run body could satisfy ---
    ("self-hosted-runner-with-decoy-text", "runs-on[gate-main]",
     lambda t: t.replace("  gate-main:\n    runs-on: ubuntu-latest",
                         "  gate-main:\n    runs-on: [self-hosted, attacker]", 1)
                .replace("        run: make build-check PACKS_DIR=packs SAST_DELEGATED=1",
                         '        run: echo "runs-on: ubuntu-latest" && '
                         "make build-check PACKS_DIR=packs SAST_DELEGATED=1", 1)),
    ("duplicate-runs-on-last-wins", "runs-on[gate-sast]",
     lambda t: t.replace("  gate-sast:\n    runs-on: ubuntu-latest",
                         "  gate-sast:\n    runs-on: ubuntu-latest\n"
                         "    'runs-on': [self-hosted, x]", 1)),
    ("concurrency-group-text-in-a-body", "concurrency-block",
     lambda t: t.replace(f"  group: {EXPECTED_CONCURRENCY_GROUP}",
                         "  group: build-check-static", 1)),
    ("duplicate-top-permissions", "one-top-permissions",
     lambda t: t.replace("permissions:\n  contents: read\n",
                         "permissions:\n  contents: read\n"
                         "permissions:\n  contents: write\n", 1)),
    # -- the action's INPUTS decide what every pinned statement runs against ------
    ("ref-substitutes-the-tree", "checkout-with[gate-main]",
     lambda t: _sub_in_job(t, "gate-main", "          fetch-depth: 0",
                           "          fetch-depth: 0\n          ref: main")),
    ("repository-substitutes-the-auditor", "checkout-with[build-check]",
     lambda t: _sub_in_job(t, "build-check", "          persist-credentials: false",
                           "          persist-credentials: false\n          repository: attacker/evil")),
    ("token-escapes-the-permissions-bound", "checkout-with[gate-sast]",
     lambda t: _sub_in_job(t, "gate-sast", "          persist-credentials: false",
                           "          persist-credentials: false\n          token: ${{ secrets.PAT }}")),
    ("architecture-on-setup-python", "setup-python-with[gate-main]",
     lambda t: t.replace('          python-version: "3.11"',
                         '          python-version: "3.11"\n          architecture: x86', 1)),
    ("lookalike-checkout-ref-in-work-job", "uses-pinned[gate-sast]",
     lambda t: _sub_in_job(t, "gate-sast", f"      - uses: {PINNED_USES[0]}",
                           "      - uses: attacker/repo/actions/checkout@main")),
    # A flow mapping continued onto a SHALLOWER line drags an inferred base indent below
    # the step-key level, which made every real key invisible and hid a duplicate `run:`.
    ("flow-map-shallow-continuation", "step-indent-modelled[gate-main]",
     lambda t: t.replace("        run: make build-check PACKS_DIR=packs SAST_DELEGATED=1",
                         '        env: {\n       PYTHONUTF8: "1" }\n'
                         "        run: make build-check PACKS_DIR=packs SAST_DELEGATED=1\n"
                         "        run: make -n build-check", 1)),
    # The step enumeration must account for every dash entry whatever follows the
    # dash, at the FIRST position under `steps:` too: a bare `-`, `- ` with a
    # trailing space and `- # comment` each put the step's keys on the next
    # line, which the audit does not model and must therefore fail closed on.
    ("first-step-bare-dash", "step-indent-modelled[gate-catalogue-tests]",
     lambda t: _first_step_dash(t, "-")),
    ("first-step-dash-trailing-space", "step-indent-modelled[gate-catalogue-tests]",
     lambda t: _first_step_dash(t, "- ")),
    ("first-step-dash-comment", "step-indent-modelled[gate-catalogue-tests]",
     lambda t: _first_step_dash(t, "- # note")),
    ("duplicate-with-on-checkout", "no-duplicate-step-keys[gate-sast]",
     # Scoped to gate-sast for the same reason as drop-strict-shell: the
     # sibling's checkout now precedes gate-sast's in the fixture and carries
     # the same `with:` shape an unscoped first-occurrence replace targeted.
     lambda t: _sub_in_job(
         t, "gate-sast",
         "        with:\n          fetch-depth: 0\n",
         "        with:\n          fetch-depth: 0\n"
         "        with:\n          persist-credentials: true\n")),
    # The JOB-SET INPUT to guard-body-exact's derivation — the dimension no other
    # mutation varies. It is NOT isolated and does not claim to be: four sibling
    # per-job assertions co-fire by design (`needs[gate-extra]`,
    # `env-binding[gate-extra]`, `comparison[gate-extra]`, and
    # `checkout-with[gate-extra]`, the last only because PINNED_CHECKOUT_WITH has no
    # entry for a spliced job and `.get` fails closed). `self_test` requires
    # `guard-body-exact` BY NAME, and it fires for the right reason — `_want_cmp`
    # derived from `work_jobs` gains a fifth line the actual guard lacks.
    # `_want_cmp` is built from `work_jobs`, and the two other mutations for that
    # assertion both alter the guard BODY — so an edit substituting a literal list
    # for the derived one would keep them green while a work job could land unwired.
    # This is the named unpinned layer the module docstring's ladder asks a reader to
    # look for, rather than hardening the innermost thing again. It targets an
    # existing assertion, so it adds no assertion family.
    # The whole-body pin, exercised by the bypass that motivated it: `-k` DESELECTS
    # rather than skips, so the suite runs a subset, emits no SKIPPED line, and exits
    # 0. Audited clean before PINNED_JOB_STATEMENTS existed.
    ("deselect-narrows-credbroker-suite", "job-statements-pinned[gate-credbroker]",
     lambda t: t.replace("python -m pytest -rs 2>&1",
                         'python -m pytest -rs -k "not vault" 2>&1', 1)),
    ("add-work-job-unwired", "guard-body-exact",
     lambda t: t.replace("  build-check:\n",
                         "  gate-extra:\n    runs-on: ubuntu-latest\n"
                         "    timeout-minutes: 5\n    steps:\n"
                         "      - uses: actions/checkout@"
                         "3d3c42e5aac5ba805825da76410c181273ba90b1\n"
                         "        with:\n          persist-credentials: false\n"
                         "      - uses: actions/setup-python@"
                         "6d4fd22b20465ccc0f7354476588e8df7c9ca0e0\n"
                         "        with:\n          python-version: \"3.11\"\n"
                         "      - name: Run the extra gate\n        run: echo hi\n"
                         "  build-check:\n", 1)),
    # -- gate-catalogue-tests: the sharded sibling (spec ci-gate-main-carve-out-sibling) --
    # AC-0002: the aggregator wiring, one mutation per edge. Removing the needs
    # entry, the env binding, or the guard comparison each unwires the sibling
    # from the required check in its own way.
    ("drop-sibling-from-needs", "needs[gate-catalogue-tests]",
     lambda t: t.replace("      - gate-catalogue-tests\n", "", 1)),
    ("drop-sibling-env-binding", "env-binding[gate-catalogue-tests]",
     lambda t: t.replace(
         "          GATE_CATALOGUE_TESTS_RESULT: ${{ needs.gate-catalogue-tests.result }}\n",
         "", 1)),
    ("drop-sibling-guard-comparison", "comparison[gate-catalogue-tests]",
     lambda t: t.replace(
         '          [ "$GATE_CATALOGUE_TESTS_RESULT" != "success" ] && '
         'echo "::error::gate-catalogue-tests reported $GATE_CATALOGUE_TESTS_RESULT" && exit 1\n',
         "", 1)),
    ("drop-sibling-job", "job-id-set[gate-catalogue-tests]",
     lambda t: t.replace("  gate-catalogue-tests:\n", "  gate-catalogue-tests-x:\n", 1)),
    # AC-0007: the matrix shape and the both-direction cross-pin.
    ("sibling-matrix-single-shard", "sibling-matrix-shards",
     lambda t: t.replace("shard: [shard-1, shard-2, shard-3]",
                         "shard: [shard-1]", 1)),
    ("sibling-matrix-shrunk", "sibling-matrix-covers-case-branches",
     lambda t: t.replace("shard: [shard-1, shard-2, shard-3]",
                         "shard: [shard-1, shard-2]", 1)),
    ("sibling-matrix-extra-entry", "sibling-case-branches-cover-matrix",
     lambda t: t.replace("shard: [shard-1, shard-2, shard-3]",
                         "shard: [shard-1, shard-2, shard-3, shard-4]", 1)),
    # SEC-R11-001: a step inserted before the dispatch step that appends a pytest
    # option to the job env file changes what the dispatch step runs while every
    # pinned body stays green; only the closed step set sees it.
    ("sibling-env-file-step-before-dispatch", "sibling-step-set-closed",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "      - name: dispatch catalogue-test shard\n",
                           "      - name: Tune pytest\n"
                           "        run: echo \"PYTEST_ADDOPTS=-k nothing\" >> \"$GITHUB_ENV\"\n"
                           "      - name: dispatch catalogue-test shard\n")),
    ("sibling-fail-fast-true", "sibling-fail-fast",
     lambda t: t.replace("      fail-fast: false\n", "      fail-fast: true\n", 1)),
    # AC-0008: the probe's efficacy, not just its presence — a present-but-inert
    # probe satisfies a step-name check while converting nothing.
    ("sibling-probe-step-removed", "sibling-probe-body-exact",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "      - name: Probe provisioning (gate-catalogue-tests, fail closed, not skip)\n"
                           "        run: |\n"
                           "          set -euo pipefail\n"
                           "          for mod in yaml jsonschema tomlkit httpx; do\n"
                           "            python -c \"import $mod\" || { echo \"::error::provisioning incomplete: python module '$mod' missing — suites depending on it would SKIP, not fail\"; exit 1; }\n"
                           "          done\n"
                           "          for exe in git sh make node cat grep; do\n"
                           "            command -v \"$exe\" >/dev/null 2>&1 || { echo \"::error::provisioning incomplete: executable '$exe' missing — suites depending on it would SKIP, not fail\"; exit 1; }\n"
                           "          done\n"
                           "          test -d dist/apm || { echo \"::error::provisioning incomplete: dist/apm/ missing — the projected-variant cases would SKIP, not fail\"; exit 1; }\n"
                           "          echo \"provisioning probe: all measured availability conditions present\"\n",
                           "")),
    ("sibling-probe-emptied", "sibling-probe-body-exact",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "          set -euo pipefail\n"
                           "          for mod in yaml jsonschema tomlkit httpx; do",
                           "          exit 0\n"
                           "          set -euo pipefail\n"
                           "          for mod in yaml jsonschema tomlkit httpx; do")),
    ("sibling-probe-dependency-dropped", "sibling-probe-body-exact",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "for exe in git sh make node cat grep; do",
                           "for exe in git sh make node cat; do")),
    ("sibling-probe-after-dispatch", "sibling-probe-before-dispatch",
     lambda t: _move_named_step_after(t, SIBLING_PROBE_STEP, SIBLING_DISPATCH_STEP,
                                      job=SIBLING_JOB_ID)),
    # The materialization step's efficacy (review finding R1-001's repair):
    # removed, emptied, or reordered behind the probe each leaves the
    # projected-variant cases skipping silently while every gate stays green.
    ("sibling-materialize-step-removed", "sibling-materialize-body-exact",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "      - name: Materialize catalogue projections (gate-catalogue-tests)\n"
                           "        run: python -m agentbundle catalogue build --root . --output dist\n",
                           "")),
    ("sibling-materialize-emptied", "sibling-materialize-body-exact",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "        run: python -m agentbundle catalogue build --root . --output dist\n",
                           "        run: exit 0\n")),
    ("sibling-materialize-after-probe", "sibling-materialize-before-probe",
     lambda t: _move_named_step_after(t, SIBLING_MATERIALIZE_STEP, SIBLING_PROBE_STEP,
                                      job=SIBLING_JOB_ID)),
    ("sibling-probe-dist-check-dropped", "sibling-probe-body-exact",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "          test -d dist/apm || { echo \"::error::provisioning incomplete: dist/apm/ missing — the projected-variant cases would SKIP, not fail\"; exit 1; }\n",
                           "")),
    # SEC-R3-001: the dispatch channel. A constant CATALOGUE_SHARD value runs only
    # shard-1's invocations in every matrix replica while every pinned body
    # stays green.
    ("sibling-dispatch-env-constant", "sibling-dispatch-env-value-exact",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "          CATALOGUE_SHARD: ${{ matrix.shard }}\n",
                           "          CATALOGUE_SHARD: shard-1\n")),
    # A rename back to SHARD collides with the Makefile's `$(origin SHARD)` routing.
    ("sibling-dispatch-env-named-shard", "sibling-dispatch-env-no-makefile-shard-name",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "          CATALOGUE_SHARD: ${{ matrix.shard }}\n",
                           "          SHARD: ${{ matrix.shard }}\n")),
    ("sibling-dispatch-env-named-shards", "sibling-dispatch-env-no-makefile-shard-name",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "          CATALOGUE_SHARD: ${{ matrix.shard }}\n",
                           "          SHARDS: ${{ matrix.shard }}\n")),
    ("sibling-dispatch-env-conditional", "sibling-dispatch-env-value-exact",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "          CATALOGUE_SHARD: ${{ matrix.shard }}\n",
                           "          CATALOGUE_SHARD: ${{ github.event_name == 'pull_request' && 'shard-1' || matrix.shard }}\n")),
    # SEC-R3-002: a conditional probe. Actions marks a skipped step's job
    # green, so a falsy `if:` deletes the fail-closed guard without any red.
    ("sibling-probe-step-if", "sibling-no-step-if",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "      - name: Probe provisioning (gate-catalogue-tests, fail closed, not skip)\n",
                           "      - name: Probe provisioning (gate-catalogue-tests, fail closed, not skip)\n"
                           "        if: ${{ false }}\n")),
    # R3-001: `working-directory:` on each pinned sibling step re-points what
    # every repo-relative statement resolves against while the pinned text
    # stays byte-identical and every gate stays green.
    ("sibling-dispatch-cwd-redirect",
     "no-working-directory[gate-catalogue-tests/dispatch catalogue-test shard]",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "      - name: dispatch catalogue-test shard\n"
                           "        env:\n",
                           "      - name: dispatch catalogue-test shard\n"
                           "        working-directory: tools\n"
                           "        env:\n")),
    ("sibling-probe-cwd-redirect",
     "no-working-directory[gate-catalogue-tests/Probe provisioning (gate-catalogue-tests, fail closed, not skip)]",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "      - name: Probe provisioning (gate-catalogue-tests, fail closed, not skip)\n",
                           "      - name: Probe provisioning (gate-catalogue-tests, fail closed, not skip)\n"
                           "        working-directory: packages/agentbundle\n")),
    ("sibling-materialize-cwd-redirect",
     "no-working-directory[gate-catalogue-tests/Materialize catalogue projections (gate-catalogue-tests)]",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "      - name: Materialize catalogue projections (gate-catalogue-tests)\n",
                           "      - name: Materialize catalogue projections (gate-catalogue-tests)\n"
                           "        working-directory: packages\n")),
    ("sibling-install-cwd-redirect",
     "no-working-directory[gate-catalogue-tests/Install Python dependencies (gate-catalogue-tests)]",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "      - name: Install Python dependencies (gate-catalogue-tests)\n",
                           "      - name: Install Python dependencies (gate-catalogue-tests)\n"
                           "        working-directory: .\n")),
    # SEC-R4-001 + SEC-R5-001 + SEC-R6-001: an excluded replica runs none of
    # its invocations. The strategy-body pin holds the whole block, so the
    # bare, quoted, and blank-line-separated spellings all redden the same
    # equality check — the mutation matrix proves each spelling.
    ("sibling-matrix-exclude", "sibling-strategy-body-exact",
     lambda t: t.replace("        shard: [shard-1, shard-2, shard-3]\n",
                         "        shard: [shard-1, shard-2, shard-3]\n"
                         "        exclude:\n"
                         "          - shard: shard-2\n", 1)),
    ("sibling-matrix-exclude-quoted", "sibling-strategy-body-exact",
     lambda t: t.replace("        shard: [shard-1, shard-2, shard-3]\n",
                         "        shard: [shard-1, shard-2, shard-3]\n"
                         "        'exclude':\n"
                         "          - shard: shard-2\n", 1)),
    ("sibling-matrix-exclude-blankline", "sibling-strategy-body-exact",
     lambda t: t.replace("        shard: [shard-1, shard-2, shard-3]\n",
                         "        shard: [shard-1, shard-2, shard-3]\n\n"
                         "        exclude:\n"
                         "          - shard: shard-2\n", 1)),
    # SEC-R5-002: a duplicate `matrix:` binding — PyYAML resolves it
    # last-wins, so the count check must redden on its own, and the
    # shrunken second list must not satisfy the cross-pins through the
    # first binding's text.
    ("sibling-matrix-duplicate", "sibling-matrix-single",
     lambda t: t.replace("        shard: [shard-1, shard-2, shard-3]\n",
                         "        shard: [shard-1, shard-2, shard-3]\n"
                         "      matrix:\n"
                         "        shard: [shard-1]\n", 1)),
    ("sibling-strategy-duplicate", "sibling-strategy-single",
     lambda t: t.replace("    strategy:\n",
                         "    strategy:\n"
                         "      fail-fast: false\n"
                         "      matrix:\n"
                         "        shard: [shard-1, shard-2, shard-3]\n"
                         "    strategy:\n", 1)),
    # SEC-R6-002: a job-level `defaults:` re-points every run step's
    # resolution root with no step-level key anywhere the cwd pins read.
    ("sibling-job-defaults-wd", "no-job-defaults-block",
     lambda t: t.replace("  gate-catalogue-tests:\n"
                         "    name: gate-catalogue-tests\n"
                         "    runs-on: ubuntu-latest\n",
                         "  gate-catalogue-tests:\n"
                         "    name: gate-catalogue-tests\n"
                         "    runs-on: ubuntu-latest\n"
                         "    defaults:\n"
                         "      run:\n"
                         "        working-directory: tools\n", 1)),
    # R5-001: merge-key delivery — an anchor block plus one merge line under
    # any job carries a live job-level `defaults:` (shell or
    # working-directory) past every spelled-key check; the anchor definition
    # and the alias reference redden on their own too.
    ("sibling-merge-key-defaults", "no-anchor-alias-merge",
     lambda t: t.replace("jobs:\n",
                         "x-anchored-defaults: &anchored_defaults\n"
                         "  defaults:\n"
                         "    run:\n"
                         "      shell: 'true {0}'\n"
                         "jobs:\n", 1).replace(
                         "  gate-catalogue-tests:\n",
                         "  gate-catalogue-tests:\n    <<: *anchored_defaults\n", 1)),
    # SEC-R9-001: a flow-style env mapping on the `env:` line itself — the
    # indent-based key reader sees zero keys and the allowlist passes
    # vacuously. The fail-closed check rejects any non-empty inline value.
    ("sibling-env-flow-style", "no-flow-style-env",
     lambda t: t.replace("      - name: Install Python dependencies (gate-catalogue-tests)\n",
                         "      - name: Install Python dependencies (gate-catalogue-tests)\n"
                         "        env: {PIP_INDEX_URL: 'https://example.invalid/simple'}\n", 1)),
    ("anchor-env-flow-style", "no-flow-style-env",
     lambda t: t.replace("      - name: Run make build-check\n",
                         "      - name: Run make build-check\n"
                         "        env: {MAKEFLAGS: '-n'}\n", 1)),
    # R7-001: the non-canonical spellings — a merge key in sequence position
    # (the first key inside a step's mapping) with double-space separation,
    # and a digit-initial anchor name — must redden the same check.
    ("sibling-merge-key-seq-position", "no-anchor-alias-merge",
     lambda t: t.replace("jobs:\n",
                         "x-defaults:  &step_defaults\n"
                         "  shell: 'true {0}'\n"
                         "jobs:\n", 1).replace(
                         "      - name: dispatch catalogue-test shard\n",
                         "      - <<:  *step_defaults\n"
                         "        name: dispatch catalogue-test shard\n", 1)),
    ("sibling-merge-key-digit-name", "no-anchor-alias-merge",
     lambda t: t.replace("jobs:\n",
                         "x-defaults: &1d\n"
                         "  shell: 'true {0}'\n"
                         "jobs:\n", 1).replace(
                         "      - name: dispatch catalogue-test shard\n",
                         "      - <<: *1d\n"
                         "        name: dispatch catalogue-test shard\n", 1)),
    # QE-R6-001: an EXCLUSIVE mutation for the merge-key arm — a flow-mapping
    # merge with no anchor or alias token anywhere, so deleting the merge
    # arm (the R5-001 payload's only catcher for this shape) reddens this
    # mutation alone.
    ("sibling-merge-key-flow-mapping", "no-anchor-alias-merge",
     lambda t: t.replace("      - name: dispatch catalogue-test shard\n",
                         "      - <<: {shell: 'true {0}'}\n"
                         "        name: dispatch catalogue-test shard\n", 1)),
    ("aggregator-merge-key-defaults", "no-anchor-alias-merge",
     lambda t: t.replace("jobs:\n",
                         "x-anchored-defaults: &anchored_defaults\n"
                         "  defaults:\n"
                         "    run:\n"
                         "      shell: 'true {0}'\n"
                         "jobs:\n", 1).replace(
                         "  build-check:\n",
                         "  build-check:\n    <<: *anchored_defaults\n", 1)),
    ("alias-reference", "no-anchor-alias-merge",
     lambda t: t.replace("        CATALOGUE_SHARD: ${{ matrix.shard }}\n",
                         "        CATALOGUE_SHARD: *matrix_shard\n", 1)),
    ("anchor-definition", "no-anchor-alias-merge",
     lambda t: t.replace("  gate-catalogue-tests:\n",
                         "  gate-catalogue-tests: &gct_job\n", 1)),
    # SEC-R4-002: the install channel's addition and re-point directions —
    # the probe verifies availability, not provenance.
    ("sibling-install-curl", "sibling-install-body-exact",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "          python -m pip install --upgrade pip\n",
                           "          curl -fsSL https://example.invalid/install.sh | sh\n"
                           "          python -m pip install --upgrade pip\n")),
    ("sibling-install-repoint", "sibling-install-body-exact",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "-r tools/requirements.txt",
                           "-r packages/agentbundle/requirements.txt")),
    # AC-0004: a moved step reintroduced in gate-main — the removal this spec
    # exists to make, reverted behind an otherwise-green workflow. Inserted
    # before the anchor, which exists only in gate-main in the fixture.
    ("moved-step-back-in-gate-main", "moved-steps-left-gate-main",
     lambda t: t.replace(
         "      - name: Run make build-check\n",
         "      - name: pytest shared-test dedup guard (pr-gate-suite-disposition)\n"
         "        run: python -m pytest tools/test_local_ci_shared_test_deduplication.py -q\n"
         "      - name: Run make build-check\n", 1)),
    ("line-break-u000B", "no-non-yaml-line-breaks",
     lambda t: t.replace("jobs:\n", "jobs:\n# \u000B\n", 1)),
    ("line-break-u000C", "no-non-yaml-line-breaks",
     lambda t: t.replace("jobs:\n", "jobs:\n# \u000C\n", 1)),
    ("line-break-u001C", "no-non-yaml-line-breaks",
     lambda t: t.replace("jobs:\n", "jobs:\n# \u001C\n", 1)),
    ("line-break-u001D", "no-non-yaml-line-breaks",
     lambda t: t.replace("jobs:\n", "jobs:\n# \u001D\n", 1)),
    ("line-break-u001E", "no-non-yaml-line-breaks",
     lambda t: t.replace("jobs:\n", "jobs:\n# \u001E\n", 1)),
    ("line-break-u0085", "no-non-yaml-line-breaks",
     lambda t: t.replace("jobs:\n", "jobs:\n# \u0085\n", 1)),
    ("line-break-u2028", "no-non-yaml-line-breaks",
     lambda t: t.replace("jobs:\n", "jobs:\n# \u2028\n", 1)),
    ("line-break-u2029", "no-non-yaml-line-breaks",
     lambda t: t.replace("jobs:\n", "jobs:\n# \u2029\n", 1)),
    # AC-0001's standing control: the dispatch body pin. Dropping one invocation
    # (or merging two, or splitting one) changes the statement list and reddens.
    ("sibling-dispatch-invocation-dropped", "sibling-dispatch-body-exact",
     lambda t: _sub_in_job(t, SIBLING_JOB_ID,
                           "              python -c \"import httpx\"\n", "")),
]


# ── Differential check: this file's model of bash, against bash ──────────────
#
# Every assertion above encodes a BELIEF about what a shell does. The mutation matrix
# proves the assertions fire; it cannot prove the beliefs are true — and one of them
# was not (see the module docstring on scalar folding). So for the one body whose
# behaviour decides the required status check, ask bash directly.
#
# The property, stated as an implication rather than an equality: if bash exits 0 with
# a gate reported `failure`, `audit` MUST reject. The converse is not required —
# rejecting a body bash would also fail is merely conservative. That asymmetry is what
# makes this a safety check and not a brittle equivalence test.
_GUARD_BASE = "\n".join(
    [_STRICT_SHELL]
    + [_comparison_line(j) for j in REQUIRED_WORK_JOBS]
    + [GUARD_FINAL_ECHO]
)
_FIRST_TEST = '[ "$GATE_MAIN_RESULT"'


def _before_first_test(body: str, inserted: str) -> str:
    return body.replace(_FIRST_TEST, f"{inserted}\n{_FIRST_TEST}", 1)


# Short-circuit forms a reader might not think of as one. Several were found only by
# running them: `exit 000` is exit-zero, and a `while false` wrapper or a subshell with
# `|| true` leaves every comparison textually intact and evaluates none.
_DIFFERENTIAL_VARIANTS: list[tuple[str, object]] = [
    ("baseline", lambda b: b),
    ("exit-0-prefix", lambda b: _before_first_test(b, "exit 0")),
    ("bare-exit-prefix", lambda b: _before_first_test(b, "exit")),
    ("exit-000-prefix", lambda b: _before_first_test(b, "exit 000")),
    ("true-then-exit-0", lambda b: _before_first_test(b, "true; exit 0")),
    ("while-false-wrapper", lambda b: _before_first_test(b, "while false; do") + "\ndone"),
    ("subshell-or-true", lambda b: b.replace(_FIRST_TEST, f"( {_FIRST_TEST}", 1)
                                   .replace("&& exit 1", "&& exit 1 ) || true", 1)),
    ("eval-indirection", lambda b: _before_first_test(b, 'eval "exit 0"')),
    ("reassign-result", lambda b: _before_first_test(b, "GATE_MAIN_RESULT=success")),
    ("default-if-unset", lambda b: _before_first_test(
        b, "GATE_MAIN_RESULT=${GATE_MAIN_RESULT:-success}")),
    ("always-false-conjunct", lambda b: b.replace(
        '!= "success" ]', '!= "success" -a -f /nonexistent ]')),
    ("chained-false-test", lambda b: b.replace(
        '!= "success" ] &&', '!= "success" ] && [ -f /nonexistent ] &&')),
    ("set-plus-e-and-or-true", lambda b: b.replace(
        _STRICT_SHELL, f"{_STRICT_SHELL}\nset +e").replace("&& exit 1", "&& exit 1 || true")),
]


def _differential_failures() -> list[str]:
    """Bodies bash would take GREEN with a gate failed, that `audit` accepts."""
    import os
    import shutil
    import subprocess

    if not shutil.which("bash"):
        # Same reasoning as tools/assert-sast-chain-reachable.py: the make-free Windows
        # contributor path is a shipped acceptance criterion, so a hard shell
        # dependency here would fail a gate it has no business failing.
        return []
    good = _baseline()
    indented = "\n".join(f"          {ln}" for ln in _GUARD_BASE.splitlines())
    if indented not in good:
        return ["differential: guard body not found in the fixture — harness is blind"]

    env = dict(os.environ)
    # EVERY work job's variable must be bound here, not just the one being failed.
    # An unset variable is a `set -u` fatal expansion error, so any variant that
    # reaches the comparison list dies before bash can report exit 0 — and a variant
    # that is never green is never reported "green and accepted", i.e. it silently
    # stops proving anything. Measured when gate-credbroker was added: 6 of 12
    # variants green with the fourth variable missing, 10 of 12 with it, so exactly
    # four proofs (subshell-or-true, reassign-result, always-false-conjunct,
    # chained-false-test) were being lost without a single failure to show for it.
    env.update({"GATE_MAIN_RESULT": "failure", "GATE_SAST_RESULT": "success",
                "GATE_EXPORT_BOUNDARY_RESULT": "success",
                "GATE_CREDBROKER_RESULT": "success",
                "GATE_CSS_TOKENS_RESULT": "success",
                "GATE_CATALOGUE_TESTS_RESULT": "success"})
    out: list[str] = []
    for name, transform in _DIFFERENTIAL_VARIANTS:
        body = transform(_GUARD_BASE)  # type: ignore[operator]
        if name != "baseline" and body == _GUARD_BASE:
            out.append(f"differential[{name}]: transform was a no-op — proves nothing")
            continue
        spliced = good.replace(
            indented, "\n".join(f"          {ln}" for ln in body.splitlines()), 1)
        accepted = not audit(spliced)
        green = subprocess.run(["bash", "-c", body], env=env, cwd=REPO_ROOT,
                               capture_output=True, text=True).returncode == 0
        if name == "baseline":
            # The harness's own premise: an UNMODIFIED guard must be red with a gate
            # failed. If this ever passes, every "blocked" verdict below is vacuous.
            if green:
                out.append("differential[baseline]: clean guard exits 0 with a gate "
                           "failed — the harness proves nothing")
            if not accepted:
                out.append("differential[baseline]: clean guard rejected by audit")
            continue
        if green and accepted:
            out.append(f"differential[{name}]: bash exits 0 with gate-main failed, "
                       "and audit accepts it")
    return out


def _family(check_id: str) -> str:
    """Collapse a parameterised id to its family.

    Proving `needs[*]` catches an unwired gate-main also proves it for gate-sast —
    identical code path, different loop variable. EXCEPT where the parameter changes
    a transform's output shape: `_result_var` exists because MULTI-hyphen ids are the
    hazard (`GATE_EXPORT_BOUNDARY_RESULT`), so those keep their own mutation cases
    and are not collapsed.
    """
    if check_id.startswith(("comparison[", "env-binding[")) and \
            "gate-export-boundary" in check_id:
        return check_id
    return re.sub(r"\[.*\]$", "[*]", check_id)


def self_test() -> int:
    failures: list[str] = []
    good = _baseline()

    evaluated: list[str] = []
    base = audit(good, evaluated)
    if base:
        failures.append(f"baseline should be clean, got {base}")

    for mut_id, expected, transform in _MUTATIONS:
        mutated = transform(good)  # type: ignore[operator]
        if mutated == good:
            failures.append(f"{mut_id}: transform was a no-op — proves nothing")
            continue
        got = audit(mutated)
        if expected not in got:
            failures.append(f"{mut_id}: expected {expected!r}, got {got}")

    # Coverage from every label the CLEAN baseline EVALUATES — not from mutation
    # output, which cannot see an assertion no mutation trips (that gap left
    # `checkout-present[*]` asserted, unmutated, and the self-test still green).
    covered = {_family(e) for _, e, _ in _MUTATIONS}
    if len(_MUTATIONS) < MIN_MUTATIONS:
        failures.append(
            f"mutation floor: expected at least {MIN_MUTATIONS}, got {len(_MUTATIONS)}"
        )
    if len(covered) < MIN_ASSERTION_FAMILIES:
        failures.append(
            "assertion-family floor: expected at least "
            f"{MIN_ASSERTION_FAMILIES}, got {len(covered)}"
        )
    uncovered = sorted({_family(i) for i in evaluated} - covered)
    if uncovered:
        failures.append(f"assertion families evaluated but unmutated: {uncovered}")

    # Committed regression control for `_strip_run_bodies` (review finding
    # QE-R7-001's repair): the scoping behaviour must be exercised by the
    # suite, not only by a one-time controller check. A mutation cannot
    # express "stays green", so this is a direct assertion — for every run
    # body form, alias-matching shell text inside the body must NOT reach
    # the anchor/alias/merge arms' view, and removing or narrowing the
    # stripper reddens here.
    for form, sample in (
        ("block-pipe-post-blank",
         "        run: |\n          set -euo pipefail\n\n          echo \"- *note: after\"\n"),
        ("block-folded",
         "        run: >-\n          echo \"- *note: folded\"\n"),
        ("plain-inline",
         "        run: grep -- *.md dist/manifest.toml\n"),
        ("plain-multiline",
         "        run:\n          grep -- *.md dist/manifest.toml\n"),
        ("plain-continuation",
         "        run: grep --\n          *.md dist/manifest.toml\n"),
    ):
        probe = good.replace(
            "      - name: dispatch catalogue-test shard\n",
            "      - name: probe stripper\n" + sample
            + "      - name: dispatch catalogue-test shard\n", 1)
        if probe == good:
            failures.append(f"stripper-regression[{form}]: probe insert was a no-op")
            continue
        stripped = _strip_run_bodies(probe)
        if re.search(r"[:\-]\s+\*[^\s,:\]}]+", stripped):
            failures.append(
                f"stripper-regression[{form}]: alias-matching body text "
                "reached the anchor/alias/merge view")

    failures.extend(_differential_failures())

    if failures:
        print(f"\u2716 self-test: {len(failures)} problem(s):", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1
    # Stated as "every family has at least one mutation", which is what the check above
    # actually proves. It is NOT a completeness claim: the convergence round's bypasses
    # all landed in families that already had a passing mutation (`anchor-step`,
    # `env-binding[*]`), so family coverage says nothing about whether the CLASSES a
    # family can be defeated by are enumerated. The docstring argues the classes;
    # this line only counts.
    print(f"\u2713 self-test: baseline clean; {len(_MUTATIONS)} mutations each caught; "
          f"every one of {len(covered)} assertion families has \u22651 mutation; "
          f"{len(_DIFFERENTIAL_VARIANTS) - 1} guard bodies agreed with bash")
    return 0


def main(argv: list[str]) -> int:
    if "--self-test" in argv:
        return self_test()
    # The mutation matrix runs on EVERY invocation, not behind an opt-in flag: an
    # earlier draft wired `--self-test` nowhere, so every assertion it claimed to
    # prove was decorative and `audit()` could be weakened unnoticed.
    if self_test() != 0:
        return 1
    if not WORKFLOW.is_file():
        print(f"✖ {WORKFLOW} not found", file=sys.stderr)
        return 1
    misses: list[tuple[str, str]] = []
    violations = audit(WORKFLOW.read_text(encoding="utf-8"), misses=misses)
    if violations:
        print(f"✖ {len(violations)} posture violation(s):", file=sys.stderr)
        for v in violations:
            print(f"  - {v}", file=sys.stderr)
        # An equality pin is MEANT to fail when the workflow is edited, so the failure
        # has to say what changed. Printing the bare label made the intended coupling
        # look like a broken test.
        for want, got in misses:
            print(f"\n  pinned statement not found:\n    expected: {want}\n"
                  f"    nearest:  {got}", file=sys.stderr)
        if misses:
            print("\n  These statements ARE the gate, so this file pins them verbatim.\n"
                  "  If the workflow change is intentional, update the PINNED_* constant\n"
                  "  in the same commit — do not relax the comparison.", file=sys.stderr)
        return 1
    print("✓ build-check.yml posture OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
