# ADR-0191: Accept the wcmatch globstar advisory in the SAST toolchain until Semgrep allows a fixed release

- **Status:** Accepted
- **Date:** 2026-12-22
- **Areas:** security, ci
- **Reversibility:** high
- **Decision-makers:** repository maintainers
- **Supersedes:** none
- **Supersedes in part:** none
- **Superseded by:** none
- **Superseded in part:** none
- **Related:** ADR-0186 (the earlier `wcmatch` acceptance, same shape), ADR-0131 (an advisory suppression is a governed allowlist entry), ADR-0133 (the `fixed_in` field), ADR-0113 (`gate-sast` owns the scan)

## Decision summary

- **Decision:** Accept CVE-2026-141598 (GHSA-5fhc-4v76-7q52) in `wcmatch` 8.5.2 as one entry in `tools/pip-audit-allowlist.toml`.
- **Because:** Every Semgrep release up to 1.190.0, the latest on 2026-12-22, declares `wcmatch~=8.3`, which excludes the fixed `wcmatch` 13.0, so no pin or constraint here can reach it. The advisory needs a pattern with three or more `**` segments, and the only path pattern `make sast` passes never holds more than two.
- **Applies to:** the `wcmatch` distribution that `tools/requirements-sast.txt` installs as a Semgrep dependency.
- **Tradeoff accepted:** the SCA leg reports one more advisory as accepted instead of blocking, until Semgrep permits wcmatch 13.0.

## Context

`gate-sast` began failing on 2026-12-22 when the feed published CVE-2026-141598: with the `GLOBSTAR` flag, a pattern holding three or more `**` segments separated by other text takes time that grows as a high power of the path length to reject a long path. It is the `**` case that the fix for CVE-2026-132276 (ADR-0186) left open.

`wcmatch` reaches this repository only through Semgrep, which `tools/requirements-sast.txt` installs for `make sast`. A direct pin to `wcmatch>=13.0` makes the resolve unsatisfiable. The block hits every pull request and `main`, independent of their content. `wcmatch` is already in the file's `allowed_packages` (ADR-0186).

## Decision

Add one `[[allow]]` entry with the reachability finding below as its `reason` and the Semgrep release that permits the fixed version as `unblocked_when`.

### Reachability finding (verified 2026-12-22, against Semgrep 1.190.0 and wcmatch 8.5.2)

- **How Semgrep matches.** `semgrep/target_manager.py` calls `glob.globmatch(path, pattern, flags=glob.GLOBSTAR | glob.DOTGLOB)`. `preprocess_path_patterns` emits each include or exclude pattern twice: as written (rooted at `/` when it holds a non-trailing slash, otherwise prefixed with `**/`) and with a trailing `/**`.
- **What `make sast` passes.** The only path pattern is `--exclude "tools/semgrep/fixtures/*/positive.py"`, and no `.semgrepignore` exists. Its variants hold at most two `**`.
- **Measured.** All four possible variants (`/…`, `/…/**`, `**/…`, `**/…/**`) reject crafted paths of 1, 4 and 16 KB built from repeated pattern segments in at most 0.0009 s. With the same library, the advisory's own three-`**` pattern takes 6.3 s on a 4 KB path, which confirms the advisory reproduces and the gate's pattern does not trigger it.

## Consequences

- `gate-sast` passes again for every pull request and `main`.
- The gate reports the advisory as accepted on every run, so it stays visible.
- When Semgrep permits wcmatch 13.0, `pip-audit` stops reporting the id and `tools/run-pip-audit-gate.py` exits 2 naming the retired entry, which forces its removal (ADR-0131's enforced retirement).

**Revisit if:** `make sast` gains a path pattern with a `**` of its own or more than one `*` wildcard, a `.semgrepignore` appears, or another dependency brings `wcmatch` into the audited closure.

## Confirmation

- **Mode:** enforced. The gate's retirement path runs on every scan.
- **Signal:** `tools/run-pip-audit-gate.py tools/requirements-sast.txt` reports the advisory as accepted and blocks nothing, and exits 2 naming the entry once a Semgrep release lets `pip-audit` resolve a fixed version. `tools/test-run-pip-audit-gate.py` covers that retirement path.
- **Owner:** eugenelim.

## Alternatives considered

- **Pin `wcmatch>=13.0`.** Rejected: Semgrep's pin makes the resolve unsatisfiable.
- **Raise the Semgrep floor.** Rejected: every release through 1.190.0 declares the same pin.
- **Wait for a Semgrep release.** Rejected: the block stops every pull request in the meantime, and the path is measured harmless here.
