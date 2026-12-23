# Spec: Shared environment capture hardening

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** shared-environment-session-accounting
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

Capture and redaction take a credential wrapped as a DynamoDB typed attribute, and the person and session names that real AWS read output carries in a `LastModifiedUser`, a `get-caller-identity` `UserId`, a URL-encoded policy ARN and an `AWS::STS::AssumedRole` resource. Role ARNs, the session issuer's role name, source identity and `keep_session_prefix` sessions stay, and no 4-character run of a redacted value reaches any file of a capture run folder.

## What Changes

- Credential rules accept the `{"S": "..."}` wrapper; new name rules for `LastModifiedUser`, `UserId` and percent-encoded ARNs; `USER_RESOURCE` covers `AWS::STS::AssumedRole` — `scripts/envlib.py`.
- The redaction lists in `references/aws.md` and `formats.md`, and the IP-only rule for the listed-values file.
- The downstream source's run-folder and unclearable-text tests at `09ac6908`, new shape tests, and the parity list.
- Pack version 1.3.3 and a changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Operations | What capture redacts and keeps | `references/aws.md` § `Capture redacts in memory`; `formats.md` § `Kept session prefix` | platform-engineering pack | AC2, AC3 | Each new shape is named once per surface |
| Release history | A patch release | `docs/product/changelog.d/`; `pack.toml`, `plugin.json` at 1.3.3 | platform-engineering pack | AC6 | Fragment names 1.3.3 |

## Agent Rules

### Always do

- Keep every redaction in memory, before any write, and keep each rule linear in its input.

### Ask first

- Any rule that keeps a value the profile does not name, or redacts a role ARN.

### Never do

- Put a real name, account, hostname or credential in a fixture: placeholders only.

## Testing Strategy

- Typed credentials: Behavior pin — scan and redact at the flat lengths, spaced and escaped forms, and a capture run.
- Person names: Behavior pin — each real shape through `redact_text`, `scan_text` and a capture run, with the run-folder check and the kept values.
- Downstream tests: the source's tests at `09ac6908`, ported; parity list.
- Release wiring: goal-based — changelog validator, roster version pin, lint gates.

## Acceptance Criteria

- [x] AC1 — A secret access key or session token in a DynamoDB typed attribute, plain, spaced, at any JSON indent (including AWS CLI output nested in a map attribute or an `Items` list) or escaped inside a JSON string, is flagged and redacted at the flat lengths (an 8-character secret is flagged, 7 is not; a 16-character keyed token is flagged, 15 is not), other typed attributes are unchanged, and a captured `get-item`, `query` or `batch-get-item` reply leaves no 4-character run of either value in the run folder; `TypedSecretTests`, `CaptureShapeTests::test_a_typed_secret_never_reaches_the_run_folder` and `CaptureShapeTests::test_a_cli_printed_typed_secret_never_reaches_the_run_folder` pass.
- [x] AC2 — A CloudTrail event (both `ResourceType` and `ResourceName` key orders), a `get-caller-identity` reply, trust policies plain and URL-encoded (with `/` encoded or not), a VPC endpoint policy string, an inline policy with a user ARN in `Resource` and in a `Condition`, `LastModifiedUser` as a user ARN, a session ARN and a plain name, and an event selector lose every person name, each name holding the IAM name characters `. _ + = , @ -` and one email-shaped, and plain names in both `ResourceName` key orders and a federated `UserId`, with no 4-character run of it left in `redact_text` output or a capture run folder (overlapping matches are redacted as one span, so a name continuing past an email's domain loses its tail; in a comma-joined ARN list, plain or URL-encoded, each ARN's name is redacted on its own), while `scan_text` flags each raw input; `PersonShapeTests` and `CaptureShapeTests::test_no_name_of_a_real_shape_reaches_the_run_folder` pass.
- [x] AC3 — Role ARNs, the session issuer's role name, `sourceIdentity`, and `keep_session_prefix` sessions in a role `UserId`, an `AWS::STS::AssumedRole` resource and an encoded session ARN stay; a federated `account:name` `UserId`, a plain `LastModifiedUser`, an IAM or federated user resource (also one whose name spells `assumedrole`) and an encoded name holding an escape are redacted whatever their prefix; an encoded name keeps every escape of a name character inside it; `PersonShapeTests::test_a_session_resource_keeps_a_prefixed_session_and_redacts_a_user_resource` passes.
- [x] AC4 — The source's `InMemoryRedactionTests::test_credentials_never_reach_the_run_folder_and_the_seal_needs_no_waiver`, `test_text_redaction_cannot_clear_is_refused_and_stops_the_run_without_a_faked_raise` and `ScanGapTests::test_private_key_header_and_short_secrets` at `09ac6908` pass, and `test_harvest_parity.py` holds every source skill test ID at `09ac6908` (470).
- [x] AC5 — `references/aws.md` names the new redacted shapes and states that the listed-values file takes IP addresses only; `formats.md` names the new kept session positions.
- [x] AC6 — `pack.toml` and `.claude-plugin/plugin.json` carry version `1.3.3`, the roster pin passes, `python3 tools/changelog.py validate`, `make lint-ruff lint-mypy` and `make precheck` exit 0.

## Follow-ons

- eugenelim: the quadratic type-span cost in the scan, unchanged by this work apart from about 10% from the comma rule: any text dense in `arn:...::` prefixes or `AWS::` types triggers it, not only `ResourceName` and `AWS::` type pairs. Measured with `scan_text`: 4,000 comma-joined session ARNs (263 KB) take 7.6 s, 8,000 (527 KB) 29 s and 20,000 (1.3 MB) 155 s; 4,000 plain role ARNs take 6.2 s; repeated `ResourceName` and `AWS::` type pairs take about 17 s at 366 KB and do not finish within 10 minutes at 2 MB. The per-call timeout bounds only the AWS CLI subprocess, and no timeout bounds the redaction that follows; `redact_text` scans the text two to four times, so a dense listing stalls capture for at least about twice the figures above.
- eugenelim: an email-shaped name in a plain session or user ARN is redacted from the account colon onward (or from 64 characters before the `@` when the role name or path is longer), as one span with the name: a run writes `arn:aws:sts::111111111111:<redacted-email>`, losing the session's role name or the user's `user/` and path, plus any name characters glued after the domain (`...test@AWS::IAM::User` becomes `...:<redacted-email>::IAM::User`). This over-redacts; no part of the name survives.
- eugenelim: free-text names in tags and descriptions — the per-read field-withholding setting in 1.4.0.

## Assumptions

- Technical: a `get-caller-identity` `UserId` for a role session is `AROA` plus 17 letters or digits, a colon and the session name. A placeholder such as `AROAEXAMPLE:name` is not that shape and is redacted as a federated `account:name` value, so it is never kept. If a real role ID had another length, its prefixed session would be redacted rather than kept, which fails closed.
