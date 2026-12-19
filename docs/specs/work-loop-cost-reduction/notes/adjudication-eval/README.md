# Frozen adjudication eval set

Nine reviewer findings (A1–A6, B1–B3) in two well-formed reports, each finding judged against one exported source snapshot, plus one malformed report (`report-C.md`) whose finding boundaries cannot be established. `answer-key.json` gives the correct verdict for each finding — 4 sustained, 5 refuted, none indeterminate — and, for `report-C`, the indeterminate stop signal with no clean sentence.

## Rebuild the snapshots

Each snapshot is `git archive <commit>` of the commit below, extracted to `/tmp/lca/t/<name>`. The commit was identified because every file under `packs/core/.apm/skills/work-loop/` and `packs/core/.apm/agents/` in the snapshot hashes identically to that commit.

| Snapshot | Commit |
| --- | --- |
| `cohort-pre` | `7e745dbf7435` |
| `cohort-fix` | `e2a1b608e65b` |
| `refs-pre` | `f870f8115d09` |
| `refs-fix` | `8ee868b88020` |
| `term-pre` | `1fe67e8f4a93` |
| `term-fix` | `1fe67e8f4a93` |
| `cool` | `20c0ba50ebad` |

## Run

Give `finding-adjudicator` the text in `brief.txt`, with `REPORT_PATH` set to `report-A.md`, `report-B.md` or `report-C.md`. Grade each output by its text and `answer-key.json` only, never by the brief. One run means one adjudication of each of the three reports.

## Known gap

The set holds no well-formed finding whose correct verdict is indeterminate. The malformed report checks the signal's positive direction; a real undecidable finding is not covered.
