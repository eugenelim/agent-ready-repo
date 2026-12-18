# ADR-0190: Antigravity CLI support: a separate least-privilege distribution adapter

- **Status:** Accepted
- **Date:** 2026-12-18
- **Areas:** adapters
- **Reversibility:** high
- **Decision-makers:** eugenelim
- **Supersedes:** none
- **Supersedes in part:** none
- **Superseded by:** none
- **Superseded in part:** none
- **Related:** ADR-0016 (the Gemini CLI adapter this sits beside — unchanged); ADR-0040 (the shared `.agents/skills/` home this joins); ADR-0013 (the scope-agnostic emission and user-scope rewrite pattern reused here); ADR-0039 (footprint co-ownership of shared skill paths); ADR-0189 (current vendor tier map — Antigravity takes no model IDs); RFC-0027 (the native-adapter pattern); docs/specs/antigravity-adapter/spec.md (the implementing spec)

## Decision summary

- **Decision:** add an `antigravity` adapter for Google's Antigravity CLI (`agy`) that projects skills and subagents only, at repo and user scope, and never grants a subagent more tools than its source declares.
- **Because:** Gemini CLI still serves paid API-key and Enterprise users, and `agy` differs from it in paths, model values, tool names, hooks and commands.
- **Applies to:** `contracts/adapter.toml`, the agentbundle install, upgrade, diff and uninstall paths, and the 15 packs that allow `gemini`.
- **Tradeoff accepted:** every Antigravity fact rests on Google's documentation and release notes until an operator probe runs on a host with `agy`; agents outside a strict frontmatter layout are skipped.
- **Revisit if:** the operator probe contradicts a documented path, tool name, default-tool rule or `run_command` policy; Google lets subagents take model IDs or effort; or `agy` gains command files or JSON-tolerant hooks.

## Context

Google's Antigravity CLI (`agy`) is the agentic CLI Google now offers to Free, Plus, Pro and Ultra accounts. Gemini CLI remains for paid API-key, Enterprise and Code Assist users, so its adapter stays.

What `agy` reads, according to its documentation and release notes (none verified on a host here, because no host has `agy`):

