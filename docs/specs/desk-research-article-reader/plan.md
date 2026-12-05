# Article reader implementation plan

- **Status:** Done
- **Spec:** [Article reader](spec.md)

## Tasks

### T1 — Bound public HTTPS and isolate browser replay

**Depends on:** none

**Criteria:** AC-0002, AC-0003

**Verification:** behavior pin, transport tests and a real renderer fixture.

Implement the public HTTPS transport and isolated optional renderer in article_transport.py. Verify destination validation, bounds, redirects, cleanup and the render path.
### T2 — Extract and classify article evidence

**Depends on:** none

**Criteria:** AC-0001, AC-0002

**Verification:** behavior pin, article extractor fixture suite.

Implement local HTML parsing and evidence classification in article_extract.py. Verify usable, preview, shell, denied and empty results, markup filtering and bounded output.
### T3 — Connect the reader to parent research sessions

**Depends on:** T1, T2

**Criteria:** AC-0001 through AC-0004

**Verification:** behavior pin, subprocess CLI JSON and integration tests.

Connect both modules through article-retriever.py and the parent workflow. Verify orchestration, failure handling, quick-mode behavior and absence of duplicate child reads.
### T4 — Verify the installed pack and release metadata

**Depends on:** T3

**Criteria:** AC-0001 through AC-0004

**Verification:** actual-surface verification, installed adapter reader and repository gates.

Update release metadata and evaluation coverage, run pack tests and repository gates, and review the integrated boundary.

## Construction checks

Drive installed adapter scripts as well as the source CLI. Test an allowed redirect and a private redirect, mixed DNS answers, public JavaScript content, attempts by page code to reach a private destination, a missing renderer, access-denied fixtures and a hard timeout. Exercise the same checks on every supported browser platform. When the isolation control is unavailable, emit a bounded status and retain static HTTP capability. Run pack tests, precheck and independent security review before release.

## Changelog

- Drafted the implementation sequence and acceptance checks.

## Verification commands

- T1: `python3 -m pytest --import-mode=importlib packs/desk-research/tests/skills/desk-research/test_article_transport.py -q`. Run a checked public shell with the installed renderer; record platform and actual result in `verification.md`.
- T2: `python3 -m pytest --import-mode=importlib packs/desk-research/tests/skills/desk-research/test_article_extract.py -q`.
- T3: `python3 -m pytest --import-mode=importlib packs/desk-research/tests/skills/desk-research/test_article_retriever.py -q`. Drive `python3 packs/desk-research/.apm/skills/desk-research/scripts/article-retriever.py https://www.iana.org/help/example-domains` and verify the three-key envelope and supporting passage.
- T4: `make lint-ruff lint-mypy`, `make precheck`, and the release and installed-adapter checks in `docs/VERIFICATION.md`. Record results in `verification.md`.

Run each skill test directory in its own pytest process. For the desk-research changes use `python3 -m pytest packs/desk-research/tests/skills/desk-research -q` and `python3 -m pytest packs/desk-research/tests/pack -q`. For the installed reader, set AGENTBUNDLE_USER_ROOT to a fresh temporary directory, initialize a temporary Git repository, run `PYTHONPATH=packages/agentbundle python3 -m agentbundle install . --pack desk-research --scope repo --adapter codex --yes --output "$reader_repo"`, then run `python3 "$reader_repo/.agents/skills/desk-research/scripts/article-retriever.py" https://www.iana.org/help/example-domains`.
