# Enhancing the GitHub PR skill

> Discipline: applied (practitioner-pattern survey)

Research date: 2026-12-01. Scope: PR creation, reviewer-facing writing,
stacking, and practices worth adapting from public agent repositories.

## Recommendation

[synthesis] Add **Create** as a fourth `github-pr` mode. Share a short writing
reference between creation and iteration. Treat stacks as a property of the
work that all modes understand, with a separate reference for stack operations.
Keep one skill entry point; avoid copying another repository's whole workflow.

[synthesis] Deliver creation and writing first. Add stack detection at the same
time so existing adoption cannot mistake a stack member for a standalone PR.
Add stack mutation only after defining its wider authorization and recovery
contract. This survey proposes changes; it does not change the shipped skill.

## Current repository gap

The [source skill](packs/github/.apm/skills/github-pr/SKILL.md) explicitly
excludes opening PRs. It routes only review, iterate, and adopt. It already
provides strong controls for untrusted PR content, repository identity,
recorded commits, exact posted text, and sandboxed execution. Its blanket
ban on force-pushing conflicts with normal stack restacking. [low]

The [adopt reference](packs/github/.apm/skills/github-pr/references/adopt.md)
uses a single-PR merge command and checks head and base changes. The
[iterate reference](packs/github/.apm/skills/github-pr/references/iterate.md)
handles feedback and checks, but has no dedicated PR-description refresh
workflow. These are extension points, not reasons to replace existing controls.
[low]

Confidence for these observations is limited to this checkout (`single source`);
they describe inspected files, not measured workflow effectiveness.

## Findings

### 1. Optimize for a coherent review unit

