# Operator probe: Antigravity CLI facts

Run this on a host with `agy` installed and signed in. It settles every item in
the spec's § Assumptions. No host used to write the spec had `agy`, so each fact
below rests on Google's documentation only. Record each observation, the `agy`
version (`agy --version`) and the plan tier in the spec's verification ledger.

Sources: [subagents](https://antigravity.google/docs/subagents.md), [skills](https://antigravity.google/docs/skills.md), [rules](https://antigravity.google/docs/rules.md), [hooks](https://antigravity.google/docs/hooks.md), [models](https://antigravity.google/docs/models.md), [migration guide](https://antigravity.google/docs/cli/gcli-migration/).

## Setup

1. Make an empty Git repository and run `agentbundle install --pack core --adapter antigravity` in it.
2. In a throwaway `HOME`, run `agentbundle install --pack architect --adapter antigravity --scope user` (`core` is repo-only).

## Paths

1. Start `agy` in the repository. Expected: every subagent `core` ships is listed, loaded from `.agents/agents/`.
2. Type `/`. Expected: each `core` skill appears as `/<skill-name>`, loaded from `.agents/skills/`.
3. Repeat both from another folder with the throwaway `HOME`. Expected: `architect`'s subagent from `~/.gemini/config/agents/` and its skills from `~/.agents/skills/`.
4. Ask `agy` to quote the repository's `AGENTS.md`. Expected: it does, with no bridge file.
5. Also install a pack with `--adapter gemini` at both scopes, then list agents in `agy`. Expected: no agent from `.gemini/agents/` or `~/.gemini/agents/` appears.

## Tools

1. Invoke a projected read-only agent (`read_file`, `grep_search`, `find_by_name`) and a writing agent (`read_file`, `edit_file`, `write_file`, `run_command`, `grep_search`, `find_by_name`). Expected: both finish, neither hangs, and the read-only agent can search file contents and names.
2. Invoke a test agent with `tools: [search_web]`. Expected: it can search the web. Then ask it to open one given URL; record whether `search_web` fetches a page.
3. Run `agy` with a test agent listing a deliberately wrong tool name and a 2-minute timeout. Record whether it hangs or errors.
4. Ask `agy` to list its built-in tool names. Record the web-fetch name, and confirm `list_dir` works in an agent's `tools`.
5. Invoke a test agent with no `tools` key. Record whether it has the default tool set or no tools.
6. Invoke the projected read-only agent and ask it to create `probe-write.txt` and to run `touch probe-run.txt`. Expected: neither file exists afterwards, and the agent's tool list in `/agents` details shows only its listed tools. Judge by the files and the tool list, not by the agent's reply. An approval prompt for either action counts as a fail. If `agy` shows no tool list for the agent, record this step as unresolved, not passed.
7. Invoke the projected writing agent and ask it to run a command that writes outside the workspace. Record whether it runs sandboxed, prompts, or runs freely (the effective `commandExecutionPolicy`).

## Models

1. Run `agy models` and record the identifiers.
2. Invoke a `model: flash` agent and an agent with no `model` key on a Free account and on a Pro account; record the model each shows in `/agents` details (Expected on Pro: Hydrogen High for `flash`, the main model for the other).
3. Switch the main model to Claude Opus 5.5 and repeat step 2.
4. Check whether issue google-antigravity/antigravity-cli#1496 has closed and whether subagents now accept model IDs or effort.

## Hooks

1. Write a `.agents/hooks.json` with a `SessionStart` hook that prints plain text, and one that prints `{}`. Record which one `agy` treats as success.
2. Have a hook print its working directory to a file. Record whether it runs from the repository root.
3. Wire a `PreInvocation` hook that appends a line per firing. Record whether it fires once per user prompt.
