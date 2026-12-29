# Plan: Shared environment address detector limits

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (version bump, eval harness, test cost); ADR-0071 (tests under `packs/platform-engineering/tests/`); `envlib._matches` IPv4 and IPv6 passes and `classify`; existing pins in `test_envlib.py` (`check_scan`).

## Approach

One code task, then docs and release. The IPv6 pass changes from "trim a run until something parses as global" to "try anchored candidates and classify by the public rule"; the IPv4 pass adds trimmed variants.

## Constraints

- ADR-0071: tests live in `packs/platform-engineering/tests/skills/shared-environment/`.
- Standard library only; Python 3.11 is the lowest CI interpreter, and `ipaddress.is_global` differs across versions for some ranges, so the public rule never relies on it outside `2000::/3`.
- Shipped pack text cites no internal records.

## Design (LLD)

- **IPv6 public rule (`classify`)**: parse the value; a `%` ends the `IPV6` run, so a zone suffix is never part of a candidate and stays in the text. Embedded IPv4 values: `ipv4_mapped`; `sixtofour`; both `teredo` addresses; the low 32 bits under `64:ff9b::/96`, `64:ff9b:1::/48` or `::ffff:0:0:0/96`, or when the top 96 bits are zero and the value is above `::1`. Public if any embedded value is global; else public when in `2000::/3` and either in a hard-coded kept block (`2001:1::1/128`, `2001:1::2/128`, `2001:3::/32`, `2001:4:112::/48`, `2001:20::/28`, `2001:30::/28`) or outside the hard-coded `2001::/23`, `2001:db8::/32`, `2002::/16`, `3fff::/20`. An IPv4 value is public when `is_global` or it is `192.0.0.9` or `192.0.0.10`, the two addresses whose status changed across 3.11 patch releases. A listed address still wins as `listed-ip`.
- **IPv6 candidates**: within each `IPV6` run, a start is any position where `(?i)[23][0-9a-f]{3}:|0{1,4}:|::|64:ff9b:` matches, found with a lookahead so starts may overlap. From each start a grammar walk reads up to eight groups of at most four hex digits with at most one `::`, and yields only syntactically complete ends: each group end; the one-to-four-digit cuts of a group glued to further hex (the walk stops there); and a dotted IPv4 tail with each last-octet length. Ends are tried longest first; the first public one is flagged. No start is skipped because of an earlier non-public parse. The AWS type and ARN prefix skip and its regexes are removed, since the public rule already spares that text; `span_overlap_test` loses its only caller and goes with its test.
- **IPv4 candidates**: starts are found with a lookahead form of `IPV4`, so matches may overlap (`10.8.8.8.8` yields `10.8.8.8` and `8.8.8.8`) and a digit glued on the left is covered by the next start. For each, classify the match, then variants with one or two trailing digits dropped from the last octet and with leading zeros stripped from each octet; flag the first public variant.
- **Why the bound holds**: one IPv6 start per character at most, and at most 15 ends per start (one `::`, eight group ends, three extra cuts, three dotted tails); one IPv4 start per character with four variants.
- **Evidence**: a throwaway prototype of this design (not committed) met the AC7 span property on 6,000 generated runs with the widened token set (about half the runs hold an oracle hit), and stayed at no more than 1.0 IPv6 parse attempts per character on the AC8 runs.

## Construction tests

`DetectorTests` in `test_envlib.py` calls `envlib.scan_text` and `envlib.redact_text` directly and checks hit kinds, following the existing `check_scan` pins and their made-up public-range values. AC7's oracle tries every substring of each run with the same public rule and the end rule AC7 states, then checks span overlap both ways; the generator draws from a fixed token list with `random.Random(seed)`. AC8 patches `envlib.ipaddress.ip_address` (or the parse helper the code uses) with a counting wrapper.

## Durable-output map

| Spec output | Task |
| --- | --- |
| Operations (`formats.md`) | T2 |
| Skill evaluation | T2 |
| Release history | T2 |

## Tasks

### T1 — Detector and tests

- **Depends on:** none
- **Spec mapping:** AC1–AC8 and the AC9 pins.
- **Verification mode:** TDD.
- **Tests:** `DetectorTests`; the existing `test_envlib.py`, `test_session_prefix.py` and `test_capture*.py` scan pins stay green; the class also passes under `uv run --python 3.11`.
- **Done when:** those pass and lint is clean.

### T2 — Docs, eval and release

- **Depends on:** T1
- **Spec mapping:** AC9–AC11.
- **Verification mode:** goal-based.
- **Tests:** the `formats.md` content pin; changelog validate; roster pin; `make lint-ruff lint-mypy`; `make precheck PRECHECK_ARGS="--with-tests --base origin/main"`.
- **Done when:** those exit 0.

## Rollout

Patch release 1.5.2. Redacted output can change for the same input where the detector now flags or stops flagging text; no stored format records detector results.

## Risks

- Hex-and-colon text shaped like a `2000::/3` address is still flagged; AC9 pins it as known.
- Text dense in ARNs scans about 2.6 times slower than before (1.9 MB of session ARNs: 0.36 s to 0.94 s), because each `::` is now a candidate start where the removed ARN-prefix skip used to drop it. The cost stays linear and within AC8, and a pattern-based skip would reopen the blind spots the public rule closed, so the cost is accepted.

## Changelog

- 2026-12-29: owner approved the spec after six review rounds (shaping 6, 5, 3, 2, 1, 0; security 5, 4, 2, 1, 1, 0).
