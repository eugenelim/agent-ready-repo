# Verification ledger: shared-environment-session-suffix

## Owner decisions

- 2026-12-22: the owner approved porting downstream `52306c41` (session-ID suffix 17 to 64) into 1.3.1, with this skill's wider redaction shapes on the same range, and merging when CI is green.

## Implementation

- Source: the downstream `aws-lab-environment` skill at `52306c41` (`envlib.py`, `session_log.py`, `session_match.py`, `formats.md`, `test_session_accounting.py`).
- Mutation proof: each of these turns a test red — the redaction bound back to 17 or up to 65, the ledger input bound back to 17 or up to 99, the ledger row bound widened to 16–99, the matcher bound back to 17.

## Review

- security-reviewer (implementation): one nit, fixed by documenting the limit in `formats.md` — an operator-pasted ID cut short before its AWS suffix splits at the last hyphen and would store the end of the name. No wrong split on a full ID, no weaker redaction, linear cost on 2 MB hostile input, and no forged joins.
