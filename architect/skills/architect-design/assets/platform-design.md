# <Solution> platform design

**Baseline** · <application release and revision>

**Architecture revision** · <version, date, owner, review state, approvers>

**Scope** · <desired outcome, audience, environments, exclusions and their owners>

| Revision and date | Author role | Change and affected keys |
|---|---|---|
| <revision> | <role> | <change> |

## Design views

Draw each view from the records below. Name its environment, legend and key design question. Give every diagram a text equivalent.

| View | Show |
|---|---|
| Solution overview | Tiers, logical component keys, hosting classes, external peers and main interface flows. Distinguish calls and messages. |
| Deployment | Runtime units nested in hosting nodes, with replica placement across failure domains. |
| Network | Zones, ingress and egress paths, gateways, filtering and mesh controls. Label each flow with its key, protocol and port. |
| Trust | Identities crossing boundaries and the enforcement points for authentication, authorization, encryption and audit. |
| Integration | Interface keys, zones, middleware, direction, transport and contract owner. |

## Deployment and capacity

| Platform key | Provider and region | Account or cluster role | Environment, purpose and namespace | Data classification | Promotion order |
|---|---|---|---|---|---|
| <platform> | <placement> | <logical identifier> | <environment> | <class> | <order> |

| Unit key and kind | Runtime and version | Hosting target | Environments | Placement and replicas |
|---|---|---|---|---|
| <unit> | <runtime> | <platform> | <environments> | <failure domains and range> |

| Unit | CPU and memory requests / limits | Scaling signal and threshold | Ephemeral or persistent storage | Sizing evidence |
|---|---|---|---|---|
| <unit> | <values or platform equivalent> | <metric> | <capacity> | <quality target key and evidence> |

| Resource key | Engine and version | Capacity and rate | Replication | Recovery time and recovery point objectives | Backup, retention and personal data |
|---|---|---|---|---|---|
| <database, broker or store> | <engine> | <size> | <failure domains> | <objectives and verification reference> | <policy> |

## Network and access

| Zone | Purpose and trust level | Ingress controls | Egress controls |
|---|---|---|---|
| <key> | <purpose> | <enforcement> | <enforcement> |

| Flow | From and to zones | Direction and purpose | Protocol and port | Authentication and transport protection |
|---|---|---|---|---|
| <key> | <registered zone pair> | <interaction> | <protocol> | <controls> |

| Identity class | Authentication | Authorization source | Credential lifetime |
|---|---|---|---|
| <human or workload role> | <method> | <authority> | <duration> |

| Permission key | Principal | Resource scope | Allowed actions | Boundary type and enforcement point | Review interval |
|---|---|---|---|---|---|
| <key> | <role> | <resource> | <least privilege> | <control> | <interval> |

| Protected item class | Custodian and store | Rotation | Protection in transit, at rest and at field level |
|---|---|---|---|
| <key, certificate or secret class> | <logical service> | <policy> | <controls or reason> |

## Integration operations

Repeat per logical interface. Use its versioned contract for functional details. Record environment endpoint references permitted for this audience.

| Interface | Transport, format and middleware | Authentication and classification | Expected volume | Timeout and service objective | Retry, idempotency and failure route | Endpoint and contract references |
|---|---|---|---|---|---|---|
| <key> | <style> | <controls> | <rate> | <bounds> | <policy> | <references by environment> |

## Design decisions and implementation order

| Principle or guideline | Rationale | Applies to | Decision reference |
|---|---|---|---|
| <design rule> | <reason> | <keys> | <decision revision> |

| Prerequisite | Dependent element | Owner | Evidence of readiness |
|---|---|---|---|
| <element> | <element> | <role> | <reference> |

Link the deployment plan for procedures, dates and rollback steps. Link test plans for execution evidence and the costed bill of materials when one exists.

## Coverage and approval

Use one row per component in the pinned application inventory. Keep this as the owning component-to-physical mapping. Derive diagram labels from that mapping and from intrinsic relations such as a traffic flow's endpoints.

| Component | Units | Zones | Data and messaging resources | Permissions | Interfaces | Quality targets addressed |
|---|---|---|---|---|---|---|
| <key> | <keys> | <keys> | <keys> | <keys> | <keys> | <keys> |

Before approval, reconcile the component key set, every interface and every quality target with an infrastructure consequence against the pinned release. Check that all physical units, zones, resources and permission boundaries appear in the mapping. Check keys in all views, both endpoints of every flow, environment-specific differences and least-privilege scopes. Use individual keys. Explain inapplicable cells. For unknown values, record the evidence needed and its owner.

| Check, risk, assumption or open decision | Result or missing evidence | Owner | Reviewer and date |
|---|---|---|---|
| <item> | <result or gap> | <role> | <review> |

**Approval decision.** <Actual decision, role, date and conditions, or pending.>

## Decision and risk snapshots

| Decision, assumption, dependency, risk or issue | Title | Owner | Status at capture | Source and capture time |
|---|---|---|---|---|
| <source key> | <summary> | <role> | <status> | <query or locator, date and zone> |

## References and definitions

| Reference | Authoritative source | Revision | Captured at | Locator |
|---|---|---|---|---|
| <key> | <application release, platform definition, contract, decision, deployment or test plan> | <version> | <date and zone> | <source> |

| Term | Meaning in this design |
|---|---|
| <term or acronym> | <definition> |
