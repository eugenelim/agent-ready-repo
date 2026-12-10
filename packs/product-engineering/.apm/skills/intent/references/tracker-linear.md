# Linear

Bind the workspace, issue UUID and observed team. Re-read the issue's updated time, selected fields, parent and material ancestors before a dispatch or merge. The display identifier may change when moving between teams.

For an issue-based intent tree, label the strategy, capability and feature separately. Use **Set Parent** on the capability and feature. Linear does not inherit the parent's labels. Combine the intent-level labels with the top-level issue filter to find candidate missing parents. Verify the lookup under the reader's team access. Converting a parent issue into a project removes its sub-issue relationships, so recheck affected edges before using an existing snapshot.

For example, delegate an approved feature to the installed agent. A verified `AgentSessionEvent` with action `created` identifies a session. A `prompted` follow-up belongs to that session. Bind the native session ID and revalidate the actor, issue and requested action under [tracker intents](tracker-intents.md). An ordinary issue update can refresh the view without launching a session.

[Parent and sub-issues](https://linear.app/docs/parent-and-sub-issues) · [Agent session interaction](https://linear.app/developers/agent-interaction)

## Bind an incoming Linear session

A workspace admin installs the agent application and enables **Agent session events**. An authorized user delegates an issue to the agent in Linear. Linear creates the native session before your receiver sees its signed event. This path requires no repository intent or backlog commit.

In the trusted webhook receiver, pass the **exact raw request body** on standard input to the installed skill's helper:

```text
python3 -I <installed-intent>/scripts/linear_native_session.py
```

Supply the signing secret through the receiver's secret store as `LINEAR_WEBHOOK_SECRET` and the `Linear-Signature` header as `LINEAR_SIGNATURE`. Set `LINEAR_EXPECT_ORG`, `LINEAR_EXPECT_CLIENT`, `LINEAR_EXPECT_APP_USER`, `LINEAR_EXPECT_ACTOR`, `LINEAR_EXPECT_ACTION` and `LINEAR_EXPECT_ISSUE` from the trusted installation and authorized route. For a prompted event, also set `LINEAR_EXPECT_SESSION` from the existing claim. Keep credentials and raw bodies inside the receiver. Invoke through private pipes with a bounded request deadline. Return a timely HTTP acknowledgement independently of downstream work.

The helper verifies the signature, signed timestamp, installation, actor and issue binding. It returns the native session and issue IDs and the event action. A repeated created event names the same session. A prompted event can only steer its matched session. Recheck eligibility, current authorization and disclosure before using these IDs to fetch content. Deduplicate follow-up activities by signed activity ID in the receiver before forwarding their contents. The receipt establishes the identity of an existing session. Any external worker launch still requires the atomic claim and fencing guarantees in the shared host contract.

[Linear webhook signing](https://linear.app/developers/webhooks) · [Linear agent webhook schema](https://raw.githubusercontent.com/linear/linear/master/packages/sdk/src/schema.graphql)
