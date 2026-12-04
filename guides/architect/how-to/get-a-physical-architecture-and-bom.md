---
title: Get a physical architecture and bill of materials
summary: Turn a finished design into where each part runs and what it costs, as a physical architecture and a priced bill of materials.
pack: architect
kind: how-to
---

# Get a physical architecture and bill of materials

You can turn a finished design into a physical architecture, which shows where each part of the system runs, and a bill of materials (BOM), which lists every item the design needs and what it costs.

## Install the pack

To get this job, install the `architect` pack:

```bash
agentbundle install --pack architect
```

Without Core, the result comes back in chat or goes to a folder you choose; with Core, it is saved beside the design in your repository.

## Ask for it after a design

Once you accept a design from `architect-design`, ask for the physical view:

```text
Add a physical architecture and bill of materials to this design.
```

The agent drafts where each deployable part runs, then lists every item it needs.

## Review the platform design

Give the agent the application release revision, component and interface keys, quality targets, and available platform decisions. Ask:

```text
Use architect-design in platform-design mode for Notifications release 2. Take the receipt worker through placement, sizing, network and permission boundaries, and the operational settings for IF-3. Draw the five architecture views. Flag missing recovery and load evidence with owners. Produce platform-design.md and its standalone HTML companion.
```

The platform owner confirms placement, the security owner reviews permitted actions, and operations reviews sizing and recovery. The agent maps their decisions back to the release keys. The separate platform design links to the logical specification, deployment plan and BOM.

### Worked example

Suppose the receipt worker files a receipt through `IF-3`. The platform owner places runtime unit `UNIT-1` in the application zone. The records service sits in the partner zone. The proposed grant lets the workload identity create receipts, with enforcement by the records service. The security owner still needs to approve that scope before production promotion. Throughput remains open until the platform team supplies a load test.

| Component | Unit | Zone crossing | Permission | Evidence still due |
|---|---|---|---|---|
| Receipt worker | UNIT-1 | FLOW-1 · application to partner | PERM-1 · create receipt | Capacity target and measured load |

The screenshot shows the corresponding synthetic HTML review. Open `platform-design.html` locally to share the same revision with platform, security and operations reviewers.

### Read the physical diagrams

![Target architecture and production deployment diagrams showing the broker, runtime instances and failure domains.](images/platform-design-diagrams.png)

![Network topology, identity and permission boundaries, and integration architecture labelled with zones and interface keys.](images/platform-design-diagram-detail.png)

### Check the supporting records

![Deployment view placing the receipt worker and partner service in separate zones, with failure domains, sizing evidence and environment differences.](images/platform-design.png)

Read the trust view alongside the deployment view. The egress policy allows the route. The partner separately authenticates the worker and authorizes receipt creation. Operations still needs evidence for the retry limits and recovery objectives.

![Trust boundary enforcement, scoped create permission, retry behavior, and outstanding recovery evidence for IF-3.](images/platform-design-detail.png)

## Read the bill of materials

To see what each line costs and what is still missing, ask:

```text
Which BOM lines are unpriced, and why?
```

Each line names the exact item, such as a cloud plan, a container image address, or a library and its version, and shows whether its price is cited, unpriced (no grounded price was found), or has no direct cost.

## Price a change

To see what a change to an existing system adds or removes, ask:

```text
Show the delta BOM for this change.
```

Each line is marked add, remove, or resize, and the total shows the net monthly change: added cost minus removed cost, per month.

## Save it

To keep the result, say:

```text
Save the physical architecture beside the design.
```

The agent shows the file path, waits for your yes, and saves `physical-architecture.md` in the design's folder.