Small, focused changes with enough context are the common recommendation of
[Google](https://google.github.io/eng-practices/review/developer/small-cls.html),
[GitHub](https://docs.github.com/en/pull-requests/concepts/helping-others-review-your-changes),
and [Sentry](https://raw.githubusercontent.com/getsentry/skills/main/skills/pr-writer/SKILL.md).
They converge on reviewability, not a universal line limit. [high]

Google includes related tests in the change and warns against splitting so
finely that reviewers cannot understand an API's use. Its advice also permits
larger mechanical changes. [low]

Downgrade for the narrower Google guidance: `single source`.

[synthesis] Split by independently explainable behavior or prerequisite.
Keep regression tests with their fix. Separate integration tests only when
they span layers; do not turn “code, then tests” into a blanket stack recipe.

### 2. PR prose should explain behavior and intent

[Google's description guide](https://google.github.io/eng-practices/review/developer/cl-descriptions.html),
[GitHub's reviewer guidance](https://docs.github.com/en/pull-requests/concepts/helping-others-review-your-changes),
and [Sentry's writer](https://raw.githubusercontent.com/getsentry/skills/main/skills/pr-writer/SKILL.md)
support concrete change descriptions and useful motivation. [high]

[synthesis] Define “no AI slop” through observable rules:

- Lead with the changed behavior and affected user or system.
- Explain the problem and the reason for a non-obvious approach.
- Describe the final diff, not the agent's task list or conversation history.
- Remove praise, vague claims, repeated summaries, invented measurements,
  exhaustive file inventories, and empty template sections.
- Include a before/after example when it makes the change easier to assess.
- Report only verification actually performed; separate pending checks.
- Preserve required attribution and disclosure. Removing filler is not hiding AI use.

[synthesis] Use the repository's template and title conventions. In this repo,
[AGENTS.md](AGENTS.md) requires what changed, why, verification, and considered
scope exclusions, in that order. Sentry's preference to omit routine validation
must not override that requirement. A short paragraph can still answer all four.

Illustrative PR copy, with hypothetical evidence:

> **fix(github): reuse an existing PR when creation is retried**
>
> PR creation now checks for an open PR with the same head and base branches.
> Retrying after a lost response returns that PR instead of creating another.
>
> Verified with the duplicate-creation regression test. Closed PRs remain
> unchanged because reopening them needs a separate decision.

### 3. Creation needs an explicit, repeatable workflow

The [GitHub CLI manual](https://cli.github.com/manual/gh_pr_create) supports
explicit base/head branches, body files, and draft creation. Its `--dry-run`
can still push changes, so it is unsuitable as a read-only preview. [low]

Downgrade: `single source`. This is an authoritative tool contract, not a
claim that one workflow outperforms another.

[synthesis] Proposed Create flow:

1. Resolve the trusted repository, branch, base, push destination, and existing
   open PR. Distinguish “no PR” from authentication or network failure.
2. Inspect the whole proposed diff and commits against the chosen base.
   Identify uncommitted work without staging unrelated files.
3. Read applicable repository templates and guidance from a trusted source.
4. Prepare exact title, body, draft/ready state, and requested metadata.
   Use issue-closing language only for work this PR actually completes.
5. Reuse current verification evidence when it covers the proposed commit;
   run required missing checks under the applicable execution policy.
6. Execute within the user's authorized scope. If scope is missing, present
   the finished proposal before asking. Creating a PR does not authorize merge.
7. Push to the verified destination, create with explicit arguments and a body
   file, then read back URL, base, head, state, title, and body.
8. If creation has an uncertain outcome, query before retrying. Return an
   existing matching PR rather than blindly creating another.

[synthesis] Draft is a useful default when readiness is uncertain. Respect an
explicit request for a ready PR. Keep the worktree for subsequent feedback.

### 4. Stacking fits dependent work

A stack is a chain of PRs where each layer depends on the one below it.
[GitHub's overview](https://docs.github.com/en/pull-requests/get-started/about-stacked-prs)
and [Google's small-change guide](https://google.github.io/eng-practices/review/developer/small-cls.html)
describe this as a way to continue work while prerequisites await review. [low]

Downgrade: only two independent source groups; the applied survey requires
three for a material practice claim. No measured benefit is claimed here.

[synthesis] Choose among three shapes:

| Work shape | PR shape | Reason |
| --- | --- | --- |
| One coherent change | One PR | No dependency chain to manage |
| Several independent changes | Separate PRs against trunk | Avoid false ordering |
| Reviewable changes with real dependencies | A short stack | Expose the dependency and each layer's diff |

[synthesis] Plan boundaries before implementation when possible. A lower layer
must remain valid if higher layers are delayed or abandoned. Keep stack depth
proportional to review capacity; do not impose an unsupported numeric cap.

### 5. Native stacks change the meaning of merge

GitHub documents same-repository stacks, cascading rebases, trunk-based rule
and CI enforcement across layers, and bottom-up merges. Cross-fork stacks are
not supported. Selecting a middle or top PR for merge includes lower PRs.
[GitHub overview](https://docs.github.com/en/pull-requests/get-started/about-stacked-prs).
[low]

Downgrade: `single source`. These are current platform semantics; verify
availability in the target repository rather than infer it from documentation.

[synthesis] Record trunk, ordered PRs, bases, and head commits. Before any
mutation, refresh that set. A merge request must resolve to the full affected
set, not just the visible PR number. Report queued and merged as distinct states.
If native support is unavailable, offer a single PR or sequential PRs; ordinary
dependent branches must not be represented as having native-stack guarantees.

### 6. Stack commands need their own operation boundaries

[GitHub's command reference](https://docs.github.com/en/pull-requests/reference/stacked-prs-cli-commands)
states that `submit` pushes branches and creates/updates PRs; Git push atomicity
does not extend to all API operations. `sync` can rebase and push with leases.
`submit --auto` generates text and defaults new PRs to drafts; `--open` can also
mark existing PRs ready. [low]

Downgrade: `single source`.

[synthesis] Do not treat sync as a status read or silently exempt it from the
current force-push ban. Define a narrow restack contract covering affected
branches, expected remote commits, worktree ownership, conflict recovery, and
post-operation verification. Preserve the ban outside that contract.

[synthesis] Avoid publishing generated placeholder bodies and fixing them
later. Investigate creating PRs with exact prepared bodies, then linking them
through the native stack API/tool. Validate this path before adopting it.

## Useful agent repositories

These are a relevance-ranked shortlist, not a popularity leaderboard. Each
entry is direct source inspection with `[low]` confidence for effectiveness
(`single source`; no comparative benchmark).

| Repository and source | Adapt | Do not copy wholesale |
| --- | --- | --- |
| [getsentry/skills: pr-writer](https://raw.githubusercontent.com/getsentry/skills/main/skills/pr-writer/SKILL.md) | Behavior-first prose; whole-diff refresh; minimal useful structure; temporary body file | Sentry title types and omission of validation conflict with local conventions |
| [github/gh-stack](https://raw.githubusercontent.com/github/gh-stack/main/skills/gh-stack/SKILL.md) | JSON state, noninteractive commands, layer ownership, explicit remote, recovery references | Auto-generated PR prose and broad mutation commands need our contract |
| [obra/superpowers: finishing-a-development-branch](https://raw.githubusercontent.com/obra/superpowers/main/skills/finishing-a-development-branch/SKILL.md) | Verify the integrated state; identify the base; retain worktree after PR creation | Mandatory full-suite runs and repeated choice menus need local adaptation |
| [anthropics/claude-code: commit-commands](https://github.com/anthropics/claude-code/blob/main/plugins/commit-commands/README.md) | A complete commit/push/create path and returned PR URL; inspect all branch commits | Bundling commit, push, and creation must not absorb unrelated changes |
| [trailofbits/skills: differential-review](https://raw.githubusercontent.com/trailofbits/skills/master/plugins/differential-review/skills/differential-review/SKILL.md) | Evidence-backed findings, history of removed controls, caller impact, honest coverage limits | Universal long reports and coarse risk categories are excessive for routine PRs |

The Anthropic comparison uses its README; the historical command-file URL did
not resolve. No claim is made about that command's current implementation.

## Proposed skill shape and delivery checks

[synthesis] Keep the router short. Add `references/create.md`, a shared
`references/writing.md`, and conditional `references/stack.md`. Extend review,
iterate, and adopt to detect stack membership and use the correct comparison
base. Keep security review of the full affected behavior where a layer depends
on lower changes.

[synthesis] Acceptance scenarios should cover:

- Creation with no PR, an existing PR, wrong base, divergent push destination,
  unrelated dirty files, and an uncertain API response.
- Accurate description refresh after scope changes; no fabricated test claims,
  issue IDs, screenshots, or attribution removal.
- Single PR versus independent PRs versus a true dependency chain.
- Stack unavailable, forked heads, moving ancestors, conflicts, dirty worktrees,
  partial publication, and sync that reports no change despite successful exit.
- A merge target that expands to lower PRs, missing checks on a layer, and a
  queued result that must not be reported as merged.
- Existing injection, repository pinning, sandbox, and approval regressions.

[synthesis] Implementation should update the owning pack sources, tests, public
guide, manifest metadata, and generated projections through the normal build
workflow. Creation and stack mutation expand authority, so they need security
review rather than only prose lint.

## Known unknowns

- **Known-unknown:** Which stack features are enabled on the target repository,
  and which extension version is installed? Close with capability inspection.
- **Known-unknown:** Can exact-body creation plus native linking preserve the
  existing publication contract through failures? Close with a disposable-repo
  integration exercise and current CLI/API inspection.
- **Known-unknown:** How should locally authored code inherit work-loop test
  evidence while contributor code keeps its sandbox boundary? Close in the
  implementation contract; do not relax execution controls by assumption.
- **Known-unknown:** Which repositories are “top” by adoption? No consistent
  usage dataset was inspected. The shortlist ranks applicability only.
- **Unknowable:** The review-time improvement this change will deliver here.
  That future outcome needs a pilot; track review delay, rework, and restack cost.

## Evidence limits and moderation

This is a practitioner survey of primary documentation and published skill
sources. Multiple GitHub pages count as one independent source group. Source
files on moving branches are access-date snapshots, not pinned dependencies.

The moderation pass followed the stack submission reference because it could
invalidate the exact-text proposal. It exposed auto-generated text, broader
ready-state changes, partial API success, and history rewrites. Those constraints
are reflected above. No third-party skill was installed or executed.

## Coordinator consultation and implementation decision

A user-selected coordinator supplied sanitized practices from managing parallel
sessions. This is one practitioner account, not independent proof of prevalence.
Its strongest contribution is to keep a dependency graph separate from a landing
queue: code dependencies justify ancestry; delivery priority does not. Source
proof is needed for CI prerequisites. A four-PR queue may include one two-PR
stack plus two branches based on main.

The skill applies this distinction through one acknowledged writer per branch,
reuse of active executors, scoped messages, and separate preparation and merge
permissions. Delivery receipts are not completion. Readiness uses fresh head,
base, target, full check/job results and review evidence; delayed reports cannot
replace newer verified state. Account identity is per process. Retargeting needs
real ancestry and a narrow diff. Whole-session closeout includes unopened work
and resource obligations; idle resources are not automatically released.

The implemented first slice adds Create and Coordinate modes, plain PR writing,
and read-only stack detection. Native stack mutation remains unsupported. The
[GraphQL PullRequest contract](https://docs.github.com/en/graphql/reference/pulls)
exposes `stack`, with explicit null for nonmembership; an absent field or failed
query is unknown. The [stack API reference](https://docs.github.com/en/pull-requests/reference/stacked-pull-requests-apis-and-webhooks)
confirms read-only GraphQL inspection and asynchronous merge effects. These
contracts support detection; they do not validate a native mutation executor.

## Follow-up: blocked main, requalification and reviewer context

[synthesis] A shared security blocker deserves the first eligible repair slot
when current evidence connects it to blocked target updates. Severity or a label
alone is insufficient. Keep one repair owner, preserve the failed evidence, and
requalify affected PRs after the repair lands. This is the requested coordination
policy, not a claim that all security findings block all repositories.

[low — single vendor] GitHub code-scanning rules are separate from status checks
and can block merges for qualifying alerts, pending analysis or a missing required
tool. Their documented exceptions include merge groups and some Dependabot
analysis; inspect the actual rule and failure rather than equate a red scanner
with a universal main freeze. [GitHub merge protection](https://docs.github.com/en/code-security/concepts/code-scanning/merge-protection).

[low — single vendor] GitHub recommends updating a PR against its base to catch
conflicts and test failures. Merge queues instead test a group against the latest
base and earlier queued work. [Base updates](https://docs.github.com/en/pull-requests/how-tos/create-pull-requests/keeping-your-pull-request-in-sync-with-the-base-branch),
[merge queues](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue).
[synthesis] Bind readiness to head, target and tested integration revision.
Refresh already-raised work through its owner, repair failures, renew affected
reviews, and repeat when the target moves. Honor a repository's merge queue
without adding gratuitous branch rewrites.

[low — two independent practitioner cohorts] GitHub asks authors to explain the
problem, approach and result and to review their own diff. Google's engineering
guide adds durable rationale, useful bug/design references and enough context
when links expire. [GitHub reviewer context](https://docs.github.com/en/pull-requests/concepts/helping-others-review-your-changes),
[Google descriptions](https://google.github.io/eng-practices/review/developer/cl-descriptions.html).
[synthesis] Start with a short conversational summary of changed behavior.
For a bug, supply sanitized reproduction or a permitted issue reference, expected
versus actual behavior and the regression check. Keep the required local template,
actual evidence and consequential limitations. This is positive writing guidance,
not merely a banned-word list.

[synthesis — explicit user privacy requirement] Inspect the whole publication
surface, not just prose: commits, fixtures, logs, screenshots and attachments can
carry personal data. Use invented fixtures and audience-safe references. Hold
publication on findings and describe their location/category without repeating
values. Already-published exposure needs owner-led remediation; editing the body
cannot erase commit history. GitHub documents that removed sensitive data may
remain in clones, cached views and PR references. [Exposure/removal limits](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).

[synthesis] For CI dependency cycles, validate the causal edges first. Break the
cycle with an independently testable prerequisite or compatible staged interface;
use a consolidated PR only with the owners' authority and reconciled content,
coverage and provenance. Reordering or rerunning unchanged branches is not a fix.
This policy derives from the requested workflow and graph constraints, not an
unverified third-party feature.

Known-unknown: live ADE locking, acceptance and cross-session identity support
need per-host contract tests. Known-unknown:
which effective security rules block a given target requires live repository
rules and current check evidence. Unknowable here: future throughput improvement
needs a pilot; no measured performance benefit is claimed.

Moderator pass: repository-specific rule exceptions argue against a universal
security-freeze assumption. The implementation keeps its no-bypass,
no-force-push and fresh-evidence boundaries.
