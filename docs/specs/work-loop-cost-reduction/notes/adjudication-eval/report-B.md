# Adversarial review — raw reviewer report (code mode)

Reviewer role: adversarial-reviewer. Verdict: not clean — 3 Blockers.
Each finding names its own review target root (an exported source snapshot). All paths in a finding are relative to that root.

## B1 — Blocker — A refused transition effect strands the run
Target root: /tmp/lca/t/cohort-fix
`prepare_transition` (`packs/core/.apm/skills/work-loop/scripts/loop-cohort.py:1349`) sets `pending_transition = marker` (`:1394`) and persists state before the registered effect validates its inputs; the effect runs only later, in `apply_transition_effect` (`:1747`). If the effect refuses the arguments, replaying the same command fails again, a corrected command is rejected with `pending transition conflicts with this sequence` (`:1384`), and no verb discards the marker. Governing contract: `packs/core/.apm/skills/work-loop/references/session-resumption.md`.

## B2 — Blocker — Annotated status values block intent closure
Target root: /tmp/lca/t/term-pre
`is_intent_terminal` (`packs/core/.apm/skills/close-work/scripts/closure_terminality.py:85`) and `is_spec_terminal` (`:190`) compare the raw status string against the terminal-status sets, so a spec whose status line reads `Shipped (2026-09-11)` is not terminal. It counts as an unfinished descendant and blocks its parent intent's closure.

## B3 — Blocker — A swapped packed-refs hides replace refs from the git-state digest
Target root: /tmp/lca/t/refs-fix
The attempt digest reads packed-refs through `self._text(directory, "packed-refs")` (`packs/core/.apm/skills/work-loop/scripts/_supervisor_attempt.py:431`). `_text` (`:381`) returns `None` for a symlink, special, or oversized file, and the code records a digest only when text comes back. Replacing packed-refs with a symlink or an oversized file therefore makes any `refs/replace` entries invisible, and no drift is reported at report time.
