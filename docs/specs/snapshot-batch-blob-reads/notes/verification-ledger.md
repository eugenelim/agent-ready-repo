# Snapshot batch blob reads: verification ledger

## Planning evidence

- Base: `d3bf9833e3addf31614dcc5525c36d9fe499a2b7`.
- Freshness helper: `skipped`; configured origin could not resolve. No retry.
- Dispatch: no matching ready or active spec.
- Grounding: existing Git port, bounded runner, materializer and snapshot architecture own the relevant responsibilities. No new boundary or dependency is needed.
- Read-only disconfirming probe: current `HEAD` has 9,119 entries. The first 256 blobs contain 3,348,845 content bytes; metadata was 13,091 bytes and the framed payload was 3,362,192 bytes. Both calls used `GitPort.run` with explicit output caps; all IDs, types, sizes, separators and final offset matched. This proves compatibility of the proposed batch transport with the current local Git, not performance or implementation correctness.
- The supplied historical measurement is order-biased and uses a different tree. It supplies no full-materialization speed promise.
- Knowledge provider unavailable.

## Resolve-versus-surface dispositions

- Resolved: cold shaping review is Clean after ownership, measurement-boundary and criterion-separation corrections.
- Deferred Nit: adversarial review cites `plan.md:38-42` for repeated limits and measurement schedule. The contract remains authoritative; no mutation is made from this advisory finding.
- Resolved: independent adjudication of the security report is Clean. The owner explicitly approved the available host profile under strict read-only adjudicator instructions on 2026-11-27. This exception grants no write, network, project-code execution, recursive dispatch, or spec/plan approval authority.
- Resolved: the owner approved spec digest `d3ff8581c1bdeb47f1b95d4320999369d3d827955894a21837d78611976863ef`; the plan reviewer approved plan digest `defe29bacdf77f94e57ca9f3b4910ff857268f0e0be80a3ab1c7761dbe77f71f`. Both exact digests came from their approval answers on 2026-11-27.
- Resolved by scope: sparse copies, persistent caches, snapshot deletion and record consolidation are excluded.

## Artifact and review evidence

- Contract alignment: pass, one spec checked, zero findings.
- Spec status: pass; existing corpus warnings remain outside this change.
- Typed graph pointers: pass, one artifact checked, zero violations.
- Priority lint: pass.
- Spec SHA-256: `1bfcea035c52c3aa3ddc0f079d51da9dba59ea788e947637c0742ea682639e88`.
- Plan SHA-256: `1cb8f0bcf1f9edc71d1ccf0e0ab86fbf3c60d5281120730c1e6408a5711f5ada`.
- Adversarial raw report SHA-256: `ab1fe84d7894a17e41ada59502c8a4b24e8b22727528098ae2a90d854f03f530`; validated, one Nit, no footer.
- Security raw report SHA-256: `87042591053239038e48b470b970cd6f1a1da196b3f8309a327b813acf3cbe1a`; validated, zero findings, footer present.
- Security adjudication SHA-256: `47a0414ef9ad23fc57c400daea426e8f1ddd1b32c0196af0d0382dd6016d953a`; validated and strictly classified clean. Spec-stage round 1 recorded with zero retries for the unchanged combined spec/plan subject.
- These file hashes identify reviewed bytes. They are not supervisor approval digests or approvals.

## Approval boundary

The owner answered `approved` to this exact question: "Will you authorize a workflow exception allowing the adjudicator to use this host’s available profile under read-only instructions? Spec and plan approvals would still follow; this exception resolves only the host-profile blocker." The approved exception applies only to this adjudication dispatch; the host still exposes broader tools. The unchanged raw report and target hashes remain bound above.

## Execution evidence

Implementation has not started. No tests or measurements here claim the proposed code exists.
