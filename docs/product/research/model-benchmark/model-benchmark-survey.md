# Repeatable model benchmarks for agentic coding: applied survey

> Discipline: applied (practitioner-pattern survey)

Research date: 2026-12-17. This survey grounds the design in
[`docs/architecture/model-benchmark.md`](../../../architecture/model-benchmark.md).
It answers one question: how should this repository build a repeatable benchmark
that runs the same coding tasks across models, agent harnesses, and
instruction-pack arms?

## Bottom line

A credible small benchmark uses four things:

- a pinned, clean workspace per trial
- a hidden mechanical verifier that the agent cannot see
- repeated trials summarised as pass^k with clustered or bootstrap intervals
- an instrument check (a reference solution must pass, and doing nothing must fail) before any scored run

On 20–60 tasks, only large effects resolve. The tool must report that limit
rather than declare winners on small gaps. [synthesis]

## Findings

### F1. The field has converged on one task shape [high]

Harbor, the framework behind Terminal-Bench 2.0, defines each task as a
directory of five parts:

- `instruction.md`
- `task.toml` for timeouts, resources, and network
- an `environment/`
- a reference solution, `solution/solve.sh`
- a verifier, `tests/test.sh`

The verifier is copied in only at grading time and writes a reward.[^harbor-tasks]
SWE-bench and SWE-bench Pro work the same way: a pinned repository state, then
hidden fail-to-pass and pass-to-pass tests.[^swebench][^swepro] Inspect AI uses
a Dataset → Solver → Scorer split with Docker sandboxes.[^inspect] Three
independent groups share the shape.

### F2. Harnesses plug in as named agent adapters [high]

Harbor ships pre-integrated agents for `claude-code`, `codex`, `gemini-cli`,
`cursor-cli`, `copilot-cli`, `opencode` and about 40 others. It selects them
with `-a` for the agent and `-m` for the model.[^harbor-agents] Inspect SWE wraps Claude Code and
Codex CLI.[^inspect] OpenAI recommends `codex exec` for repeatable
non-interactive skill evals.[^openai-skill-evals] This repository's
`agentbundle pack evals` already holds a declarative backend table for
`claude -p` and `codex exec`
(`packages/agentbundle/agentbundle/commands/pack_evals.py:320-333`).

### F3. Infrastructure failures must be separated from agent failures [high]

Harbor sorts each error into retry, grade, and valid-reward flags. Build
failures, out-of-memory errors, and provider rate limits are retried and
excluded from the score. Agent timeouts and context overflows count as real
failures.[^harbor-errors] Inspect has `--retry-on-error`.[^inspect] SWE-bench
leaves no report when the harness crashes.[^swebench] Mixing the two classes
biases a model comparison toward whichever provider was less overloaded that
day. [inference]

### F4. Reliability needs pass^k, not only pass@1 [high]

pass^k is the chance that all k trials succeed. A 75% per-trial rate gives
about 42% pass^3.[^anthropic-demystify][^taubench] Zapier's AutomationBench 1.5
headlines pass^5. It also scores "Mastery", which is pass^5 discounted for tool
calls above a per-task par.[^automationbench] The unbiased per-task estimator
from n trials with c successes is C(c,k)/C(n,k), the mirror of the Codex-paper
pass@k estimator 1 − C(n−c,k)/C(n,k). [inference; formula not seen in a fetched
primary page]

### F5. The task, not the trial, is the unit of analysis [high]

Anthropic's "Adding error bars to evals" makes four points:[^anthropic-errorbars]

- Cluster standard errors on the unit that was randomised. Clustered errors were up to 3× the naive ones.
- Compare models with paired differences on the same questions. Frontier models' per-question scores correlated 0.3–0.7.
- Resample each question several times and average per question.
- Run a power analysis before claiming an effect.

Inspect calls repeated samples "epochs" and ships `pass_at_k` and `pass_k_k`
reducers.[^inspect] This repository's own paired-run record found about 22
repetitions per arm per task were needed to resolve a 5-point text-metric
difference (`docs/specs/cognitive-rule-inlining/notes/measurement-record-paired-run.md:129`).

### F6. Small suites detect only large effects [moderate]

