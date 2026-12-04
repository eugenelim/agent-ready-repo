# <Application> release <increment>

| Value stream | Revision and date | Owner | Review state | Approvers |
|---|---|---|---|---|
| <stream> | <revision and date> | <role> | Draft | <roles> |

**Audience and related specifications.** <Who reviews, builds, integrates, tests and operates this release. Link its parent specification and separately owned deployment, operations and test plans.>

**Scope.** <Users, capabilities, boundary, linked exclusions, context and container designs.>

| Increment, revision and date | Author | Added, changed and retired keys | Requirement changes | Summary |
|---|---|---|---|---|
| <increment, revision, date> | <role> | <keys by change> | <keys> | <change> |

## Source records

Use the project's keys throughout. Replace placeholder rows and record gaps with owners.

| Component | Kind and layer | Responsibility | Owner and reuse | Parent and role | Change and profile state |
|---|---|---|---|---|---|
| <key and name> | <kind, layer> | <purpose> | <team, source> | <parent, role> | <states> |

### Adopted patterns and application archetypes

Complete this section when a team uses an organization-owned or public pattern. Reuse the catalogue's names and role definitions. Record one application of a pattern per row and link its instantiated components.

| Catalogue name and revision | Source and owner | Why it applies | Component keys and roles | Adaptation and decision reference |
|---|---|---|---|---|
| <local name> | <catalogue entry> | <conditions> | <keys and local roles> | <difference, rationale and decision if required> |

### External systems register

Include systems on either side of the application boundary. Reuse their keys in the context diagram, interface register and dependency view. Record inbound, outbound or both relative to the application and name the interaction.

| External system key and name | Owner | Direction | Transport | Contract reference |
|---|---|---|---|---|
| <key and name> | <team> | <relative to app> | <style> | <reference> |

### Interface register

| Interface | Interaction and transport | Provider or producer | Consumers | Endpoint or channel | Contract revision |
|---|---|---|---|---|---|
| <key> | <call or message, protocol> | <key> | <keys> | <locator> | <reference> |

### Data structure register

| Data | Owner | Store or channel | Personal data | Fields or schema revision |
|---|---|---|---|---|
| <key> | <component> | <location> | <classification> | <types, constraints and allowed values> |

For a structure without a pinned schema, repeat this field dictionary under its data key.

| Field | Type | Required | Constraints, allowed values and meaning |
|---|---|---|---|
| <name> | <type> | <yes or no> | <definition> |

### Business rules

| Rule | Implementing component | Trigger | Observable outcome |
|---|---|---|---|
| <key> | <key> | <condition> | <result> |

## Requirement and validation evidence

Reuse the supplied handoff as the editable trace table, or populate this table when starting from requirements. Keep the owning source and capture date for snapshots of features, requirements, test results and open work.

| Requirement and feature | Acceptance criterion or quality target and conditions | Primary and supporting components | Interfaces, data and rules | Test, validation level and evidence |
|---|---|---|---|---|
| <keys> | <criterion or source> | <primary, supporting> | <individual keys> | <case, level, result or gap> |

### Quality targets

| Requirement | Quality attribute and metric | Target | Measurement conditions | Verification evidence |
|---|---|---|---|---|
| <key> | <attribute, metric and unit> | <threshold or percentile> | <environment, load, volume and window> | <source reference> |

### Dated snapshots

Repeat this block for features, functional requirements, test execution and risks, assumptions, issues, dependencies or decisions. Preserve the source state at capture. Reference queries or test plans by their source keys. Link design evidence in the trace table.

**Snapshot:** <record set, source reference, saved selection, capture time and zone>

| Source key | Type and summary | Owner if applicable | State at capture | Source link |
|---|---|---|---|---|
| <key> | <record> | <role> | <status> | <locator> |

## Views for this increment

- **Context and logical structure.** Link the context and container diagrams. Group inventory members by layer and composite parent in the detailed logical view. Label edges with interface keys and distinguish calls from messages.
- **Composite layout.** For each composite, select direct members by parent. Match their roles to its declared required and optional roles. Show missing roles and reasons. Repeat for nested groups.
- **Component profile.** Repeat for each component. Describe its design and budget. Select interfaces by provider and consumer, peers from the opposite endpoint, owned data by owner, used data by trace evidence and rules by implementing component. Confirm ambiguous usage with the owner.
- **Runtime.** Draw a numbered Mermaid sequence for each critical requirement, including failure branches. For asynchronous delivery, draw a separate ordered event view showing every consumer and known error route.

### Composite role coverage

Repeat for each composite, including nested ones. Derive filled roles from the component register. Record the agreed reason for each unused optional role.

| Composite key | Role | Required or optional | Member in this increment or gap |
|---|---|---|---|
| <key> | <declared role> | <obligation> | <derived key or reason> |

### Component profile

Repeat under each component key, including composites. Derive the relationship fields from source records. Give a reason wherever an area does not apply.

| Design and responsibility | Provides and consumes | Data owned and used | Integration peers and direction | Allocated performance budget | Business rules |
|---|---|---|---|---|---|
| <design or linked detail> | <interface keys> | <data keys> | <peer keys> | <measure, budget and conditions> | <rule keys> |

### Component dependency view

Derive one row per component, interface and peer. For calls, the caller depends on the provider. For messages, the consumer depends on the producer's event contract. Show the inverse row for each in-scope peer. Keep external keys, include each consumer of a shared interface, and explain components with no registered dependencies. Record a known dependency without an interface as an open design item.

| Component | Depends on | Depended on by | Interface | Relationship |
|---|---|---|---|---|
| <component key> | <peer or inapplicable> | <peer or inapplicable> | <key> | <calls, serves, consumes from or produces for> |

## Review record

| Gap or decision | Evidence or action needed | Owner | Status and date |
|---|---|---|---|
| <key and question> | <source or check> | <role> | <state> |

For each check below, record the actual result, evidence, reviewer and date. Carry failures to the open-item owner. A pending test keeps its execution status even if the specification is accepted.

| Check | Result and evidence | Reviewer and date |
|---|---|---|
| Trace keys equal the distinct functional and quality requirement keys, with exactly one row per requirement. | <result> | <review> |
| Every feature, component, interface, data, rule and test key resolves. Each cited interface has a participant among the row's components. | <result> | <review> |
| Every row identifies its primary implementer, marks supporting roles, lists individual keys and explains inapplicable links. Missing evidence has an owner. | <result> | <review> |
| Every component has coverage or a reason and a complete six-area profile. Every parent exists, required roles are filled and optional gaps explained. | <result> | <review> |
| Diagram keys and dependency directions match registered components, external peers and endpoints. | <result> | <review> |
| The prior revision accounts for each addition, change and retirement. Retired keys remain reserved. | <result> | <review> |

**Specification decision.** <Actual approver, role, decision and date, or pending.>

## References and terms

| Reference key | Authoritative source | Revision or saved query | Captured at | Locator |
|---|---|---|---|---|
| <key> | <code, schema, design, test plan, tracker or runbook> | <revision> | <date and zone> | <source> |

| Local term or acronym | Meaning in this application |
|---|---|
| <term> | <definition> |
