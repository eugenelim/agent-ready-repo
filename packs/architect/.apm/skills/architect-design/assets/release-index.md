# <Application> release <increment>

| Value stream | Revision and date | Owner | Review state | Approvers |
|---|---|---|---|---|
| <stream> | <revision and date> | <role> | Draft | <roles> |

**Scope.** <Users, capabilities, boundary, linked exclusions, context and container designs.>

| Revision | Author | Added, changed and retired keys | Requirement changes | Summary |
|---|---|---|---|---|
| <revision> | <role> | <keys by change> | <keys> | <change> |

## Source records

Use the project's keys throughout. Replace placeholder rows and record gaps with owners.

| Component | Kind and layer | Responsibility | Owner and reuse | Parent and role | Change and profile state |
|---|---|---|---|---|---|
| <key and name> | <kind, layer> | <purpose> | <team, source> | <parent, role> | <states> |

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

## Views for this increment

- **Context and logical structure.** Link the context and container diagrams. Group inventory members by layer and composite parent in the detailed logical view. Label edges with interface keys and distinguish calls from messages.
- **Composite layout.** For each composite, select direct members by parent. Match their roles to its declared required and optional roles. Show missing roles and reasons. Repeat for nested groups.
- **Component profile.** Repeat for each component. Describe its design and budget. Select interfaces by provider and consumer, peers from the opposite endpoint, owned data by owner, used data by trace evidence and rules by implementing component. Confirm ambiguous usage with the owner.
- **Runtime.** Draw a numbered Mermaid sequence for each critical requirement, including failure branches. For asynchronous delivery, draw a separate ordered event view showing every consumer and known error route.

### Component dependency view

Derive one row per component, interface and peer. For calls, the caller depends on the provider. For messages, the consumer depends on the producer's event contract. Show the inverse row for each in-scope peer. Keep external keys, include each consumer of a shared interface, and explain components with no registered dependencies. Record a known dependency without an interface as an open design item.

| Component | Depends on | Depended on by | Interface | Relationship |
|---|---|---|---|---|
| <component key> | <peer or inapplicable> | <peer or inapplicable> | <key> | <calls, serves, consumes from or produces for> |

## Review record

| Gap or decision | Evidence or action needed | Owner | Status and date |
|---|---|---|---|
| <key and question> | <source or check> | <role> | <state> |

Record the coverage checks, reviewer and date. Cite each source with its revision, capture time and locator. Define local terms used in the views.
