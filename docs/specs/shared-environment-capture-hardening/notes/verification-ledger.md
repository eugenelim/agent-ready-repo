# Verification ledger: shared-environment-capture-hardening

## Owner decisions

- 2026-12-23: the owner approved building the generic redaction changes into the pack, with test cases supplied as placeholders by the downstream adopter, and the port of the downstream tests at `09ac6908`.

## Implementation

- Source tests: the downstream `aws-lab-environment` test suite at `09ac6908` (`test_capture_hardening.py`).
- Mutation proof: each change turns a test red — the typed wrapper removed; the `LastModifiedUser` rule removed; `AWS::STS::AssumedRole` removed from either key order; either encoded ARN rule removed; an unencoded `/` refused; `UserId` removed from the principal rule; the `AssumedRole` keep branch or the encoded-session keep removed; the email rule removed; the final scan-and-raise in `redact_text` removed.
- Linear cost: a 2 MB hostile input for each new rule scans in under 1 s. The existing `AWS::` type-span cost (about 18 s on 2 MB of repeated `ResourceName` and type pairs) is unchanged from main.

## Review

- Independent security review: pending at PR open.
