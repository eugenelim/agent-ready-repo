# Verification ledger: shared-environment-capture-hardening

## Owner decisions

- 2026-12-23: the owner approved building the generic redaction changes into the pack, with test cases supplied as placeholders by the downstream adopter, and the port of the downstream tests at `09ac6908`.

## Implementation

- Source tests: the downstream `aws-lab-environment` test suite at `09ac6908` (`test_capture_hardening.py`).
- Mutation proof: each change turns a test red — the typed wrapper removed; the `LastModifiedUser` rule removed; `AWS::STS::AssumedRole` removed from either key order; either encoded ARN rule removed; an unencoded `/` refused; `UserId` removed from the principal rule; the `AssumedRole` keep branch or the encoded-session keep removed; the email rule removed; the final scan-and-raise in `redact_text` removed.
- Linear cost: a 2 MB hostile input for each new rule scans in under 1 s. The existing `AWS::` type-span cost (about 18 s on 2 MB of repeated `ResourceName` and type pairs) is unchanged from main.

## Review

- security-reviewer (implementation), three findings, all fixed:
  - Blocker: the typed wrapper allowed at most 16 quote or whitespace characters, so a typed secret the AWS CLI prints at indent 4, nested in a map attribute or a `query` `Items` list, was neither flagged nor redacted. The wrapper now takes any whitespace run, newlines included, between fixed characters. Tests cover CLI-printed `get-item`, `query` and `batch-get-item` output through `scan_text`, `redact_text` and a capture run with the run-folder check, plus a 4096-space indent; 2 MB inputs of long whitespace runs scan in under 0.5 s.
  - The `AWS::STS::AssumedRole` keep looked for `assumedrole` anywhere in the match, so a user named `keep-assumedrole-alice` was kept. The keep now reads the captured `ResourceType` value only; tests cover IAM and federated user resources with such a name in both key orders.
  - The encoded ARN rules stopped at an escape outside `+=,@` (such as `%2E`), leaving the rest of the name, and a kept prefix could keep the part before it. An escape that decodes to any name character now stays inside the name, any other escape ends the ARN, and a name holding an escape is never kept.
- Mutation proof for the fixes: restoring the 16-character wrapper, the substring keep or the old escape set each turns a test red, and so does taking an encoded quote as a name character.
- Not checked: whether a real `AWS::STS::AssumedRole` `ResourceName` is a bare session name or an ARN. Either form is redacted (an ARN whole), so it fails closed.
