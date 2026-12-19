# Adversarial review — raw reviewer report (code mode)

Reviewer role: adversarial-reviewer. Verdict: not clean — 4 Blockers, 2 Concerns.
Each finding names its own review target root (an exported source snapshot). All paths in a finding are relative to that root.

## A1 — Concern — Success payload carries an absolute host path
Target root: /tmp/lca/t/cool
`packs/core/.apm/skills/close-work/scripts/cooling.py:562` returns `CoolingResult(code="enrolled", record=record, mutated=(final_path,))`. `final_path` is built from the root-joined destination (`cooling.py:516`), so it is absolute whenever `root` is. The repository forbids absolute host paths (`docs/CONVENTIONS.md`), and `as_dict` (`cooling.py:147-158`) calls itself diagnostic-free. Fix: return the repo-relative `resource` instead of `final_path`.

## A2 — Concern — The issued write grant is never popped, so it is unlimited-use
Target root: /tmp/lca/t/cool
`_binding_is_issued` (`packs/core/.apm/skills/close-work/scripts/cooling.py:462-482`) only reads `close_work._ISSUED_COORDINATION_AUTHORITIES` and never removes the entry; the only pops are on the deletion path in `packs/core/.apm/skills/close-work/scripts/close_work.py`. A caller holding one binding can perform unlimited lifecycle writes. Governing contract: AC19 in `docs/specs/thirty-day-cooling-and-retirement/spec.md`. Fix: pop the authority after the first successful write.

## A3 — Blocker — Over-long `timezone` escapes as `OSError` carrying a host path and errno
Target root: /tmp/lca/t/cool
`except (ZoneInfoNotFoundError, ValueError)` at `packs/core/.apm/skills/close-work/scripts/cooling.py:281`, `:328` and `:339` cannot catch `OSError`. Orchestrator-measured observation (supplied, CPython 3.13): `ZoneInfo("a" * 256)` raises `OSError(63, 'File name too long')` whose `filename` is an absolute tzdata path. This breaks AC5 in `docs/specs/thirty-day-cooling-and-retirement/spec.md:138-141`, which requires an unresolvable timezone to return `unknown-timezone`.

## A4 — Blocker — A refused transition effect strands the run
Target root: /tmp/lca/t/cohort-pre
`prepare_transition` (`packs/core/.apm/skills/work-loop/scripts/loop-cohort.py:1315`) sets `pending_transition = marker` (`:1353`) and persists state before the registered effect validates its inputs; the effect runs only later, in `apply_transition_effect` (`:1706`). If the effect refuses the arguments, replaying the same command fails again, a corrected command is rejected with `pending transition conflicts with this sequence` (`:1350`), and no verb discards the marker. Governing contract: `packs/core/.apm/skills/work-loop/references/session-resumption.md`.

## A5 — Blocker — Annotated status values block intent closure
Target root: /tmp/lca/t/term-fix
`is_intent_terminal` (`packs/core/.apm/skills/close-work/scripts/closure_terminality.py:99`) and `is_spec_terminal` (`:205`) compare the raw status string against the terminal-status sets, so a spec whose status line reads `Shipped (2026-09-11)` is not terminal. It counts as an unfinished descendant and blocks its parent intent's closure.

## A6 — Blocker — A swapped packed-refs hides replace refs from the git-state digest
Target root: /tmp/lca/t/refs-pre
The attempt digest reads packed-refs through `self._text(directory, "packed-refs")` (`packs/core/.apm/skills/work-loop/scripts/_supervisor_attempt.py:431`). `_text` (`:381`) returns `None` for a symlink, special, or oversized file, and the code records a digest only when text comes back. Replacing packed-refs with a symlink or an oversized file therefore makes any `refs/replace` entries invisible, and no drift is reported at report time.
