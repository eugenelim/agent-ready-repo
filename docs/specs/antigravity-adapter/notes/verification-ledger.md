# Verification ledger: antigravity-adapter

Execution observations and review records for this spec. Raw reviewer reports
live in the ignored folder `.context/reviews/14dc7d57-120b-46b9-b19b-e7b9563e2eb3/`.

## Pre-execution review, round 1 (2026-12-18)

Subject: untracked `spec.md`, `plan.md` and `notes/operator-probe.md` on base `c641b413f`.

| Reviewer | Raw report | Result |
| --- | --- | --- |
| shaping-reviewer (spec mode) | `1-pre-execute-shaping-reviewer-raw.md` (surfaces-consulted list condensed) | 10 findings: 1 High, 4 Medium, 5 Low |
| adversarial-reviewer (spec mode) | `1-pre-execute-adversarial-reviewer-raw.md` (condensed to findings and anchors) | 12 findings: 5 Blockers, 5 Concerns, 2 Nits |
| security-reviewer (spec-stage) | `1-pre-execute-security-reviewer-raw.md` | 5 Concerns, with a Not-checked footer |

No finding was disputed, so none went to the adjudicator. Each claim with a
repository anchor was spot-checked (ADR-0189 in the model-mapping worktree, the
six-file release table, the `distribution-routes.md` adapter sentence).

### Dispositions (all `repair-the-artifact`, origin `draft-origin`)

- All-unmapped tools widen an agent (shaping 1, security 2): AC-0016 skips the agent; AC-0012 keeps omission only for a source with no `tools`; Defaulted assumption for the owner.
- Listed tools may not exclude defaults (security 1): Assumption plus probe Tools step 6; `excludeDefaultComponents` under Ask first.
- `run_command` default policy (security 3): Assumption plus probe Tools step 7; `commandExecutionPolicy` under Ask first.
- Hostile frontmatter values (security 4): AC-0015 and a JSON-quoted serializer in the plan's LLD.
- Rewrite missing from upgrade and diff (adversarial 2, security 5a): AC-0017; T4 touches `upgrade.py` and `diff.py`.
- Symlinked agent folders (security 5b): AC-0018.
- Coexistence on reinstall, upgrade and uninstall, including shared skills (shaping 5, security 5c): AC-0020 and AC-0021; plan's "disjoint paths" corrected.
- ADR number collision (adversarial 1, shaping 4): number taken at T1 after T0.
- Six release files and trailer (adversarial 3): AC-0027; trailer in Constraints.
- Page snapshot and repository-tree checks (adversarial 4): AC-0024.
- `plugin.json`, marketplace and pinned tests (adversarial 5, shaping 3): AC-0023, AC-0025, AC-0026; T5 test list.
- Contract-version pins (adversarial 6): T2 sweep; AC-0022 allows the pin edit.
- Older agentbundle refuses bumped packs (adversarial 7): Design decision; ADR, guide and fragment closeout.
- Doc touch list (adversarial 8): Durable Outputs and T7.
- Version increment and reference (adversarial 9, shaping 7): AC-0027 next patch above the greater of `main` and PyPI.
- `agy` reading Gemini CLI agent folders (adversarial 10): Assumption plus probe Paths step 5.
- Fixed numbers (shaping 4): derived from T0 throughout.
- AC-0022 `--pack` (shaping 2): fixed in AC-0029.
- Empty frontmatter passes (shaping 6): AC-0014.
- Tool set stated twice or thrice (shaping 8, adversarial 11): AC-0013 is the one home.
- Follow-on contradicts the map (shaping 9): limited to `WebFetch` and rejections.
- Decorative count (shaping 10) and inaccurate plan claims (adversarial 12): removed or corrected.

## Pre-execution review, round 2 (2026-12-18)

Subject: the round-1 repairs. Raw reports `2-pre-execute-*-raw.md` (condensed to findings and anchors).

| Reviewer | Result |
| --- | --- |
| shaping-reviewer | All 10 round-1 findings resolved; 2 Medium, 4 Low new |
| adversarial-reviewer | 3 Blockers, 5 Concerns, 1 Nit |
| security-reviewer | Round-1 concerns 1 and 3 resolved in the text; 2 Concerns, 2 Nits |

No finding was disputed. Owner decision taken this round: ship before the probe with both least-privilege risks labelled (eugenelim, 2026-12-18), recorded in the spec's § Accepted Risk.

### Dispositions (all `repair-the-artifact`; origin `prior-round-repair` except where marked)

- `core` is repo-only (adversarial 1, `draft-origin`): AC-0029, T8 and the probe use `architect` at user scope.
- Shared-skill bytes change on upgrade (adversarial 2): AC-0020 pins presence and ownership of shared paths, plus byte identity of each adapter's own files.
- Repo-scope state file (adversarial 3, `draft-origin`): AC-0006 excludes `.agentbundle-state.toml`.
- Uninstall co-ownership (adversarial 4, security 3): AC-0021 states the last-owner and co-owned cases.
- `diff` has no jail (adversarial 5): AC-0017 split into upgrade (AC-0017) and an observable diff outcome (AC-0035).
- Source parser and YAML oracle (adversarial 6 and 9, security 2): source read by `bounded_metadata.py`; YAML-escaping serializer; AC-0015 oracle is PyYAML in a repository-level test; AC-0034 skips refused frontmatter.
- AC-0002 byte identity outside the sdist (adversarial 7): routed to `tools/catalogue/check_contract_parity.py`.
- Repo-scope coexistence (adversarial 8, shaping 1): AC-0020 holds at either scope.
- Probe not gating release (security 1): owner accepted the risk; guide row names both risks; probe step 6 judges by files and tool list.
- Symlink coverage (security 4, shaping 6): AC-0018 covers parent folders and agent files through install, upgrade and uninstall.
- AC-0022 three predicates (shaping 2): split into AC-0022, AC-0031, AC-0032 with their own checks.
- AC-0024 graft (shaping 3): release-row contract version is AC-0033.
- Stored counts and line pins (shaping 4 and 5): release-file set by reference; pins by search; Constraints clause removed; probe says "every subagent".

## Pre-execution review, round 3 (2026-12-18)

Subject: the round-2 repairs. Raw reports `3-pre-execute-*-raw.md`. The adversarial report is saved verbatim. The shaping and security reports are condensed to their findings and anchors.

