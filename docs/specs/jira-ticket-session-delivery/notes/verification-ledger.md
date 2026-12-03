# Jira delivery verification

The 39 launch, frontier and cross-pack processor checks passed against generic fixtures. The integrated scenario uses the actual plan, claim, receipt and selection helpers with a synthetic Jira transport and a simulated session host. Independent reviewers approved the implementation after field readback, cross-revision replay, confined claim storage and bounded lock contention were corrected.

| Acceptance | Observed result |
| --- | --- |
| AC-0001 | The CLI verified an approved edit against the subsequent issue read and rejected mismatched fields. Reference fields compare the approved identity against enriched responses. |
| AC-0002 | Concurrent claimants received one dispatch permit. A lost reply required lookup. A busy lock returned a retryable refusal without dispatch. |
| AC-0003 | An unknown comment effect retained the pending receipt. A new source revision and confirmation could not post it again. The worker's exit did not close the ticket. |
| AC-0004 | A held or unverified prerequisite kept its dependent blocked. Current acceptance released the dependent while independent work remained available. |

The Codex repo-scope install exposed both helper entry points. The installed launch helper issued a dispatch permit in a temporary checkout, and the frontier helper returned an empty selection for empty input. No live worker or remote issue was used.

Ruff, mypy, catalogue precheck and the site build passed. The rendered site had 45,191 valid internal links across 793 pages. The [automated cluster benchmark](cluster-benchmark.md) covers AC-0005 and AC-0006. It creates four synthetic issues for two owners and verifies the session update with no external service or operator interaction.
