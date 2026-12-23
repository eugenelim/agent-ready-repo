# Plan: Shared environment session ID in any streamUrl value

- **Spec:** [`spec.md`](spec.md)
- **Status:** Approved
- **Repository anchors:** `packs/AGENTS.md` (version bump, pack tests); the shared-environment plan's conformance constraints (Python 3.9, ruff clean).

## Approach

Keep the `SESSION_STREAM` skip, and skip only when the match is neither in a URL nor in a `streamUrl` value.

## Design (LLD)

- **Where the value starts.** The scan runs on the unescaped text, so an escaped inner JSON string reads like plain JSON. The value starts after the last quote, space or angle bracket before the match, within 2048 characters, the same look-back `_in_url` uses. The text just before that start must end in a `streamUrl` key, a `:`, and an optional opening quote.

## Tasks

### T1 — Fix and release

- **Spec mapping:** AC1–AC4.
- **Verification mode:** Behavior pin, red before green, plus mutation proof on the new check.
- **Depends on:** none
- **Tests:** `StreamUrlValueTests` in `test_session_accounting.py`; the existing bare-words case (`"note": "data-channel/..."`); version pins and gates.
- **Done when:** Tests and gates pass.

## Changelog

- 2026-12-23: owner approved fixing #1827 as 1.4.1.