With 40 tasks near a 50% pass rate, the standard error is about 0.079. The 95%
interval is therefore about ±15 points. Pairing two models whose task scores
correlate at 0.5 narrows the detectable gap to roughly 15 points. [inference
from F5's method]

Anthropic recommends 20–50 tasks drawn from real failures as a starting suite.
It notes that early effects are large enough for small samples.[^anthropic-demystify]
Downgrade: the arithmetic is derived, not read from a source.

### F7. Harness choice moves cost far more than accuracy [moderate]

Vals AI's harness benchmark ran 155 coding tasks from 5 benchmarks. It compared
native harnesses (Claude Code, Codex, Antigravity) with Pi and OpenCode. For a
fixed model, accuracy moved by at most about 5 points, inside error bars, while
cost and steps varied more. For example, Claude Opus 5.5 ranged from 58.63% to
63.60%, and GPT-6.2 Sol from 58.29% to 60.62% (page dated 2026-12-09/10).[^vals-harness]

Downgrade: one source, read through search summaries. A secondary write-up
reports a 2–4× cost gap.[^alphasignal] Implication: a benchmark that reports
only accuracy hides the variable most likely to differ between arms. [inference]

### F8. Repository context files raise cost and do not reliably raise success [moderate]

"Evaluating AGENTS.md" (ETH Zurich SRI Lab with LogicStar AI, ICLR 2026) found
that context files raised inference cost by over 20%. The v1 abstract says they
lowered task success. The accepted abstract says they gave no improvement.[^agentsmd]

SkillsBench found curated skills add +16.2 pp on average (+16.4 pp in the
NeurIPS version). Self-generated skills scored about −1.3 pp.[^skillsbench]
The two results are compatible. Packaged domain procedure helps. Generic
repository prose costs tokens for little gain. [synthesis]

Downgrade: both are single studies on public task sets, not on governance-heavy
loops like work-loop.

### F9. Instruction-count limits are real but not linear [low]

IFScale tested up to 500 simultaneous keyword instructions on 20 models. The
best model reached about 68% at 500, and the paper reports three degradation
patterns that vary by model.[^ifscale] A secondary summary places the
earlier-instruction bias peak near 150–200.

Downgrade: indirectness. Keyword-inclusion instructions are not
governance rules. This motivates measuring a pack's effect directly rather than
reasoning from instruction counts. [inference]

### F10. Grader validity is the main threat to a coding benchmark [high]

OpenAI stopped reporting SWE-bench Verified on 2026-02-23. Of 138 problems that
o3 did not reliably solve, 59.4% had flawed tests or descriptions. OpenAI also
found contamination in every frontier model it tested.[^openai-verified]
SWE-bench Pro reruns gold tests to drop flaky ones and has humans review each
fail-to-pass test.[^swepro]

Anthropic flags a 0% pass rate across many trials as the usual sign of a broken
task. It recommends a reference solution that passes the graders.[^anthropic-demystify]
Harbor ships an `oracle` agent that runs `solve.sh` and a `nop` agent that does
nothing.[^harbor-agents]

### F11. LLM judges need calibration and a cross-family judge [moderate]

Anthropic gives four rules for model graders:[^anthropic-demystify]

- calibrate against human experts
- give the judge an "unknown" escape hatch
- use one isolated judge per dimension
- prefer code-based graders where possible

Downgrade: the self-preference and position-bias literature was not retrieved
this session. This repository's graded runs already give the grader only the
output and the assertions, never the case prompt (`docs/specs/github-pr/notes/eval-run.md`).

### F12. Measurement programmes die from apparatus cost [moderate]

This repository's plan-evolution experiments were abandoned on 2026-10-02. Both
measuring arms were "killed by their own apparatus". A case cost about 35
subagent starts and 2.5 million returned tokens. Raw results were never kept in
the repository (`docs/product/research/plan-evolution-experiments/FINDINGS.md`).

The paired-run record found its harness discarded the init event that names the
model, and called this a harness defect
(`docs/specs/cognitive-rule-inlining/notes/measurement-record-paired-run.md:41-44`).
Survivorship bias applies: published benchmark write-ups rarely describe
abandoned efforts.

## Fact-check of the pasted guidance

| Claim | Verdict |
| --- | --- |
| Vals harness benchmark: 155 tasks, 2–5 pt spread, cost more sensitive | Confirmed (F7). Gemini 4 Neon's lower bound reads 53.64%, not 53.0%. |
| Agent Arena: 5.2M sessions, Fable 5.2 at 1432 and $12.06 per task | Partly confirmed. The methodology cites 1.7M+ sessions. Snapshots show Fable 5.2 at 1,449–1,487 and $19–26 per task.[^arena] |
| Vals Index: GPT-6 Luna #20 of 65, 58.45%, $0.42 per test | Confirmed for the 2026-09-22 launch snapshot. The rank is probably stale.[^vals-luna] |
| AutomationBench 1.5: Neon leads at 71% pass^5 | Confirmed. Neon's Mastery falls to about 26%, and the Kaggle listing shows 65%.[^automationbench] |
| SkillsBench: curated skills add +12.66 pp | Contradicted. The paper says +16.2 pp. 84–87 tasks, depending on version (F8). |
| Linear decline past 150–200 instructions | Contradicted on "linear". The patterns vary by model (F9). |
| Ponytail vs bare Codex: +44.5% tokens, wins 3 of 8 | Not found. Available reports point the other way.[^ponytail] |
| "Unprompting" studies; Four Decisions (Authority, Autonomy, Effort, Done) | Not found as a named framework. |
| AGENTS.md studies | Confirmed (F8). |

## Known unknowns

- **Known-unknown:** whether work-loop's governance prose changes pass^k or only cost on this repository's own tasks. Would be closed by: the benchmark this survey motivates.
- **Known-unknown:** Harbor's exact result-file fields for tokens and timing. Would be closed by: reading `docs.harborframework.com` trial-result pages, which returned HTTP 410 through a mirror.
- **Known-unknown:** whether `codex exec --json` reports per-run cost. Would be closed by: a probe run against the pinned Codex CLI version.
- **Known-unknown:** the trial count that balances cost against power for agentic tasks here. Would be closed by: a pilot run's within-task variance share.
- **Unknowable:** whether any public benchmark task was absent from a model's training data. Why not: providers do not disclose training corpora. Private tasks written after a model's cutoff are the only defence.

## Search record

- **Retrieval:** 2026-12-17, four parallel retrievers: harness designs, evaluation statistics, a claim fact-check, and a read-only survey of this repository.
- **Collections:** web search; Harbor, Inspect, and SWE-bench primary docs; arXiv abstracts; vendor blogs and leaderboards; local `docs/`, `tools/`, and `packages/`.
- **Contrary evidence sought:** harness-insensitivity of accuracy (F7), negative effects of context files (F8), and broken-task critiques (F10).
- **Inaccessible:** some Harbor mirror pages (HTTP 410), and the full text of the error-bars paper (summary only).
- **Independence:** vendor leaderboards (Vals, Arena, Zapier) count as one source each. Several numbers were read through search summaries, not the live page.

[^harbor-tasks]: https://docs.harborframework.com/tasks/overview and /tasks/configuration (primary)
[^harbor-agents]: https://docs.harborframework.com/agents/pre-integrated-agents.md (primary)
[^harbor-errors]: https://docs.harborframework.com/jobs/error-classification.md (primary)
[^swebench]: https://www.swebench.com/SWE-bench/guides/evaluation/ (primary); arXiv:2310.06770 (primary)
[^swepro]: https://arxiv.org/html/2509.16941v2 (primary)
[^inspect]: https://inspect.aisi.org.uk/agents.html and /options.html (primary)
[^openai-skill-evals]: https://developers.openai.com/blog/eval-skills (primary, read through a search summary)
[^anthropic-demystify]: https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents (primary)
[^anthropic-errorbars]: https://www.anthropic.com/research/statistical-approach-to-model-evals (primary)
[^taubench]: https://arxiv.org/abs/2406.12045 (primary, abstract)
[^automationbench]: https://zapier.com/blog/introducing-automationbench-1-5/ (primary)
[^vals-harness]: https://www.vals.ai/benchmarks/harness-benchmark (primary, read through a search summary)
[^alphasignal]: https://alphasignal.ai/news/vals-ai-finds-coding-agent-wrappers-drive-a-2-4x-cost-gap (secondary)
[^vals-luna]: https://www.vals.ai/models/openai_gpt-6-luna (primary)
[^arena]: https://arena.ai/leaderboard/agent/code and https://arena.ai/blog/agent-arena-methodology/ (primary)
[^agentsmd]: https://arxiv.org/abs/2602.11988 (primary)
[^skillsbench]: https://arxiv.org/abs/2602.12670 (primary)
[^ifscale]: https://arxiv.org/abs/2507.11538 (primary)
[^openai-verified]: https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/ (primary)
[^ponytail]: https://upstash.com/blog/ponytail-claude-code-benchmark.md (secondary)
