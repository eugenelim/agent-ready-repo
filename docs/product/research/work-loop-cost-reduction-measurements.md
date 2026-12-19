# Work-loop cost reduction — measurements

**Bottom line:** On one frozen full-depth task, the new `work-loop` (core 5.0.16) finished with 27% fewer input tokens, 43% fewer tool calls, 36% lower cost and 57% less wall time than the baseline (core at `c641b413f`), and both after runs passed the hidden tests. The skill body a session loads shrank by 71%. The samples are small: 1 valid full-depth baseline run against 2 after runs, so treat each percentage as indicative, not as a stable effect size.

## Method

- **Baseline:** core at commit `c641b413f`, measured on 2026-12-18.
- **After:** core 5.0.16 from the final branch working tree, measured on 2026-12-18, before the `session-handoff` skill joined core. Its `references/session-loop.md` was 41 words longer than the shipped one (1,417 against 1,376); the static table below counts the shipped tree.
- **Task:** `t2-priority-full`, a private copy of the benchmark starter task `t2-priority`. It adds a validated `priority` field to a small to-do package, including loading files saved before the change. Its instruction asks for the work loop at full depth, with spec and plan approval granted once their reviews are clean.
- **Harness:** the repository's model-benchmark harness, `tools/model_benchmark/bench.py`, with Claude Code 2.1.345, `claude-opus-5-5`, a benchmark-owned home, 2 trials per side, a 2,400-second timeout and a $15 budget per trial.
- **Static sizes:** a word count of each route's files after the skill frontmatter. Words convert to tokens at about 1.33 tokens per word.

Commands, run from the checkout that holds the harness, with one matrix per side:

```bash
python3 tools/model_benchmark/bench.py prepare-arms <matrix>
python3 tools/model_benchmark/bench.py run <matrix> --run-dir .context/model-bench/runs/<label>
python3 tools/model_benchmark/bench.py report .context/model-bench/runs/<label>
```

The two matrices differ only in the arm: the baseline arm pins `ref` to the baseline commit, and the after arm installs core from the branch working tree.

**Supervised route.** A supervised run cannot start headless, because `start` needs the spec and plan approvers' own answers. No supervised run on core 5.0.16 exists yet, so this note measures the session route only. The supervised call savings below are estimates from recorded sessions, not measurements.

## Static size

| Route | Baseline words | After words | Change |
| --- | ---: | ---: | ---: |
| Skill body (`SKILL.md`) | 11,968 | 3,492 | −71% |
| Session route (skill body and `references/session-loop.md`) | 13,004 | 4,868 | −63% |
| Supervised route (adds `references/supervisor.md` and `references/supervisor-mode.md`) | 25,568 | 17,854 | −30% |
| Three reviewer definitions | 13,387 | 13,476 | +1% |

In every run the agent loaded the skill on its first or second turn, and the skill stayed resident for the rest of the run. At baseline that was about 15,900 skill-body tokens for 92 turns, about 1.46M token-turns. After, it was about 4,600 tokens for 76 and 82 turns, about 0.35M and 0.38M token-turns.

## Controlled runs

The baseline's second trial is excluded from the comparison. It ended its headless turn after dispatching the pre-execution reviews ("Both pre-execution reviews are running; implementation waits on their results."), implemented nothing, ran no full-depth review and failed the hidden tests. Its figures: 23 turns, 40 tool calls, 1 review round, 2.13M input tokens, $2.07, 3 min 54 s.

