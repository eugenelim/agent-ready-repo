---
title: Model a business domain
summary: Sketch business concepts during discovery and refine them into a release model with agreed owners, events and rules.
pack: product-engineering
kind: how-to
---

# Model a business domain

Use the [Product Engineering pack](../../_shared/how-to/install-packs.md) to agree on what a domain owns and what its words mean.

## Sketch the domain during discovery

At the domain and MVP review, ask:

```text
Use frame-domain to sketch the Notifications domain. Walk through a completed send, name the actors, concepts and events, and show where ownership is uncertain.
```

The agent adds the conceptual sketch to the initiative’s `domain-framing.md` and records scope exclusions in `scope-boundary.md`. For example, “a completed send can lead to a receipt” captures a business relationship early. Whether a retry counts as another send is a question for the domain owner.

To see that first discussion as HTML, ask for the conceptual view of the framing. Its working terms and questions stay visible even when the owners are undecided.

![Early Notifications sketch showing a tentative receipt definition, a single transaction and an ownership question.](images/conceptual-domain.png)

## Refine a candidate boundary

Ask, “Show what changes if a retry represents a new send. Mark which meaning the Delivery and Receipts teams use, and who can settle it.” The agent updates the sketch with the exception and the owner’s answer. At release review, carry that answer into the model as confirmed, revised or still open.

## Refine the model for a release

Give the agent the framing sketch, any prior domain revision, the release scope and available contracts. Ask:

```text
Use frame-domain in domain-model mode for Notifications release 2. Trace a completed send across Delivery and Receipts. Ask who owns receipt identity, catalogue the event, check the invariant and show unresolved decisions. Produce the domain Markdown and its standalone HTML view.
```

Suppose the owners agree that Delivery publishes `EV-1 DeliveryCompleted`, and Receipts consumes it and owns the receipt register. The Receipts invariant permits at most one receipt per completed send. A redelivery of the same event therefore exercises an existing business rule. The owner still needs to decide how a new send attempt is identified.

The agent records the decision in the domain’s `domain-model.md`, derives the context and event views from the records, and produces `domain-model.html` for review. The application specification can then link the business event to an interface. Its platform design owns transport and access controls.

![Synthetic Notifications domain review showing the Delivery and Receipts boundaries, their event, the receipt invariant and an open ownership question.](images/domain-model.png)

Next, [design the application architecture](../../architect/how-to/shape-an-architecture-concept.md).