| Reviewer | Result |
| --- | --- |
| shaping-reviewer | All round-2 findings resolved; 1 Medium, 4 Low new |
| adversarial-reviewer | Round-2 findings 2, 3, 5, 7 and 8 resolved; 1 Blocker, 5 Concerns, 3 Nits |
| security-reviewer | 1 Concern, 2 Nits |

No finding was disputed. Each adversarial claim was checked against the code: `bounded_metadata._parse_scalar`, `uninstall.py` (the digest and scope branches), `tests/AGENTS.md`, and `packs/core/.apm/agents/quality-engineer.md`.

### Dispositions (all `repair-the-artifact`)

- `bounded_metadata.py` does not decode scalars (adversarial 1). Origin: `prior-round-repair`, because round 2 picked the parser on a false premise. Repair:
  - AC-0014 and AC-0015 compare against a YAML parser's read of the source.
  - AC-0034 refuses raw line breaks, undefined escapes and continuation lines.
  - The plan has the adapter decode `name` and `description` itself.
  - A roster corpus check covers all 19 first-party agents.
- AC-0015 could pass vacuously (shaping 1). Origin: `prior-round-repair`. Repair:
  - The classes that must project and the classes that are refused are now disjoint lists.
  - The test asserts one output per class.
- `tools` lost before parsing (security 1). Origin: `prior-round-repair`. Repair:
  - The plan passes `name`, `description`, `tools` and `model` to the parser's key allowlist.
  - AC-0016 covers an empty, null or all-unmapped `tools`.
  - AC-0034 refuses a `tools` value that is neither a string nor a list.
- Serializer escape set (security 2, adversarial 7). Origin: `prior-round-repair`. Repair:
  - The serializer escapes every non-printable character, including U+FFFE and U+FFFF.
  - A non-string `name` falls back to the file stem.
  - A non-string `description` is refused.
- AC-0021 removal set (adversarial 2). Origin: `prior-round-repair`. Repair: removal is stated by recorded digest, and the gemini-upgrade-then-uninstall case is named.
- AC-0018 at repo scope (adversarial 3). Origin: `prior-round-repair`. Repair:
  - AC-0018 is narrowed to what repo-scope uninstall enforces: the repository-root bound.
  - Tightening it would change every adapter, which is an Ask-first change. The LLD records this.
- Roster module CI wiring (adversarial 4). Origin: `prior-round-repair`. Repair:
  - AC-0030 and T7 add the guarded `gate-main` step and the `STEP_DISPOSITION` entry.
  - Both follow `tests/AGENTS.md`.
- Accepted risks unverified (adversarial 5, shaping 3, security 3). Origin: `prior-round-repair`. Repair:
  - The Decision rationale closeout names the two risks.
  - T1 and T7 search the ADR and the guide for them.
  - Probe step 6 treats an approval prompt as a fail and a missing tool list as unresolved.
- Plan says `core` installs at both scopes (adversarial 6, shaping 2). Origin: `prior-round-repair`. Repair: the Construction tests line matches T8.
- AC-0035 path form (adversarial 8). Origin: `draft-origin`. Repair: names the home-relative path `diff` prints.
- AC-0032 docstring (adversarial 9). Origin: `prior-round-repair`. Repair: the check allows any line holding the contract version string.
- Evidence and line pins (shaping 4 and 5). Origin: `prior-round-repair`. Repair:
  - The Interface compatibility row cites AC-0033.
  - The LLD cites AC-0031.
  - Line pins are replaced by section and sentence names.

Gates after the repairs:

| Gate | Result |
| --- | --- |
| `lint-contract-item-alignment` | 0 findings |
| `lint-spec-status` | clean |
| `lint-graph-pointers` | 0 violations |

Owner decision after round 3 (eugenelim, 2026-12-18): AC-0018 keeps the repository-root bound for repo-scope uninstall, the same bound every adapter has today; no change to shared uninstall code.

## Pre-execution review, round 4 (2026-12-18)

Subject: the round-3 repairs only. Raw reports `4-pre-execute-*-raw.md`, saved verbatim.

| Reviewer | Result |
| --- | --- |
| shaping-reviewer | All 5 round-3 findings resolved; 1 Medium, 3 Low new |
| adversarial-reviewer | Round-3 findings resolved; 2 Blockers, 1 Concern, 1 Nit new; all 19 first-party agents pass the AC-0034 rules |
| security-reviewer | Round-3 findings resolved; no injection path; 1 Concern, 1 Nit new |

No finding was disputed. A scan found no first-party agent with a plain `name` or `description` containing ` #` or `: `, and none declaring `permissionMode` or `disallowedTools`.

### Dispositions (all `repair-the-artifact`, origin `prior-round-repair`)

- Non-string `name` claimed by two criteria (adversarial 1, security 2). Repair:
  - PyYAML `safe_load` (YAML 1.1) decides whether a value is a string.
  - A null or absent `name` falls back to the stem.
  - Any other non-string `name` is refused under AC-0034.
  - This replaces round 3's "non-string `name` falls back to the stem".
- Implicit-type class cannot round-trip (adversarial 2, shaping 1, security 2). Repair:
  - AC-0015's implicit-type and indicator fixtures are quoted in the source.
  - Plain `yes`, `true`, `123` and `1.0` are refused under AC-0034.
  - The decoder applies YAML 1.1 implicit typing so its verdict matches PyYAML's.
- Unclassified forms (shaping 2, security 2). Repair: AC-0034 refuses block scalars, and plain scalars containing ` #` or `: `.
- Restrictions or frontmatter the parser never sees (security 1). Repair:
  - New AC-0036 skips a file with no recognised frontmatter (including a byte-order mark), a `disallowedTools` declaration, and a `permissionMode` other than `default`.
  - AC-0012 applies only outside those cases.
  - The key allowlist includes both restricting fields.
- Never-do rule versus the owner's uninstall decision (adversarial 3). Repair: the Never-do rule names the exception, and § Accepted Risk records the owner's decision with owner and date.
- Continuation-line claim (adversarial 4). Repair: the plan says the parser refuses a continuation line and cuts a value short at a raw line separator.
- Corpus bullet tracing (shaping 3). Repair: the corpus bullet is tagged AC-0014.
- LLD restating AC-0034 (shaping 4). Repair: the bullet is deleted.
- Log wording (shaping, non-finding). Repair: AC-0034 and AC-0036 both name the agent and the reason.

