# Spec: Shared environment kept session prefix and downstream sync

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** shared-environment
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary, persistent-representation

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

A team whose sessions carry a fixed, non-personal name prefix can set one tracked profile line, `- keep_session_prefix: <prefix>`, so redaction keeps session names that start with it, and every seal written under it records the prefix; with the line absent, redaction is unchanged. The skill also carries the downstream source's fixes up to commit `7ea62be9`, so the downstream repository can replace its local copy with the pack.

## What Changes

- This spec replaces the shared-environment spec's "no prefix exemption" redaction rule with an opt-in, tracked-only key. That spec's ban on shipping the downstream source's own fixed prefix stays in force.
- Profile key `keep_session_prefix` (optional, tracked profile only, one value) — `references/formats.md` § `Profile (repo-owned, read as data)` and `scripts/envlib.py` `parse_profile`.
- Redaction takes the kept prefix as an argument and applies it to session-name positions only; with none, it behaves as in 1.2.0 — `scripts/envlib.py` (`scan_text`, `redact_text`), `scripts/envwrite.py` (`write_seal`, `redact_file`).
- `SEAL.json` gains optional `kept_session_prefix` and `profile_sha256` fields, and `verify_seal` reports them — `references/formats.md` seal section, `scripts/envlib.py`, `scripts/envwrite.py`.
- The tools that redact or scan read the prefix from a profile: `capture.py run` from its required `--profile`; `capture.py seal`, `seal_write.py`, `redact.py` and `redaction_scan.py` from a new optional `--profile`.
- Skill text admits the kept prefix as the one sanctioned profile relaxation, and the owner, observer, review and verification steps pass `--profile` — `SKILL.md`, `references/formats.md`, `references/aws.md`, `references/owner.md`, `references/observe.md`, `references/review.md`.
- `redact.py` and `redaction_scan.py` report the prefix and profile digest they applied.
- Downstream sync to `7ea62be9`: a lane capture verified without `--lane`, `--decisions` and `--journal` is refused, while `capture.py seal` checks the chain only; the `_rotation_blocked` docstring; the matching tests and one new source test ID — `scripts/capture_verify.py`, `scripts/capture.py`, `scripts/envwrite.py`, `references/formats.md`, the suite.
- One activation query for the kept-prefix job — `evals/eval_queries.json`.
- Pack version 1.2.1 and a changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Interface compatibility | A new profile key, new optional seal fields and new optional CLI flags | `references/formats.md` profile and seal sections; each tool's `--help` | platform-engineering pack | AC1, AC2, AC7, AC9, AC12 | The key, its form, its tracked-only rule and the seal fields are defined once in `formats.md` |
| Release history | A patch release | `docs/product/changelog.d/` fragment; `pack.toml`, `plugin.json` at 1.2.1 | platform-engineering pack | AC15, AC16 | Fragment names 1.2.1 |
| User-facing promise | none — the guide's promises do not change; the key is an adopter option documented with the record format | — | — | — | — |

## Agent Rules

### Always do

- Keep redaction with no kept prefix the same as 1.2.0: every existing redaction test passes unchanged.
- Keep the downstream sync behavior identical to the source at `7ea62be9`.

### Ask first

- Letting the local profile, an environment variable or a direct CLI value set or widen the kept prefix.
- Applying the kept prefix beyond session-name positions (user names, display names, subjects, emails, keys, tokens, addresses, hosts, principal IDs).

### Never do

- Add a third-party dependency or a new tool script.
- Name the downstream repository's own prefix, or any adopter name, in shipped skill text.

## Testing Strategy

- Kept prefix in redaction and scanning: TDD — the cases fail before the change and pass after, through `envlib` function calls with exact input strings.
- Prefix validation and the tracked-only rule: TDD through `parse_profile` on synthetic tracked and local profiles.
- Tools reading the prefix from `--profile`, and the seal record: TDD through each CLI with a temporary profile.
- Skill text: content pins in the suite.
- Downstream sync: ported regression tests from the source at `7ea62be9`, plus the parity list.
- Release wiring: goal-based checks — catalogue lint, changelog validator, the repository lint gates and the roster version pin.

## Acceptance Criteria

