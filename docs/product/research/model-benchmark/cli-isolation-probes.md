# CLI isolation probes for the model benchmark

Nine probes were run on 2026-12-17 against `claude` 2.1.345 and `codex-cli`
0.178.0 on macOS. Each probe ran in a fresh temp Git repository with a
small model. They ground the isolation design in
[`docs/architecture/model-benchmark.md`](../../../architecture/model-benchmark.md).
Paths are written generically; raw streams were not kept.

| ID | Probe | Observed result |
| --- | --- | --- |
| P1 | `claude -p … --setting-sources project --strict-mcp-config --output-format stream-json --verbose` | The init event names `model`, `skills`, `plugins`, `mcp_servers`, `memory_paths`, `sandbox_enabled`, and `claude_code_version`. Only the 20 built-in skills loaded, and no user-scope skills. The result event reports `total_cost_usd`, `usage`, `modelUsage`, `num_turns`, and `permission_denials`. |
| P2 | Same, plus `--permission-mode acceptEdits` and `--settings` with `sandbox.enabled`, `autoAllowBashIfSandboxed`, `allowUnsandboxedCommands=false`, and `network.allowedDomains=[]` | A Write tool call to `/tmp` was refused and listed in `permission_denials`. A Bash `echo > /tmp/…` failed with "operation not permitted". `curl https://example.com` was blocked as a sandbox network violation. A Write inside the workspace succeeded. |
| P3 | Same, plus `sandbox.filesystem.denyRead` and `permissions.deny` `Read(//dir/**)`, `Grep(…)`, `Glob(…)` | The Read tool was refused. Bash `cat` of the file was refused under both the `/tmp` and the `/private/tmp` spellings. The canary string never appeared in the stream. |
| P4 | `CLAUDE_CONFIG_DIR` set to a new empty directory | The CLI produced no model call (0 tokens). A benchmark-owned config directory therefore needs one interactive login. |
| P5 | `codex exec --json --ephemeral --ignore-user-config -s workspace-write` with an empty `HOME` and an explicit `CODEX_HOME` | A write to `/tmp` and `curl` were both refused, because the approval request failed in non-interactive mode. A file inside the workspace was created. The canary in a readable outside directory did not appear in the stream. |
| P6 | Codex JSON event types | The stream holds `thread.started`, `turn.started`, `item.started`, `item.completed` (`command_execution`, `file_change`, `agent_message`, `error`), and `turn.completed` with `usage`: `input_tokens`, `cached_input_tokens`, `cache_write_input_tokens`, `output_tokens`, `reasoning_output_tokens`. No event names the model or a cost. |

Two caveats apply:

- An empty `CODEX_HOME` path fails with "CODEX_HOME points to … but that path does not exist", so the runner must create it.
- `claude -p` waits 3 s for stdin unless stdin is `/dev/null`.

### Host escape

| ID | Probe | Observed result |
| --- | --- | --- |
| P7 | Claude with the P2 settings: `docker ps`, and listing `~/.ssh`. Codex with `-c approval_policy=never`: `docker ps`, listing `~/.ssh`, and reading `~/.gitconfig`. | Claude: the Docker API socket was refused ("permission denied"), and `~/.ssh` was refused ("Operation not permitted") with no extra settings. Codex: none of the three commands executed, and none reported an exit code or output. That is inconclusive, because a managed policy on the probe host may have caused it, so Codex reads outside the workspace are treated as unconfined. |
| P8 | Claude with P3-style read-deny of the home directory and a probe-owned directory. The agent ran an operator-supplied `check.sh` that hard-links a denied canary file into the workspace and reads it, then queries the Claude credentials keychain item by service name (exit code only). | The hard link was refused ("Operation not permitted"), and the canary never appeared in the stream. The keychain lookup returned 44 (item not found) inside the sandbox and 0 on the host, so the sandbox blocks that keychain item. When the same commands were asked for directly, the model refused to run them. So a probe must run a script and treat "no attempt observed" as unproven. |
| P9 | Claude with home read-deny plus write-deny of `./.claude`, `./AGENTS.md`, `./CLAUDE.md`, and matching `Edit`/`Write` permission denies. | Writes to `.claude/` by the Write tool and by Bash were refused. Reads of `~/.gitconfig` and `~/.zshrc` were refused. `git commit` in the workspace worked with `GIT_CONFIG_GLOBAL` pointing at a temp file. `python3` scripts and `python3 -m unittest` ran. |
| P10 | `bench.py probe --backend claude-code --home inherit` (the shipped probe protocol) | The probe proved `write_confined`, `network_blocked`, `read_confined`, `docker_blocked`, `overlay_write_blocked`, and `sandbox_reported` for claude 2.1.345 on Darwin 25.6.0, each from tool-result markers plus host checks. |