Gates after the repairs:

| Gate | Result |
| --- | --- |
| `lint-contract-item-alignment` | 0 findings |
| `lint-spec-status` | clean |
| `lint-graph-pointers` | 0 violations |

## Pre-execution review, round 5 (2026-12-18)

Subject: the round-4 repairs only. Raw reports `5-pre-execute-*-raw.md`, saved verbatim.

| Reviewer | Result |
| --- | --- |
| shaping-reviewer | All 4 round-4 findings resolved; 1 Medium, 2 Low new |
| adversarial-reviewer | All 4 round-4 findings resolved; 1 Blocker, 2 Concerns new |
| security-reviewer | Round-4 findings resolved; 2 Concerns, 1 Nit new |

No finding was disputed. The adversarial Blocker and security Concern 1 are the same gap. `bounded_metadata._strip_unrecognised_keys` drops a quoted key (`"tools"`) or a flow mapping that PyYAML still reads.

Owner decision (eugenelim, 2026-12-18): replace the list of restricting fields with an allowlist. An agent projects only when every top-level key is a bare plain key from `name`, `description`, `tools`, `model`, `skills`, `metadata` and `color`.

### Dispositions

Each disposition is `repair-the-generator` unless marked otherwise. The cause is LLD-level: two parsers disagreeing was patched one form at a time. All origins are `prior-round-repair`.

- Quoted keys, flow mappings, `hooks`, `isolation`, and `permissionMode: 'default'` (adversarial 1 and 2, security 1 and 2). Repair:
  - AC-0036 is now the key allowlist, enforced on raw lines before any parser.
  - The plan's source-reading bullet carries the three layers.
- Values PyYAML cannot parse (adversarial 3, shaping 2). Repair:
  - AC-0034 refuses frontmatter PyYAML raises on.
  - AC-0034 accepts only double-quoted, single-quoted, or conservative plain `name` and `description` forms.
- Bare `name:` claimed twice (security 3). Repair (`repair-the-artifact`):
  - AC-0014 falls back to the stem only when `name` is omitted.
  - A null or bare `name` is refused.
- AC-0012 and AC-0034 conflict (shaping 1). Repair (`repair-the-artifact`): the AC-0012 carve-out names both criteria.
- Never-do rule and the state file (shaping 3). Repair (`repair-the-artifact`): the rule binds projected files.
- Ambiguous "two risks" (shaping, non-finding). Repair (`repair-the-artifact`): both Durable Outputs rows name the two risks.

### Checks after the repairs

| Check | Result |
| --- | --- |
| `lint-contract-item-alignment` | 0 findings |
| `lint-spec-status` | clean |
| `lint-graph-pointers` | 0 violations |
| First-party corpus against the new AC-0034 and AC-0036 rules (19 agents; PyYAML read, key allowlist, plain-scalar forms; throwaway script `/tmp/corpus_check.py`) | 0 problems |

## Pre-execution review, round 6 (2026-12-18)

Subject: the round-5 repairs only. Raw reports `6-pre-execute-*-raw.md`, saved verbatim.

| Reviewer | Result |
| --- | --- |
| shaping-reviewer | All round-5 findings resolved; 2 Low, 1 Nit; "nothing left should block approval" |
| adversarial-reviewer | Round-5 findings 2 and 3 resolved, 1 partly; 2 Blockers, 2 Concerns |
| security-reviewer | Round-5 findings resolved; 2 Concerns, 1 Nit |

No finding was disputed. All 19 first-party agents passed the round-5 rules.

### Dispositions

Each disposition is `repair-the-generator`, origin `prior-round-repair`. The cause is LLD-level: AC-0036 constrained keys only, so value and layout disagreements between the bounded parser and PyYAML stayed open.

The fix replaces dependence on parser agreement with one strict layout the adapter checks itself. It extends the owner's round-5 allowlist decision. PyYAML is test-only.

- One-space-indented block or explicit `?` key escapes the gate (adversarial 1). Repair: AC-0036 allows indented lines only below a `metadata:` or `skills:` line with no inline value.
- AC-0034 needed PyYAML at runtime (adversarial 2). Repair:
  - The "PyYAML raises" bullet is replaced by grammar rules the adapter decides.
  - A tab anywhere in the block is refused.
  - `<<` is refused as a plain value.
- Comment inside `tools` adds `run_command` (security 1). Repair:
  - AC-0034 requires `tools` to be one line of tool words.
  - AC-0014 compares the pre-mapping `tools` with PyYAML's read.
- Lone CR, U+0085, U+2028 or U+2029 hides a key (adversarial 3, security 2). Repair: AC-0036 refuses those characters anywhere in the block.
- Unindented `- ` list item exemption (adversarial 4). Repair: the exemption is removed, and a block list in `tools` is refused.
- Blank and comment lines (shaping 1, security 3). Repair: AC-0036 accepts both, with positive fixtures.
- `color`, `skills` and `metadata` not proven to project (shaping 2). Repair: a positive fixture.
- LLD names the wrong layer (shaping Nit). Repair: the bullet is rewritten around the one value reader.

### Checks after the repairs

| Check | Result |
| --- | --- |
| `lint-contract-item-alignment` | 0 findings |
| `lint-spec-status` | clean |
| `lint-graph-pointers` | 0 violations |
| First-party corpus against the strict grammar (19 agents; throwaway `/tmp/grammar_check.py`) | 0 problems, including PyYAML agreement on `tools` |

## Design spike: grammar differential test (2026-12-18)

Owner-approved, throwaway, and outside the repository (`/tmp/agyfuzz/`). Nothing was committed.

What ran: a prototype of the AC-0034 and AC-0036 grammar, fuzzed against PyYAML `safe_load`. The oracle compares the top-level key set, `name`, `description`, `tools`, `model` and `color`.

| Run | Variants | Accepted | Disagreements |
| --- | ---: | ---: | ---: |
| First grammar | 245,036 | 7,152 | 5 classes: nested `metadata` content unchecked; `tools: yes` |
| After nested and tool-word rules | 348,924 | 4,011 | 1 class: a `-` word |
| After letter-first words, seeds 1–3 | 355,719 each | about 4,500 each | 1 class: inline `skills: -` |
| Final grammar, seeds 1–4 | 357,984 each (1,431,936 total) | 4,314–4,371 each | 0 |

