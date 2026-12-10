---
title: Create and refine a repo-origin backlog
summary: Keep intent in Markdown, hand an accepted revision to delivery, and refine the next feature using pilot evidence.
pack: product-engineering
kind: how-to
---

# Create and refine a repo-origin backlog

Keep your strategy, capabilities, and features in Git so the team can trace a delivery decision to the exact requirements it reviewed.

## Frame the strategy in Markdown

[Install Product Engineering and Core](../../_shared/how-to/install-packs.md). Repository-owned shaping is the default. Choose an output directory inside the repository when prompted. With `docs/product` as the output directory, each intent gets its own Markdown file under `docs/product/intents/`.

```text
Frame a product strategy for workspace owners who spend too much time cleaning up old exports. Record how we’ll measure cleanup time and which assumption to test first.
```

Review the proposed outcome and measure in the strategy file. Record the test result there before deciding which capability to pursue.

## Build the tree and refine the first slice

If the strategy survives its test, decompose it one level at a time.

```text
Decompose the strategy into a retention capability. Frame and test that capability. If it survives, cut a feature for setting default expiry on new exports.
```

Each child records its parent in the **Parent intent** field. Suppose design review finds that historical exports lack expiry metadata. Keep the first feature scoped to new exports, record the design evidence, and add historical cleanup as a sibling under retention. Review the related Markdown edits together in one pull request.

## Start delivery from the accepted revision

Open your usual agent session in the delivery repository. Give it the feature path and merged commit SHA directly, or give it a tracker issue that links to them. For the issue route, the session needs an authenticated connector, CLI, or API that can read the issue.

```text
Look up DEMO-42 and follow its link to the accepted Markdown feature. Read it at the linked commit SHA and start delivery here through Core intake. If the link or revision is missing, ask me for the feature path and SHA.
```

Core routes an independently shippable feature to a spec. If the team also tracks delivery in an issue, link it to the accepted revision. Treat later requests in issue comments as proposed changes to review in the repository.

## Refine the backlog after release

Compare the pilot result with the strategy’s original measure.

```text
New exports now expire as expected. Pilot owners still spend ten minutes a week cleaning up historical exports. Record that evidence and propose what should move up next.
```

Link the delivery evidence to the shipped feature and the pilot finding to the capability. Review the historical-cleanup sibling for the next slice. If the pilot already met the target, record why the sibling can wait.

Next: [Review delivery and outcome evidence](review-delivery-and-outcomes.md).
