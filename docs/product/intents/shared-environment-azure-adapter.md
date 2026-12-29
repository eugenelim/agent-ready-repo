# Shared environment on Azure

- **Slug:** `shared-environment-azure-adapter`
- **Level:** feature
- **Owner:** eugenelim
- **Status:** Accepted
- **Accepted:** 2026-12-23 by eugenelim, lifecycle owner. Revision `03bd45789569c9f352cfc1cd4a9732153fa8fca3` (file blob) returned a clean independent intent-mode shaping review with zero `MALFORMED` tokens; the owner confirmed the transition.

## Outcome

A team that shares one Azure subscription runs owner, observer and reviewer work through the `shared-environment` skill with the same journal, decisions, seals, holds and verdicts it gets on AWS. Every verdict states which evidence Azure could not supply.

## Boundary

- **Shape:** it is the Azure provider adapter behind the skill's provider contract, with Azure scripts carrying an `azure` prefix and an Azure provider reference. It is not a separate skill.
- **Mapping.** It owns how the skill's concepts map onto Azure:
  - **lanes:** resource groups as the isolation unit;
  - **audit evidence:** Activity Log, which records control-plane writes but not reads by default;
  - **interactive access:** Bastion, whose session records need diagnostic settings;
  - **identity check:** one that proves the active principal, not the CLI's cached account;
  - **records:** a locked immutable Blob container;
  - **redaction:** Azure credential and person-identifier shapes.
- **Gaps:** where Azure cannot supply evidence the AWS adapter relies on, the tools report "not provable" instead of passing.
- **Excludes:**
  - AWS or GCP behaviour;
  - any change to published AWS formats;
  - Azure services beyond those a first lab needs.
- **Prerequisites:** it starts only once the provider contract (the AWS adapter refactor) has shipped and a real Azure subscription is available. It ships only after one live validation run in a sandbox subscription.

## Unresolved questions

- `no-allocating-path`
- Which Azure subscription and team will use it first, and what work they run there. This sets the services to cover.
- Whether reviewers accept write-only audit evidence, or whether the profile must require reads through diagnostic settings, which may cost money.
- The Activity Log settling delay and window-bound behaviour at the CLI. Microsoft documents 3 to 20 minutes for availability. Bound inclusivity at the CLI is unverified.
- The authoritative shapes of Entra client secrets and tokens for redaction. Microsoft does not publish a format.

## Projection

Not yet selected.

## Opportunity

The skill's workflow core is provider-neutral, and 15 of its 29 scripts never call a cloud. Azure differs from AWS in what can be proved. Its tag conditions cover only Blob and Queue data, its activity log records no reads by default, and `az account show` reads a local cache. A plain port would therefore overstate its guarantees.

## Assumptions

### Riskiest assumption

Write-only audit evidence is enough for a reviewer to return a useful verdict on Azure. The Activity Log does not record reads by default. So the "reads are explained, writes are flagged" rule has no Azure input, and an observer's read-back cannot be matched to an audit event. If reviewers need read evidence, the profile must require diagnostic settings that cost money. The adapter then needs a paid-logging precondition, not just a mapping. **Untested.** Test it in the first live sandbox run: run one booked change, then check whether a verdict from write events alone catches an injected unjournalled read. Kill condition: it does not catch the read and the owner will not require diagnostic settings.

## Source

- Mode: chat
- Locator: owner direction in session, 2026-12-23
- Revision: f0fa7fc66
- Authority: transferred-to-repository