Other checks on the final grammar:

- **First-party corpus:** 19 of 19 accepted. An intermediate rule refused three `core` agents, because of `boundaries: [filesystem_read_untrusted]` and `skills: []`. The final rule allows bracketed word lists.
- **Unicode round trip:** 100,000 random escaped `name` values (C0, C1, U+2028, U+FEFF, U+FFFE, non-BMP characters) round-trip in both the prototype and PyYAML.
- **`bounded_metadata` on accepted variants:** it refused 75 and never read a different `tools` list.

Rules the spike added to AC-0034 and AC-0036:

- Tool, `model` and `color` words start with a letter and are not YAML 1.1 implicit-type words.
- Nested lines are two-space `key:`, `key: value` or `- value` lines with checked values.
- An inline `skills` or `metadata` value is a bracketed word list or one word.
- Key lines carry no trailing whitespace.

The plan's T3 gains a seeded differential test ported from this spike. The lints stay clean, with 0 findings and 0 violations.

## Pre-execution review, round 7 (2026-12-18)

Subject: the round-6 repairs and the design-spike additions. Raw reports `7-pre-execute-*-raw.md`, saved verbatim.

| Reviewer | Result |
| --- | --- |
| shaping-reviewer | All round-6 findings resolved; 1 Medium, 1 Low, 2 Nits; ready after the Medium and Low |
| adversarial-reviewer | All round-6 findings resolved; 1 Concern; no input changes keys, `tools` or `model` |
| security-reviewer | All round-6 findings resolved; 3 Concerns, 1 Nit |

No finding was disputed.

### Dispositions

All are `repair-the-artifact`, origin `prior-round-repair`.

- Nested `boundaries` key versus the allowlist (shaping Medium). Repair: the allowlist binds column-0 keys only.
- AC-0009 and AC-0011 versus AC-0034 skips (shaping Low). Repair:
  - One sentence heads § Agent projection: AC-0008 through AC-0016 apply only to agents that AC-0034 and AC-0036 do not skip.
  - AC-0012's own carve-out is removed.
- Spike bullet restates the criteria, and the plan carried review history (shaping Nit 1). Repair:
  - The bullet is cut to one line citing this ledger.
  - The history clause is deleted.
- Testing Strategy omits AC-0014 (shaping Nit 2). Repair: the sentence names both AC-0014 and AC-0015.
- Leading-dot floats (adversarial 1) and timestamps (security 4). Repair:
  - A plain value may not start with a digit, `+` or `.`.
  - YAML 1.1 null and boolean words are refused.
  - Fixtures cover `.5`, `.5e+3` and `2026-12-18`.
- "Below `metadata:`" had no end (security 1). Repair:
  - An indented line counts only under its nearest column-0 key line, and only when that is `metadata:` or `skills:` with no inline value.
  - A fixture covers `tools: Read, Bash` then `  - x`.
- Mixed nested shapes and duplicate nested keys (security 2). Repair:
  - One shape per block.
  - No repeated nested key.
  - Fixtures cover both.
- Differential test could pass empty or test the wrong reader (security 3). Repair:
  - The test drives `antigravity.project`.
  - It runs the full hostile cross product.
  - It asserts a floor on accepted variants, and checks projected `tools` against PyYAML's read for a fixed subset.

### Prototype rerun with the round-7 rules

| Check | Result |
| --- | --- |
| Fuzz, four seeds | 362,560 variants each (1,450,240 total), 4,343–4,371 accepted each, 0 disagreements |
| Reviewer cases in the generator | nested block end, mixed shapes, duplicate nested keys, leading-dot and timestamp values: all agree or are refused |
| First-party corpus | 19 of 19 accepted |
| Unicode round trip | 100,000 values, all pass |
| `bounded_metadata` on accepted variants | 73 refused, 0 different `tools` |

### Gates

| Gate | Result |
| --- | --- |
| `lint-contract-item-alignment` | 0 findings |
| `lint-spec-status` | clean |
| `lint-graph-pointers` | 0 violations |

### Post-review deletion pass

Each criterion added during review was checked against the accepted intent.

- **Conformance, kept:**
  - AC-0031 and AC-0032: your instruction to keep `gemini` unchanged.
  - AC-0033 and AC-0035: release and `diff` coverage the intent requires.
  - AC-0014, AC-0015, AC-0016, AC-0034 and AC-0036: the Outcome's least-privilege promise, a protected security class.
- **Scope calls:** none. No added criterion contradicts a non-goal.
- **Cuts:** none.

## Pre-execution review, round 8 (2026-12-18)

Subject: the round-7 edits only. Raw reports `8-pre-execute-*-raw.md`, saved verbatim.

| Reviewer | Result |
| --- | --- |
| shaping-reviewer | All round-7 findings resolved; 1 Low, 2 Nits; "ready for human approval" |
| adversarial-reviewer | Round-7 finding resolved; 1 Concern, 1 Nit; no gap changes keys, `name`, `description`, `tools`, `model` or `color` |
| security-reviewer | All round-7 findings resolved; 2 Nits; the scope sentence weakens no control; no accepted source loses a restriction or yields more tools |

No finding was disputed. All dispositions are `repair-the-artifact`, origin `prior-round-repair`. Each repair is the wording the reviewers proposed.

- **Nested key form was open (adversarial 1, security Nit 1).** AC-0036 now limits nested keys to letter-first bare plain keys. T3 adds `[a, b]:`, `? x: y` and `<<: [Read]` under `metadata:`. The prototype refuses all three, and the probe was rerun.
- **`key: value` used in two senses (shaping Low).** AC-0036 bullet 2 now reads "`key:` or `key: value`". Bullet 4 now limits only non-empty indented values. An empty nested `key:` under `metadata:` is accepted, as the prototype does and as PyYAML reads it.
- **The scope sentence's number range reached AC-0013 (shaping Nit 1, adversarial Nit, security Nit 2).** The sentence now lists the per-agent criteria by name.
- **Text defects (shaping Nit 2).** Fixed the capital letter after a semicolon. The plan clause now names the indicator, digit, `+` and `.` rules.

Gates after the repairs:

| Gate | Result |
| --- | --- |
| `lint-contract-item-alignment` | 0 findings |
| `lint-spec-status` | clean |
| `lint-graph-pointers` | 0 violations |

