# <Domain> model

| Domain owner | Document owner | Release and revision | Review state | Approvers |
|---|---|---|---|---|
| <role> | <role> | <release, version, date> | <state> | <roles> |

Describe the business outcome, users, realizing systems, audience, scope and exclusions. Keep the model in one domain-owned location across releases.

| Release and date | Revision and author | Section | Added, changed or retired keys | Reason and source | Actual approval |
|---|---|---|---|---|---|
| <release> | <revision> | <section> | <keys> | <driver> | <decision or pending> |

## From discovery to release

| Framing revision and concept or hypothesis | Confirmed, revised or open | Supporting evidence and decider | Resulting domain key or open item |
|---|---|---|---|
| <source and proposition> | <disposition> | <evidence and role> | <key> |

## Capabilities and neighbours

| Capability | Function and business outcome | Owning domain | In scope | Realizing subdomains |
|---|---|---|---|---|
| <key> | <function> | <one accountable domain> | <yes or no> | <keys or reason> |

| Boundary | Neighbour and relationship | What crosses outward | What comes inward | Boundary rule |
|---|---|---|---|---|
| <key> | <domain or external party> | <business fact or data> | <need> | <constraint> |

## Subdomains, contexts and language

| Subdomain | Core, supporting or generic | Inside and outside | Boundary rationale | Owner | State and first release |
|---|---|---|---|---|---|
| <key and name> | <kind> | <responsibility and destination of exclusions> | <reason> | <role> | <state> |

| Context | Subdomain | Responsibility | Implementing application or component key | System owner | State and first release |
|---|---|---|---|---|---|
| <key and name> | <key> | <meaning and decisions owned> | <release reference> | <role> | <state> |

| Local term | Context | Meaning and example |
|---|---|---|
| <term> | <key> | <definition specific to this context> |

| Context relationship | Upstream | Downstream | Mapping pattern | Exchange style and rationale |
|---|---|---|---|---|
| <key> | <context> | <context> | <customer–supplier, translation layer, shared kernel or other agreed pattern> | <event, API or batch> |

For an application composed of reusable transaction modules, record their application component keys and map them to the contexts they serve. A module can span contexts.

| Module | Transaction | Coordinating and supporting component roles | State and first release |
|---|---|---|---|
| <key> | <business transaction> | <component keys and roles, including optional roles where relevant> | <state> |

## Entities, aggregates and value objects

| Element | Kind and business definition | Identifier or value equality | Key attributes | Lifecycle |
|---|---|---|---|---|
| <key and name> | <aggregate root, entity or value object> | <identity or equality> | <facts> | <states or reason> |

| Relationship | From and to | Cardinality | Aggregate boundary and meaning |
|---|---|---|---|
| <key> | <element keys> | <multiplicity at both ends> | <ownership, reference or containment> |

## Business events

| Event | Domain or subdomain scope | Business meaning and trigger | Identifiers and key facts | Versioned contract | State and first release |
|---|---|---|---|---|---|
| <key and past-tense name> | <scope> | <what became true> | <facts> | <reference or open item> | <state> |

## Data accountability

| Data area | Defining entities | Owning context | Authoritative system | Steward | Classification |
|---|---|---|---|---|---|
| <key and subject> | <entity keys> | <one context> | <one system> | <role> | <class> |

| External data | Owning domain and authoritative system | Acquisition | Permitted use |
|---|---|---|---|
| <key and subject> | <owner> | <event, query or copy> | <read, cache or other agreement> |

## Rules, obligations and constraints

| Rule | Testable statement | Kind | Source and effective release |
|---|---|---|---|
| <key> | <condition and observable outcome> | <invariant, policy, calculation or validation> | <reference> |

| Executable rule set | Purpose | Revision and count at capture | Authoritative source |
|---|---|---|---|
| <key> | <decision supported> | <version and count> | <reference> |

| Constraint or standard | Category | Business consequence | Source revision |
|---|---|---|---|
| <key> | <regulatory, industry, contractual or technical> | <specific restriction> | <reference> |

## Context coverage and derived views

| Context | Modules | Elements defined | Events published | Events consumed | Data consumed | Rules and rule sets | Context relationships |
|---|---|---|---|---|---|---|---|
| <key> | <keys> | <keys> | <keys> | <keys> | <owned or external keys> | <keys> | <keys> |

Record each relationship once at its owning row. Derive five views from those records: domain and neighbours with labelled exchanges, subdomain boundaries and dependencies, a context map labelled with mapping patterns, an aggregate/entity model with cardinalities, and the business event flow across context boundaries. Label the diagrams with the same keys and include readable captions.

## Evidence and release review

Capture separate dated snapshots for functional, data and regulatory requirements and for risks, assumptions, dependencies, issues and decisions. Record source query, capture time and zone, key, summary, type, priority or owner, state and locator. Cite each source once with revision and capture date, including policy, data dictionary, event contracts and applicable application and platform designs. Define abbreviations in the glossary and qualify business terms by context.

| Coverage check | Result or missing evidence | Owner | Reviewer and date |
|---|---|---|---|
| Every in-scope capability maps to a subdomain and every subdomain realizes a capability. Exclusions name their owners. | <result> | <role> | <review> |
| Every context has a subdomain, system owner and unique trace row. Each modeled element has one defining context. | <result> | <role> | <review> |
| Each locally defined event has one publisher and a contract reference. Imported events identify the external publisher. Each owned data area has one authority and each imported area names its owner. | <result> | <role> | <review> |
| Every rule, rule set and applicable transaction module appears in context coverage. All referenced and diagrammed keys resolve individually. Inapplicable links have reasons. | <result> | <role> | <review> |
| Changes and retirements reconcile to the prior revision. Retired keys remain reserved. Capture actual approval or leave the revision in review. | <result> | <role> | <review> |
