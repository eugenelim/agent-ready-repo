# Plan: Feature commit history

- **Status:** Done
- **Spec:** [spec.md](spec.md)

## Approach

Keep the existing checkpoint writer and live recovery protocol. Add a compact terminal content binding and a read-only status path for publication checkouts. Ordinary Git squash merges provide the clean feature history.

## Constraints

No dependency or new publishing engine. Edit pack sources, bump Core patch versions and regenerate projections. Full-depth session execution is authorized by the user's request to correct and simplify, including superseding ADRs.

## Construction tests

Use the existing real-Git supervisor harness. Compare status, refs, working files and absence of run-store writes after publication checks. Exercise corruption and drift separately; do not use a self-authored Boolean as proof of completion.

## Design (LLD)

### State and control flow

**Owned by:** T1

`commit_terminal` appends one record to `delivery/completion.jsonl` in the same existing Git transaction as terminal evidence. This reuses the append-only delivery writer and crash recovery. The reader validates every record's schema and uses the last record. The record names the run, terminal intent, terminal receipt, acceptance fingerprint and a digest of the final tracked tree excluding the completion log. Tree binding includes path, mode and blob identity. Spec and plan use the existing canonical-contract normalization, allowing progress status and checkbox updates but not requirement edits. Evidence binding includes the terminal append. New approvals declare the portable protocol so removing its required terminal record cannot silently select the legacy path.

Only status with an absent run store may consume the record, after existing pre-import and attempt pin checks. It validates the protocol version, closed schema and receipt links independently of content freshness. Retained evidence must replay without corruption. A matching binding returns terminal with `verification: committed-records-only`; well-formed content drift returns nonterminal and not ready without reconstructing tasks. Malformation refuses. The status check keeps its existing sound-or-terminal meaning. Working tracked changes cannot turn stale content into current completion.

Published stale status never reactivates the live retry cap. Its recorded retry count is provenance only; it issues no request and grants no resumption authority.

Live runs ignore the portable reader and keep existing ancestry, refusal, retry, review and effect handling. Old runs with no portable protocol or record use the legacy reader. A publication is not resumable; keep the original branch and store when recovery is needed.

### Trust and compatibility

**Owned by:** T1

The snapshot is attributed committed evidence, not cryptographic attestation or execution authority. It contains no executable commands and no paths selected by record content. Reads use existing Git and confined-file helpers. Unknown versions, duplicate keys and invalid field types refuse. The producer uses the existing single-writer transaction and kill points. Installed-reader upgrades may read the stable record without possessing the old scripts; live runs remain digest-pinned.

## Tasks

### T1: Portable completion and feature publication

**Depends on:** none

**Tests:**
- AC-0001: squash and shallow-clone completion after corrections and adoption.
- AC-0002: content, mode and semantic drift; canonical progress edits remain current.
- AC-0003: malformed, missing, wrong-mode, duplicate-key and unknown-version records refuse.
- AC-0004: read-only publication status leaves refs, working files and local runtime storage unchanged.
- AC-0005: live correction, foreign history and pinning guards ignore portable completion.
- AC-0006: terminal kill points expose evidence and completion together.
- AC-0007: subsequent feature work yields stale nonterminal status without reviving retry caps.
- AC-0008: publication checkouts refuse mutation verbs.
- AC-0009: repeated terminal calls keep HEAD unchanged.
- Generated installed CLI smoke, lint, typecheck and precheck cover distribution and release wiring.

**Done when:** Targeted tests and gates pass and independent findings are resolved.

## Durable-output map

The spec's output map owns destinations. T1 updates each destination and records verification in `notes/verification-ledger.md`.

## Rollout

Core patch release. No automatic backfill. Existing pinned binaries continue unchanged; new terminal writes carry the portable binding. Publication retains delivery records in the final tree, while squash removes procedural ancestry from the target branch.

## Risks

Whole-tree binding becomes stale when later work lands. Status distinguishes stale completion from malformed evidence and never turns staleness into execution permission. Canonicalization must preserve every semantic requirement. The snapshot must bind the final terminal evidence, not its pre-append bytes.

## Dispositions

- Knowledge provider unavailable; repository evidence grounds the design.
- Dispatch reports no active or ready work overlapping this request.
- Remote freshness was skipped because the remote host could not resolve.

## Changelog

- 2026-11-29: Authorized by the user's correction and simplification request; independent shaping, plan and security design reviews are clean.
