---
title: Review delivery and outcome evidence
summary: See the delivery forecast, fixed date, risks and sourced outcome readings for a named set of intents.
pack: product-engineering
kind: how-to
---

# Review delivery and outcome evidence

Use the strategic progress review to see when a unit might finish and what evidence the organization has gathered about its intended outcome.

## Select the review scope

Install the [product-engineering pack](../../_shared/how-to/install-packs.md). In the repository’s `agentbundle-layout.toml`, set `[product] output_dir` to the directory containing your `intents/` folder.

Copy the installed skill’s `assets/review-input.example.json` into the repository as `review.json`. Set the intent slugs, provider selection and target ID. Include the fixed business date and known risks when available. If you have a forecast, place its JSON result in the `forecast` field. Either provider can supply it.

## Render the review

From a repository with a repo-scope Codex installation, run:

```sh
python .agents/skills/strategic-progress-review/scripts/progress_review.py --repo-root . --input-root . --input review.json --format html > review.html
```

Open `review.html` locally. The delivery section retains the forecast’s history window, acquisition time and limits. The outcome section lists each selected intent and its declaration. Include a measure, baseline, observed value, source, observation time and owner to show a reading. Without a supplied reading the intent stays on the page. Choose `--format json` to pass the same review to another process.

![Synthetic strategic review showing a forecast, fixed date, risk and two outcome declarations with different evidence.](images/strategic-progress-review.png)

Next, [read the intent fields and modes](../reference/intent-fields-and-modes.md).
