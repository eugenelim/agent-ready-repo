# Verification ledger: shared-environment-session-prefix

## Owner decisions

- 2026-12-21: the owner approved a generic `keep_session_prefix` profile setting, off by default, after the downstream session showed its Diagnostics contract and 336 sealed evidence files depend on its session prefix. It replaces the fixed exemption the shared-environment spec removed.
- 2026-12-21: downstream PR #1385 merged as `7ea62be9`; nothing else in flight downstream.

## Spec review round 1

- security-reviewer: 1 blocker, 3 concerns, 1 nit. adversarial-reviewer: 5 blockers, 7 concerns, 2 nits. Dispositions:
  - Invalid prefix reaching redaction; `capture.py run` refusal; entry validation → AC1 (returns `None` on every invalid case), AC3, AC8.
  - Tracked `<local>` plus local value → AC2 names three cases and `ignored_local_keys`.
  - Reach beyond session names; free-text kept values → reach narrowed to session-name positions, kept-value shape, AC4/AC5 exact strings including an email inside a kept name and user-name shapes. Downstream's evidence uses only session-name positions.
  - Arbitrary `--profile` path; seal not recording the exemption → accepted in part: the seal records `kept_session_prefix` and `profile_sha256` (AC9). Refusing untracked profiles is declined: every other profile-driven control (caps, never-touch, lanes) already takes `--profile`, and the seal record makes the profile used reviewable.
  - Escaped names → escaped names are redacted (design, AC5).
  - AC3 AROA principal-id → AC4 expects `principal-id` to remain.
  - SKILL.md floor, `formats.md` "may not weaken", `aws.md` stale claim → AC10.
  - Owner/review/verification steps without `--profile` → AC11.
  - Other missing keys must not block the `--profile` tools → AC7.
  - Roster version pin → AC15. Eval harness → AC14. Parity count 422→423 → T1 and AC13. Exact AC strings → AC4/AC5. Cross-reference to the shipped spec's rule → What Changes. Ledger dates are UTC; the CI and downstream timestamps on 2026-12-21 UTC.

## Spec review round 2

- adversarial-reviewer: 2 blockers, 5 concerns, 4 nits. Dispositions:
  - `principalId` `account:name` is a federated user → kept only for a role principal (`AROA…`); AC4 uses that shape, AC5 adds the federated shapes.
  - `observe.md` and `aws.md` outside AC11 → both in What Changes and AC11, which now counts the instruction sites (at least 7).
  - Missing user-name and subject shapes; key spellings → AC4/AC5 widened.
  - Kept-value shape only partly pinned → AC5 adds `_ = , +`, space, bare prefix and over-length.
  - Seal-field rejection → AC9.
  - AC7 undecidable for `capture.py seal` → AC7 split per tool.
  - Unsealed outputs carry no record of the prefix → `redact.py` and `redaction_scan.py` report it (AC7).
  - Nits: AC2 names the same environment; the grammar has one home (`formats.md`); T1 mode is Behavior pin; the escape invariant now rests on the kept-value shape.
- A pre-existing test mock of `redact_text` (`test_capture_hardening.py`, dirty output without the waiver) takes the new `keep_prefix` keyword; its assertions are unchanged.
- Mutation proof: disabling the escape check, the role-principal check or the kept-value shape each turns one `test_session_prefix.py` test red.

## Implementation

- Suite: 454 passed, 111 subtests (pytest); macOS `/usr/bin/python3` 3.9.6 unittest: 453 run, only `test_harvest_parity` errors (it needs pytest), as in 1.2.0.
- Gates: ruff check and format clean on the skill and suite; `make lint-ruff lint-mypy`, `make precheck` (bandit included), `agentbundle catalogue lint --deep`, `changelog.py validate`, roster version pin — all exit 0.
- Mutation proof (each turns a `test_session_prefix.py` test red): escape check, role-principal check in `PRINCIPAL_FIELD`, `AROA` check in `PRINCIPAL_TEXT`, kept-value shape, the seal writer's own prefix check.

## Implementation reviews

- security-reviewer: 2 concerns.
  - Non-role principals (`AIDA`, `AIPA`, `ANPA`) also qualified a name for keeping → `PRINCIPAL_TEXT` keeps only after `AROA`; AC5 adds the three shapes.
  - A federated user's `UserId` (`account:name`) is never redacted. This predates the change and happens with no prefix → recorded under Follow-ons, outside this change.
- adversarial-reviewer: 2 blockers, 3 concerns, 2 nits.
  - AC3 untested for `write_seal` and `redact_file` → tests added, including the unscanned path where the writer's own check is the only guard.
  - Spec and plan status → Shipped and Done with every AC checked.
  - AC10/AC12 text pins were vacuous → they now pin the section's grammar, rules and the floor exception, none present on origin/main.
  - A kept prefix with `--allow-unscanned` refused → it is accepted, keeps nothing and records neither field (`formats.md`, AC9, test).
  - Security implementation review recorded above. Plan test location corrected. Seal-tamper test gained a valid-pair positive control.
