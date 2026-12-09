# Stack-aware decisions

A stack is a chain of PRs whose code depends on the layer below. Use one PR for
one coherent change, separate PRs for independent work, and a short stack for
real dependencies. Review priority or a shared CI failure alone is not a code
dependency. Keep regression tests with their change; cross-layer integration
tests may be a later concern. Each lower layer must be safe to land on its own.

## Read membership before changing an existing PR

After normal repository pinning, query the PR explicitly. Do this at gather and
again immediately before every remote mutation in Review, Iterate, or Adopt.
Validate the PR number as a positive integer and use GraphQL variables:

```text
gh api graphql -f owner=<owner> -f repo=<repo> -F number=<N> -f query='query($owner:String!,$repo:String!,$number:Int!){repository(owner:$owner,name:$repo){pullRequest(number:$number){headRefOid baseRefName stack{number baseRefName}}}}'
```

Require successful transport, no GraphQL `errors`, a non-null repository and
pullRequest, and an explicit `stack` field. Only explicit null confirms no
native stack. An object means a native stack; missing fields, unavailable
schema, permission failure, and partial responses mean unknown, never nonmember.
Compare head/base with the mode's current expected snapshot and stop on
unexpected movement. After this run's authorized push, advance the expected
head only after remote readback confirms the exact pushed commit; retain the
approved base and invalidate prior checks/reviews as the mode requires. This
does not admit another actor's push or a base change without reconciliation.

Native stack members and unknown membership permit read-only review and
planning here, but no posting, editing, pushing, or merging through the
single-PR procedures. Explain this limit and return the next owner action.
Do not fall back to an old merge command, infer absence from a CLI error, or
install an extension to bypass it. Native stack mutations require a separately
authorized, supported workflow; this skill does not execute or delegate them.

## Plan dependent work

Map each layer to one concern, owner, base, head, prerequisite and verification
evidence. Prefer planning layers before code is spread across branches. Report
the per-layer diff and the whole feature's integration check separately. Keep
unrelated work out; a dependency cycle needs a changed boundary, not an arbitrary
order. Use [Coordinate](coordinate.md) when different sessions own the layers.

Native GitHub stacks require branches in the same repository. Do not promise
cross-fork stacking. With no supported native stack workflow, coordinate
sequential PRs: land a prerequisite, have the owner refresh the next branch
against the actual target, and verify again. Do not retarget a live PR or rewrite
its history just to make a proposed order appear real.

## Restacking and merge scope

Native stack sync can fetch, rebase, push rewritten history, and update PR
relationships. Submission can publish several PRs with generated text and can
partially succeed at the API layer. Neither operation is a status read.
Merging a middle or top layer can include all lower unmerged PRs; native merges
use the asynchronous stack path and may queue. A single-PR authorization is not
authority to merge that larger set. Keep these operations held in this skill.

After an externally completed prerequisite merge or restack, reread actual
heads/bases, invalidate affected readiness, and ask owners to verify the new
integration target. An old green head, a synthetic qualification branch, or a
queued merge is not proof the final target passed or landed.
