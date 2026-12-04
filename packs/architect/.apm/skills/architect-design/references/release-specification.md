# Designing a release for review

Identify the application, value stream, release, revision, date, accountable owner, review state and approvers. Name the users, capability, scope boundary and owners of excluded work. Keep a revision log with author, requirement changes and component additions, changes and retirements. Retain retired identities and never reassign them.

Use the release specification as an index. Link the application/system design for its context and container views. Put the complete inventory and trace checks in the release specification, with links to subsystem designs for internal structure. For review, check the linked designs at their own zoom and reconcile their keys against the inventory.

## Build the logical inventory

Give each component a stable key, kind, responsibility, team, reuse source, change state and profile status. Include shared units and composite boundaries. Record each member's parent and role once. Declare the required and optional roles of each composite type. Derive each composite layout from those memberships, including nested groups. Check for missing parents, cycles, empty required roles and unexplained optional gaps.

Give each external system a key, owner, direction of interaction, transport and contract reference. Give each interface a key, endpoint or channel, transport, provider or producer, consumers and versioned contract. For each data structure identify its owner, store or channel and personal-data classification. Define fields with type, requiredness, constraints and allowed values, or cite the pinned schema containing them.

For every component, including a composite, show its design, interfaces provided and consumed, data owned and used, integration peers, performance budget and business logic. Give each rule a key, condition and observable result. Allocate quality targets under stated load and data volume. Explain inapplicable budgets. Resolve peers and dependencies from interface endpoints and distinguish call direction from message delivery.

## Draw views from the inventory

Use a context view for people, automated actors and external peers, with each interaction labelled by protocol and interface key. Show the logical components by layer with composite boundaries and distinct synchronous and asynchronous connections. Link detailed composite views showing member roles, stores and message paths. Use stable keys and legends across views.

For each critical flow, number the steps, name the requirement, participants and interfaces, and show responses and failure branches. For messaging, show ordered delivery from each producer to each consumer, including error and dead-letter routes where used. Record why the event view is inapplicable for a synchronous-only release.

## Check the release evidence

Use the product team's requirement links to derive component data usage and coverage. Check every cited key against its register, including diagram labels. For each requirement, confirm at least one listed component participates in each cited interface. Reconcile the release inventory with the prior revision and account for components with no direct requirement. Resolve incomplete profiles before marking the specification complete.

Define domain terms, abbreviations and role meanings once. Cite authoritative sources by stable reference with revision, capture date and locator. Link physical topology, deployment, detailed test design, code and operating procedures at the point of use.
