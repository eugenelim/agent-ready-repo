# Supervisor — driving a full-mode run

> **Loaded when:** a full-mode run starts, resumes, or needs to answer a
> request, a refusal, or a human decision. `SKILL.md` keeps the loop's shape and
> the decisions each step owns. This file owns the commands, the request kinds,
> the result shapes, and the refusals.
> **Why progressive disclosure:** light mode never runs the supervisor, and a
> full-mode run needs each verb only at the step that uses it.

The supervisor, `scripts/work-supervisor.py`, owns procedure for an approved
spec: it projects the plan's tasks, decides what happens next, commits each
admitted step to Git, records approvals and evidence, and decides when the run is
ready. The controller — the agent following `SKILL.md` — owns everything a
worker cannot be trusted with: it writes spec and plan edits, dispatches
subagents, runs the gates, and carries a named human's answers. Never edit
anything under `<spec-dir>/.supervisor/` or `<spec-dir>/delivery/` by hand.

Every verb prints one JSON object and runs from the repository root under the
standard library alone (Python 3.11 or later):

| Verb | What it does |
| --- | --- |
| `park <spec-dir> --gate spec-approved\|plan-approved --intent code\|spec-plan --code-trust trusted\|untrusted` | Records that a human approval gate is waiting, in one record per spec under `<git-dir>/agentbundle-supervisor/gates/`, and answers `{"status": "parked" \| "current", "gate", "spec_dir", "spec_digest", "plan_digest", "intent", "code_trust", "commit"}`. It refuses unless both artifacts are committed unchanged and carry the statuses the gate needs. It never approves anything and writes nothing under the spec directory; running it again on an unchanged gate answers `current`. |
| `gates` | Read-only. Answers `{"gates": [...]}`: one entry per parked gate, sorted by spec directory, with `spec_dir`, `gate`, `spec_digest`, `plan_digest`, `intent`, `code_trust`, `commit`, `read` (the two `git --no-pager --no-replace-objects --no-lazy-fetch cat-file blob <commit>:<path>` commands for the parked bytes; no flag may be removed, and `--no-lazy-fetch` needs Git 2.44 or later), `answers` (what each human answer does next), and `state`. A gate that `start` has since admitted is not listed. |
| `start <spec-dir> --intent code\|spec-plan --code-trust trusted\|untrusted --authority-ref owner[:<hex>] --review-authority-ref plan-reviewer[:<hex>] --approved-spec-digest <64 hex> --approved-plan-digest <64 hex>` | Reads the approved spec and plan, checks them against the two digests, appends the approval pair in one commit, and answers `{"status": "admitted" \| "current" \| "terminal", "run_id", "sequence"}`. A `spec-plan` intent ends terminal with no tasks. Running it again on an admitted run answers `current`. Both digest arguments are required whenever `start` records an approval pair, and are ignored when it answers `current`. |
| `next <spec-dir>` | Derives the one current action and answers `{"request": {...}}`, `{"terminal": true}`, or `{"refusal": {...}}`. It also commits a pending controller plan edit and the supervisor's own red proofs and effect intents. |
| `report <spec-dir> <result.json>` | Admits one result for the current request and answers `{"admitted": "<step>"}`, or refuses and commits nothing from it. |
| `report <spec-dir> <result.json> --next` | Runs `report`; once the result is admitted, also runs `next` on fresh state in the same call and prints `{"admitted": "<step>", "next": <what `next` prints>}`. It exits as `next` would, 1 when that part refuses. A refused report prints the refusal, exits 1, and leaves the open attempt as it was. |
| `execute-gates <spec-dir> --request <id>` | Runs the approved commands for the current `implement-task` or `run-gates` issuance and answers `{"execution": {...}, "display": {...}}`. Inspect `execution.outcome`; exit 0 alone does not mean the gates passed. See [Observed gates](#observed-gates). |
| `gate-output <spec-dir> --execution <id> --command <n> --stream stdout\|stderr` | Returns a slice of one command's retained, masked output. Read-only. See [Observed gates](#observed-gates). |
| `execute-gates <spec-dir> --request <id> --report <result.json>` | Validates the result first and refuses, running no gate command, unless the open request is `implement-task` and the result is an `implement-task` result naming the current run and that request. It then runs `execute-gates`. A `passed` outcome also runs `report` and prints `{"execution": {...}, "admitted": "<step>"}`; any other outcome prints only the execution, records no report, leaves the issuance open, and exits as plain `execute-gates` does; if `report` then refuses, it prints `{"execution": {...}, "refusal": {...}}` and exits 1, the issuance stays open, and a corrected `report` can follow. |
| `correct-task <spec-dir> --task <task-id-or-Tn> --reason <text>` | Opens an owner decision for an admitted task; see [Correcting an admitted task](#correcting-an-admitted-task). |
| `commit-record <spec-dir> --manifest <file>` | Commits the controller's exact declared record bytes plus an audit row; see [Controller record commits](#controller-record-commits). |
| `run-concurrent <spec-dir> --request <id>` | Blocks while it runs the one `run-concurrent` request `next` issued: spawns the run's pinned launcher, checks its containment attestation before releasing the worker, reads the one access line the launcher sends at the end, ingests the attempt directory itself, and integrates the result in floor order (by exact source only when its access attestation is incomplete). A request runs once: a second invocation refuses `request-consumed` and spawns nothing. Answers `{"run_concurrent": {"outcome": "landed" \| "held" \| "conflict" \| "floor" \| "cancelled" \| "residue", ...}}`, or `"batch"` with one such entry per attempt. |
| `status <spec-dir> [--json] [--check]` | View (also reclaims orphan gate processes and scratch): run, stage, retry count and cap, readiness, task list with completion and failed attempts, the current request, and any refusal. The run and readiness include `review_budget`; a non-terminal run also prints `run_store` and `worktree_removal_warning`. With `--check`: exit 0 when the run is sound or terminal, 1 on a refusal, 3 when the retry cap is reached on a run that is not terminal (this wins over 1). |
| `resolve-effect <spec-dir> --operation <key> --decision effect-confirmed\|do-not-retry\|retry-authorized --authority-ref effect-authority[:<hex>]` | Records a named human's decision about an external effect whose outcome could not be established. |

`--json` goes after the verb on every verb. It is accepted and changes nothing,
since every verb already prints one JSON object. Separately,
`status`, `next` and the `next` part of `report --next` carry a `route` field
naming the next action; its strings are the routing table in session-resumption.md
([link](session-resumption.md)).

Each action a procedure engine would own has one home among these verbs:

| Action | Verb |
| --- | --- |
| Waiting human approval gates: record one, list them | `park`, `gates` |
| Run initialization, plan approval, and plan locking | `start` |
| Phase transitions, task scheduling in dependency order, and wave advance | `next` derives the one current action from committed facts; no wave or phase is set by hand |
| Attempt and dispatch recording | `next` opens the attempt, `report` closes it |
| Full-mode review recording | `report` of a selection, a review report, an assessment, or a human decision |
| Status and run identity | `status`, which prints the run id, stage, and retry count |
| External-effect decisions | `resolve-effect` |
| Reset | none: a run is never reset; `start` on an admitted run answers `current`, and a plan edit reprojects tasks |

Exit codes: 0 success (and `status --check` on a sound or terminal run), 1
refusal, 2 usage error, and 3 only from `status --check`, when the retry cap is
reached on a run that is not terminal. A usage error prints
`{"error": "usage", "detail"}`: a bad argument, a path outside the repository, no
Git repository, or an `unsupported-git-version`. A refusal prints
`{"refusal": {"code", "owner", "detail"}}`; `owner` names who must act next, and
[Refusals and their owners](#refusals-and-their-owners) lists the codes.

## Parked gates

A gate is parked after its pre-EXECUTE reviewers are clean and before a human
answers. `park` is the only writer; `gates` and every other verb only read.

- **Order.** Park `spec-approved` while the spec is `Draft`. The spec approver
  then writes `Status: Approved` and the plan Changelog entry, and the controller
  parks `plan-approved`, which needs the spec `Approved` and the plan `Drafting`. A `plan-approved` park refuses `gate-spec-changed` when
  the spec differs from the one the spec gate recorded.
- **Approval entry.** One line, placed under the file's last `## Changelog`
  heading: `- YYYY-MM-DD: spec|plan|amendment approved by <handle>`, optionally
  followed by ` (scope)`, ` (build strategy)` or ` (scope and build strategy)`;
  the final period is optional. The entry region ends at the first later heading
  or fence line (a line starting, after any indentation, with `#`, three backticks
  or three tildes); lines from there on count toward the digest as written. The kind is `spec`, `plan`, or `amendment`. A wrapped or differently worded entry is ordinary text and
  changes the gate digest. This is the one statement of the form; other files
  point here.
- **Entry fields.** `gates` prints the parked digests, the commit, the exact
  `git --no-pager --no-replace-objects --no-lazy-fetch cat-file blob <commit>:<path>`
  commands a human can run to read the parked bytes (no flag may be removed),
  and one `answers` line per outcome (`approve`, `reject`, `no-answer`). Show
  the human the entry. The read commands print exactly the stored bytes, so
  what the human reads is what `start` will check.
- **States.** `pending`: the record still matches the committed and working
  bytes and the statuses the gate needs, so a human may be asked. `stale`: an
  artifact changed, was removed, or can no longer be read at the parked commit;
  the entry is not approvable, so review the new bytes and park again. `invalid`:
  a store entry is not a readable park record; it carries no digests, and `park`
  replaces it.
- **No default.** A parked gate is never approved by the supervisor. No answer, a
  timeout, a stale entry, or a listing is not an approval. Dispatch no
  implementation work for a parked spec, and edit its spec or plan only through
  the rejected-gate route in the lifecycle reference.
- **Digests come from the answers.** The spec digest passed to `start` is the one
  the spec approver answered with; the plan digest is the one the plan approver
  answered with. A digest copied from `park` or `gates` output without that
  answer is not an approval.

## Before `start`

`start` needs a spec at `Approved` or `Implementing` and a plan at `Approved` or
`Executing`; a terminal intent in the spec's `## Terminal Intent` section that
equals `--intent`; and every record the spec cites readable inside the
repository. It also commits to Git, so run it from a clean branch.

- **`--intent`** is `code` for implementation work and `spec-plan` for work that
  ends once the spec and plan are approved.
- **`--code-trust`** is `trusted` only when running this repository's own code —
  stubs, tests, gates — on this host is acceptable. `untrusted` on a host with no
  verified containment makes the supervisor open an `untrusted-code`
  human decision before it runs any task code.
- **`--authority-ref`** names the human who approved the scope, and
  **`--review-authority-ref`** the one who approved the plan. Each is a role
  name, optionally followed by `:` and 12 to 64 hexadecimal characters that
  identify the person: `owner`, `owner:0123456789ab`. The supervisor records the
  reference; it does not authenticate it, so take it from the human, never from
  a worker's output.
- **`--launcher-sha256`** and **`--launcher`** are optional. They name the
  executable the supervisor may spawn for a concurrent attempt: 64 lowercase
  hexadecimal characters taken from the owner's own approval answer, and the
  path of a file outside the work tree. `start` records the digest in the
  approval line and copies the file into the run store only when its bytes hash
  to that digest; the copy is the launcher for the life of the run. A digest with
  no matching file pins nothing and records a security event, and neither case
  refuses `start`. A launcher file that is a test fixture refuses
  `launcher-fixture-refused`.
- **`--approved-spec-digest`** and **`--approved-plan-digest`** are 64 lowercase
  hexadecimal characters: the gate digests each approver answered with. `start`
  reads `spec.md` and `plan.md` once, before it writes anything, and refuses
  unless both gate digests equal the arguments. They are required whenever
  `start` would record an approval pair (no pair yet, or a changed envelope,
  intent, or trust), and ignored when it answers `current`. Never take them from
  `park` or `gates` output alone.

`start` requires a linked worktree. The explicit `--allow-primary-checkout`
override allows the primary checkout and is recorded in the approval; it never
bypasses another run's reservation. One active run reserves each checkout,
across specs. Terminal cleanup re-reads state under the run lock before release;
a reopened run keeps its reservation. A reservation whose run store is absent
is stale and does not block. Existing admitted runs without a
reservation continue without retrofitting one.

Pass `--review-run-id <pre-execute-uuid>` to carry the spec-stage review budget
into admission. Without it, first admission creates a fresh review identity;
it cannot infer which pre-EXECUTE artifacts belong to this run. The identity
cannot be rebound after admission.

From the moment `start` is admitted the installed skill's scripts are pinned: if
any supervisor file differs from the pinned digests, every verb refuses
`supervisor-changed`. The one exception is `status` in a checkout with no store
for the run, which answers from the committed records. Do not edit the installed
skill during a run; regenerate
it only when a `regenerate` request asks for it.

### Concurrent attempts

`supervisor-policy.json` ships `concurrency: sequential`: one attempt at a time,
and nothing below applies. When the policy names `enforced-allowlist` or
`complete-trace`, `next` names the first ready task in a `run-concurrent`
request only when every one of these holds, and otherwise issues it as an
ordinary request:

- the task declares `Reads:` and `Writes:` (repository paths; a `Reads:` entry
  may end in `/` for a listing or `/**` for a walk, a `Writes:` entry in `/**`
  for a subtree), none of them a malformed path, a glob other than a trailing
  `/**`, a `Writes:` entry ending in `/`, or a path under `delivery/` or the spec
  directory;
- the task has no `stub` fence, and its reprojection bound is unspent;
- the host is POSIX, Git is 2.41 or later, and the repository configuration has
  no `merge.*` key;
- the run pinned a launcher at `start`; and
- the task's dependencies are integrated.

A batch is the first tasks, in the order the sequential loop would issue them,
that are admissible and whose declared reads and writes do not meet one another's
writes, up to `max_concurrent_attempts`. The `run-concurrent` request names them in
that order; at most one such request is open, and no floor request issues while it
is. Each task kept on the floor carries one reason code in
the journal line `next` appends (`floor_reason`) and in `status`
(`concurrency.floor_reason`): `reads-missing`, `writes-missing`, `invalid-path`,
`invalid-glob`, `writes-listing`, `protected-path`, `stub-fence`,
`reprojection-bound`, `non-posix-host`, `git-version`, `merge-config`, or
`launcher-pin`. After an attempt that did not land, the same field carries the
reason it ended: for example a `binding-*` or `denial-missing` check of the
containment attestation, an `access-*` check of the access attestation,
`processes-not-ended`, `launcher-changed`, `attempt-lost`, or `end-unconfirmed`.
No launcher-supplied text appears in either place. An attempt that ended in
`end-unconfirmed` leaves its directory behind, because the end of its launcher's
process group could not be confirmed.

A `run-concurrent` request is checked like any other attempt, and every verb
first settles an attempt whose `run-concurrent` run died: it records the attempt
as landed when its commit is already in history, keeps it held when its result was
already recorded, and otherwise ends the launcher's process group and issues the
task on the floor.

#### Held results and ordered integration

The verb runs the attempts side by side and settles each as it finishes. A finished
result is first recorded by its identity: a record in the run store's `held/`
directory (the tree the supervisor ingested, the digest of the access line, the
attested reads and writes, and the source commit) and a ref
`refs/agentbundle/delivery/<run>/<token>/held/<attempt>` that names the tree. A held
result is not an open attempt and its task is not complete, so a floor attempt for
an earlier task can still be issued, and a task that depends on the held one is not.
Every later attempt's manifest includes the held record and ref; a worker that
changes, adds, or removes either gets `attempt-residue`. Integration lands only a held
record that the supervisor's own consumed and result records for the same request,
attempt, task, tree, and access-line digest back, and whose held ref names its tree.
A result that changes a path under the installed skill directory, the spec directory,
or a cited record fails its attempt as `protected-path-changed` before it is held.
A concurrent landing records a `concurrent-integration` receipt, not a task-gate
pass: no gate ran for it, and `run-gates` stays the gate of record.

Integration takes one cross-process lock, `integration.lock` in the run store, and
lands results in the sequential order whatever order they finished in. These verbs
integrate: `run-concurrent` as each attempt finishes, `report` for a floor result
(after landing it, every held result now next follows), and `next` before it
derives. Under the lock the supervisor reads the tip once and uses that one read
for each of these steps:

1. A result whose source commit is the tip lands as it is. Any other result needs a
   complete access attestation; without one it is refused as `incomplete-attestation`.
2. Every attested read and write is checked against each path changed from the source
   commit to the tip, both ends of a rename and each parent directory included; a
   meeting is refused as `meets`. The same closed rows decide a meeting as at
   admission, and paths compare in Unicode NFC, folded for case on a repository
   whose `core.ignoreCase` is true.
3. A `merge.*` key in repository or worktree configuration is refused as
   `merge-config`, and a `merge` attribute from any source other than a committed
   attributes file is refused as `merge-attribute`. Attributes are read only from the
   empty tree, through Git's global `--attr-source` option.
4. The merge is `git merge-tree --write-tree` with its merge base pinned to the
   source commit, attributes read from the empty tree, and no strategy option. A
   conflict is `content`.
5. The merged tree may differ from the tip only at paths the result changed
   (`outside-changed-paths`), and every symbolic link in it must still point inside
   the work tree and away from trusted and protected paths (`link-target`).
6. The commit carries the attempt's trailer, and `HEAD` and the product ref move
   together from the tip that was read; a ref that moved first is `cas-lost`. The
   supervisor then records the integration (source commit, tip, result commit and
   tree, access-line digest, and the merge algorithm with the Git version that ran
   it) and brings the working tree and index to the product ref before any floor
   request issues.

Any refusal leaves the product ref, `HEAD`, the index, and `delivery/` as they were,
writes one conflict record under `conflicts/` (repository paths only, capped, with
the total count and a truncation flag), and projects the task again from the new tip
under a new request. Each such projection counts toward the reprojection bound; a
task that spent it runs on the floor. A killed run converges on the next verb: a
commit carrying the attempt's trailer on the tip's first-parent chain since the
source commit is the landed result, and the verb records it without a second commit.

#### Failures, cancellation, and plan changes

A failure has task blast radius. An attempt that fails, is refused, or conflicts is
dealt with alone, and so is each running sibling whose declared reads and writes meet
its own; every other sibling's result integrates as it would have. Each such sibling
is cancelled: the verb sends its launcher `abort`, ends the launcher's process group,
and confirms the end within 10 seconds before the task is projected again onto a
fresh attempt directory (`cancelled`, reason `sibling-failed`). An end that cannot
be confirmed sends the task to the floor and leaves the attempt directory behind
(`residue`). A cancelled attempt's result is never admitted, even one that arrives
after the cancellation. An attempt that sends no access line within
`attempt_timeout_seconds` is cancelled the same way (reason `access-timeout`).

A task projected again, whether after an integration conflict or after a cancellation
whose end was confirmed, counts toward `reprojection_bound`; at the bound its next
attempt runs on the floor (`reprojection-bound`). An attempt directory refused at
ingestion (any ingestion code except `protected-path-changed`) is cancelled the same
way (a symbolic link named like `.gitmodules`, or one of its HFS or NTFS aliases, is
`attempt-git-name`; link resolution that needs more than 1,000,000 steps in all is
`attempt-too-large`; a Git failure during ingestion is `attempt-unreadable`, and its
message never reaches the verb's output): its task is projected again and the attempt counts toward the bound. Each
projection again is a journal line (`outcome` `conflict` or `cancelled`,
`reprojected: true`) and an entry in `status` (`concurrency.attempts`,
`reprojected: true`). Each attempt whose result is held also journals one
`outcome: settled` line as it settles, so the journal's order is completion order.

A controller replan or a stub-fence revision is admitted only while no attempt is
open; an edit beside one is `attempt-residue`. Once the open attempts end, it is
admitted as one `replan` step, which discards every held result: the held record and
ref are removed, the attempt closes as `discarded` (reason `plan-changed`), and the
task is projected again under a new request. A discard does not count toward the
bound. No `run-gates`, `review-role`, or evidence receipt issues while an attempt is
open or a result is held, and each names a commit the product ref has held.

#### Reason codes

Every reason in the journal (`reason`, `floor_reason`) and in `status`
(`concurrency.attempts[].reason`, `concurrency.floor_reason`) is one code from a
closed set, and no launcher-supplied text appears in either place. Besides the
admission codes above, the set names:

- each check of the containment attestation: `containment-timeout`,
  `containment-oversized`, `containment-schema`, `containment-missing`,
  `binding-run-id`, `binding-attempt-id`, `binding-grant-id`, `binding-nonce`,
  `binding-launcher`, `read-enforcement`, `allowlist-mismatch`, `network-allowed`,
  `write-roots`, `broader-than-grant`, `denial-missing`;
- each defect that fails an attempt: `access-oversized`, `access-schema`,
  `access-binding`, `access-token`, `access-extra-line`, `access-timeout`,
  `access-missing`, `processes-not-ended`, `launcher-changed`, `launcher-closed`,
  `launcher-spawn-failed`, and the ingestion codes `attempt-location`,
  `attempt-too-large`, `attempt-special-file`, `attempt-hard-link`,
  `attempt-bad-path`, `attempt-git-name`, `attempt-unsafe-link`, `attempt-changed`,
  `attempt-unreadable`, `protected-path-changed`;
- each defect that leaves an integration by exact source only (the result lands, and
  the code is its reason): `access-mode`, `access-read-outside`, `access-bad-path`,
  `access-too-many`, `access-write-missing`, `access-incomplete`;
- each refusal reason of an integration that did not land: `meets`, `content`,
  `merge-attribute`, `merge-config`, `outside-changed-paths`, `stale-authority`,
  `cas-lost`, `incomplete-attestation`, `link-target`; and
- `sibling-failed`, `plan-changed`, `attempt-lost`, `end-unconfirmed`,
  and `attempt-error`.

The run's mode (`concurrency.mode`) says whether the policy opted in.

### Git settings the supervisor does not support

The supervisor runs every Git call with hooks, fsmonitor, filters, external diff,
text conversion, signing, replace refs, and system and global configuration
switched off. These kinds of configuration make a run impossible, so fix them
before `start`:

- **A code-running setting in repository or worktree configuration.** `start`
  refuses `unsupported-git-config` and names the setting. These settings run a
  program: `filter.<name>.clean`, `.smudge`, and `.process`;
  `diff.<name>.textconv` and `.command`; `diff.external`; `core.sshCommand`;
  `core.fsmonitor` set to anything but a boolean; `core.hooksPath`;
  `gpg.program` and `gpg.<name>.program`; `gpg.ssh.defaultKeyCommand`;
  `include.path` and `includeIf.<condition>.path`; and any other key whose name
  ends in `command` or `program`.
- **A merge driver in repository or worktree configuration**
  (`merge.<name>.driver`). `start` refuses `unsupported-git-config`.
- **A filter defined in global or system configuration that an attributes file
  Git reads for the worktree uses.** `start` refuses `unsupported-git-config`
  the same way. Git LFS is the common case: remove the filter from the
  repository's attributes, or run the work in a checkout without it.

A Git older than 2.32 does not honour the empty global configuration the helper
sets, so every verb answers `{"error": "usage"}` with a `detail` starting
`unsupported-git-version` and exits 2: it is a usage error, never a refusal.
Upgrade Git.

## The loop

After `start` is admitted, repeat until `next` answers `terminal`:

1. `next <spec-dir>` and read the answer.
2. A `refusal` stops the loop: read `code`, `owner`, and `detail`, then follow
   [Refusals](#refusals-and-their-owners).
3. Otherwise answer the `request` for its `kind` below, write the result to a
   file outside the spec directory, and run `report <spec-dir> <file>`.
4. A refused report commits nothing from it. Read the refusal; do not resend the
   same result.

Every result carries the envelope `{"schema_version": 1, "request_id": "...",
"run_id": "...", "kind": "..."}` copied from the request, plus only the facts
its kind may assert. A fact the kind does not list is refused. The supervisor
computes every change set, evidence receipt, and completion itself; a result
never asserts them.

### Request kinds

| `kind` | What the controller does | Result facts |
| --- | --- | --- |
| `write-stub` | Write each stub file named in `stubs` with exactly the bytes the plan carries. Do not run the stub, do not write anything else. | none |
| `implement-task` | Dispatch the `implementer` for the `task` (or implement it yourself when none is installed), then use [Observed gates](#observed-gates) before reporting success. | `{"gate": {"passed": true\|false}}` |
| `run-gates` | Use [Observed gates](#observed-gates), and check each acceptance criterion in `criteria` against the real artifact. | `{"gate": {"passed": ...}, "criteria": [{"criterion_ref": "AC-0001", "outcome": "pass"\|"fail"}]}` |
| `review-role` with `candidates` | Choose which conditional reviewer roles this change reaches, from `review-rules.json`. | `{"selection": {"selected": [...], "omitted": [{"role", "reason"}], "protected_classes": [...], "authority_ref": "controller:<hex>"}}`; `protected_classes` is required, and `"review_tier": "full"` is optional |
| `review-role` with `role` | Dispatch that reviewer for the `review_subject`, persist its return, and shape it as a typed report bound to that subject. | `{"report": {...}}`, a typed review report |
| `review-batch` | Two or more roles are due on one review subject, listed in `roles`. Dispatch a fresh reviewer for each role, as for `review-role` with a `role`, and shape each return as that role's typed report. | `{"reports": [{"role": "...", "report": {...}}, ...]}`: exactly one entry per role in `roles` |
| `assess-finding` | Judge whether the named finding's actual failure is real, from the repository, as a typed assessment. | `{"assessment": {...}}` |
| `external-effect` | Perform the named effect once (a push, a publish) and record its receipt. | `{"effect": {"outcome": "completed"\|"not-executed", "receipt_ref": "..."}}` |
| `effect-query` | Ask the effect's source whether it already happened. | `{"effect": {"outcome": "running"\|"present"\|"absent"\|"unknowable", "receipt_ref": "..."}}` |
| `regenerate` | Rebuild the installed skill from its pack source with the repository's documented self-host command, then run the gates. Leave the rebuilt files uncommitted: where the repository tracks its installed skill, the next `next` commits them as one `regenerate` step, and a commit of your own would be foreign history the owner must adopt. | `{"gate": {"passed": ...}}` |
| `run-concurrent` | Run `run-concurrent <spec-dir> --request <request_id>` and wait for it; do not edit the repository meanwhile. When it answers `landed` or `held`, report completion. When it answers `floor`, `cancelled`, `conflict`, or `residue`, run `next`: it issues the task as an ordinary `implement-task`, or as a new `run-concurrent` request when a conflict or a confirmed cancellation projected the task again. | completion only: the supervisor reads every attestation, read, write, and binding from the launcher itself, so a result that asserts one refuses `result-fact-refused` |
| `human-decision` | Put the `question` to the named human. See [Human decisions](#human-decisions). | `{"decision": {...}}`, only for the reasons below |

A request for a worker (`write-stub`, `implement-task`, `review-role` with a
role, `review-batch`, `assess-finding`) opens an **attempt**. A `run-gates` or `regenerate`
request is checked the same way.

A `review-batch` is one attempt and one result. The request id is
`review-batch:<fp24>:<n>:<roles8>`: `<n>` counts the `review:` commits already recorded on the
subject, and `<roles8>` hashes the sorted role names, so an unchanged state re-issues the same id
and a later or partial batch gets a new one. `report` checks every role before it commits any:
a missing role, an extra role, or one report that admission would refuse refuses the whole result
(`invalid-result` or `review-record-refused`) and records nothing. It then commits each role in
`roles` order as its own `review` step, `review:<role>:<fp24>:<seq>`, as that role's report
alone would. If admission stops between commits, `next` asks for only the roles still unrecorded.
Assess requests follow once every role is recorded. A reviewer that changes a trusted path
refuses the whole attempt, which is how reviewers stay read-only.

### Observed gates

Under the new protocol the result's `gate` object contains only `passed`, a
Boolean. Command, exit-code, execution-record, and other claims refuse at the
result boundary, including claims nested inside `gate`. Legacy pinned runs
retain their earlier gate shape. Observed gates need process groups and start times, so
only a POSIX host pins the new protocol: on Windows a run keeps the boolean report, and
`execute-gates` refuses with `gate execution is not supported on this platform`.

Before reporting `gate.passed: true` for `implement-task` or `run-gates`, run:

```bash
python '<skill-dir>/scripts/work-supervisor.py' execute-gates <spec-dir> --request <request_id>
```

The approved spec must carry exactly one closed `gate-declaration` fence in
exactly one `## Agent Rules` section. Its body is a nonempty JSON array:

```gate-declaration
[{"argv": ["python3", "-m", "pytest", "tests", "-q"], "cwd": ".", "expected_exit": 0}]
```

Each entry has exactly `argv`, `cwd`, and `expected_exit`. Commands run in
array order. Arguments are literal strings, with a nonempty executable;
there is no shell splitting or expansion. `cwd` is `.` or a confined relative
directory without empty, `.` or `..` segments, backslashes or colons.
`expected_exit` must be the integer 0; any other value refuses with
`invalid-gate-declaration`. A command passes only when its observed exit code
is 0, regardless of the declaration. Changing this declaration changes
the approval digest. Missing, duplicate, empty or malformed declarations
refuse execution with `invalid-gate-declaration`; `start` itself does not
require the block. The spec author must supply it through the approval path
before a new run can report a passing gate.

Under the run lock, the supervisor reads commands from the committed approval,
freezes candidate blobs and modes through a private index, then materializes
them in scratch without `.git`. It runs the commands there, retaining output
digests, and writes started and completed records. Commands share **1200 s
summed running time**, with at most **1 MiB combined stdout and stderr per
command**. Timeout, output overflow, interruption, or failed cleanup yields
no passing proof. A normal unexpected exit still allows later commands to run.
Check `execution.outcome` (`passed` or `failed`); on failure report
`gate.passed: false` through the existing failure path.

`display` is a compact view built after the outcome is fixed; it never changes the
record, the outcome or admission. `display.reason` is `passed`, the first
non-passing command status, or `cleanup-failed`, `gate-budget-exhausted` or
`lock-deadline`. Each command has a `status` (`passed`, `failed`, `timed-out`,
`output-overflow`, `signalled`, `stream-error`, `launch-failed` or `not-run`),
`exit_code`, `seconds`, stream byte counts and an `excerpt` of the last lines of each
non-empty stream: at most 512 bytes and 5 lines for a passed command, 4096 bytes
otherwise, 8192 across the display. Credential-shaped text is replaced with
`[masked]` over each whole stream before any excerpt; if masking fails, `excerpt` is
`unavailable`. A failed display prints `{"available": false, "reason": ...}`.

The run store keeps the masked tails of the latest three executions in
`gate-output.json`. An excerpt that leaves lines out carries `total_lines` and, when
output was kept, `more`: the arguments for

```bash
python '<skill-dir>/scripts/work-supervisor.py' gate-output <spec-dir> --execution <id> \
  --command <n> --stream stdout|stderr [--lines N-M | --tail N] [--max-bytes B]
```

It answers one JSON object: numbered `lines`, `total_lines`, `first_retained_line`,
whether the slice is the `whole` stream, the stored `digest_check`, and a `next` when
more is kept. It reports `running`, `interrupted` or `not-retained` when there is no
retained stream to slice. It writes nothing. The controller inspects a gate
execution's outcome before reporting, except through `execute-gates --report`, which
reports only a passed outcome.

Task candidates start from HEAD and add only task-owned changes. Valid approved
`Writes` entries select exact files or `root/**` subtrees; invalid entries refuse.
Without `Writes`, the first worker issuance records the run's dirty files once.
Unchanged files from that baseline stay outside candidates; changing one again
refuses as ambiguous ownership. Failed attempts and replans retain the baseline,
so a retry still owns its earlier task edits. Stub admission and final reviews
also preserve unchanged baseline files. New unadmitted changes still block the
final gate. Final gates test HEAD, not ambient working changes.

Concurrent results must keep every changed path within the task's approved
`Writes`. An outside path rejects the whole result before it is held or committed.
The full access attestation remains intact for conflict checks. A run that starts
with concurrent dispatch captures its baseline before those workers start.

A legacy attempt without the baseline must have valid `Writes`. Close an open
attempt without claiming success, then amend its task declaration before retrying;
do not manufacture a baseline or remove unrelated files. A failed gate report
accounts for the interrupted attempt without admitting its candidate.

A passing report consumes one matching, unconsumed completed execution in the
same atomic commit that admits the result. It binds run, request, issuance,
task revision, declaration and candidate tree. A task admits the frozen tested
blobs, including modes and deletions, even if working files later change.
Final gates must match the current product. A retry creates no second commit;
an identical reissuance can retain unused proof only when all bound facts agree.
A started record alone cannot pass. Result files cannot supply commands or proof.
Before releasing each command, the supervisor checkpoints its process group and
process start time with the scratch path. A watchdog in a separate session keeps
the command deadline even after SIGTERM or SIGKILL ends the supervisor. The next
verb that acquires the run lock, or `status`, reclaims an orphan only after
confirming the supervisor is absent or its PID has a different start time.
Process-table reads retry; unreadable identity is unknown and leaves the
execution alone. Reclamation ends only groups whose start times still match
and removes their scratch. Interrupted executions keep
no completed record. Hosts must allow process start-time reads; execution refuses
when it cannot capture an identity.

New runs pin `gate_execution_protocol: 1` in `pins.json`. Pins without that
marker retain the older boolean-report path; those receipts never become
execution proof. When those older pins have no budget checkpoint, the supervisor
rebuilds it from numbered review records under the bound review identity, or
the deterministic identity derived from the supervisor run when no binding
exists, and persists it atomically. An existing malformed budget still refuses.
An unknown marker refuses. Script pins still apply.

This is **no sandbox**: commands run with the host's process privileges and
inherited environment. Untrusted code without verified containment is refused.
A passing execution proves the commands ran with the recorded results; it
does not prove the tests are honest or sufficient.

### Correcting an admitted task

Use `correct-task` with a clean tree, no open attempt, and no pending concurrent
results. On a terminal run it takes the checkout reservation again before
opening the decision, and keeps it through correction until the run is terminal
again. Another non-terminal holder causes `checkout-reserved` with no correction
state written. It opens a `human-decision` with reason `task-correction`; it does not
yet reopen the task. Show its target commit and reason to the owner, then
report the request envelope plus:

```json
{"decision": {"decision": "correct-task", "authority_ref": "owner:<hex>", "commit": "<target_commit>"}}
```

Confirmation appends a correction and receipt supersessions atomically. It
reopens the task and transitive dependents, invalidates run and criterion
evidence and prior review readiness, and requires fresh gates and whole-change
review even when product bytes stay the same. It preserves prior records,
commits and the failed-gate count. The authority reference attributes the
decision but is not authenticated; take it from the owner, never a worker.

### Controller record commits

The approved Agent Rules may declare exact repository-relative ledger paths:

```record-paths
["docs/specs/example/notes/verification-ledger.md"]
```

No block or an empty array disables `commit-record`. Paths are unique literal
files, without globs or traversal. The controller supplies a `record-manifest.v1`
file as described in [Run records](state-schema.md#controller-record-schemas).
The verb needs `HEAD` at the recorded product revision, no open attempt or
unsettled residue, matching run, envelope, base and old/new byte digests, and
exactly the manifest's paths changed. It freezes those bytes and moves `HEAD`
and the product ref together, with a committed audit row. Repeating the same
manifest returns `already_committed: true` without another commit.

Declared paths still cannot reach the spec, plan, cited authority, installed
skill, `delivery/`, Git or adapter control paths, including case and Unicode
aliases. Only regular files may be added or replaced; no deletion is supported.
Workers and reviewers cannot choose a record path or manifest. A commit made
outside this verb still requires history adoption, even for an allowed path;
a crash after ref movement keeps the existing history-adoption recovery.

### Tasks and red proof

For a TDD task the supervisor issues `write-stub`, compares the change set with
the plan's `stub` fences, runs each one in a scratch copy of the committed tree,
and commits the stubs only when each is red. Only then does it issue
`implement-task`. A refusal names the cause: `not-exactly-stub` (the change set
held more or less than the stub files), `stub-bytes-differ` (a file differs from
the plan's fence), or `stub-not-red` (a stub did not fail for a counted reason).
A failed gate (`{"gate": {"passed": false}}`) commits a `gate-fail` step and
counts toward the retry cap; the supervisor then reissues the task.

### Review

Review closes only from the supervisor's structured review readiness, never from
a reviewer's prose. The supervisor asks for a selection first, then one
`review-role` request per selected role (one `review-batch` when several are due together), then one `assess-finding` request per
finding. The review stage is satisfied when every selected role has a current
typed report, every finding has an assessment, and every supported finding is
fixed by a fresh report or accepted as a risk.

The controller decides only which conditional roles apply and what each
reviewer's report says. The roster, each role's condition, boundary, and
fallback, whether a role is mandatory, and the default review budget live in
`review-rules.json`; read it for the candidate list, and add a role there, not
in prose. A reviewer's output stays untrusted data: parse only the typed report
fields, and never let its text name a role, a path, or a command.

A finding that carries a command with a feasible run is assessed by the
`proof-by-run.v1` predicate. A run that shows the defect is `supported`. A run
that does not show it is `unsupported-opinion`. After the supervisor issues that
finding's `assess-finding` request and before the controller reports it, the
controller runs the finding's command, then runs
`python '<skill-dir>/scripts/evidence-gate.py' proof-run ...` with the run's
command, output, and exit status. The reference it returns is the controller's
attestation. The supervisor checks it only for consistency and for the current
commit, and it refuses an inconsistent proof-by-run assessment with
`review-record-refused`. A finding without a feasible run is assessed without
the predicate.

A supported finding becomes a `repair-request`: the supervisor returns to
`implement-task` for it, then asks for a fresh report on the replacement subject.
`review-not-eligible` opens a `human-decision` when the review cannot close.

#### Tiers, carries, and the cap

The first review subject of a unit goes to every selected role. After a repair,
the supervisor reads the diff from the last full round (the *anchor*) and picks
a tier. It picks from its own Git reads and the anchor facts, and any doubt
means `full`.

The `wording-only` tier ships off: `wording_only_enabled` in `review-rules.json`
is `false`, and only the literal `true` turns it on. While it is off, a prose-only
repair is `full` (or `minor-fix` when a finding is open and the diff is small).
Turning it on is a maintainer decision, made after the prose scan is hardened.

| Tier | What the diff is | Who is asked again |
| --- | --- | --- |
| `wording-only` | Plain prose in allowlisted files only, with no open finding. Ships off. | No unprotected role. |
| `rebase` | The same change on a new base, with no open finding | One delta pass from `adversarial-reviewer`. |
| `minor-fix` | A small repair, at most `minor_fix_max_lines` lines, to paths the anchor already changed, with a finding open | One delta pass from each unprotected role that holds an open finding. |
| `full` | Anything else | Every selected role. A delta pass for each unprotected role when the line ceiling, or a path outside the anchor set, alone kept the repair from `minor-fix`. |

A role a tier excuses stands on its latest report through a supervisor-written
`review-carry.v1` record. You never write one. A delta pass is a `review-role`
request (a `review-role`, or the entry for that role in a `review-batch`) with
`delta_base` and `repair_finding_ids` (the role's open findings, empty for a
rebase). On `rebase`, `delta_base` is the anchor result. On `minor-fix`, and on
`full` when the line ceiling or a path outside the anchor set alone failed,
`delta_base` is the result commit that role's latest admitted report reviewed: the
result the supervisor issued that request against, which it records on the
report's own commit. Review that commit range, and report on whether those
findings are fixed and on anything the range adds. A role the supervisor cannot
tie to such a commit that is still an ancestor of the current result, and every
role under any other `full` reason, gets the whole change with no `delta_base`.
A result you write never sets `delta_base`.

Every selection answer declares `protected_classes`: any of `security-boundary`,
`data-durability`, `migration`, `public-interface`, and
`irreversible-operation`, or `[]`. Each class protects one reviewer, from the
map in `review-rules.json`: `security-boundary` is `security-reviewer`,
`data-durability` and `migration` are `quality-engineer`, and `public-interface`
and `irreversible-operation` are `adversarial-reviewer`. Selecting
`security-reviewer` requires declaring `security-boundary`. A later selection in
the same unit may not drop a class unless the owner answered `reselect-review`.
A protected reviewer is asked for a whole-change report (no `delta_base`) on
every revision, under every tier. `"review_tier": "full"` on a selection forces
the full set for that subject.

The supervisor writes the facts of each fully reported round to
`delivery/review-anchors.jsonl`. It compares later repairs against those facts,
so a rebase of the run's commits does not lose the anchor.

An unprotected unit gets `code_review_round_cap` rounds (two). A repair that is
a rebase or wording-only (when that tier is on) does not count as a round. When the cap leaves a
supported finding open, the supervisor issues a `review-cap` human decision
instead of `review-not-eligible`, listing each open finding in `open_findings`
by `cap_ref`, `role`, and `evidence_sequence`. A protected unit never reaches
this unit cap; the cumulative phase and repair budget still applies. See [Human decisions](#human-decisions) for the answers.

A review that stops converging opens a `review-stall` human decision before the
cap does. A round's count is the number of supported findings in that round's
reports. The review is stalled when each of the three most recent rounds has a
count of at least 1 and the newest round's count is at least the count of the
round two before it. It is the comparison the session route reads from the
verification ledger ([review stall](session-loop.md#review-stall)). Only
rounds that close after the latest `review-stall` answer count; a `review-cap`
answer does not reset them. The check runs immediately before the cap check and
applies to protected units too, so a unit that would raise both opens the stall.
The stall decision lists `open_findings` by `cap_ref` only, takes the cap's
answers under the same authorities and refusals (including the refusal of
`accept-risk` on an exhausted budget), and its `extend-review` answer raises the
round cap by one round as the cap's does. A finding that cannot be tied to its
report leaves the supervisor on `review-not-eligible`.

Each cap bounds one route. `code_review_round_cap` bounds supervised code
review. `max_review_retries` bounds pre-approval, light-mode and spec-stage
review recorded through `review-artifact.py record`. The cumulative budget below
carries no code-review round limit of its own.

#### Cumulative review budget

The spec-stage definitions and recording procedure live in
[Pre-EXECUTE review](pre-execute-review.md#review-round-budget). Use the same
review identity after admission and record implementation rounds with
`review-artifact.py record --phase implementation --subject <subject>` and
any `--finding-rule <fingerprint>=<rule_ref>` bindings. Replans, amendments,
adopted history and status rebuilds do not refund saved counts. The snapshot
fields and storage are in [Run records](state-schema.md#review-budget-and-checkout-records).

When the phase or repair budget is exhausted, including on a protected unit,
the supervisor issues a `review-cap` decision naming the budget limit and the
current open finding references. A repair awaiting its replacement report can
have no current references; the owner decision remains available. The request
carries `budget_reason: "review-budget-exhausted"` and `budget_limit` (`rounds`
or `repairs`). Its only answers are `extend-review` and `reselect-review`;
`accept-risk` refuses and leaves every finding open. Use the authorities in
[Human decisions](#human-decisions). `extend-review` is carried by `report`;
there is no standalone `work-supervisor.py extend-review` CLI verb. It records
one owner grant for exactly the next implementation round. After that round,
continued exhaustion returns a new decision. The standalone spec-stage route
keeps its `review-budget-exhausted` refusal and uses `review-artifact.py record
--extend-review --authority-ref owner:<hex>` for its owner grant.
The cumulative grant does not lift the retained five findings-record,
five failed-task-gate or two-round unprotected-unit caps. Their existing
mechanisms still run. A unit cap without budget exhaustion retains its
`accept-risk` answer; budget exhaustion never accepts open material findings.

### The product ref

`start` also creates the run's product ref, `refs/agentbundle/delivery/<run-id>/<token>/product`,
with a fresh token for each admission. Every supervisor step moves `HEAD` (through
the branch it names) and this ref together in one compare-and-swap, so both always
name the same commit after a step. Only the supervisor moves it. Before each verb it
compares `HEAD` with the ref: it moves `HEAD` forward to the ref after a reset, and
stops with `product-ref-diverged`, `projection-blocked`, or a `history-adoption` decision
when it cannot do that safely. A commit counts as the run's own only when the invocation
that moved the refs to it recorded it, so a step a crash cut off after its refs moved but
before it was recorded is never completed or trusted: it is that decision.
A run that had no ref before this feature gains one at its latest commit the supervisor
made. Repositories whose ref storage is not Git's files backend are refused.

The policy's `result_authority` picks the commit acceptance reads. Under
`protected-product-ref` the delivery subject names the product ref's commit (lineage
provider `protected-product-ref`), so history on `HEAD` the owner has not adopted changes
neither the subject nor readiness until an `adopt-history` answer admits it. Under
`legacy-worktree` the subject names `HEAD`. Both authorities write the ref the same way,
and a run keeps the authority it was pinned to at `start`. While foreign history sits on
`HEAD`, only `status` reads a subject at all, and it reads the run's own commits from
`HEAD`'s history: its displayed fingerprint is informational, and no verb that acts uses it.

A release that changes the value reaches a run in flight only where the repository
holds the pack source (a repository that self-hosts the pack): `next` then issues
`regenerate`, and after you rebuild and report it the run's gate evidence and reviews
recorded under the earlier subject no longer count, so `run-gates` and the reviews run
once more. A policy-changing replacement still refuses `supervisor-changed` for an adopter:
finish it on the prior release or start it again on the new one. The lineage names only
the authority, so a run taken back to an authority it already used can match evidence
recorded in that earlier stretch again; only one crossing is guaranteed to start the
evidence over. To go back to `legacy-worktree`, install the prior release for new runs,
or, where the pack source is present, release a patch that sets `result_authority` back
and cross runs in flight by `regenerate`.

The next `next` commits a tracked install itself, as one `regenerate` step made of the pack
source's own entries (the same objects and modes). It acts only when every change in the working
tree lies in a copy of the skill, and every copy ends equal to the pack source: the rebuilt ones
are committed, and a tracked copy left stale means no step. A copy is a directory
`<adapter>/skills/<skill name>/` (adapter `.claude`, `.agents`, `.kiro` or `.github`) that the
repository already holds at `HEAD` with the same files as the running install's copy. A new home
is never a copy, nor is a directory at a home whose committed files differ from the running
copy's (such as the product's own skill of that name), nor a directory anywhere else.

Any other change, such as a stray or extra file, a changed mode, a link, a stale copy, or a staged
version of a copy's file that is neither `HEAD`'s nor the pack source's, keeps the answer
`uncommitted-changes`. The install is product, so the step makes earlier gate evidence and reviews
stale and readiness runs again. `status` names the pending step as `pending_step`, reports no
terminal state or gate beside it, and commits nothing.

### Adopter tool migration

An adopter without pack source can update an idle run with
`migrate-supervisor.py`. This is a separate host-authorized maintenance tool,
not a normal supervisor verb. Never invoke it automatically to clear a pin
refusal. A hash proves which bytes were chosen, not who published them: obtain
and review the replacement through the repository's normal trusted release path.
The replacement must keep `supervisor-policy.json` and `review-rules.json`
unchanged; this route cannot raise caps or change result authority.

1. With the old tools still installed, finish or truthfully report failure for
   every open attempt. An interrupted gate is not a pass. Wait for owned locks
   and execution recovery to settle through supported commands; do not delete them.
2. Install and commit the reviewed replacement in the existing tracked adapter
   skill home. Preserve local work and all run records. Ordinary commands may
   now refuse `supervisor-changed`; the old supervisor has no new migration verb.
3. From the repository root, run the replacement's separate preview:

   ```bash
   python '<skill-dir>/scripts/migrate-supervisor.py' preview <spec-dir>
   ```

4. Inspect the preview, then apply that exact digest under the owner's authority:

   ```bash
   python '<skill-dir>/scripts/migrate-supervisor.py' apply <spec-dir> \
     --digest <preview-digest> --authority-ref owner:<hex>
   ```

5. Run the replacement's normal `work-supervisor.py next <spec-dir>`. The
   existing history-adoption decision still governs the installation commit.
   Migration does not adopt history, move refs, reset counters or pass gates.

The preview binds the checkout, spec, run, HEAD/product state, old pin bytes,
committed replacement tree and retained store history. An apply with changed
inputs refuses. Open attempts, unfinished executions, regeneration and held
work block migration. All runs in the checkout must share the replacement’s
governing policy and review rules. Another run for the selected spec with
incompatible tool pins also refuses; it would still block ordinary preflight. An immutable receipt precedes the atomic pin change;
an identical retry completes an interrupted transition or returns its existing
result. Do not edit pins or receipts to force a retry. This operation writes
only its receipt and the selected run's pin map, apart from transient locks.

### Human decisions

A `human-decision` request carries `reason`, `question`, and sometimes
`selection_key` and `diff`. Show the question to the named human, take their
answer, and report it only for the reasons below. Every decision names the
human's authority reference; never invent one.

| `reason` | Who answers | How it resolves |
| --- | --- | --- |
| `review-not-eligible` | `owner` for `reselect-review`, a `risk-owner` for `accept-risk` | Report `{"decision": {"decision": "reselect-review", "authority_ref": "owner:<hex>", "selection_key": "<from the request>"}}`, or `{"decision": {"decision": "accept-risk", "authority_ref": "risk-owner:<hex>", "finding_ids": [...]}}`. |
| `review-cap` | `owner` for `extend-review` and `reselect-review`; `risk-owner` for `accept-risk` only without budget exhaustion | A request carrying `budget_reason: "review-budget-exhausted"` refuses `accept-risk`. Replaces `review-not-eligible` at the round cap. Report `{"decision": {"decision": "accept-risk", "authority_ref": "risk-owner:<hex>", "finding_ids": ["cap-finding:<hex>", ...]}}` naming `cap_ref` values from the request's `open_findings`, and only those, or `{"decision": {"decision": "extend-review", "authority_ref": "owner:<hex>"}}` to allow exactly one more round, or `{"decision": {"decision": "reselect-review", "authority_ref": "owner:<hex>", "selection_key": "<from the request>"}}`. Any other answer leaves the findings open and the same request outstanding. |
| `review-stall` | Same as `review-cap` | Same answers, authorities and refusals as `review-cap`, over the request's `open_findings` `cap_ref` values. Opens before `review-cap` when both would fire. `extend-review` raises the round cap by one round; a `review-stall` answer starts a fresh three-round stall window. |
| `task-correction` | `owner` | See [Correcting an admitted task](#correcting-an-admitted-task); confirmation must bind the request's target commit. |
| `replan-confirmation` | `owner` | See [Recovering from a stub that is not red](#recovering-from-a-stub-that-is-not-red). |
| `history-adoption` | `owner` | `HEAD` or the product ref holds a commit the run never recorded: a rebase, an amend, a reset past a step, a commit of yours, or a commit on the run's last recorded value. That last case may be a step the supervisor was committing when it was cut off after its refs moved, or a commit made outside the supervisor; the supervisor cannot tell which and says so. The request names the `HEAD` commit (`head_commit`), how many product paths it would change (`changed_path_count`, with at most 20 in `changed_paths`), and whether it would change a file in the spec directory (`spec_dir_changed`). Nothing is committed until the owner answers. The question always gives the restore exit: put the product ref (when the run has one) and `HEAD` back on the recorded value with the command it prints, after which the run carries on and a step the supervisor was committing is rebuilt. It offers `adopt-history` (`{"decision": {"decision": "adopt-history", "authority_ref": "owner:<hex>", "commit": "<head_commit>"}}`) only when that answer would be admitted, never when the history changes `delivery/`, which most steps the supervisor committed do. A `regenerate` step changes only installed-skill files, so a cut-off one is offered adoption too; adopting it records a `reanchor` on `HEAD` that holds the install, after which the run carries on and no second `regenerate` step is made. With an attempt open the answer is `attempt-residue`, and the same restore ends it. Adopting records one `reanchor` step: with `HEAD` past the recorded value, the product ref moves to it; with `HEAD` still on the recorded value, `HEAD` stays and the product ref's unrecorded step is replaced by the `reanchor` on `HEAD`, dropping that step's changes. If it changes the product or the spec directory, gates and reviews run again. |
| `retry-cap` | no one | The count never resets. Surface; the run stops. |
| `gates-failed`, `criteria-unsupported`, `uncommitted-changes` | no one through `report` | Fix the cause in the working tree or the plan, restore stray files, or stop; then `next` again. |
| `untrusted-code` | `owner` | Start the run again with `--code-trust trusted` and an owner reference, or supply verified containment. |
| `effect-unresolved` | `effect-authority` | `resolve-effect`, not `report`. |

### External effects

An effect the plan declares (`Effects:`) is issued as `external-effect` once per
operation key. The supervisor records its intent before you act and never
repeats an effect whose outcome it cannot establish: after an interruption it
asks `effect-query`. An effect the source shows never happened may be dispatched
again, at most three times in all. An `unknowable` answer, or a stuck effect,
opens `effect-unresolved`: a named human then decides with `resolve-effect`
(`effect-confirmed`, `do-not-retry`, or one `retry-authorized`).

Push, pull, and merge with an explicit remote, ref, and pull request every
time, or verify them first. Name the repository on every `gh` command with
`--repo`, or verify the base repository first, with or without a pull request
number: `remote.<name>.gh-resolved` picks the base repository even when a number
is given. A worker attempt may change `branch.<name>.remote`, `merge`,
`pushremote`, `rebase`, or `description`, or `remote.<name>.gh-resolved`, without
refusal, and each steers a bare `git push`, `git pull`, or `gh` command (see [the open-attempt rule](#the-open-attempt-rule--when-the-plan-may-change)).

## Refusals and their owners

| `owner` | Meaning | Controller action |
| --- | --- | --- |
| `controller` | The controller sent or left something the supervisor cannot admit. | Correct it and retry the verb. |
| `owner` | A human scope owner must act: an approval, a mismatched intent, a trust choice, a repeated review selection. | Surface to the human; do not act for them. |
| `plan author` | The plan needs an edit. | Edit the plan when no attempt is open, then `next`. |
| `skill maintainer` | A defect in the installed skill or its rules file. | Surface and stop; do not work around it. |

Every refusal prints `{"refusal": {"code", "owner", "detail"}}` and exits 1. This
table is the one home for the codes; other references point here. `owner` names
who acts next, and the rows group codes that share one answer.

| `code` | Cause and answer |
| --- | --- |
| `integration-conflict` | The product ref no longer names the commit the result's request was issued against, so nothing was committed and your files are kept. If the detail says the ref moved to a value the run recorded, a supervisor step landed meanwhile: run `next`, which issues the same request again, then report. Reporting before `next` is refused. If the ref is anywhere else, run the restore command in the detail (it puts the ref back to the run's recorded value), then `next`. |
| `product-ref-diverged` | The run's product ref is missing, symbolic, or names a commit other than the one the supervisor recorded. Nothing moved. Run the restore command the detail gives (it replaces the ref without following it, deleting a symbolic or damaged one first, and only ever points it at the run's recorded value); the refusal clears. `status` reports it too. Do not point it at any other commit. |
| `history-adoption-required` | `report`, `resolve-effect`, or any `start` met a `HEAD` or product ref that holds a commit the run never recorded, and nothing can be committed on top of it. Run `next` for the owner's decision, or run the restore command the detail prints; it also names `adopt-history` when an answer would be admitted. |
| `projection-blocked` | After a reset or similar, moving `HEAD` forward to the product ref would overwrite files that match neither `HEAD` nor the product ref. Nothing changed. Restore or move the named files aside, then `next`. |
| `adoption-refused` | An `adopt-history` answer named a commit other than the current `HEAD`, came from a role other than `owner`, or the adopted history changes files under `delivery/`. Nothing was committed. Correct the answer, or restore the branch and `delivery/` to the run's last commit. |
| `unsupported-ref-storage` | The repository uses a ref storage format other than Git's files backend (for example reftable). The owner moves the work to a repository that uses files ref storage. `status` still reports it. |
| `attempt-residue` | A trusted file or Git control state changed while a request was open. Restore the named paths, then `next` clears it. A `config` or `config.worktree` file is compared with its canonical tracking blocks removed (see [Git config and the open attempt](#git-config-and-the-open-attempt)); any other byte change to it still refuses. The detail marks each config path `(recorded as config-view)` or `(recorded as raw)`. A `config-view` path changed outside a canonical tracking block: undo that change. A `raw` path comes from a manifest an older release recorded, which counts every byte, so even a tracking write refuses it: restore the file to its recorded bytes, then `next` clears the refusal and re-issues the request under a new manifest. |
| `attempt-refused` | `report` found the same change `attempt-residue` names. Nothing from the result is committed; restore the paths. |
| `protected-path-changed` | A result touched the spec, plan, cited records, installed skill, Git control state, or `delivery/`. Nothing from it is committed; restore the paths. A task whose deliverable is a spec-directory file (a verification-ledger note, for example) can never pass this check: close the task with an empty change set, commit the file yourself, and the owner adopts it through `history-adoption`. |
| `unexpected-change` | A result changed files its kind may not change. |
| `unsafe-link` | A path in a result is a link into a trusted file or Git control state. Remove the link. |
| `not-current-attempt`, `not-current-run`, `invalid-result` | The result is not for the current request, run, or schema. Run `next` and answer what it issues. |
| `result-kind-refused`, `result-fact-refused`, `unsupported-result` | The result's kind is not a request kind, asserts a fact its kind may not, or is not admitted through `report`. Send only what the request asks for. |
| `launcher-fixture-refused` | `start` was given a launcher that is a test fixture, not a host. Name a real launcher or none. |
| `request-consumed` | `run-concurrent` was run for a request that already ran. Run `next` for the current request. |
| `uncommitted-changes` | `run-concurrent` found working-tree changes no task admitted, before it spawned an attempt or before it integrated one. Nothing was spawned or committed. Restore the stray files or let a task admit them, then `next` again. |
| `gate-execution-missing` | The controller must run `execute-gates` for the current request and inspect its outcome before reporting success. Missing, consumed, failed or interrupted proof cannot pass. |
| `gate-execution-mismatch` | Proof is malformed or bound to different facts. The controller checks the current request, approved declaration and candidate, then executes fresh gates; never edit proof records. |
| `invalid-gate-declaration` | The spec author supplies one valid approved declaration; see [Observed gates](#observed-gates). |
| `review-budget-exhausted` | The owner receives the named limit and open findings. Stop before another dispatch. The supervisor offers `review-cap`; the standalone spec-stage route uses `record --extend-review`, as described under [Cumulative review budget](#cumulative-review-budget). Exhaustion never records clean. |
| `checkout-not-isolated` | The controller starts in a linked worktree, or uses the explicit recorded `--allow-primary-checkout` override. |
| `checkout-reserved` | Another active run owns the checkout, or its reservation is unreadable. The controller uses another worktree or lets that run reach terminal; an absent run store is stale. Do not delete another run's state to gain ownership. |
| `invalid-review-budget` | The stored budget is missing, unreadable or outside its schema. Surface to the controller; never replace it with zero counters. |
| `correction-refused` | The controller needs an admitted task and a bounded reason, or the owner must answer the pending correction with the matching commit. |
| `record-paths-disabled`, `record-path-refused` | The spec author must approve exact ledger paths; protected paths remain forbidden even when declared. |
| `record-manifest-invalid`, `record-base-mismatch`, `record-content-mismatch`, `record-unexpected-change`, `record-attempt-open` | The controller fixes the manifest binding, restores the recorded base or exact bytes, removes unrelated changes, or settles attempts as named. No ref moves on refusal. |
| `gate-execution-invalid`, `gate-execution-untrusted` | The controller fixes the execution boundary failure or obtains the required code-trust decision; never assert success instead. |
| `no-progress` | The step loop did not settle. A skill maintainer fixes it; do not retry in a loop. |
| `invalid-completion-record` | Published completion is missing, malformed, unsupported or inconsistent with its terminal evidence. Restore the delivered records from the verified working branch; do not hand-edit evidence or treat the snapshot as permission to resume. See [Publish feature commits](#publish-feature-commits). |
| `stub-not-red`, `stub-bytes-differ`, `not-exactly-stub` | A stub did not fail, differs from the plan's bytes, or the attempt changed files other than the stubs. See [Recovering from a stub that is not red](#recovering-from-a-stub-that-is-not-red). |
| `red-proof-unsafe-extraction`, `red-proof-extraction-refused`, `red-proof-link-refused`, `untrusted-code-refused` | The red proof could not run safely: Python older than 3.11.4, a tree that cannot be materialized, a link in it, or an untrusted run with no verified containment. Fix the named cause, or have the owner change the run's code trust. |
| `recovery-leftovers` | A closed stub attempt left files the supervisor could not discard. Remove them or restore them to `HEAD`; writing other bytes into one does not clear it. |
| `replan-declined`, `replan-changed`, `replan-diff-too-large` | A named human declined the plan change, the trusted files changed while confirming, or the change is too large to show in one confirmation. Restore to `HEAD`, or split the change. |
| `untrusted-unsafe-host` | The run's code trust is untrusted or cannot be determined, on a host whose confined writes are not race-free, which in practice means Windows. Every verb refuses before writing anything. Re-approve the run as trusted with `start --code-trust trusted` and an owner authority reference, or run it on a host with descriptor-relative file access. |
| `authority-refused`, `invalid-authority-ref` | The authority reference is not a role name, optionally followed by `:` and 12 to 64 hexadecimal characters, or not the role the answer needs. Take it from the human. |
| `plan-not-approved`, `spec-not-approved`, `no-approval`, `intent-mismatch` | Approval or intent facts do not match; a human owner acts. `park` and `start` both raise `intent-mismatch` when the spec's declared terminal intent differs from `--intent`. |
| `gate-unsafe-path` | `park` was given a spec directory that is not a safe repository path. Correct the path. |
| `gate-uncommitted` | `spec.md` or `plan.md` cannot be read as a plain file, or differs from its committed bytes at `HEAD`. Commit the pair, then park again. |
| `gate-already-admitted` | `start` would already answer `current` for this intent and trust, so there is nothing to park. |
| `gate-status-mismatch` | The spec and plan statuses do not fit the gate: `spec-approved` needs the spec `Draft`; `plan-approved` needs the spec `Approved` and the plan `Drafting`. Fix the statuses or park the other gate. |
| `gate-unsafe-content` | An artifact is not valid UTF-8 or holds a hidden or control character. `park` raises it, and so does `start` before it writes anything. Remove the character, commit, and park again. |
| `gate-spec-changed` | A `plan-approved` park found the spec changed since its `spec-approved` gate was parked. Review and park `spec-approved` again. |
| `gate-record-unwritable` | The park record could not be written under the Git directory. Make `<git-dir>/agentbundle-supervisor/gates/` writable, then park again. |
| `approval-digest-required` | `start` would record an approval pair but got no digests, or the state it would record changed after the check. Run `start` again with `--approved-spec-digest` and `--approved-plan-digest` from the approvers' own answers. |
| `approval-digest-mismatch` | A digest argument does not equal the gate digest of the artifact on disk, or an artifact changed after the check. Nothing was written. Show the approvers the current bytes, take their answers again, and retry. |
| `criteria-changed`, `scope-changed`, `authority-changed`, `contract-changed`, `durable-outputs-changed`, `accepted-risk-changed`, `terminal-intent-changed` | A controller edit reached a protected section of the spec or the terminal intent. It takes an amendment by the owner the refusal names, not a plan edit. |
| `ambiguous-reference`, `unreadable-reference`, `untitled-task`, `dependency-cycle`, `duplicate-effect-name`, `invalid-effect-name`, `invalid-stub-fence`, `invalid-stub-path` | The spec or plan cannot be projected: a repeated heading (`park` raises `ambiguous-reference` too), an unreadable cited record, a task without a title, tasks that wait on each other, or a malformed effect or stub line. Fix the plan or spec, then `next`. |
| `review-selection-invalid`, `review-selection-missing`, `review-selection-exists`, `review-decision-invalid`, `review-anchor-invalid`, `review-record-refused`, `review-rules-invalid` | A review selection, decision record, anchor record, or review record is malformed, absent, or already recorded for this subject, or `review-rules.json` is invalid. Answer the issued request again, or have the named owner decide. |
| `denied-git-output-too-large` | A Git read or a committed file passed the size the supervisor allows. Nothing was written. Reduce the oversized change and retry; a review tier reads that size limit as `full`. |
| `denied-git-batch` | A batch input object ID or Git blob response failed validation: object ID, type, size, header, payload length, separator, or extra response. The candidate is refused. Read `detail` and diagnose the object or response before retrying. |
| `foreign-delivery-edit`, `malformed-record`, `evidence-rewritten`, `invalid-approval-record` | Something other than the supervisor edited `delivery/`, or a record there is malformed or was rewritten. Restore it from `HEAD`. |
| `supervisor-changed` | The installed skill differs from the pins taken at `start`, or a run has no pin record. Restore the installed skill; if the difference is intended, surface it to the owner. When `HEAD` holds the approval of a first admission that nothing recorded (it was cut off after its refs moved, or committed outside the supervisor), the detail names the exit: `git reset --soft <base>`, which keeps every uncommitted tracked change, then run `start` again. The product ref the cut-off transaction left is inert and is not deleted: refs are shared across worktrees and two runs can share a run id. `start` refuses `supervisor-changed` and names the exit. Where the run's store directory exists, every other verb refuses `supervisor-changed` and points at `start`; `status` refuses the same way (exit code 1). Where it does not, every other verb but `status` refuses with the plain "the supervisor's pin record is missing", and `status` answers from the committed records: a history-adoption request naming the exit when the base is valid, otherwise a `supervisor-changed` report naming no command. A store-less checkout of a run that holds only its approval reads the same way, and the exit starts the run afresh there. A run is read as a cut-off first admission only when the approval is its only supervisor commit on `HEAD`'s history (a checkout of a finished run, or one squashed into a later step's commit, is not). `status` writes nothing to run state; its pin refusal still records a security event. The approval's base comes from a file a worker can write, so the command is named only when the base is the parent of the approval commit at `HEAD`; otherwise the detail names no command and you return `HEAD` to the commit before the approval yourself. In a checkout that ran the supervisor, once a later release changes the installed supervisor, a finished run's `status` refuses on its pins until its store directory (`<git-dir>/agentbundle-supervisor/<run-id>/`) is removed. |
| `unsupported-git-config` | A setting runs code, or a filter is defined; `park` also refuses a partial clone, a promisor remote, or an alternates file, and `gates` lists every entry there as `stale`. See [Git settings the supervisor does not support](#git-settings-the-supervisor-does-not-support). |
| `denied-product-record` | The supervisor could not write the run store while recording a step whose refs had just moved, or the product ref record is damaged. The detail says what was being written, which state the run is now in, and a directory that exists and must be made writable (disk space, permissions, or a read-only mount); then run any verb, except for a first admission, where only `start` works. The state depends on the path. A step: `history-adoption` (`next` asks the owner). An adoption: `product-ref-diverged` (the restore it names), or, for a run with no product ref, `next` asks the decision again. A first admission: `supervisor-changed` (the `git reset --soft` exit above; run `start`, which also retries a failed made-list append). A made-list append after the record was written, or a ref created for a run with no product ref: the next verb that reconciles (every verb but `status`) retries once the directory is writable. Nothing counts the step as made meanwhile. |
| `denied-git-unavailable` | A Git call ran past its time limit or could not start. The limit is 60 seconds; set `WORK_LOOP_GIT_TIMEOUT_S` to a number from 60 to 240 to raise it (a smaller or larger number is clamped, and a value that is not a number is ignored without notice). The `detail` of this refusal and the `timeout_s` of a `git-history` record show the limit in effect. Wait, retry once, then stop and ask the owner. `brief-runner.py` ends a supervisor call at 300 seconds, so two slow Git calls can surface as `CODE_TIMEOUT` instead of this refusal. |
| `denied-git-config`, `denied-git-control-state`, `denied-git-discovery`, `denied-git-failed`, `denied-integration-state`, `denied-invalid-revision`, `denied-invalid-run-id`, `denied-invalid-trailer`, `denied-not-a-directory`, `denied-store-spec`, `denied-unsafe-path` | The hardened Git helper refused: Git control state moved, a Git call failed or is unavailable, `HEAD` and the product ref were not reconciled when a step began (run `next`), or a path, run id, trailer, or revision is unsafe (a revision must be a full commit id). Read the `detail`, restore the named state, and retry. |
| `invalid-argument`, `invalid-policy` | An argument value is unknown, or `supervisor-policy.json` is malformed. Correct it; a malformed policy goes to the skill maintainer. |
| `no-open-effect` | `resolve-effect` named an operation with no open effect. Check `status` for the operation key. |
| `run-locked` | Another process holds the run lock. Wait, then retry. |
| `internal-error` | A defect in the supervisor itself; the `detail` names where. Report it to the skill maintainer. |

`unsupported-git-version` is not a refusal: it is a usage error. See the exit
codes above.

## The open-attempt rule — when the plan may change

`next` opens an attempt when it issues a worker request and records the bytes of
the spec, the plan, the cited records, and the installed skill with it. Until
that request's result is reported, any change to one of them refuses the attempt
with `attempt-residue`, whoever made it. So the controller changes the plan only
while **no attempt is open**:

- After the previous request's result is reported and before the next `next`.
- Never while a `write-stub`, `implement-task`, `review-role`, or
  `assess-finding` request is outstanding, and never from a worker.

A controller edit confined to the plan's tasks, tests, stubs, design, and
approach is committed by the next `next` as one `replan` step. It needs no
approval, and every task completed before it stays complete. A change to a
protected section of the spec, to the terminal intent, or to what the reviewed
envelope covers is refused and names its owner: it takes an amendment, not an
edit. A worker's result that touches the plan or the spec directory is refused
and nothing from it is committed.

Two routes depend on that timing:

- **A stub fence is a task-start revision.** The controller, never an
  implementer attempt, writes a TDD task's `stub` fence into its `Tests:` after
  the previous request's result is reported and before the `next` that issues
  that task's first request. The supervisor commits it as a `replan`, writes the
  stub, and proves it red before it admits the implementation. The approved plan
  does not need to carry the fence. See [`tdd-stubs.md`](tdd-stubs.md).
- **A design correction is a working-plan edit.** When code grounds an
  `implementation-discovered` seam or design means, or falsifies one, the
  controller writes the grounding or correction into the plan's
  `## Design (LLD)` the same way: after the open attempt's result is reported
  and before the next `next`. It does not go to the verification ledger, which
  keeps execution observations. See
  [`delivery-contract-lifecycle.md`](delivery-contract-lifecycle.md).

### Derived Git advertisements and safe recovery

The attempt fingerprint excludes exactly `git:info/refs` and `common:info/refs`,
the derived advertisements regenerated by `git update-server-info`. Loading a
validated legacy manifest discards those same two keys before comparison, so
creating, changing, or removing either advertisement does not refuse an attempt.
`objects/info/packs` is already outside the fingerprint. All other `info/`
entries remain pinned, including `exclude`, `attributes`, `sparse-checkout`,
and unknown files. Graft detection still rejects `info/grafts`.

Restoring a derived Git file never authorizes deleting branches or refs the run
did not create, including other runs' refs. If exact restoration cannot be shown
safe, stop and surface the blocker. This limit applies to `attempt-residue`,
`attempt-refused`, and `protected-path-changed`; their restoration instructions
grant no broader cleanup authority.

### Git config and the open attempt

A sibling session in a linked worktree writes the shared Git config when it runs
`git push -u`, `git checkout -b <branch> origin/<branch>`, `gh pr checkout`, or
`gh repo set-default`. Those writes do not refuse an open attempt. For each
`config` and `config.worktree` file the attempt records a fingerprint of the
file with its canonical tracking blocks removed:

- A `[branch "<name>"]` block whose lines are only `remote`, `merge`,
  `pushremote`, `rebase`, or `description`, written as `\t<key> = <value>`.
- A `gh-resolved` line inside a `[remote "<name>"]` block, written the same way.

Every other byte stays in the fingerprint, so any other change refuses the
attempt, including `core.hooksPath`, `include.path`, a remote URL, `user.email`,
a key outside that set in a branch block, and an excluded key in a shape Git does
not write. A file that holds a carriage return, a line ending in a backslash, or
no final newline is fingerprinted whole. The refusal still names `common:config`
or `git:config.worktree`.

## Recovering from a stub that is not red

When a `write-stub` result is refused `stub-not-red` and the attempt checks find
no difference, the supervisor **closes that attempt** and commits nothing from
it. No other refusal closes an attempt, and an attempt also refused for residue
stays refused until the residue clears.

1. **The refusal.** `report` answers `stub-not-red`; the task's fence did not
   fail for a counted reason. Make it fail for the intended reason, or remove it.
2. **The leftovers.** The supervisor discards the files the attempt and its
   launch left. A path it could not remove is named in `status` under
   `recovery_leftovers`, and every step refuses `recovery-leftovers` until the
   controller removes it or restores it to `HEAD`. Writing other bytes into it
   does not clear it.
3. **The edit.** Edit the fence in the plan (no attempt is open now). That is the
   first trusted-file change after the closure, so the next `next` does not
   commit it. It answers a `human-decision` with `reason: "replan-confirmation"`,
   the unified `diff` of the exact bytes, and a `selection_key` that is a digest
   of them.
4. **The confirmation.** Show the diff to a named human in this session;
   `status` shows the same request. Their answer is the only one this reason
   admits, reported while the edit is still uncommitted and only when the change
   set is exactly the files the digest binds:

   ```json
   {"schema_version": 1, "request_id": "...", "run_id": "...", "kind": "human-decision",
    "decision": {"decision": "confirm-replan", "authority_ref": "owner:<hex>",
                 "selection_key": "<the request's selection_key>"}}
   ```

   The supervisor commits the change as one `replan` only when the bytes match the
   digest at commit time; any difference opens a new decision and commits nothing.
   The decision is recorded under the human's authority reference.
5. **A decline.** `{"decision": "decline-replan", ...}` is recorded and commits
   nothing. `next` then refuses `replan-declined` until the trusted files match
   `HEAD` again, which brings back the fence that was not red, so the stub runs
   again. The next fence edit after that closure needs a new confirmation.

Deleting the journal, `run.json`, or the security log neither reopens the closure
nor clears the confirmation owed. No other `human-decision` may be reported over
uncommitted plan edits, and a confirmation reported with any extra changed path
is refused.

## Status, resume, and the retry cap

`status <spec-dir> --json` is the way to resume: it shows the run, the stage
(`admitted`, `implementing`, `gating`, `reviewing`, `awaiting-human`,
`terminal`), the tasks and which are complete, readiness, the recovery decisions
and leftovers, and the current request or refusal. `run.review_budget` and
`readiness.review_budget` expose phase rounds, repairs by class, active hours,
retries, findings records, failed task gates, code-review rounds, and extension.
Task `failed_attempts` excludes corrections. A non-terminal run also prints
`run_store` and `worktree_removal_warning`: removing its worktree discards the
local store even though committed delivery records survive. `next` re-derives the same
action from Git history and the committed records, so a lost session or a
deleted `run.json` loses nothing. Run `start` again only to learn the run is
`current`.

A live code run's terminal receipt is bound to its product tree, correction
epoch and current acceptance fingerprint. Adopting a spec-only change that
changes that fingerprint requires fresh gates and reviews before `next` returns
terminal again; completed tasks stay complete. Live history rewrites still
require history adoption. Preserved terminal trailers alone never prove
completion for a different acceptance state.

### Publish feature commits

Keep supervisor checkpoints on the working branch. After terminal verification,
publish a coherent feature commit through the repository's normal squash-merge
and signing policy. Retain the delivered files and `delivery/` records. Keep the
original branch and local run store when you need to resume or correct the run;
a published snapshot cannot resume it. Do not rewrite the live branch just to
clean the target branch's history.

New terminal checkpoints append a content binding to `delivery/completion.jsonl`
in the same commit as terminal evidence. A fresh clone, including a shallow
clone or squash with no supervisor trailers, checks this record without replaying
the checkpoint ancestry. The binding covers tracked paths, file modes, canonical
spec and plan content, and delivery evidence. Normal status and progress-checkbox
updates use the existing contract normalization. Keep other closeout edits in
the reviewed result; changes to bound content make publication evidence stale.

Only status without the original run store uses this path. It reports
`verification: committed-records-only` and `publication.resumable: false`.
Completed review accounting is unavailable without the local store and ancestry;
`run.review_budget` is null and `publication.review_accounting` is `unavailable`.
`publication.status: current` means the binding matches; `stale` means terminal
and readiness are false. Malformed records refuse. A stale old publication does
not fail the sound-or-terminal `status --check` solely because later work changed
the repository, and does not restart tasks or retry caps. Check `terminal` and
`readiness.ready` when completion itself is required. Content binding proves
consistency with committed evidence, not a verified signature or local attempt
attestation. Existing pinned runs without this record retain their history
requirements; no automatic migration or backfill occurs.

`status --check` is the gate the pre-PR hooks run: exit 0 sound or terminal, 1
refusal, 3 retry cap reached (this wins over 1). `status` also reports
`verification`: `pinned` when it checked the supervisor against the pins in the
run's store, or `committed-records-only` when the checkout has no store and it
answered from the committed records alone. A fresh clone, CI, or a squash-merged
`main` reports `committed-records-only`. The implementation retry cap counts failed gates
and cannot be reset by a replan, an amendment, or a new approval; at the cap the
run is stopped and Surfaced.

Existing admitted runs keep their pinned protocol and scripts; see
[Observed gates](#observed-gates) for legacy boolean reports.

## What the supervisor writes

- `<spec-dir>/delivery/` — committed approval, evidence, review selection, and
  decision records, written only by the supervisor.
- `<spec-dir>/.supervisor/` — local run status, journal, and security log; not
  committed, safe to delete.
- `<git-dir>/agentbundle-supervisor/<run-id>/` — the run store under the Git
  directory: attempt manifests, pinned digests, recovery decisions. Local, not
  committed; a checkout without it checks committed records only.
- `.loop-run/events.jsonl` — one line per supervisor step.
- Git commits trailered with the run id for every admitted step.

None of these is hand-edited, and a repository whose ignore rules omit
`.supervisor/` and `.loop-run/` still finishes a run without committing them.
