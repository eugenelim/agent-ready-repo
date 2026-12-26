---
title: "Operate a shared environment"
summary: "Run owner, observer and reviewer work in a shared AWS lab or sandbox account, with a journal, recorded decisions and sealed evidence."
pack: platform-engineering
kind: how-to
uses: [platform-engineering]
---

# Operate a shared environment

You can change a shared AWS lab or sandbox account through one owner session, with your direct go for each change and sealed evidence a reviewer can check.

Install `platform-engineering` with `agentbundle install --pack platform-engineering` in your repository. The tools need macOS or Linux, Python 3.9 or later, and AWS CLI v2[^cli]. The skill does not write Terraform or review code; use `generate-iac` for infrastructure code.

## Point the agent at your profile

A profile is a Markdown file of `- key: value` lines that holds the account facts: region, the name of the credential source to use (such as an AWS CLI named profile, never a key or secret), expected identity, spend cap, the IDs nobody may touch, and one lane per person with its own spend ceiling. Add a row to your `AGENT_RULES.md` so agents find it:

```markdown
| work in the shared AWS environment `lab` | `docs/environments/lab.md` | the shared-environment profile |
```

The agent reads the profile as data. Each lane keeps its records in a private folder, `~/.agentbundle/shared-environment/<environment>/<lane>/`, and its resources carry the lane's tags and name prefix. By default nothing blocks a call on another lane's resources; the reviewer checks the tags after each change. With `isolation: abac` you also attach the skill's IAM policy template to each lane role, which stops change calls on the services it covers; reads stay unchecked, and the template is untested against a live account.

## Bind each session to one role

You grant each session one role, owner, observer or reviewer, by answering the owner session's question:

```text
Take the owner role for the lab environment in my lane.
```

The owner is the only session that changes the account. The observer takes redacted, read-only captures. The reviewer makes no AWS calls and returns `CLEAN`, `FINDINGS` or `CANNOT-REVIEW` from sealed evidence.

## Make a change

You ask the owner session for the change:

```text
Book a two-hour run to try the new queue, estimate the cost, and create it in my lane.
```

The owner shows the exact action, IDs and estimate, and waits for your go in that session; a go relayed from anywhere else never counts. It journals each call, then asks the observer for a read-back and the reviewer for a verdict.

## Stop or hand over work

You can stop all changes at any time:

```text
Put a hold on the lab environment.
```

Any session can put on a hold; your direct go in the owner session lifts it. A hold the reviewer placed to await its verdict also needs that sealed verdict, or a profile deadline that has passed. A new session can take over a role after it verifies the records and you bind it.

## Account for Session Manager sessions

You can have the owner prove that every event in a booked window came from a session you expected. You ask for it when you book the run:

```text
Book the run with session accounting for the two hosts, and log each Session Manager session.
```

The owner names the hosts and the expected and void events in the booking question and waits for your go. It records each session in a ledger, with only the ID's suffix, then matches the observer's sealed CloudTrail capture against the booking and the ledger. The reviewer reruns that match, and `unexplained_events.py --rebuild` clears the session and agent writes it explains. Every setting is on the [profile reference](../reference/shared-environment-profile.md).

## Withhold fields from captures

You can keep chosen fields out of sealed evidence by listing them in the tracked profile. Add one line per field, naming the read and the path to the value:

```markdown
- withhold_field: ec2 describe-instances Reservations[].Instances[].Tags
```

When the observer captures that read, the runner replaces each listed value with `<withheld>` in memory, before anything is written, and records the path and count in the chain. It refuses the call and stops the run when it cannot find the listed path for certain, and it refuses a `--query` step for that read. The reviewer runs `capture_verify.py --profile` to recheck the run against the profile. Withheld `Tags` keep their keys but no values, so the reviewer needs a capture of a read whose `Tags` are not withheld to check lanes and the tracking tag. Withholding covers each call's output only; the plan, each call's arguments and the runner's identity check are written as given. The [profile reference](../reference/shared-environment-profile.md) has the path rules.

The tools cannot find names hidden in free text or tags, and a verdict covers only the evidence that was sealed.

Next: [Change infrastructure](change-infrastructure.md)

[^cli]: AWS CLI v2 install guide: <https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html>