| Metric | Baseline trial 1 | After trial 1 | After trial 2 | After mean | Change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hidden tests | pass | pass | pass | — | — |
| Full-depth review ran | yes | yes | yes | — | — |
| Wall time | 27 min 6 s | 10 min 20 s | 12 min 51 s | 11 min 35 s | −57% |
| Cost | $11.55 | $6.76 | $8.02 | $7.39 | −36% |
| Assistant turns | 92 | 76 | 82 | 79 | −14% |
| Tool calls | 318 | 163 | 197 | 180 | −43% |
| Tool calls per turn | 3.46 | 2.14 | 2.40 | 2.27 | −34% |
| Turns with 2 or more calls | 41% | 25% | 20% | 22% | −19 points |
| Review rounds | 14 | 4 | 8 | 6 | −57% |
| Input tokens, all roles | 15.93M | 11.20M | 11.91M | 11.56M | −27% |
| Input tokens, main thread | 13.02M | 9.69M | 9.34M | 9.52M | −27% |
| Adjudicator stop-signal hits | 4 | 0 | 0 | 0 | — |

Input tokens include cache writes and cache reads.

### Tokens by role

| Role | Baseline share | After trial 1 share | After trial 2 share |
| --- | ---: | ---: | ---: |
| Main thread | 81.8% | 86.5% | 78.4% |
| `adversarial-reviewer` | 10.7% | 8.1% | 11.3% |
| `finding-adjudicator` | 3.8% | 0% | 0% |
| `shaping-reviewer` | 3.3% | 3.0% | 2.7% |
| `quality-engineer` | 0.5% | 2.4% | 7.6% |

Reviewers and the adjudicator together took 2.90M tokens at baseline, and 1.51M and 2.57M after.

### Reviewer input per dispatch

Each value is one dispatch, in dispatch order, in thousands of input tokens. Each streamed message is counted once, so each role's dispatches sum to its role total above.

| Role | Baseline | After trial 1 | After trial 2 |
| --- | --- | --- | --- |
| `adversarial-reviewer` | 155, 263, 89, 316, 164, 152, 325, 235 | 161, 167, 122, 171, 172, 115 | 152, 439, 125, 359, 133, 141 |
| `quality-engineer` | 82 | 94, 122, 51 | 170, 182, 159, 100, 113, 90, 90 |
| `shaping-reviewer` | 30, 95, 93, 144, 91, 69 | 158, 102, 74 | 72, 148, 98 |
| `finding-adjudicator` | 82, 52, 83, 58, 117, 56, 152 | none | none |

- An `adversarial-reviewer` dispatch had a median of 199k input tokens at baseline (8 dispatches) and 156k after (12 dispatches across both runs).
- Later dispatches were not reliably cheaper than the first. The adversarial reviewer's first dispatch against the mean of its later ones was 155k against 221k at baseline, 161k against 149k in after trial 1, and 152k against 239k in after trial 2.
- The session route has no delta-scoped re-review; `delta_base` applies to supervised runs only, so this task does not measure it.
- The run-level saving came from fewer review rounds and fewer dispatches (22 at baseline, 12 and 16 after).

## What explains the difference

- **No adjudicator dispatches after the change.** The session route sends only disputed findings to `finding-adjudicator`; that rule is the same on both sides. The baseline agent adjudicated every finding because the old skill body it loaded still carried the supervised review procedure inline. With that procedure moved to a reference that supervised and light-mode runs load, the after agents followed the session route as written and fixed accepted findings directly.
- **Fewer, smaller main-thread turns.** The main thread made 92 turns at baseline and 76 and 82 after, each carrying about 11,300 fewer skill-body tokens.
- **Fewer review rounds.** 14 rounds at baseline against 4 and 8 after.

## Supervised call savings (estimate)

From 16 recorded supervised sessions dated 2026-11-25 to 2026-12-10, counted from tool calls only:

- `report --next` saves one call per admitted report that a `next` follows: a median of 8 calls per session.
- `execute-gates --report` saves one call per passed `implement-task` gate run: at most 5 calls per median session.
- Together that is up to 13 of a median 27 supervisor calls (48%), or 5.5% of a median 237 tool calls per session.

## Limits

- One valid baseline run and two after runs. Run-to-run spread on the after side alone was 6% in tokens and 19% in cost.
- One task, one model and one harness. The task is small, so delta-scoped later rounds have little to save.
- The supervised route is not measured; its savings are estimates.
