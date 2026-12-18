---
title: "Install packs for your agent"
summary: "Install packs for Claude Code, Codex, Cursor, Copilot, Gemini CLI, or Kiro, one at a time or as a profile."
pack: _shared
kind: how-to
aliases:
  - guides/_shared/explanation/install-routes
  - guides/_shared/how-to/install-a-profile
  - guides/_shared/how-to/install-user-scope-pack-into-codex
  - guides/_shared/how-to/install-user-scope-pack-into-kiro
  - guides/_shared/how-to/install-the-whole-lifecycle
  - guides/_shared/how-to/preview-install-or-upgrade
---

# Install packs for your agent

Install a pack and your agent picks up its skills in the next session. For a direct install, set up [`agentbundle`](install-agentbundle.md).

## Install a pack

See what the catalogue offers, then install a pack from inside your repository:

```bash
agentbundle list-packs
cd path/to/your-repo
agentbundle install --pack core
```

Start a new agent session so it loads the new skills.

## Ask your agent

Your agent can run the install for you:

```text
Use agentbundle to install the core pack into this repository.
```

It runs the command and tells you to start a new session.

## Choose a scope

Install a personal tool into your home folder instead of the repository:

```bash
agentbundle install --pack desk-research --scope user
```

Repo scope is shared with your team and versioned with the code. User scope follows you into every repository. The [Packs page](/agent-ready-repo/docs/packs/) shows each pack's default.

## Pick your agent

In a repository, `agentbundle` installs for Claude Code unless you name another agent:

```bash
agentbundle install --pack core --adapter codex
```

For a user-scope install it looks in your home folder for `~/.claude/`, `~/.codex/`, or `~/.kiro/` and picks the first match. Cursor, Gemini CLI and Antigravity CLI are never detected, so name them with `--adapter`, or [save a default](configure-agentbundle.md#set-your-agent) once.

The adapters are `claude-code`, `codex`, `cursor`, `copilot`, `gemini`, `antigravity`, `kiro-ide`, and `kiro-cli`. [Adapter support](../reference/adapter-support.md) shows what each one receives.

## Install a profile

Install a ready-made set of packs in one command:

```bash
agentbundle install --profile inception
```

`inception` and `solution-architect` install at user scope. `full-ceremony` installs the team set at repo scope.

## Preview first

See every file an install would write, without writing anything:

```bash
agentbundle install --pack core --dry-run
```

## Install as a Codex or VS Code plugin

Use this repository URL as your marketplace source. In Codex CLI, add it once and install a pack by name:

```bash
codex plugin marketplace add https://github.com/eugenelim/agent-ready-repo.git
codex plugin add architect@agent-ready-repo
```

In VS Code with the Copilot harness, enter these commands in chat:

```text
/plugin marketplace add https://github.com/eugenelim/agent-ready-repo.git
/plugin install architect@agent-ready-repo
```

To install from the VS Code interface, add `https://github.com/eugenelim/agent-ready-repo.git` to the `chat.plugins.marketplaces` setting. Open **Agent Customizations**, select **Browse**, and choose **Architect**. Manage the plugin through the same interface you used to install it. [VS Code plugin reference](https://code.visualstudio.com/docs/agents/reference/agent-plugin-reference)

To check the installation, ask Architect to draft a concept for adding notifications to your project. A short concept with options and trade-offs is your first result.

During workflows that call a specialist, the pack can use a native agent or hand the role's skill to a separate agent with the required tool limits. Desk Research can do retrieval inline when the session enforces those limits. If a workflow needs independent review and no suitable reviewer is available, the review stays open.

For Product Engineering, replace `architect` with `product-engineering` in the install command. Try `lean-canvas` for a single-session task. To start discovery, ask Codex to run `discovery-loop`, describe the idea, and name the discovery directory. The current session acts as the lead, saves the intake, and asks you to confirm the scope. Two separate reviewers handle the later design review.

The packaged Codex review helper requires Python 3.11 or later and a signed-in `codex` CLI version 0.173.0 on your path. It submits the selected design evidence to each reviewer in a fresh session. If a prerequisite or permission check fails, Codex reports the missing review and keeps the decision open. Confirm the delivery handoff yourself at the final gate. For a repository that uses the `work-intake` handoff, install the `core` pack there.

GitHub Copilot CLI registers the packaged agents under qualified names. The parent session calls `product-engineering:discovery-lead` and separately calls `product-engineering:discovery-threat-reviewer` and `product-engineering:discovery-reliability-reviewer` at G2. Start the full discovery loop from an ordinary Copilot session so the caller can launch the sibling reviewers. For lead-only intake, use `copilot --agent product-engineering:discovery-lead`. Running the agents requires Copilot CLI access for your account.

For Atlassian, Figma or Linear, install the required broker pack before using credentialed skills. For Codex, run this command. In VS Code, replace `codex` with `copilot`:

```bash
agentbundle install --pack credential-brokers --scope user --adapter codex
```

Run the installed `credential-setup` skill to configure the service account you intend to use. The plugin marketplace leaves broker installation and credential setup to you.

## Install as a Claude plugin

In Claude Code, add the marketplace once, then install a pack:

```bash
claude plugin marketplace add eugenelim/agent-ready-repo
claude plugin install desk-research@agent-ready-repo
```

**The plugin route is user-scope only.** A plugin lives in your global cache, so the marketplace carries only packs whose `allowed-scopes` admits `user`. Repo-scoped packs install with `agentbundle`: `core`, `catalogue-curation`, `repo-governance`, `monorepo-extras`, `platform-engineering`, `user-guide-diataxis`.

## After the install

Installing `core` at repo scope ends with a `Next:` line. It asks you to run `adapt-to-project`, a read-only check of how ready the repository is.

Plugin and APM installs print no `Next:` line, so run `adapt-to-project` yourself. [What each route leaves behind](../reference/agentbundle.md#install-details) covers seeds, markers, and hooks.

Next, [configure agentbundle](configure-agentbundle.md) to save your agent. The [command reference](../reference/agentbundle.md#install-details) covers profiles, Codex and Kiro detection, and preview output in full.
