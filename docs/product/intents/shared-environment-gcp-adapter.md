# Shared environment on Google Cloud

- **Slug:** `shared-environment-gcp-adapter`
- **Level:** feature
- **Owner:** eugenelim
- **Status:** Accepted
- **Accepted:** 2026-12-23 by eugenelim, lifecycle owner. Revision `0933ab2111bb05feb67b86dbbf13fffdfed2e9cb` (file blob) returned a clean independent intent-mode shaping review with zero `MALFORMED` tokens; the owner confirmed the transition.

## Outcome

A team that shares a Google Cloud project or folder runs owner, observer and reviewer work through the `shared-environment` skill. It gets the same journal, decisions, seals, holds and verdicts as on AWS, and every verdict states which evidence Google Cloud could not supply.

## Boundary

- **Shape:** the work is the Google Cloud provider adapter behind the skill's provider contract. Its scripts carry a `gcp` prefix, and it adds a Google Cloud provider reference. It is not a separate skill.
- **Mapping.** It owns how the skill's concepts map onto Google Cloud:
  - **Lanes:** a project per lane, or Resource Manager tag conditions where an organization node exists.
  - **Audit evidence:** Cloud Audit Logs. Admin Activity is always on. Data Access is off by default and billed when enabled.
  - **Interactive access:** IAP and OS Login. Their identity is carried by `principalEmail`, not by a session ID.
  - **Identity check:** a check that proves the credentials actually used, because gcloud's own account and Application Default Credentials can differ.
  - **Records:** a locked GCS bucket or object retention.
  - **Redaction:** Google Cloud credential shapes, and identifiers such as service-account emails that embed the project.
- **Missing evidence:** where Google Cloud cannot supply evidence the AWS adapter relies on, the tools report "not provable" instead of passing.
- **Excluded:**
  - AWS or Azure behaviour;
  - any change to published AWS formats;
  - Google Cloud services beyond those a first lab needs.
- **Gates:**
  - It starts only once the provider contract (the AWS adapter refactor) has shipped and a real Google Cloud environment is available.
  - It ships only after one live validation run in a sandbox project.

## Unresolved questions

- `no-allocating-path`
- **First user:** which Google Cloud project or folder and team will use it first, and whether an organization node exists. This decides whether lanes are tags or projects.
- **Read evidence:** whether the profile must turn on Data Access logs to get read evidence, given the ingestion cost.
- **Settling delay:** what it should be. Google publishes no delivery-latency figure, so it needs a measured value from a live project.
- **Redaction shapes:** the authoritative shapes of refresh tokens for redaction. Google documents no format.

## Projection

Not yet selected.

## Opportunity

The skill's workflow core is provider-neutral: 15 of its 29 scripts never call a cloud. Google Cloud differs from AWS in what can be proved:
- IAM conditions read tags, not labels;
- read audit logs are off by default and cost money;
- there is no named session ID.

A plain port would therefore overstate its guarantees.

## Assumptions

### Riskiest assumption

Cloud Audit Logs deliver events soon enough after the window closes, and identify the caller well enough, to support the skill's settling-delay match. Google publishes no delivery-latency figure, and interactive access carries identity only in `principalEmail`, with no session ID. If delivery lags past any practical settling delay, or sessions cannot be told apart, session accounting and the settled-pass rule do not carry over. **Untested.** Test it in the first live sandbox project by measuring the lag from `timestamp` to `receiveTimestamp` over one booked window. Kill condition: the lag has no stable upper bound within an hour.

## Source

- Mode: chat
- Locator: owner direction in session, 2026-12-23
- Revision: f0fa7fc66
- Authority: transferred-to-repository
