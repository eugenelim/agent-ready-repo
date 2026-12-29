# Spec: Shared environment address detector limits

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** none
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

The shared-environment public-address detector (`envlib._matches`, behind `scan_text`, `redact_text`, the redaction scan and the seal) treats an IPv6 value as public when it carries a public IPv4 address (IPv4-mapped, IPv4-translated, IPv4-compatible, 6to4, Teredo server or client, NAT64 `64:ff9b::/96` or `64:ff9b:1::/48`) or lies in `2000::/3` outside `2001::/23`, `2001:db8::/32`, `2002::/16` and `3fff::/20` (the IANA global blocks inside `2001::/23` stay public); an IPv4 address is public when `ipaddress` calls it global or it is `192.0.0.9` or `192.0.0.10`. It flags every substring that parses as a public value and ends at a group boundary or inside a hex run longer than four digits, overlapping matches included, at a bounded cost per character, and every limit that remains is listed in one docs section and pinned by a test, so an adopter knows a clean scan is not proof.

## What Changes

- `envlib.py`: the IPv4 and IPv6 passes of `_matches` and its `classify` helper.
- `test_envlib.py`: a `DetectorTests` class.
- `references/formats.md`: a `Public-address detection` section that is the single list of remaining limits.
- Eval query, patch release 1.5.2, roster pin, changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Operations | Adopters rely on the scan before sharing evidence | `references/formats.md` § Public-address detection | platform-engineering pack | AC9 | The section lists every remaining limit |
| Skill evaluation | Non-cosmetic pack change | `.apm/skills/shared-environment/evals/eval_queries.json` | platform-engineering pack | AC10 | A query covers it |
| Release history | A patch release | `docs/product/changelog.d/`; `pack.toml`, `plugin.json` at 1.5.2 | platform-engineering pack | AC11 | Fragment names 1.5.2 |

## Agent Rules

### Always do

- Spare IPv6 text only through the public rule in the Outcome; keep no pattern-based skip in the IPv6 pass.
- Keep the detector standard-library only, with the same result on Python 3.11 and later for every value the tests name.
- Use made-up values or well-known public service addresses in tests, as the existing scan pins do; never an address taken from a capture.

### Ask first

- Decoding base64, or any other encoding, inside the detector.
- Removing a kind (`public-ip`, `public-ipv6`, `ec2-dns`, `listed-ip`) or changing what a hit records.

### Never do

- Add a module, a dependency or a profile key.
- Copy any real address, host name or capture value into the repository.

## Testing Strategy

- AC1–AC4: TDD in a new `DetectorTests` class (`test_envlib.py`) calling `envlib.scan_text`; the cases the current detector gets wrong are red before the change, and the rest guard against regression.
- AC5 and AC6: regression guards.
- AC7: a differential test against a brute-force oracle over a fixed-seed generated corpus, comparing covered spans.
- AC8: an instrumented test that counts parse attempts.
- AC1–AC8 also pass under Python 3.11 (`uv run --python 3.11`) before closeout.
- Docs, eval and release: goal-based — a content pin, the changelog validator, the roster version pin, lint and `make precheck`.

## Acceptance Criteria

