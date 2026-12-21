# Verification ledger: shared-environment-seal-subject-scan

## Owner decisions

- 2026-12-21: the owner approved porting downstream PR #1393 (`39875973`) into 1.2.2 and merging when CI is green.

## Implementation

- Source change: the downstream `aws-lab-environment` skill files at `39875973` (`redaction_scan.py`, `aws.md`, one test). The other downstream commit since `7ea62be9` (`cdefedfc`) adds only repository tooling outside the skill, with 59 test IDs not ported.
- Suite: 455 passed, 111 subtests (pytest); macOS `/usr/bin/python3` 3.9.6 unittest: 455 run, only `test_harvest_parity` errors (it needs pytest).
- Gates: ruff, `make lint-ruff lint-mypy`, `make precheck` (bandit), deep catalogue lint, changelog validate, roster version pin, spec-status lint — all exit 0.
- Mutation proof: removing the file-beside check or the `SEAL.json` self-name check turns the ported test red.

## Review

- security-reviewer (implementation): Clean. It probed duplicate and decoy `subject` keys, a nested `subject`, escapes, a directory named like the subject, and neighbouring name fields; all failed closed. Noted, within the accepted rule: a person-shaped name with a record extension (`alice.smith.txt`) passes, as file names are not scanned by design, and in single-file mode the beside check follows a link without reading it.
