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
