# Designing a release for review

## Guide the release owner

1. **Set the boundary.** Open the [release index template](../assets/release-index.md). Prefill from the supplied handoff or requirements, prior revision and available designs. Show the increment and proposed changes. Ask the owner to settle any ambiguity about what ships before treating that boundary as agreed.
2. **Build the records.** Populate the inventory and contracts below. Ask the relevant owner one focused question when alternatives change the design, such as whether delivery is synchronous or queued. Keep a draft gap when the evidence is missing. Resume from the current index after an answer.
3. **Produce the views.** Apply the recipes below to the same records. Show the owner one end-to-end requirement with its implementing and supporting components. If the owner corrects it, update the source row and regenerate affected views.
4. **Review the increment.** Return the filled Markdown index, diagrams, changes since the prior release and unresolved items with owners. Invite the release owner to confirm or correct the evidence. Record actual reviewer decisions and dates only when supplied.

Identify the application, value stream, release, revision, date, accountable owner, review state and approvers. Name the users, capability, scope boundary and owners of excluded work. Keep a revision log with author, requirement changes and component additions, changes and retirements. Retain retired identities and never reassign them.

Use the release specification as an index. Link the application/system design for its context and container views. Put the complete inventory and trace checks in the release specification, with links to subsystem designs for internal structure. For review, check the linked designs at their own zoom and reconcile their keys against the inventory.

## Build the logical inventory

Give each component a stable key, kind, responsibility, team, reuse source, change state and profile status. Include shared units and composite boundaries. Record each member's parent and role once. Declare the required and optional roles of each composite type. Derive each composite layout from those memberships, including nested groups. Check for missing parents, cycles, empty required roles and unexplained optional gaps.

Start with the adopter’s declared architecture guidance, approved pattern catalogue or supplied pattern cards. Use the organization’s exact names, revisions, owners, applicability conditions and required or optional roles. Local patterns can stand alone or specialize an industry pattern. If the catalogue is unavailable, ask for the relevant entry or record the gap. If the organization uses no catalogue, proceed with the agreed design. Require an exception decision only when the adopter’s policy calls for one.

When a team adopts an architectural pattern, name it and explain which design decision it guides. For example, Pipes and Filters connects independent processing stages through a common message format. When a team adopts a reusable application archetype, cite its actual catalogue name and revision and map its instantiated components to their release keys. Record adaptations and ownership in the component profiles. Draw domain boundaries from business responsibilities.

Give each external system a key, owner, direction of interaction, transport and contract reference. Give each interface a key, endpoint or channel, transport, provider or producer, consumers and versioned contract. For each data structure identify its owner, store or channel and personal-data classification. Define fields with type, requiredness, constraints and allowed values, or cite the pinned schema containing them.

For every component, including a composite, show its design, interfaces provided and consumed, data owned and used, integration peers, performance budget and business logic. Give each rule a key, condition and observable result. Allocate quality targets under stated load and data volume. Explain inapplicable budgets. Resolve peers and dependencies from interface endpoints and distinguish call direction from message delivery.

## Draw views from the inventory

Use a context view for people, automated actors and external peers, with each interaction labelled by protocol and interface key. Show the logical components by layer with composite boundaries and distinct synchronous and asynchronous connections. Link detailed composite views showing member roles, stores and message paths. Use stable keys and legends across views.

For each critical flow, number the steps, name the requirement, participants and interfaces, and show responses and failure branches. When presenting the sequence, offer to walk the owner through a separate event-flow view for messaging. In the release index, show ordered delivery from each producer to each consumer, including error and dead-letter routes where used. Record why the event view is inapplicable for a synchronous-only release.

## Check the release evidence

Use the product team's requirement links to derive component data usage and coverage. Check every cited key against its register, including diagram labels. For each requirement, confirm at least one listed component participates in each cited interface. Reconcile the release inventory with the prior revision and account for components with no direct requirement. Resolve incomplete profiles before marking the specification complete.

Define domain terms, abbreviations and role meanings once. Cite authoritative sources by stable reference with revision, capture date and locator. Link physical topology, deployment, detailed test design, code and operating procedures at the point of use.

When a domain model exists, pin its revision and carry its context, business event, data authority and rule keys into the application mapping. Record which component implements or enforces each relevant decision. Send a disputed business meaning back to the domain owner. The physical design inherits the release keys for placement and controls.
