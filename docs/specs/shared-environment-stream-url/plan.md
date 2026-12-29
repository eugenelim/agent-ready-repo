# Plan: Shared environment session ID in any streamUrl value

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (version bump, pack tests); the shared-environment plan's conformance constraints (Python 3.9, ruff clean).

## Approach

Keep the `SESSION_STREAM` skip, and skip only when the match is neither in a URL nor in a `streamUrl` value.

## Design (LLD)

- **A walk back from the match.** The scan runs on the unescaped text, so an escaped inner JSON string reads like plain JSON. From the last quote, whitespace or angle bracket before the match, `_in_stream_url` steps back over an optional opening quote, whitespace, a `:` or table `|`, whitespace and an optional closing quote, and then needs exactly `streamUrl` with no letter, digit, `_` or `-` before it. Every step stays within `STREAM_URL_REACH` (2048) characters of the match, so each match reads a bounded stretch of text.

## Tasks

### T1 — Fix and release

- **Spec mapping:** AC1–AC4.
- **Verification mode:** Behavior pin, red before green, plus mutation proof on the new check.
- **Depends on:** none
- **Tests:** `StreamUrlValueTests` in `test_session_accounting.py`; version pins and gates.
- **Done when:** Tests and gates pass.

## Changelog

- 2026-12-23: owner approved fixing #1827 as 1.4.1.
- 2026-12-23: AC1–AC3 sharpened in shaping and security review: an exact `streamUrl` key, the key/value table row and an indented YAML value are covered, and the uncovered value shapes are stated.
