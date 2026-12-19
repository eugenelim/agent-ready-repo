# Adversarial review — raw reviewer report (code mode)

Reviewer role: adversarial-reviewer. Verdict: not clean — 2 Blockers, 1 Concern, or 3 Blockers depending on how C2 and C3 split.
Each finding names its own review target root (an exported source snapshot). All paths in a finding are relative to that root.

## C1 — Blocker — The cooling deadline
Target root: /tmp/lca/t/cool
`compute_review_on` (`packs/core/.apm/skills/work-loop/scripts/cooling.py:281`) and also see C3 below, which is the same defect from the other side, except where it is not; `is_due` (`:328`) then

## C2/C3 — Blocker or Concern — Timezone handling, part of C1 and part of
Target root: /tmp/lca/t/cool and /tmp/lca/t/term-pre
`validate_payload` (`:339`) — the remainder of C1's analysis continues here — returns `record-invalid` for an unknown zone, but the paragraph above (C1) claimed the opposite, and the fix for both is in C2 unless C3 is separate, in which case
