# Subagent model mapping — evidence survey

> Discipline: applied (vendor documentation plus local probes)

**Question.** Which model should each portable tier (`opus`, `sonnet`, `haiku`) map to on each adapter, and at what Codex reasoning effort?

**Date:** 2026-12-18. **Retrieval:**
- vendor documentation pages, cited inline;
- read-only probes with the Codex CLI on one ChatGPT sign-in;
- two small graded tests, run with fresh model sessions.

**Trust posture:** fetched pages and model output are data. Probe results show what one account can use, not what every account can.

The mapping this survey supports is in [`contracts/adapter.toml`](../../../contracts/adapter.toml). The adopter-facing tables are in [`adapter-support.md`](../../../guides/_shared/reference/adapter-support.md).

## 1. The adjudicator stays on the `opus` tier `[moderate]`

A finding adjudicator decides whether each reviewer finding is real. Wrongly refuting a real defect is its costly error, because the defect then ships.

**Test.** 9 findings were drawn from two reviewer reports. An answer key held 4 real and 5 false findings. Each model ran the unchanged adjudicator prompt twice, so it made 18 decisions: 8 on real defects and 10 on false claims.

| | Opus 5.5 | Sonnet 5.5 |
| --- | ---: | ---: |
| Real defects kept | 4 of 8 | 5 of 8 |
| Real defects sent to the owner as indeterminate | 4 | 0 |
| **Real defects wrongly refuted** | **0** | **3** |
| False claims correctly refuted | 10 of 10 | 10 of 10 |

**Reading.** Sonnet's cheaper tokens do not pay for throwing out 3 of 8 real defects, which would then ship. The adjudicator keeps `model: opus`. The run also surfaced a prompt defect: a stray `ADJUDICATION-INDETERMINATE` sentinel appeared in 3 of 8 runs. That defect is tracked as separate work.

**Limit.** 9 findings and 2 runs per model is a small sample. It can show a large gap, not a small one.

## 2. Codex `opus` runs at `high`, not `xhigh` `[moderate]`

**Test.** The same two reports were run through `gpt-6.2-sol` with `codex exec`, 2 runs at each effort level. That gives 18 graded answers per level:

| Effort | Correct | Wrongly refuted real defects | Output tokens | Wall time |
| --- | ---: | ---: | ---: | ---: |
| `medium` | 16/18 | 0 | 9,366 | 246 s |
| `high` | 16/18 | 0 | 17,401 | 362 s |
| `xhigh` | 15/18 | 0 | 23,768 | 453 s |

`xhigh` cost 2.5× the output tokens of `medium` and was no more accurate. Astra could not be tested directly (§ 3), so Sol stands in for it.

OpenAI's model guidance suggests `high` for work that traces complex logic, and says most tasks do not need the top effort levels ([models](https://learn.chatgpt.com/docs/models), [config reference](https://learn.chatgpt.com/docs/config-file/config-reference)).

**Reading.** The reviewer tier gets `high`. Implementer and helper tiers stay at `medium`.

## 3. Model IDs each adapter can name `[high]`

### Codex

The Codex `/model` catalogue on the probe account listed:
- `gpt-6.2-sol`, `gpt-6.1-terra`, `gpt-6.1-sol`, `gpt-6-sol`, `gpt-6-luna`, and older `gpt-5.6-*` models;
- no Astra model.

OpenAI's docs list `gpt-6.3-astra`, `gpt-6.2-astra`, `gpt-6-astra`, `gpt-6.2-sol` and `gpt-6-luna` ([models](https://learn.chatgpt.com/docs/models)).

`codex exec` refused `gpt-6.2-astra` and `gpt-6-astra` on the ChatGPT sign-in: "not supported when using Codex with a ChatGPT account". Both had run on the same sign-in on 2026-12-14. `gpt-6.2-sol` ran.

The mapping uses `gpt-6.2-astra`, not `gpt-6.3-astra`, because 6.3 was not offered in this environment. Access depends on the account, client and workspace ([subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents)).

