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
Use architect-design in release-specification mode to draft the application specification for our notification release. Use the attached design, inventory and requirements. Show which components changed, which are shared, and which retired. Trace the new delivery channel through its interface, data, business rules and latency budget. Flag missing contracts or test links for review.
```

Expect a release index with stable component keys, linked designs and a list of gaps. Use it with the release owner to check coverage before sign-off.

### Worked example: add a second delivery channel

Suppose the handoff says `REQ-7` requires a receipt after a notification is sent. The owner confirms delivery is queued. Enter the notification service as producer of `IF-2`, the receipt worker as consumer, and `delivery.sent.v1` as the channel. The event view follows directly:

```mermaid
flowchart LR
    N["Notification service"] -. "IF-2 · delivery.sent.v1" .-> W["Receipt worker"]
```

The worker profile lists `IF-2` as consumed. The service profile lists it as produced. If the owner adds a second consumer, update the interface row and ask the agent to rebuild both the event view and affected profiles.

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
