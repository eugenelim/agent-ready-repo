# Verification ledger: shared-environment-lookup-step-join

## Owner decisions

- 2026-12-22: the owner approved porting downstream `17db49a2` (one-second join between `lookup-events` steps) into 1.3.2 and merging when CI is green.

## Implementation

- Source: the downstream `aws-lab-environment` skill at `17db49a2` (`session_match.py`, `test_session_accounting.py`).
- Mutation proof: each of these turns `MatchTests::test_steps_one_second_apart_join_and_two_seconds_do_not` red — no slack, a two-second slack, slack at the window start, and any earlier step opening the join.

## Review

- security-reviewer (implementation): no wrong acceptance — a brute-force per-second oracle over 200,000 random step sets found no uncovered window accepted. Two nits, both fixed in `references/aws.md`: the rule now reads "no later than one second after the previous step's end, leaving no whole second unread", and it names an event time with a fraction of a second as evidence that the rule is unsafe. A code refusal for such times would depart from the source and is not made.