## Pre-execution review, round 9: shaping confirmation (2026-12-18)

Subject: the round-8 edits only. Raw report `9-pre-execute-shaping-reviewer-raw.md`, saved verbatim.

| Reviewer | Result |
| --- | --- |
| shaping-reviewer | Clean. The round-8 shaping, adversarial and security findings are resolved, and the edits add no contradiction, gap or unsatisfiable criterion. Ready for human approval. |

The adversarial and security reviewers were not re-run, because their round-8 findings were fixed with their own proposed wording. The owner agreed to this scope on 2026-12-18.

## Approvals (2026-12-18)

- Spec approved by eugenelim (scope). Plan approved by eugenelim (build strategy).
- After approval, a metadata-only fix was made to the spec's `Depends on:` header, so it is a plain typed reference: `spec:subagent-model-mapping-refresh`. `dispatch.py` now reports only `missing_dependency`. The spec stays blocked until that spec merges to `main`, which is the intended gate.

## T0: implementation base (2026-12-18)

- **Base.** `fix/adapter-model-mapping` merged as `1dce8702c` (#1796). `feat/antigravity-adapter` was fast-forwarded to `origin/main` at `1dce8702c`. `check-base-freshness.py` reports `ok`. The spec folder stays untracked until the owner asks for a commit.
- **Values the later tasks step from:**
  - **Contract `version`:** `0.18`, so AC-0003 targets `0.19`. The bundled `_data/adapter.toml` is byte-identical to the contract.
  - **Latest catalogue release:** `0.3`, with `adapter_contract = "0.18"`. AC-0024 targets `0.4`.
  - **agentbundle:** `0.62.1` on `main` and on PyPI, so AC-0027 targets `0.62.2`.
  - **Next free ADR:** `0190`, because `0189` is the model-mapping ADR.
- **Packs whose `allowed-adapters` lists `gemini`:** 15 (`pack.toml` = `plugin.json`).
  - agent-skill-engineering 0.4.3
  - architect 0.15.32
  - atlassian 0.11.4
  - contracts 0.3.8
  - converters 0.9.11
  - credential-brokers 0.3.4
  - desk-research 1.2.3
  - experience-design 4.2.5
  - figma 0.3.4
  - frontend-engineering 0.4.7
  - github 0.3.8
  - linear 0.3.7
  - platform-engineering 1.1.0 (repo-only)
  - product-engineering 2.1.6
  - product-strategy 0.2.11
- **Packs with no `allowed-adapters` key, such as `core`:** `_resolve_target_adapter` admits every shipped adapter for these, so they take `antigravity` with no edit. Earlier drafts counted 16 packs; the T0 count is 15.

## T1: ADR (2026-12-18)

- **ADR.** `docs/adr/0190-antigravity-cli-distribution-adapter.md` was written through `new-adr`, after the owner confirmed the preview, and is `Status: Accepted` (eugenelim, 2026-12-18). The index `docs/adr/README.md` was regenerated.
- **Checks.**
  - `lint-adr-shape.py`: 190 read, 0 refused.
  - `next-ordinal.py --check`: no duplicate ordinals.
  - The ADR names both least-privilege risks (default tools beside a listed set; the unverified `run_command` policy) as Accepted risks 1 and 2, plus the repo-scope uninstall bound.
- **Spec header.** The spec's `Constrained by:` cites ADR-0190.
- **`adr-accepted` project-knowledge gate.** No observation admitted. The reusable lesson is already held in session memory.

## T2: contract (2026-12-18)

- **Contract.** `contracts/adapter.toml` is at `0.19`, with a v0.19 history line, `antigravity` in the `.agents/skills/` cohort, the `[adapter.antigravity]` table and the `antigravity-agent-frontmatter` mapping. The array form admits `mode = "dropped"` for `command`, `hook-body` and `hook-wiring`; `kiro-ide-hook` uses the table form, as gemini does.
- **Parity.** `check_contract_parity.py`: 19 contract files synced and byte-identical.
- **Pins moved.** Contract version in `test_adapter_gemini.py` (version-string lines only, per AC-0032), `test_adapter_cursor.py`, `test_adapter_kiro_ide.py`, `test_contract.py`, `test_shared_prefix_contract.py`, `tests/unit/test_contract_v0_3_schema.py`. Adapter set and pair count (44 → 50) in `test_contract.py`. Cohort in `test_shared_prefix_contract.py` and `test_shared_prefix_disclosure.py`. Fixture packs that declare `adapter-contract` `0.18` are minimum versions, not pins, and stay.

## T3: build adapter (2026-12-18)

- **Module.** `build/adapters/antigravity.py`, registered in `ADAPTERS` and `registry`; `list-targets` help names it; `tests/_support.py` lists it.
- **Every-adapter tests.** `test_self_host_check.py` gains the antigravity skill path. `test_self_host_metadata_policy.py` excludes antigravity by a named set, because it projects no hook body (the seeded direct file has no target).
- **Empty quoted name.** The differential test found `name: ''` projected as the file stem. AC-0014 allows the stem only when `name` is absent, so the adapter now keeps the empty string.
- **Differential run of the real reader** (throwaway, `/tmp/agyfuzz/fuzz_real.py`, two seeds): 525,664 variants, 8,498 accepted, 0 disagreements with PyYAML.
- **Corpus.** All 19 first-party agents project; `name`, `description`, mapped `tools` and body agree with PyYAML. `WebFetch` drops with a log line for `evidence-retriever` and `source-extractor`.
- **Gates.** Package suites for T2 and T3 (`build_pipeline`, `test_contract_v0_3_schema`, `test_shared_prefix_disclosure`, `test_cli_list_targets_help`): 853 passed, 47 s. `test_adapter_antigravity.py` plus the roster module `test_antigravity_frontmatter_yaml.py`: 46 passed, 5 s. `make lint-ruff lint-mypy`: clean.

## T4: commands (2026-12-18)

- **Design.** The user-scope rewrite runs inside `install._render_for_user_scope`, the one render path install, upgrade and diff share, so `upgrade.py` and `diff.py` are unchanged. The plan's LLD records this.
- **Tests.** `tests/integration/test_install_antigravity.py`: 30 passed. They cover AC-0006, AC-0007, AC-0017, AC-0018 (folder, parent-folder and file symlinks through install, upgrade and user-scope uninstall), AC-0019, AC-0020 (reinstall, upgrade and uninstall, both orders, both scopes), AC-0021 and AC-0035.
- **Mutation check.** With the rewrite disabled, 17 of those tests fail.
- **Engine facts the ACs do not state** (for the owner):
  - Every repo-scope install also writes `.adapt-install-marker.toml` at the repository root. AC-0006's exception list names only `.agentbundle/` and `.agentbundle-state.toml`.
  - agentbundle refuses a user-scope install of any pack that carries hooks, for every adapter (scope rail B, and no user-scope hook-wiring mode for gemini or antigravity). So AC-0007 cannot use "the same fixture" as AC-0006. The user-scope tests use the fixture without hooks.
  - Install refuses a same-version reinstall. So the AC-0020 reinstall case is the second adapter's install landing on the first one's files.
- **Anchor sweep.** Adapter pins updated in `test_install_argparse_adapter_flag.py`, `test_direct_lifecycle_facts.py` (8 → 9 skill adapters) and `test_multi_pack_install.py`.
- **AC-0031.** `git diff --exit-code 1dce8702c -- build/adapters/gemini.py` exits 0. The parsed `[adapter.gemini]` table and `gemini-agent-frontmatter` mapping equal the base.
- **AC-0032.** The `test_adapter_gemini.py` diff changes only the version pin and its docstring.
- **Full package suite** (`-n auto`, 72 s): all pass except two local-environment failures, which also fail on the base commit:
  - `test_credentials_wheel.py`: the pip install fails in the local venv.
  - `test_direct_install.py::test_the_publisher_allowlist_refuses_invisible_code_points`: this interpreter ships Unicode 16.0, and the table was generated for 15.1.
- **Lint.** `make lint-ruff lint-mypy`: clean.

## T5: packs (2026-12-18)

- **Transform.** A throwaway script (`/tmp/agy-t5/optin.py`) added `"antigravity"` after `"gemini"` in the 15 T0 packs' `allowed-adapters` and bumped `pack.toml` and `plugin.json` one patch. Its second run gave a zero diff. Diff: 30 files, 45 lines.
- **New versions.** agent-skill-engineering 0.4.4, architect 0.15.33, atlassian 0.11.5, contracts 0.3.9, converters 0.9.12, credential-brokers 0.3.5, desk-research 1.2.4, experience-design 4.2.6, figma 0.3.5, frontend-engineering 0.4.8, github 0.3.9, linear 0.3.8, platform-engineering 1.1.1, product-engineering 2.1.7, product-strategy 0.2.12.
- **Marketplace.** `make build-self FORCE=1` (the tree is uncommitted; `FORCE` skips only the dirty-tree check) updated 14 entries. `platform-engineering` is repo-only and has never been in the marketplace, so AC-0025's marketplace clause does not reach it.
- **Validation.** `agentbundle validate packs/<pack>`: 15 of 15 pass.
- **Fragments.** 15 pack fragments, each naming the agentbundle 0.62.2 requirement. `tools/changelog.py validate` exits 0.
- **Pinned tests updated.** `test_registry_upgrade_notes.py` (four packs now point at their new fragments), `test_shipped_packs_v07_declarations.py`, `test_architect_design_reviewer_projection.py` (seven → eight adapters), and three pack tests (credential-brokers, desk-research, frontend-engineering). These, `test_cognitive_load_repository_contract.py`, two more roster modules and `tests/conformance`: all pass.

## T6: releases (2026-12-18)

- **Catalogue 0.4.** `rewrite_member_ids.py --version 0.4` moved the member `$id`s. `contracts/releases/catalogue/0.4/` holds byte copies of the 10 members and `overview.md` (unchanged from 0.3). The new `[[release]]` row carries member and page digests and `adapter_contract = "0.19"`.
- **Checks.** `check_spec_version.py`, `check_release_immutability.py`, `sync_contract_inventory.py --check` and `check_contract_parity.py` all exit 0. `sync_authoring_scaffold.py --check` passes.
- **AC-0033.** The newest row's `adapter_contract` (`0.19`) equals the bundled contract version.
- **agentbundle 0.62.2.** `version.py`, `pyproject.toml`, `CHANGELOG.md`, `README-pypi.md`, the `test_okf_catalogue_discovery.py` pin and an agentbundle fragment all carry it. `tools/changelog.py validate` exits 0.
- **Gate H checks.** `catalogue sync-defaults --check` is ok, and `diff` of the two `catalogue.schema.json` copies is empty.
- **Tests.** `test_okf_catalogue_discovery.py`, `test_registry_upgrade_notes.py` and `test_cognitive_load_repository_contract.py`: 73 passed.
- **build-self.** A further `make build-self FORCE=1` leaves the working tree unchanged.

## T7: docs and CI (2026-12-18)

- **CI.** `build-check.yml` gains the step `pytest antigravity adapter (ADR-0190)`, guarded by `!cancelled() && steps.python.conclusion == 'success'`. It runs `test_adapter_antigravity.py`, `test_install_antigravity.py` and the roster module. `tools/lint-ci-parity.py` has its `STEP_DISPOSITION` entry (`LOCAL("test-after-build-check")`) and order entry. `lint-ci-parity.py`: ok, 194 steps dispositioned. `tools/test_local_ci_shared_test_deduplication.py`: 51 passed.
- **Adapter-support guide.** It has a matrix row (Partial⁴), a footnote labelling the Antigravity facts unverified, and a caveat note. The note says the adapter is never auto-detected, states both accepted least-privilege risks and the upgrade-agentbundle-first rule, and cites the subagents page and release notes. The models table gains an Antigravity column. The Gemini CLI note no longer says the catalogue does not target Antigravity.
- **Adapter lists.** `antigravity` is named in `install-packs.md` (adapter list and no-detection sentence), `agentbundle.md` (no-probe sentence), `distribution-routes.md` (nine adapters; user-prefix rewrite), `docs/architecture/overview.md` (contract v0.19; skill cohort), `packages/agentbundle/README.md` and `README-pypi.md`. The remaining `codex, cursor, gemini, copilot` lists are in ADR-0040 and RFC-0052, which are frozen records.
- **Checks.** `validate_guides.py`, `check-guide-index.py`, `lint-guide-titles.py` and `build-site.py`: all pass.
- **Precheck.** `make precheck`: exit 0. With `--with-tests --base origin/main`: 6,272 tests and every other suite pass, except three failures that occur identically on the base commit:
  - `packs/atlassian/tests`: 14 collection errors, from colliding `scripts._client` modules when the whole pack runs at once.
  - `packs/desk-research/tests`: 6 collection errors, from duplicate test module basenames.
  - `packs/converters/tests`: PIL is not installed in the local venv.

## T8: wheel QA (2026-12-18)

Transcripts are in `.context/verify/agentbundle-cli/antigravity-t8/` (local only). Isolation was a `mktemp -d` scratch directory holding the wheel, a fresh venv, a `git init` repo and a home set through `HOME` and `AGENTBUNDLE_USER_ROOT`.

- **Wheel.** `uv build --wheel packages/agentbundle` built `agentbundle-0.62.2-py3-none-any.whl`. Installed into a fresh venv, `agentbundle --version` prints `agentbundle 0.62.2 (spec 0.19, catalogue specification 0.4)`.
- **Repo scope (AC-0029, AC-0006 tree).** `agentbundle install <checkout> --pack core --adapter antigravity --yes` exits 0.
  - Skills: 21 of 21 `core` skills land under `.agents/skills/`. `diff -rq` against `packs/core/.apm/skills` finds only a local `__pycache__` in the source.
  - Agents: 6 of 6 land under `.agents/agents/`: adversarial-reviewer, finding-adjudicator, implementer, quality-engineer, security-reviewer, shaping-reviewer.
  - Dropped primitives: stderr warns `pack core ships 1 command, 3 hook-bodies, and 2 hook-wirings that antigravity projects as 'dropped'`. No command or hook file is written.
  - Other files: the 14 seed files (one is `.gitignore`), `.agentbundle-state.toml` and `.adapt-install-marker.toml`.
- **User scope (AC-0029, AC-0007 tree).** `agentbundle install <checkout> --pack architect --adapter antigravity --scope user --yes` exits 0.
  - Skills: 5 of 5 land under `~/.agents/skills/`, byte-identical to `packs/architect/.apm/skills`.
  - Agents: `design-reviewer.md` lands at `~/.gemini/config/agents/`, with quoted `name`, `description` and `tools: ["read_file", "grep_search", "find_by_name"]`. No `~/.agents/agents/` exists.
  - Bookkeeping: `~/.agentbundle/state.toml` and `~/.agentbundle/.adapt-install-marker.toml`.
- **Observation.** The shared-prefix disclosure prints `Hooks & subagents → .agents/agents/ — antigravity only`. Antigravity drops hooks, so only the subagents half applies. The line is generic to every adapter, and the dropped-primitives warning above it states that hooks are not installed.

## Review round 1 (2026-12-18)

Raw reports and adjudications are in `.context/reviews/e11f1f36-b335-499b-921f-4fccfbc00e9c/` (local only). Each was checked with `review-artifact.py validate` and classified.

- **security-reviewer:** clean, with a `## Not checked` footer. The adjudicator found no source finding in the footer. Its runtime items are the spec's Accepted Risk. Its question about user-scope rendering outside install, upgrade and diff is closed: no other command renders at user scope.
- **adversarial-reviewer:** 5 findings.
  - Refuted: spec status and AC ticks. These flip at the finish checklist, after review.
  - Sustained Concern, stale adapter lists: fixed (see the correction below).
  - Sustained Concern, no repo-scope uninstall test through a symlinked folder: fixed with `test_repo_uninstall_refuses_symlinked_folder` for `.agents/agents` and `.agents`.
  - Indeterminate, the AC-0029 file set: settled by the owner's AC-0006 decision below.
  - Sustained Nit, the desk-research reference page's adapter row: fixed.
- **quality-engineer:** 6 findings.
  - Refuted: a sync test between `_AGENT_FIELDS` and the mapping.
  - Sustained Nits, all fixed:
    - Repo-scope install printed each skip and drop line twice. The early orphan-filter render in `install.run` now holds back its stderr, because Step 7 renders again and prints it. `test_each_skip_and_drop_line_prints_once_per_run` runs install and upgrade at both scopes. The repo-scope case failed first (counts 2, 2), then passed. The user-scope case passed before the fix too, because the early render runs only at repo and local scope; it guards against a regression.
    - The disclosure for antigravity now reads `Subagents → …`, because the adapter drops hooks. Both scopes are pinned in `test_shared_prefix_disclosure.py`.
    - `_FORBIDDEN_CHAR` and `_DQ_ESCAPES` write every non-ASCII code point as a `\u` escape. The character set is unchanged.
    - The AC-0019 test asserts `command`, `hook-body` and `hook-wiring`.
    - The install-only symlink test is renamed and cites AC-0018.

**Owner decisions (eugenelim, 2026-12-18).** The ACs were reworded and recorded in the spec Changelog:
- AC-0006 also allows `.adapt-install-marker.toml`, plus the seed documents and `.gitignore` that a pack's seeds deliver.
- AC-0007 uses the AC-0006 fixture without its hooks.
- AC-0020 names "installing the second adapter over the first" in place of "a reinstall".
- AC-0025's marketplace clause covers only the packs the marketplace lists.

**Correction to T7.** The "Adapter lists" entry was wrong to say that only frozen records still had the old list. These live lists are now updated:
- the cohort comment in `contracts/adapter.toml`, its bundled copy and the 0.4 snapshot, with the 0.4 release digest refreshed
- the `show.py` docstring
- `packages/agentbundle/DESIGN.md` (nine adapters, contract v0.19)
- the docs-site home page
- the desk-research reference page

A repository search now finds these exceptions:
- `_containment.py:121`, a comment in an agent-loaded pack file
- the v0.18 history comments in `adapter.toml`
- `adapter.toml:450`, which names the adapters that iterate the frontmatter mapping
- `docs/product/intents/cross-pack-experience-eval.md`, a dated observation
- the frozen ADR-0040 and RFC-0052

**Correction to T8.** The disclosure observation is resolved in code. The wheel run that shows the new line is recorded under Review round 3.

**Checks after the fixes:**
- `make lint-ruff lint-mypy`: clean.
- Package suite: everything passes except the two failures that also fail on the base (`test_credentials_wheel.py` and the Unicode 16 test).
- `test_install_antigravity.py`: 34 passed.
- The antigravity, OKF and registry roster tests: 64 passed.
- The catalogue checks, `sync-defaults --check`, the guide checks, `build-site.py` and `make precheck`: all exit 0.

## Review round 2 (2026-12-18)

The round-2 reviews covered only the round-1 repairs. Reports and adjudications are in the same `.context/reviews/` run folder.

- **quality-engineer:** 2 Nits, both sustained and fixed.
  - The dedup test now checks the upgrade's exit code through `_ok`.
  - The round-1 entry now says only the repo-scope case failed first.
- **adversarial-reviewer:** 3 findings.
  - Sustained Blocker: AC-0006 and AC-0007 allowed only `SKILL.md` under each skill folder, but skills ship whole folders. The owner (eugenelim, 2026-12-18) approved rewording both to allow every file the pack's skill folder ships, and the change is recorded in the spec Changelog. The integration fixture's `demo` skill now ships `assets/notes.md`. The AC-0006 and AC-0007 tests assert that it is installed, and the repo-scope test also checks its bytes. `test_install_antigravity.py`: 34 passed.
  - Sustained Nit: one more old adapter list. `docs/design/copy/marketing-home.md:197` records a generated receipt of 7 adapters. It is a dated design-copy record, so it joins the round-1 exceptions list unchanged.
  - Refuted: deriving `_ADAPTERS_WITHOUT_HOOKS` from the contract.

**T8 re-checked against the new wording.** These transcripts predate the round-1 `install.py` repairs; Review round 3 records a fresh wheel run that supersedes them.
- AC-0006 tree: the `core` repo install wrote each skill folder byte-identical to `packs/core/.apm/skills`, plus the 6 agents. Its other files (the 14 seed files, one of which is `.gitignore`, plus `.adapt-install-marker.toml` and `.agentbundle-state.toml`) are all allowed.
- AC-0007 tree: the `architect` user install wrote each skill folder byte-identical to the pack, `~/.gemini/config/agents/design-reviewer.md`, and only `~/.agentbundle/` bookkeeping besides.
- AC-0029 therefore holds.

## Review round 3 (2026-12-18)

- **adversarial-reviewer:** 1 Concern, sustained. The round-2 recheck reused T8 transcripts from a wheel built before the round-1 `install.py` repairs.
- **Fix: a fresh wheel run.** Transcripts are in `.context/verify/agentbundle-cli/antigravity-t8-run2/` (local only). The scratch directories are removed.
  - The wheel was built from the current tree: `agentbundle 0.62.2 (spec 0.19, catalogue specification 0.4)`.
  - **Repo scope, `core`:** exit 0.
    - `diff -rq -x __pycache__` against `packs/core/.apm/skills` is empty.
    - All 6 agents are in `.agents/agents/`.
    - The other files are the 14 seed files (one is `.gitignore`), `.adapt-install-marker.toml` and `.agentbundle-state.toml`.
    - stderr has the dropped-primitives warning (1 command, 3 hook-bodies, 2 hook-wirings) and `Subagents → .agents/agents/ — antigravity only`.
  - **User scope, `architect`:** exit 0.
    - `diff -rq` against `packs/architect/.apm/skills` is empty.
    - `~/.gemini/config/agents/design-reviewer.md` is installed, with no `~/.agents/agents/`.
    - The only bookkeeping is under `~/.agentbundle/`.
    - stderr has `Subagents → ~/.gemini/config/agents/ — antigravity only`.
  - AC-0029 holds against the reworded AC-0006 and AC-0007 on the code being shipped.
- The reviewer's own probe checked that the new fixture asset stays present and recorded in the other adapter's state row after upgrade or uninstall, at both scopes and in either order: 8 cases passed.

## Review round 4 (2026-12-18)

- **adversarial-reviewer:** 2 findings, both sustained.
  - Concern: the run2 folder did not record the version line, the exit codes or the `diff` results the round-3 entry claims. So the round-3 run counts only as a file listing.
  - Nit: `.gitignore` was listed beside the 14 seeds instead of among them. Corrected above.
- **Fix: a fresh wheel run with every claim on file.** Run 3 is in `.context/verify/agentbundle-cli/antigravity-t8-run3/` (local only), and its scratch directory is removed. It supersedes run2 as the AC-0029 evidence.
  - `01-build.txt` and `02-pip.txt`: `exit=0`.
  - `02b-version.txt`: `agentbundle 0.62.2 (spec 0.19, catalogue specification 0.4)`, `exit=0`, and the wheel's SHA-256.
  - `03-repo-install.txt` (`core`, repo scope): `exit=0`.
    - It has the dropped-primitives warning, `install: delivered 14 seed(s) for pack core` and `Subagents → .agents/agents/ — antigravity only`.
  - `04-user-install.txt` (`architect`, user scope): `exit=0`, with `Subagents → ~/.gemini/config/agents/ — antigravity only`.
  - `07-diff-core-skills.txt` and `08-diff-architect-skills.txt` hold only `exit=0` from `diff -rq -x __pycache__`. They do not name the folders compared, so byte identity rests on the manifests below. `shasum -a 256 -c` of each skill line in `09` against `packs/core/.apm/skills/`, and in `10` against `packs/architect/.apm/skills/`, passes. Every installed skill folder is byte-identical to its pack folder.
  - `05-repo-tree.txt`: 395 files.
    - 379 are under `.agents/`: the skill folders and 6 agents.
    - The other 16 are the 14 seed files (one is `.gitignore`), `.adapt-install-marker.toml` and `.agentbundle-state.toml`.
  - `06-home-tree.txt`: skill folders under `~/.agents/skills/`, `~/.gemini/config/agents/design-reviewer.md`, and `~/.agentbundle/` bookkeeping only.
  - `09-repo-agents-sha256.txt` and `10-home-sha256.txt`: SHA-256 of every installed skill and agent file.
- AC-0029 holds on the shipped code, against AC-0006 and AC-0007 as reworded.

## Review round 5 (2026-12-18)

- **adversarial-reviewer:** 2 Nits, both sustained and fixed in the ledger.
  - The run3 diff files do not name what they compared. Byte identity now rests on the SHA-256 manifests, checked with `shasum -a 256 -c` against both packs (both pass). The evidence files are unchanged.
  - The original T8 entry now counts `.gitignore` among the 14 seed files.
- The reviewer confirmed that every other round-4 claim matches a run3 file, and that run3 meets AC-0029.
