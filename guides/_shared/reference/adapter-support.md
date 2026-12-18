---
title: "Adapter support matrix"
summary: "Compare the catalogue primitives projected to each supported agent tool and the runtime limits of each adapter."
pack: _shared
kind: reference
---

# Adapter support matrix

Which agent tools the catalogue projects to, what each one receives, and where a tool's own limits mean you get less than the full loop. The README's "any agent that reads a skill file inherits it" is true for the **universal layer** (the `AGENTS.md` conventions every tool reads); this page is the honest detail underneath it — the tool-native primitives, and the caveats.

**Source of truth.** The projection columns below are read from the adapter contract, `packages/agentbundle/agentbundle/_data/adapter.toml` (each adapter's `[[adapter.<name>.projection]]` rules). If this table and the contract ever disagree, the contract wins and the drift is a bug — file it. The *caveats* are the verified runtime findings recorded in the specs linked per row.

## The matrix

| Tool | Skill | Subagent | Slash command | Hook | Tier |
| --- | --- | --- | --- | --- | --- |
| **Claude Code** | ✅ native | ✅ native | ✅ native | ✅ native + `settings.json` merge | **Full** |
| **Codex** | ✅ native | ✅ native (`.codex/agents/*.toml`) | ❌ tool-side | ✅ native + `.codex/hooks.json` merge | **Full**¹ |
| **Copilot** | ✅ native (`SKILL.md`) | ✅ native (web on CLI/app) | ❌ tool-side | ⚠️ user-scope fires; repo-scope trust-gated | **Partial** |
| **Cursor** | ✅ native | ⚠️ native, no tool allowlist | ✅ native | ✅ native + `.cursor/hooks.json` merge | **Full**² |
| **Gemini CLI** | ✅ native | ✅ native (tool allowlist mapped) | ✅ native | ✅ native + `.gemini/settings.json` merge | **Full**³ |
| **Antigravity CLI** | ✅ native (`.agents/skills/`) | ⚠️ native, documented tools only | ❌ tool-side | ❌ dropped | **Partial**⁴ |
| **Kiro CLI** | ✅ native | ✅ native | ❌ tool-side | ✅ body + wiring | **Near-full** |
| **Kiro IDE** | ✅ native | ✅ native | ❌ tool-side | ⚠️ bodies + `.kiro.hook` events; embedded wiring dropped | **Partial** |
| **Any `AGENTS.md` reader** (…) | ➖ via `AGENTS.md` | ❌ | ❌ | ❌ | **Universal layer** |

**Legend.** ✅ native — projected to a tool-native file. ➖ — delivered through the shared `AGENTS.md` universal layer, not a per-tool file. ⚠️ — projected but with a runtime caveat (see the note). ❌ — not projected.

¹ "Full" bar slash commands — a tool-side limit for Codex and Kiro. Claude Code, **Cursor**, and **Gemini CLI** are the three tools that project commands natively (see the note on commands).

² Cursor projects all five primitives, including native slash commands and hooks. The one fidelity caveat is the subagent **tool allowlist** — see the note below.

³ Gemini CLI projects all five primitives natively, and — unlike Cursor — Gemini has a real per-agent tool allowlist, so the source `tools:` is **kept and name-mapped** to Gemini's tool ids (no fidelity loss). The source `AGENTS.md` is bridged into Gemini's context discovery via a managed `context.fileName` entry in `.gemini/settings.json`. See the gemini-full-parity note below.

⁴ Antigravity CLI (`agy`) receives skills and subagents only. Subagents land in `.agents/agents/` at repo scope and `~/.gemini/config/agents/` at user scope. Commands and hooks are dropped. The Antigravity facts on this page come from Google's documentation and release notes, not a live `agy` run, so they are **unverified** until an operator check confirms them. See the Antigravity note below.

## What "Universal layer" means

Every tool in the matrix — and any future tool that reads `AGENTS.md` — inherits the **universal layer**: the `AGENTS.md` conventions, the source-of-truth map, and the work-loop discipline, inlined as text the agent reads on every session. That is the floor, and it is the same everywhere. The columns above are what each tool gets *on top of* that floor as tool-native primitives. A tool with no native primitives still runs the loop through `AGENTS.md`; it just doesn't get per-tool subagent/command/hook files. (Gemini CLI used to be such a tool — it is now a full-parity adapter, and still reads `AGENTS.md` via the `context.fileName` bridge.)

## Per-tool caveats

- **Slash commands project to Claude Code, Cursor, and Gemini CLI; they're dropped on the others — and that's a tool limit, not a catalogue gap.** Codex deprecated custom prompts in favour of skills (which the catalogue *does* project to Codex, at `.agents/skills/`); the Copilot CLI won't load custom slash-command files by design — prompt files were superseded by skills there too (copilot-cli#618/#1113), and the catalogue projects Copilot skills as instruction files (`.github/instructions/`); and Kiro ships no standalone command-file primitive for the catalogue to project (Kiro IDE still surfaces slash commands via manual-trigger hooks and `inclusion: manual` steering). So on those tools what drops is the *slash invocation*, not reusable prompt content — that lives on as skills. **Cursor** and **Gemini CLI**, by contrast, read native command files (`.cursor/commands/<name>.md`; `.gemini/commands/<...>/<name>.toml`), so the catalogue projects commands there natively. The contract marks `command` as `dropped` for the rest rather than inventing one; when a tool ships command files, the mapping is added and tested — not projected speculatively.
- **Gemini CLI — full parity, tool allowlist kept.** Gemini projects all five primitives to `.gemini/*` at repo and user scope. Unlike Cursor, Gemini has a real per-agent tool allowlist, so the source `tools:` is **kept and name-mapped** to Gemini tool ids (`Read`→`read_file`, `Bash`→`run_shell_command`, …); `model` tiers map to the Gemini 4 line (see [Other subagent models](#other-subagent-models)). Commands serialise to TOML (`prompt` + optional `description`), fail-closed on positional `$N` args. Hook wiring and a managed `context.fileName = ["AGENTS.md", "GEMINI.md"]` bridge land in one `.gemini/settings.json` merge, so the repository's `AGENTS.md` is read.
- **Antigravity CLI — least-privilege subagents, unverified on a live host.** Install with `--adapter antigravity`, or save it as your default adapter. agentbundle never picks it automatically, because `~/.gemini/` exists for Gemini CLI users too. Subagent `tools` map only to names Google documents (`Read`→`read_file`, `Bash`→`run_command`, `Grep`→`grep_search`, `Glob`→`find_by_name`, …). An unmapped tool such as `WebFetch` is dropped with a log line. A subagent whose declared tools all fail to map is skipped, because an omitted list gives every default tool. A subagent is also skipped when its frontmatter uses a key Antigravity would honour but agentbundle cannot carry, such as `permissionMode` or `hooks`, or a layout YAML could read differently; the build logs each skip. Two risks are accepted until the operator check runs:
  - A listed `tools` set may not remove `agy`'s default tools, so a read-only subagent could still hold tools its source did not grant.
  - Whether `run_command` runs sandboxed by default is unverified.

  Packs that list `antigravity` need agentbundle 0.62.2 or later; upgrade agentbundle before upgrading those packs, because older releases refuse them.[^antigravity-subagents]
- **Cursor — subagents have no per-agent tool allowlist.** Cursor subagents inherit all parent tools, so the source `tools:` allowlist is dropped on projection; for a non-mutating agent (one declaring none of `Edit`/`Write`/`MultiEdit`/`NotebookEdit`) the catalogue derives `readonly: true` so reviewer/retrieval subagents stay least-privilege, and a mutating agent inherits all tools (no `readonly` emitted). Documented degradation.
- **Copilot — subagents get the `web` tool on the CLI + app.** Custom Copilot agents resolve `WebFetch`/`WebSearch` to Copilot's `web` tool (the custom-agents reference documents `web` aliasing both), so the `research` pack's retrieval subagents keep live web access — they are **not** degraded. The only non-coverage is the Copilot **cloud agent** (served via repo `.github/` only), which has no `web` tool. An earlier "no web tool" finding came from a confounded CLI 1.0.59 probe.
- **Copilot — repo-scope hooks load only when the folder is trusted.** Repo-scope `.github/hooks/*.json` wiring is byte-correct and correctly placed, and `.github/hooks/` *is* a loaded hook source in the current CLI — but loading is **conditional** on folder-trust, and in prompt mode (`-p`) on an opt-in, per the copilot-cli changelog (1.0.8 / 1.0.41 / 1.0.51). The AC23 acceptance smoke on CLI 1.0.60 saw the repo-scope hook not fire while the identical **user-scope** hook (`~/.copilot/hooks/`) did — the trust gate is the likely cause, not a scope-wide regression. One open conditional bug also skips repo hooks on `--resume` ([copilot-cli#1503](https://github.com/github/copilot-cli/issues/1503)). Re-checked against CLI 1.0.61 (2026-06-09); tracked in the `copilot-full-parity` follow-ons.
- **Kiro IDE — hooks split three ways.** Hook *bodies* project (to `tools/hooks/`), and standalone `.kiro.hook` IDE-event files **do** project now — the `kiro-ide-hook` primitive is active (`.kiro/hooks/<pack>--<name>.kiro.hook`, full IDE event vocabulary; verified by the Q6 probe on 2026-06-01). What drops is **agent-embedded** hook-wiring: the IDE loader silently drops any agent carrying a `hooks` key, so packs expressing hooks through the cross-adapter `hook-wiring` primitive get less here than on **Kiro CLI**, which retains it. Both Kiro targets also read the universal `AGENTS.md` layer via Kiro steering.

## Codex subagent models

Agent sources use portable tiers. Agentbundle maps them centrally in
[`contracts/adapter.toml`](../../../contracts/adapter.toml) and ships a matching
copy with the CLI:

| Source tier | Codex model | Reasoning effort |
| --- | --- | --- |
| `opus` | `gpt-6.2-astra` | `high` |
| `sonnet` | `gpt-6.2-sol` | `medium` |
| `haiku` | `gpt-6-luna` | `medium` |

This keeps reviewers on Astra, implementers on Sol, and lightweight helpers on
Luna when their source declares the matching tier. Model access depends on the
signed-in account, client, and Enterprise workspace settings. A generated model
setting does not grant access.[^codex-model-access]

OpenAI does not document a per-family `latest` alias for Codex custom agents.
Keep model IDs in the central mapping and rebuild or upgrade the installed
agents when that mapping changes. Existing sessions may need to restart to load
the updated files. Do not replace the IDs with guessed aliases.

For inheritance instead, omit `model` from the source agent. Agentbundle then
omits both `model` and `model_reasoning_effort`. Codex resolves these from the
spawn request, the `[agents]` defaults, or the parent session. An explicit model
in a custom agent file takes precedence over those defaults.[^codex-subagents]
Inheritance follows the selected model; it does not select the latest member of
a particular family.

Check the account's available models with Codex's `/model` picker or its
app-server `model/list` endpoint. The endpoint also reports supported reasoning
efforts. Public model announcements alone do not prove workspace access.[^codex-model-list]

[^codex-model-access]: [OpenAI: workspace model availability](https://learn.chatgpt.com/docs/enterprise/workspace-model-availability).
[^codex-subagents]: [OpenAI: custom agents and model precedence](https://learn.chatgpt.com/docs/agent-configuration/subagents#custom-agents).
[^codex-model-list]: [OpenAI: list available models](https://learn.chatgpt.com/docs/app-server#list-models-modellist).

## Other subagent models

The same central mapping sets the model for Gemini CLI, Antigravity CLI, Kiro and Copilot agents:

| Source tier | Gemini CLI | Antigravity CLI | Kiro IDE | Kiro CLI | Copilot |
| --- | --- | --- | --- | --- | --- |
| `opus` | `gemini-4-carbon` | none (inherits) | `claude-opus-5.5` | `claude-opus-5.5` | `claude-opus-5.5` |
| `sonnet` | `gemini-4-neon` | `flash` | `claude-sonnet-5.5` | `claude-sonnet-5.5` | `claude-sonnet-5.5` |
| `haiku` | `gemini-4-hydrogen` | `flash` | `claude-haiku-5.5` | `claude-haiku-5.5` | `claude-haiku-5.5` |

On every tool here, a source value outside the map writes no `model` field, so the
tool uses its own default. Cursor passes `model` through unchanged.

- **Gemini CLI** still serves paid Gemini API keys, Gemini Enterprise, and Code
  Assist Standard and Enterprise. Since 2026-06-18, free and Pro/Ultra accounts use
  Antigravity CLI instead, which the `antigravity` adapter targets.[^gemini-cli-transition]
  Gemini CLI's own README says its harness "isn't tuned for Gemini 4+".[^gemini-cli-readme]
- **Antigravity CLI** documents `flash`, `pro` and `inherit` for subagents. An `opus`
  agent writes no `model`, so it inherits the user's main model; `pro` is not used
  because on Google accounts it is the same Hydrogen model at higher effort.
- **Kiro** documents model display names, not IDs. The mapping uses Kiro's dotted
  ID form, which has not been confirmed against a live Kiro host. If Kiro rejects
  an ID, omit `model` from the source agent so Kiro uses its default.
- **Copilot** agents installed by `agentbundle install` carry the mapped `model`.
  If the account cannot use that model, Copilot falls back to the session model
  instead of failing.[^copilot-models] Agents installed through the Copilot plugin
  route carry no `model` and inherit the session model.

[^gemini-cli-transition]: [Google: transitioning Gemini CLI to Antigravity CLI](https://developers.googleblog.com/en/an-important-update-transitioning-gemini-cli-to-antigravity-cli/).
[^gemini-cli-readme]: [Gemini CLI README](https://github.com/google-gemini/gemini-cli).
[^antigravity-subagents]: [Antigravity: subagents](https://antigravity.google/docs/subagents/) and [Antigravity CLI releases](https://github.com/google-antigravity/antigravity-cli/releases).
[^copilot-models]: [GitHub: Copilot CLI supported models and custom-agent fields](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference#supported-models).

## Choosing a tool

- Want the whole loop with every primitive? **Claude Code** or **Cursor** (Cursor projects skills, subagents, slash commands, and hooks natively; the only fidelity loss is the per-agent tool allowlist, replaced by a derived `readonly` flag).
- Terminal-native with near-full parity? **Codex** or **Kiro CLI** (you lose only slash commands, which those tools don't have).
- On **Antigravity CLI**, expect skills and least-privilege subagents; commands and hooks do not install, and the subagent tool behaviour is unverified until the operator check runs.
- On **Copilot**, expect skills (native `SKILL.md`) + subagents (with web on the CLI + app) + user-scope hooks to work, and plan around the repo-hook caveat above.
- On any other `AGENTS.md`-aware tool, you still get the loop and the conventions through the universal layer — just no tool-native extras.
