---
title: Work through a GitHub pull request
summary: Create clear PRs, work through feedback, and coordinate dependent work across agent sessions.
pack: github
kind: how-to
---

# Work through a GitHub pull request

Create, review, or coordinate pull requests with the GitHub pack's `github-pr` skill.

Install the pack in your terminal:

```bash
agentbundle install --pack github
```

You get the GitHub skills; PR work also needs signed-in `gh` and a checkout whose `origin` is on github.com.

## Create a pull request

Ask your agent to publish committed work:

```text
Create a draft PR for this branch. Explain the behavior change and actual verification.
```

The agent shows the exact title, body and target, then publishes your approved proposal and returns its URL; an existing matching PR is reused.

## Review or address feedback

Ask for a review:

```text
Review PR 42.
```

You get verified findings to approve before the agent posts a pending review; submitting the verdict remains your choice.

Ask for fixes on your own PR:

```text
Address the review feedback on PR 42.
```

You get a per-item plan; the agent applies only approved fixes, replies and thread resolutions.

## Adopt a contribution

Ask the agent to take responsibility for a contributor's PR:

```text
Adopt PR 42 and carry it to merge.
```

You get an adoption contract naming allowed fixes, verification and merge conditions; the agent stops outside those bounds.

## Coordinate dependent work

Ask for an ordered backlog and owner coordination:

```text
Coordinate these PRs across our project sessions. Check what is already in flight and release work in dependency order.
```

You get owners, prerequisites, fresh evidence and next actions; supported session tools deliver authorized messages, while other environments provide a plan to relay yourself.

Code dependencies can form a stack: each PR builds on the branch below it. CI blockers and priorities remain separate. This skill plans stacks but does not rewrite or merge native stacks. Native membership that cannot be checked keeps PR changes on hold.

PR code runs only through a sandbox command you name. Without one, the agent relies on required remote checks. Session messages do not grant merge authority, and queued work is not reported as complete.

Next: [Start work from a GitHub milestone](intake-a-github-milestone-as-a-brief.md).
