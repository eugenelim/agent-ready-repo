# Implement Jira delivery reporting

- **Status:** Done

1. **Depends on:** none. **Mode:** Behavior pin. Run `python -m pytest packs/atlassian/tests/skills/jira/ -q`. Extend the guarded Jira update to use server-side label additions when the approved change only adds labels. Verify the added values and exercise a concurrent edit and stale replay.
2. **Depends on:** none. **Mode:** Goal-based check. Run `python -m pytest packs/atlassian/tests/skills/ai-adoption-report/ -q`. Add a delivery mode to the offline AI adoption report. Join bounded Jira and flow exports, validate dated membership, deduplicate identities, classify assistance and render traceable drill-downs.
3. **Depends on:** 1 and 2. **Mode:** Behavior pin. Run `python tools/lint-ci-parity.py` and `python tools/test-build-check-workflow.py`. Exercise the normal CLI with synthetic data, partial mappings, shared membership, missing evidence and sample thresholds. Include the new suite in the local and pull-request runners.
4. **Depends on:** 3. **Mode:** Goal-based check. Run `make precheck`, `python tools/build-site.py` and `npm run build --prefix docs-site`. Update the pack's skill instructions, version, technical documentation and release note. Verify the site, pack and repository gates.
