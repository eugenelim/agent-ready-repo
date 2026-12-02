# PR writing

Write for a reviewer who has not seen the conversation. Read the complete diff
against the actual base and all included commits; do not summarize only the
latest commit or repeat an outdated body.

Follow the repository's template, title convention, and required disclosures.
Use the smallest structure that conveys:

- What behavior changes and who or what it affects.
- Why the change is needed; include a non-obvious trade-off when useful.
- What verification actually ran on which revision, its result, and material
  gaps. Distinguish local results, hosted checks, and pending work.
- Scope exclusions the repository requires or that explain a consequential choice.

Use a concrete title, such as `fix(cache): expire entries after token rotation`,
instead of `Improve robustness`. A small change can use one paragraph. Add
headings, a before/after example, screenshot, or review order only when useful.
Never invent evidence, benchmarks, issue numbers, or screenshots. Closing
keywords belong only on the PR that completes the issue; otherwise link it.

Delete praise, vague benefits, agent/process narration, repeated summaries,
exhaustive file lists, empty headings, and unchecked boilerplate. Avoid canned
openers and claims such as “seamless”, “comprehensive”, or “production-ready”
without concrete support. Do not remove required AI attribution to make prose
look human. Keep secrets and private session details out of public text.

For a dependent PR, explain its own change and identify the prerequisite and
comparison base. Do not attribute ancestor changes to this layer.

After a material scope change in Iterate, prepare a replacement title/body from
the final full diff. Include that exact edit in the approved plan. Preserve
human-authored context still relevant to the change. A typo-only follow-up does
not require description churn. Use an outside-worktree body file and explicit
repository/PR arguments; read back the updated text before reporting success.