- [x] AC1 — `parse_profile` returns `keep_session_prefix` equal to the tracked value when the tracked profile has exactly one such line and its value fully matches the grammar `formats.md` § `Kept session prefix` defines. In every other case it returns `None`. When the tracked value is present but does not match (including empty, `a-`, `CI-`, `ci`, `ci_`, a 17-character name before the hyphen, and `<local>`) or the key appears more than once in the tracked profile, `missing_required` also lists `keep_session_prefix`.
- [x] AC2 — With a local profile that names the same environment and carries `keep_session_prefix: ci-`, `parse_profile` lists `keep_session_prefix` in `ignored_local_keys` and the returned prefix is: `None` when the tracked profile lacks the key; the tracked value when the tracked value is `dev-`; `None`, with `keep_session_prefix` in `missing_required`, when the tracked value is `<local>`.
- [x] AC3 — `scan_text` and `redact_text` raise `ValueError`, and `write_seal` and `redact_file` refuse, when given a `keep_prefix` that is not `None` and does not match that grammar, including `""`.
- [x] AC4 — With kept prefix `ci-`, `redact_text` leaves `ci-window-1` unchanged, and `scan_text` reports no finding, in `arn:aws:sts::123456789012:assumed-role/lab-role/ci-window-1`, `{"roleSessionName":"ci-window-1"}`, `{"session_name":"ci-window-1"}`, `RoleSessionName=ci-window-1` and `SessionName=ci-window-1`. In `AROAAAAAAAAAAAAAAAAAA:ci-window-1` and in `{"principalId":"AROAAAAAAAAAAAAAAAAAA:ci-window-1"}` it keeps `ci-window-1` and still redacts the principal ID, and `scan_text` reports only `principal-id`.
- [x] AC5 — With kept prefix `ci-`, no `ci-` text survives redaction, and `scan_text` reports a finding, for: the session ARN shape with session name `alice`, `xci-window-1`, `CI-window-1`, `ci-x@example.com`, `ci-a.b`, `ci-a_b`, `ci-a=b`, `ci-a,b`, `ci-a+b`, `ci-` or `ci-` plus 48 letters; `{"roleSessionName":"ci-a b"}`; `AIDA`, `AIPA` and `ANPA` principals (17 more characters) followed by `:ci-bot`, bare and as a `principalId` value; `arn:aws:iam::123456789012:user/ci-bot`; `arn:aws:sts::123456789012:federated-user/ci-bot`; `{"principalId":"123456789012:ci-bot"}`; `{"userName":"ci-bot"}`; `UserName=ci-bot`; `{"displayName":"ci-bot"}`; `{"subject":"ci-bot"}`; `{"subjectFromWebIdentityToken":"ci-bot"}`; `{"ResourceType":"AWS::IAM::User","ResourceName":"ci-bot"}`; and `{"roleSessionName":"ci\u002dwindow-1"}` (escaped).
- [x] AC6 — With no kept prefix, every text in AC4 except the principal shapes has `ci-window-1` redacted.
- [x] AC7 — With a tracked profile carrying `keep_session_prefix: ci-` and missing other required keys, and a file or run whose output holds `arn:aws:sts::123456789012:assumed-role/lab-role/ci-window-1`:
  - `seal_write.py --profile` seals the file; without `--profile` it refuses and writes no seal.
  - `redact.py --profile` publishes it unchanged; without `--profile` the published copy has the name redacted.
  - `redaction_scan.py --profile` reports it clean; without `--profile` it reports a finding.
  - `capture.py seal --profile` seals a valid run whose `out/` holds the name; without `--profile` it refuses.
  - `redact.py` and `redaction_scan.py` with `--profile` report `kept_session_prefix` and `profile_sha256`.
  - With a profile whose `missing_required` lists `keep_session_prefix`, `seal_write.py`, `redact.py` and `redaction_scan.py` exit non-zero and write nothing.
- [x] AC8 — `capture.py run` with a profile carrying `keep_session_prefix: ci-` keeps `ci-window-1` and redacts `alice` in a captured response; with a profile whose `missing_required` lists `keep_session_prefix`, it refuses before any provider call and writes no run folder.
- [x] AC9 — A seal written with a kept prefix has `kept_session_prefix` equal to it and `profile_sha256` equal to the profile file's SHA-256 in `SEAL.json`, and `verify_seal` reports both; a seal written without one, or with `allow_unscanned`, has neither field. `verify_seal` fails a seal whose `SEAL.json` carries an invalid prefix, a `profile_sha256` that is not 64 lower-case hexadecimal characters, or either field without the other.
- [x] AC10 — `SKILL.md` and `formats.md` name the tracked `keep_session_prefix` as the one profile setting that relaxes redaction, and `aws.md` no longer says every session name is redacted whatever its prefix.
- [x] AC11 — Every backticked command with flags that runs `redact.py`, `redaction_scan.py`, `seal_write.py` or `capture.py seal` in `SKILL.md`, `references/owner.md`, `references/observe.md`, `references/review.md` and `references/aws.md` passes `--profile`, and there are at least 7 of them.
- [x] AC12 — `formats.md` defines `keep_session_prefix` (form, tracked-only rule, session-name reach) and the two seal fields.
- [x] AC13 — `test_harvest_parity.py` holds every node ID the source suite collects at `7ea62be9` (423), and `python3 -m pytest packs/platform-engineering/tests/skills/shared-environment -q` exits 0.
- [x] AC14 — `evals/eval_queries.json` holds a `should_trigger: true` query about keeping a session-name prefix out of redaction.
- [x] AC15 — `pack.toml` and `.claude-plugin/plugin.json` both carry version `1.2.1`, and `tests/roster/test_repo_governance_rename_completeness.py` passes.
- [x] AC16 — `python3 tools/changelog.py validate` exits 0 with a fragment for platform-engineering 1.2.1.
- [x] AC17 — `agentbundle catalogue lint --root . --deep`, `make lint-ruff lint-mypy` and `make precheck` exit 0.

## Follow-ons

- eugenelim: a federated user's `UserId` value (`account:name`, as `sts get-caller-identity` returns it) is not redacted, with or without a kept prefix. Found by the implementation security review; it predates this change and needs its own fix.
- eugenelim: downstream first live capture and per-verb flag list (unchanged from the shared-environment spec).

## Assumptions

none