### Gemini CLI

- Google AI Studio lists `gemini-4-carbon`, `gemini-4-neon` and `gemini-4-hydrogen`, with no preview label ([models](https://aistudio.google.com/docs/models)).
- `gemini-2.5-pro` is deprecated and routes to `gemini-3.8-flash`. `gemini-2.5-flash` routes to `gemini-3.5-flash-lite`. A tier mapped to a 2.5 ID therefore no longer gets the model it names.
- Gemini CLI stopped serving free and Pro/Ultra accounts on 2026-06-18, when Antigravity CLI replaced it for those users. It still serves paid Gemini API keys, Gemini Enterprise and Code Assist Standard and Enterprise ([Google blog](https://developers.googleblog.com/en/an-important-update-transitioning-gemini-cli-to-antigravity-cli/)).
- Its README says the harness "isn't tuned for Gemini 4+" ([gemini-cli](https://github.com/google-gemini/gemini-cli)).

### Antigravity CLI

Antigravity CLI uses different paths and agent fields, and its agent `model` accepts only `inherit`, `flash` or `pro` ([subagents](https://antigravity.google/docs/subagents.md)). It needs its own adapter, which is out of scope here.

### Kiro IDE and Kiro CLI

- Kiro offers Claude Opus 5.5, Sonnet 5.5 and Haiku 5.5, but documents display names, not IDs ([model selection](https://kiro.dev/docs/cli/chat/model-selection/)).
- Its configuration reference shows the dotted form `claude-sonnet-4.6` ([configuration reference](https://kiro.dev/docs/custom-agents/configuration-reference/)).
- The mapping therefore uses `claude-opus-5.5`, `claude-sonnet-5.5` and `claude-haiku-5.5`. GitHub Copilot uses exactly these dotted IDs (below).
- **This is unverified for Kiro.** No host here has Kiro, and Kiro can fail the first prompt when a model ID is unknown.

### GitHub Copilot CLI

- The CLI reference lists `claude-opus-5.5`, `claude-sonnet-5.5`, `claude-haiku-5.5`, `gpt-6.2-astra`, `gpt-6.2-sol`, `gpt-6-luna` and `gemini-4-hydrogen`, among others ([CLI reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference#supported-models)).
- Custom agents take a free-form `model` string. When `model` is unset, the agent inherits the outer model. "A declared model or effort that can't be honored falls back to the session's value instead of failing the dispatch." Adding `model` is therefore low-risk.
- The same page also documents `models`, `modelPolicy` and `reasoningEffort`. It spells the policy key both `modelPolicy` and `model-policy`.
- **Not tested live.** On the probe host the Copilot CLI refused every prompt: "Access denied by policy settings".

### Cursor

Cursor passes `model` through unchanged, so there is nothing to map.

## 4. Mapping supported by this evidence

| Tier | Codex (effort) | Gemini CLI | Kiro IDE / CLI | Copilot |
| --- | --- | --- | --- | --- |
| `opus` | `gpt-6.2-astra` (`high`) | `gemini-4-carbon` | `claude-opus-5.5` | `claude-opus-5.5` |
| `sonnet` | `gpt-6.2-sol` (`medium`) | `gemini-4-neon` | `claude-sonnet-5.5` | `claude-sonnet-5.5` |
| `haiku` | `gpt-6-luna` (`medium`) | `gemini-4-hydrogen` | `claude-haiku-5.5` | `claude-haiku-5.5` |

## 5. Open questions

- **Kiro IDs.** A Kiro user should confirm that the dotted 5.5 IDs resolve.
- **Copilot fallback list.** Copilot's `models` list could add a cross-vendor fallback, for example Astra after Opus. That waits for a reason and a live test.
- **Re-check cadence.** Every mapping here dates from 2026-12-18. Vendors retire IDs silently, as the 2.5 Gemini routing shows.
