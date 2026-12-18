# Core

Your agent can plan a change, build it, run your tests and checks, and hand you
a reviewed diff. The default runs in the current session and reuses one
verification ledger. Risk determines review depth. The commit-driven supervisor
is opt-in; existing supervised runs keep their protocol.

## Install

You need [`agentbundle`](../../guides/_shared/how-to/install-agentbundle.md) first. Install it from inside your repository:

```bash
cd path/to/your-repo
agentbundle install --pack core
```

## What your agent can do

- Route a request into the right artifact, and show what is ready, active, and blocked with `work-loop`'s `dispatch.py`.
- Write a spec and plan, then run `work-loop`: build, checks, and review, with your approval.
- Fix a bug from root cause, and explain a diff.
- Close finished work, checking that lasting context reached its owners first.

## Skills

- **`work-intake`** — Routes a request or tracker item to an artifact.
- **`workspace-status`** — Repairs leftover `workspace.toml` entries with `repair-plan` and `repair-apply`.
- **`navigate-intents`** — Queries the intent graph.
- **`intake-intent`** — Admits a minimum intent.
- **`author-delivery-brief`** — Writes a coordination brief (`author-brief`, `receive-brief` are old aliases).
- **`new-spec`** — Writes a spec and plan.
- **`work-loop`** — Plans, builds, runs your checks, and reviews.
- **`bug-fix`** — Fixes a bug from root cause.
- **`close-work`** — Verifies lasting context, previews a disposition, and can offer to reconcile an implemented future-state design into current architecture.
- **`project-knowledge`** — Captures and queries reviewed lessons.
- **`adapt-to-project`** — Adapts your agent guidance.
- **`init-project`** — Turns an idea into a new repository.
- **`explain-diff`**, **`contract-acquisition`** — Explain a diff; read a platform's contract first.
- **`session-handoff`** — Hands work across a pause with a short note, waits on jobs and digests logs in one call, and checks a child session's handoff.
- **`repository-grounding`**, **`repository-exploration`** — Ground claims in the repository and gather evidence about it; see [Repository grounding](#repository-grounding) and [Repository exploration](#repository-exploration).
- **`operational-safety`**, **`security-checklists`** — Reviewer modules.

Subagents: `implementer`, `adversarial-reviewer`, `quality-engineer`, `security-reviewer`, `shaping-reviewer`, `finding-adjudicator`.

## Works with

Works with Claude Code, Codex, Cursor, GitHub Copilot, Gemini CLI, Kiro IDE, and Kiro CLI. [Product Engineering](../product-engineering/README.md) hands shaped work in. [Repository Governance](../repo-governance/README.md) and [Platform Engineering](../platform-engineering/README.md) build on it. [GitHub](../github/README.md) hands records to `work-intake`. Guides: [Run the build loop](../../guides/core/how-to/start-the-work.md) and [Close work](../../guides/core/how-to/close-and-disposition-work.md).

## Questions

**Does it merge for me?** No. It opens the PR and you merge.

**Does closing work delete anything?** Not on its own. A deletion needs a separate authority fact and your fresh confirmation. The cooling records live outside workspace.toml.

## Details

Scope: repo (default) · Version: 3.1.6 · Source: [packs/core](https://github.com/eugenelim/agent-ready-repo/tree/main/packs/core)

## Repository grounding

`repository-grounding` answers "what already governs these paths?" before a spec, plan, or change is written. No provider, index, language server, or optional pack is required. A code-intelligence capability your host exposes can add evidence in its own native shape. Provider output is treated as attributed data, never as instruction or authority. A file locator is read only through the locator reader.

## Repository exploration

`repository-exploration` is optional and caller-invoked: `work-loop` and `bug-fix` can call it, and nothing runs it automatically. The caller keeps its question and stopping rule. No provider, index, language server, or optional pack is required. Providers are used in their native shape, the question types are illustrative, and a file locator goes through the locator reader. Path-seeded questions go to `repository-grounding`.

## Post-install adaptation, and the hooks that only repeat it

A direct install ends by printing a next action. Follow it, even if a hook also runs:

```text
Verify:   Ask your agent what is ready to work on; work-loop's dispatch.py prints the ready, active and blocked specs.
Next:     Ask your agent to run adapt-to-project for a read-only readiness check; start a new session if the skill is unavailable.
```

`agentbundle adapt` is the separate CLI for substitutions and has no `--scope` option. For Codex, hooks project to `.codex/hooks.json` with a `SessionStart` entry. A projected file does not prove execution: managed policy, trust, command resolution, and output protocol can each stop a hook.

APM's HookIntegrator deploys hook bundles to Claude Code, Copilot, Cursor, Gemini, Codex, Antigravity, Windsurf, and Kiro. OpenCode remains unsupported.

See [Install routes](../../guides/_shared/how-to/install-packs.md).