- [x] AC1 — `scan_text` flags as `public-ipv6` a public `2000::/3` address in lower, upper or mixed case, with or without a `%zone` suffix, when glued on the right to a dot and non-digit text (`2600:1f18::1.abc`), to three or more hex digits (`2600:1f18::abcdef0`), to letters, or to `:` and one to four hex digits; and when glued on the left to hex text of any length, to letters, to `::` (including before an uncompressed eight-group address), or to an AWS type name (`AWS::EC2::Instance2600:1f18::1`).
- [x] AC2 — `scan_text` flags as `public-ipv6` an IPv6 value carrying a public IPv4 address in hex form — IPv4-mapped (`::ffff:808:808`), IPv4-translated (`::ffff:0:808:808`), IPv4-compatible (`::808:808`), 6to4 (`2002:808:808::1`), Teredo with a public server or client, and NAT64 under `64:ff9b::/96` and `64:ff9b:1::/48` — including when followed by `:` and one to four hex digits (`::ffff:808:808:1bb`); and a value in each IANA global block inside `2001::/23` (`2001:1::1`, `2001:1::2`, `2001:3::/32`, `2001:4:112::/48`, `2001:20::/28`, `2001:30::/28`).
- [x] AC3 — `scan_text` does not flag `fe80::1`, `foo::bar`, `AWS::EC2::Instance`, `2001:db8::1`, `cafe:babe::1`, or a run of two-hex-digit groups joined by single colons (a key fingerprint).
- [x] AC4 — `scan_text` flags a public IPv4 address with one or two extra digits glued to its first or last octet, inside or outside the regex match (`9251.2.3.4`, `981.2.3.4`, `51.2.3.499`, `51.2.3.4999`), one written with a leading zero (`051.2.3.4`), and one that overlaps a non-public dotted quad (`10.8.8.8.8` holds `8.8.8.8`).
- [x] AC5 — after `redact_text`, `scan_text` finds nothing in the output for each AC1, AC2 and AC4 example.
- [x] AC6 — every address the existing pins in `test_envlib.py`, `test_capture_hardening.py` and `test_review_scale.py` expect flagged is still flagged with the same kind.
- [x] AC7 — on a fixed-seed corpus of at least 2,000 generated runs, drawn from address fragments, separators, letters, AWS type names, `%zone` suffixes, Teredo values with a private server, values in `192.0.0.0/24` and the IPv4 documentation ranges, the `2001::/23` blocks and `0064:ff9b`, with some runs upper-cased: every address character of each substring a brute-force oracle finds public (excluding a `%zone` suffix and end dots) lies inside the span of some `_matches` hit, and every such hit contains or overlaps an oracle-public substring. The oracle tries every substring of at most 45 characters (15 for IPv4) under the Outcome rule, allowing an end inside a hex group only when that group is longer than four digits.
- [x] AC8 — `_matches` makes at most 15 IPv6 parse attempts per character of a hex-and-colon run, and at most 4 IPv4 parse attempts per character of text, each on at most 45 characters, on runs of 100,000 characters of `:`, `::`, `::1`, `::f:`, `0:`, `2aaa:`, `::ffff:` and `2600:1f18::1.`, on 100,000 characters of `1.` and of `0.0.0.0` repeated, and on the AC7 corpus.
- [x] AC9 — `references/formats.md` § Public-address detection states the public rule and lists the remaining limits: only one layer of JSON `\u` escapes is decoded, and a second layer whose backslash is written as `\u005c`, base64, percent-encoding, HTML references and other address spellings are not; an IPv6 value outside the public rule is not flagged, such as `ff00::/8` multicast, unique-local and link-local values, and the non-global part of `2001::/23`; hex-and-colon text that parses as a public value is flagged, including an identifier such as `x::5db8:d822` that reads as an IPv4-compatible address and a link-local value such as `fe80::8ff:fe12:3456` when some part of it reads that way; so a clean scan is not proof. `DetectorTests` pins each listed limit, and a content pin checks the list.
- [x] AC10 — `evals/eval_queries.json` holds a query that should trigger the skill about what the redaction scan can miss.
- [x] AC11 — `pack.toml` and `.claude-plugin/plugin.json` carry version `1.5.2`, the roster pin passes, and `python3 tools/changelog.py validate`, `make lint-ruff lint-mypy` and `make precheck PRECHECK_ARGS="--with-tests --base origin/main"` exit 0.

## Follow-ons

- Seal-time re-check of a capture run, including layered decoding before this detector runs: #1837.

## Assumptions

- Defaulted — Technical: an IPv6 value outside `2000::/3` with no embedded public IPv4 is not a host identifier worth redacting (`2000::/3` is the only block allocated for global unicast). If wrong: multicast or a future allocation needs adding to the public rule.
- Defaulted — Technical: base64 is not decoded; decoding every base64-looking run would flag large amounts of ordinary encoded data. If wrong: a later change adds bounded decoding under Ask first.
