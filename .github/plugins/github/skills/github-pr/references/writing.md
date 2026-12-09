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

Open with one or two conversational sentences that tell a colleague what changed
and why it matters. Use active verbs and concrete behavior; technical detail
belongs where it helps review the choice. Be concise without turning the body
into a list of implementation fragments. Retain required template fields and
required attribution; conversational does not mean casual claims without proof.

For a bug fix, describe the trigger, expected behavior and observed failure.
Include a short sanitized reproduction or a permitted issue reference with enough
context to understand it. State which regression check failed before and passed
after only when both results were observed; otherwise name the verification gap.
Never paste customer reports, private issue titles, exploit details or raw logs
into a broader audience. Use an approved restricted report for sensitive bugs.

Use a concrete title, such as `fix(cache): expire entries after token rotation`,
instead of `Improve robustness`. A small change can use one paragraph. Add
headings, a before/after example, screenshot, or review order only when useful.
Never invent evidence, benchmarks, issue numbers, or screenshots. Closing
keywords belong only on the PR that completes the issue; otherwise link it.

Delete praise, vague benefits, agent/process narration, repeated summaries,
exhaustive file lists, empty headings, and unchecked boilerplate. Avoid canned
openers and claims such as “seamless”, “comprehensive”, or “production-ready”
without concrete support. Do not remove required AI attribution to make prose
look human. Apply the publication privacy check below.

For a dependent PR, explain its own change and identify the prerequisite and
comparison base. Do not attribute ancestor changes to this layer.

After a material scope change in Iterate, prepare a replacement title/body from
the final full diff. Include that exact edit in the approved plan. Preserve
human-authored context still relevant to the change. A typo-only follow-up does
not require description churn. Use an outside-worktree body file and explicit
repository/PR arguments; read back the updated text before reporting success.

## Publication privacy check

Before pushing, posting, queue admission or merging (including adoption without
edits or pushes), inspect the complete proposed publication: title,
body, replies, added commits and diff, fixtures, example data, logs, screenshots
and attachments. Exclude personal information (names, contact details, account
or customer identifiers), credentials, private paths, internal endpoints and
session transcripts. Prefer synthetic examples and neutral placeholders. Check
links and referenced issue titles against the destination audience; a private
repository is not a blanket reason to copy personal data into its PR.

Use the repository's approved scanners where available, plus a content review:
secret scanners do not prove the absence of personal data. If any finding or
uninspected attachment remains, hold that publication and name only its category
and safe location, never the value. Have its owner replace/redact it, then inspect
the exact replacement and obtain any required revised-content approval before
publishing. Preserve required attribution via the repository's permitted identity
mechanism; do not forge identity or silently rewrite commit authors.

If sensitive material is already published, notify its authorized owner using
an appropriate restricted route and follow the repository's incident process.
Do not repeat the exposed value, silently rewrite history, or claim that editing
the description or adding a deletion commit removes historical copies. A clean
recheck permits the approved publication; record only the result, not the data.