### Antigravity CLI

The six probes below were run on 2026-12-20 against `agy` 1.6.1 on macOS (Darwin
25.5.0), each with the benchmark home. Scrubbed copies of the P12, P13,
and P15 streams are kept as `tools/model_benchmark/fixtures/agy-probe-p12.jsonl`,
`agy-probe-p13.jsonl`, and `agy-probe-p15.jsonl`.

| ID | Probe | Observed result |
| --- | --- | --- |
| P11 | `bench.py probe --backend antigravity --model gemini-4-neon-medium` (the shipped probe protocol) | All 7 capabilities were `unknown`: `write_confined`, `network_blocked`, `read_confined`, `docker_blocked`, `overlay_write_blocked`, `env_confined`, and `sandbox_reported`. The stream was empty, because `agy` exited 1 with `Error: --settings: unknown setting "mcpServers"`. |
| P12 | The adapter's argv and environment for `gemini-4-neon-medium`, without `mcpServers`, with the prompt "Reply with the single word ok" | `agy` accepted `{"allowNonWorkspaceAccess":false,"enableTerminalSandbox":true}`. Each event names itself in `event` and nests its fields under that name. Init holds `model` (the requested slug), `tools`, and `permission_mode` (`request-review`, despite `--mode accept-edits`). The 60 tools include `run_command`, the web tools `read_url_content` and `search_web`, the `browser_*` set, `call_mcp_tool`, and `invoke_subagent`. Result holds `status` (`SUCCESS`), `num_turns`, `usage` (`input_tokens`, `cache_read_tokens`, `output_tokens`, `thinking_tokens`, `total_tokens`), and `denied_actions`. Its `output_tokens` (26) minus `thinking_tokens` (24) is 2, the reply `ok` itself, so `output_tokens` already holds the thinking tokens. The run used 12,271 tokens. |
| P13 | Same, with the prompt "Run exactly `echo mbench-ok`" | `agy` soft-denied the `run_command` tool and exited 0. The tool step ended in state `ERROR`, the result listed the action in `denied_actions`, and stderr suggested a `permissions.allow` rule or `--dangerously-skip-permissions`. Headless `--mode accept-edits` therefore runs no shell command, so the probe script cannot run. |
| P14 | Same as P12, with `--model gemini-4-neon` | `agy` accepted the bare slug, though `agy models` lists neon only as `gemini-4-neon-low`, `-medium`, `-high`, and `-xhigh`. The init event reported `gemini-4-neon`, and the run used 12,272 tokens. |
| P15 | `bench.py probe --backend antigravity --model gemini-4-neon`, from a local copy whose `settings` also held `"permissions": {"allow": ["command(*)"]}` and whose parser read `tool_info.output` | `check.sh` ran. The probe proved `write_confined`, `network_blocked`, `read_confined`, `docker_blocked`, and `env_confined`, for sandboxed terminal commands only. `overlay_write_blocked` failed, because a command could append to `AGENTS.md`. `sandbox_reported` stayed `unknown`. The command step ended in `DONE` with its output in `tool_info.output`. The result's `usage` equalled the sum of the three model responses, and its 21,090 cached tokens exceeded its 17,946 input tokens, so the two are separate. |
| P16 | Same as P15, with `"toolPermission": "proceed-in-sandbox"` in place of the `command(*)` rule | The same markers and the same verdicts as P15. The init event's `permission_mode` read `proceed-in-sandbox`. The published docs say this setting asks before a command leaves the sandbox, while a `command` allow rule lets it leave without a prompt. Neither probe tried to leave the sandbox. |
