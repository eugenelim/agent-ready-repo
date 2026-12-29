# Plan: Shared environment seal subject scan

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (version bump, pack tests); the shared-environment plan's conformance constraints (Python 3.9, ruff clean).

## Approach

Port the source change into `redaction_scan.py` as a `_scan_text` helper that also passes the kept session prefix through, so the 1.2.1 `--profile` behavior is unchanged.

## Design (LLD)

- **Why rename rather than drop.** The skip rewrites the one `"subject": "<name>"` pair to `"subject_file"` before scanning, so the rest of `SEAL.json` is scanned as before and only that value escapes the name rule.
- **Why a tool-made name.** Seal subjects are the tools' own files (`journal`, `decisions`, record files); a name like `pat.smith` keeps the rule even when such a file exists.

## Tasks

### T1 — Port and release

- **Spec mapping:** AC1–AC7.
- **Verification mode:** Behavior pin (the source's test at `39875973`).
- **Depends on:** none
- **Tests:** the ported `test_owner_tools.py::ScanCliTests::test_a_seals_own_subject_key_is_not_a_person_name`; parity list at 424; version pins and gates.
- **Done when:** Tests and gates pass.

## Changelog

- Owner approved porting downstream PR #1393 into 1.2.2.
