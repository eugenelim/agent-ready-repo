---
title: "Design the architecture"
summary: "Agree an architecture on half a page, then draw it and get it reviewed."
pack: architect
kind: how-to
uses: [architect]
aliases:
  - guides/architect/how-to/diagram-a-system
  - guides/architect/how-to/review-an-architecture-artifact
---

# Design the architecture

Name the technical choice you face, and your agent checks whether an existing design already answers it.

## Frame the choice

To check whether an earlier design already answers your question, ask:

```text
Use architect-design to decide whether our existing design for account notifications answers this new delivery-channel question before creating a new architecture artifact.
```

If it does, the agent reuses it and stops. Otherwise it asks three to five questions about what you are building, who it affects, why now, and what success looks like.

## Compare options

To get the shape agreed while changing it still costs a sentence, ask:

```text
Draft the architecture concept for account notifications.
```

The agent writes a concept of half a page: the problem, your constraints, one or two candidate shapes, the cloud provider, the top quality attributes, and the key trade-off. It waits for you to agree before going further.

## Write the design

If the concept settles the decision, stop there. If trade-offs are still open, ask:

```text
Write the full design document for the agreed concept.
```

The agent drafts the document for the scope you chose, then flags any decision worth recording as an ADR (an architecture decision record).

## Specify a release

Give the agent the agreed design, the previous release inventory if one exists, and the requirements for this increment. For example, ask:

```text
Use architect-design in release-specification mode to draft the application specification for our notification release. Use the attached design, inventory and requirements. Show which components changed, which are shared, and which retired. Produce the external systems, interface and data structure registers and derive each component’s dependencies from the interface endpoints. Draw a numbered sequence for the delivery flow and show its error path. Walk me through the event flow if delivery is queued. Flag missing contracts or test links for review.
```

Expect a release index with stable component keys, linked designs and a list of gaps. Use it with the release owner to check coverage before sign-off.

If your organization maintains a pattern catalogue, attach the relevant card. For example, ask, “Use our Receipt Processor archetype, revision 3. Map its required worker and optional audit sink to this release. Show any deviations and who decides them.” The name in this example is synthetic. Use your catalogue’s real name and roles, or omit this step if your team uses no catalogue.

### Worked example: add a second delivery channel

Suppose the handoff says `REQ-7` requires a receipt after a notification is sent. The owner confirms delivery is queued. The owner also confirms that the worker files each receipt with a separate records service. The **external systems register** records that boundary.

| External key and system | Owner | Direction relative to the application | Transport | Contract |
|---|---|---|---|---|
| EXT-1 · Records service | Records team | Outbound request from receipt worker | HTTPS | Receipt API v1 |

The **interface register** identifies who sends and receives the message.

| Interface | Provider or producer | Consumer | Endpoint or channel | Contract |
|---|---|---|---|---|
| IF-2 | Notification service | Receipt worker | delivery.sent | DeliverySent v1 |
| IF-3 | EXT-1 · Records service | Receipt worker | POST /receipts | Receipt API v1 |

The **data structure register** identifies who owns the payload and what the consumer may rely on.

| Data key and structure | Owner | Channel | Personal data | Field definition |
|---|---|---|---|---|
| DATA-3 · DeliverySent v1 | Notification service | delivery.sent | No, for this synthetic payload | batch_code · required string · identifies a synthetic batch |

The **sequence diagram** shows when the worker acts and where the flow can fail.

```mermaid
sequenceDiagram
    autonumber
    participant N as Notification service
    participant W as Receipt worker
    participant R as EXT-1 Records service
    N--)W: IF-2 · DeliverySent v1 (REQ-7)
    alt Payload passes validation
        W->>R: IF-3 · File receipt
        R-->>W: Receipt accepted
    else Missing batch_code
        W->>W: Record validation failure
    end
```

*The receipt worker files a valid receipt with the records service and records a failure when the batch code is missing.*

The **event-flow diagram** shows the route between participants. It can expand as more consumers subscribe:

```mermaid
flowchart LR
    N["Notification service"] -. "IF-2 · delivery.sent" .-> W["Receipt worker"]
```

*The notification service publishes on delivery.sent through IF-2. The receipt worker consumes the event.*

The **component dependency view** uses those same endpoints. The message travels to the worker, while the worker depends on the producer’s contract.

| Component | Depends on | Depended on by | Interface |
|---|---|---|---|
| Receipt worker | Notification service’s event contract | None for this interface | IF-2 |
| Notification service | None for this interface | Receipt worker | IF-2 |
| Receipt worker | EXT-1 · Records service | None for this interface | IF-3 |

For a synchronous API, the caller depends on the provider. If the owner adds a second consumer, update the interface row and ask the agent to refresh the event view, dependency rows and affected profiles.

## Open the release review as HTML

After checking the Markdown draft, ask:

```text
Use release-specification mode with HTML output. Save a standalone HTML copy beside the Markdown, using the same release records and review status.
```

Open the HTML file locally. This screenshot shows the shipped layout with the synthetic receipt example.

### Read the application diagrams

![Application context and logical component views showing the event interface and the Records API.](images/release-specification-diagrams.png)

![Event flow and numbered sequence diagram with lifelines, a partner response and the invalid-payload branch.](images/release-specification-diagram-detail.png)

### Check the supporting records

![Application view showing the producer and consumer, changed and new components, external owner and interface contracts.](images/release-specification.png)

Follow the same interface into the runtime view. The worker checks the payload before filing a receipt. The trace links the requirement to its implementing components, rules and pending integration test. The latency target has a separate performance test.

![Runtime steps, replay and rejection paths, functional and latency requirements, and payload field constraints.](images/release-specification-detail.png)

For hosting, network, capacity and access decisions, use the separate [platform design review](get-a-physical-architecture-and-bom.md#review-the-platform-design).

## Draw it

To see the design as a picture, ask:

```text
Draw the notification service as a C4 container diagram.
```

The `architect-diagram` skill picks the notation from your words, checks the Mermaid diagram against its rubric, and offers to save it. Add "as a draw.io file" to also get an editable `.drawio` file.

## Get it reviewed

To find what is wrong with a diagram or design document, paste it or give its path and ask:

```text
Review this architecture design for our payments-routing service.
```

The `architect-review` skill answers with a verdict (SHIP IT, SHIP WITH CHANGES, MAJOR REWRITE, or WRONG ARTIFACT) and findings ordered by severity, each with a suggested fix.

Next, [design the API contract](../../contracts/how-to/generate-an-api-contract.md) the architecture exposes.