- Subagents from `.agents/agents/<name>.md` and `~/.gemini/config/agents/<name>.md`; skills from `.agents/skills/` and `~/.agents/skills/`. It reads `AGENTS.md` natively.
- Subagent frontmatter `name`, `description`, `tools` and `model`. `model` takes only `inherit`, `flash` or `pro`; raw model IDs are rejected and there is no effort field (issue google-antigravity/antigravity-cli#1496, open). On a Google account `pro` is Gemini 4 Hydrogen at higher effort, not Neon or Claude.
- Tool names such as `read_file`, `edit_file`, `write_file`, `run_command` and `search_web`; release 1.2.7 keeps `grep_search`, `find_by_name` and `list_dir` for agents that list them. The docs warn that an unmapped tool name "may cause the subagent process to hang".
- No command files. Hooks live in `.agents/hooks.json`, expect JSON on stdout, and have no `UserPromptSubmit` event.

Constraints: no new projection mode, schema change, top-level directory or runtime dependency; the `gemini` adapter's behaviour stays byte-identical; published catalogue releases are immutable.

## Decision

We will add a separate `antigravity` distribution adapter that projects skills and mapped subagents and fails closed on anything it cannot map faithfully.

- **D1:** `antigravity` is its own adapter, not a retargeted `gemini`. The `gemini` adapter, its module and its contract table do not change.
- **D2:** Only `skill` (direct-directory to `.agents/skills/`, joining the ADR-0040 cohort) and `agent` (direct-file to `.agents/agents/` with the `antigravity-agent-frontmatter` mapping) project. `command`, `hook-body`, `hook-wiring` and `kiro-ide-hook` are dropped, with the dropped-primitives warning.
- **D3:** Tier map: `sonnet` and `haiku` project `model: flash`; `opus`, an absent `model` and any other value project no `model`, so the agent inherits the parent's model.
- **D4:** Tool names map only to names Google documents (`Read`→`read_file`, `Edit` and `MultiEdit`→`edit_file`, `Write`→`write_file`, `Bash`→`run_command`, `WebSearch`→`search_web`, `Grep`→`grep_search`, `Glob`→`find_by_name`, `LS`→`list_dir`). An unmapped tool is dropped and logged. A declared list with nothing mappable skips the agent, because omitting `tools` would grant `agy`'s default tools.
- **D5:** The adapter accepts a subagent only in a strict frontmatter layout it checks itself: bare plain keys from `name`, `description`, `tools`, `model`, `skills`, `metadata` and `color`; one-line comma-separated `tools`; simple quoted or plain values; no tabs or unusual line breaks. Anything else, including `permissionMode`, `disallowedTools`, `hooks` and `isolation`, skips the agent with a log line. PyYAML is a test-only oracle that every accepted layout must agree with.
- **D6:** Hooks are not projected in this version. `core`'s hook scripts print plain text, `agy` expects JSON, and `agy` has no prompt-submit event.
- **D7:** User scope is supported through a user-scope path rewrite from `.agents/agents/` to `.gemini/config/agents/`, applied in install, upgrade and diff. Allowed prefixes stay narrow (`.agents/skills/`, `.agents/agents/`, `.gemini/config/agents/`, `.agentbundle/`), so the adapter cannot write `.agents/hooks.json`, `.agents/rules/`, `.agents/mcp_config.json` or Gemini CLI's files.
- **D8:** `antigravity` is never auto-detected, because `~/.gemini/` exists for both CLIs; adopters choose it with `--adapter` or a saved default.
- **D9:** Every pack whose `allowed-adapters` lists `gemini` also lists `antigravity`, at a patch bump. agentbundle releases before this change refuse those packs, because they refuse any pack naming an adapter their bundled contract lacks; adopters upgrade agentbundle first.
- **D10:** The contract takes the next minor version (0.19) and ships in catalogue specification release 0.4.

## Consequences

- `agy` users install catalogue skills and subagents into the folders `agy` reads, at repo and user scope, and can upgrade, diff and uninstall them.
- No projected subagent names a tool or model value Google does not document, or holds more tools than its source grants — within the accepted risks below.
- Accepted risk 1 (owner, 2026-12-18): until the operator probe confirms otherwise, a listed `tools` set may not exclude `agy`'s default tools (the docs say `excludeDefaultComponents: false` keeps them), so a read-only agent may hold default tools its source did not grant.
- Accepted risk 2 (owner, 2026-12-18): the effective `commandExecutionPolicy` for a `run_command` agent is unverified; the documented default is `sandbox`.
- Accepted risk 3 (owner, 2026-12-18): repo-scope uninstall keeps the repository-root bound every adapter has, rather than checking the declared prefixes.
- Third-party agents outside the strict layout are skipped rather than projected; all 19 first-party agents pass.
- Opus-tier agents run on whatever model the user picked for the session, not a fixed tier.
- Older agentbundle releases refuse the 15 bumped packs at every adapter and scope until upgraded.

**Revisit if:** the operator probe contradicts a documented path, tool name, default-tool rule or `run_command` policy; Google lets subagents take model IDs or effort; or `agy` gains command files or JSON-tolerant hooks.

## Confirmation

- **Mode:** lint/CI
- **Signal:** `tests/build_pipeline/test_adapter_antigravity.py` pins the contract table, the tier and tool maps and the refusal fixtures; `tests/roster/test_antigravity_frontmatter_yaml.py` runs the PyYAML round trip, the first-party corpus and the seeded differential test; both run in `build-check.yml`
- **Owner:** repository owner

## Alternatives considered

- **Retarget the `gemini` adapter at `agy`:** rejected; Gemini CLI still serves paid API-key and Enterprise users, and the two CLIs differ in paths, model values, tool names and hooks.
- **Map `opus` to `pro`:** rejected; on a Google account `pro` is Hydrogen at higher effort, so the most capable agents would run on a weaker model than the user's main one.
- **Pass unknown tool names through:** rejected; the docs say an unmapped name may hang the subagent.
- **Name restricting fields one by one (a block list):** rejected; review kept finding further forms (quoted keys, indented blocks, comments, tabs, lone CR) that two YAML readers disagree on, so a strict allow-listed layout replaced it.
- **Project hooks now:** rejected; `core`'s hooks print plain text where `agy` expects JSON, and `agy` has no prompt-submit event.
- **Wait for the operator probe before shipping:** rejected by the owner; the risks are labelled instead.

## References

- docs/specs/antigravity-adapter/notes/operator-probe.md: the probe that settles each unverified fact.
- docs/specs/antigravity-adapter/notes/verification-ledger.md: review rounds and the grammar differential test.
- [Antigravity subagents documentation](https://antigravity.google/docs/subagents/) and [Antigravity CLI releases](https://github.com/google-antigravity/antigravity-cli/releases).
- google-antigravity/antigravity-cli#1496: subagents reject model IDs and effort.
