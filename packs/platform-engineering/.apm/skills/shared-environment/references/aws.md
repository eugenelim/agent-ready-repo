# AWS provider notes (owner)

- **Identity.** Before any call, the caller names the credentials. `aws sts get-caller-identity` must match the profile's `credential_ref` and `expected_identity`. Do not write its output into shared files.
- **Read-only verbs.** `describe-*`, `list-*`, `get-*`, `sts get-caller-identity`, `cloudtrail lookup-events`. Anything else is a write and needs a gate.
- **Idempotency.** Pass a client token where the API offers one (for example `--client-token`) and record it as `client_token`.
- **Tags.** Every created resource, including a snapshot or volume made from an image, carries the run's tracking tag (the one `tag_coverage.py --tag` checks). In a lane profile it also carries the tags `environment` and `lane` and a `Name` starting `<environment>-<lane>-`. Delete only by journalled ID; in a lane journal, modify only IDs this lane created or adopted too.
- **Evidence.** CloudTrail output holds other people's session tokens, access-key IDs (ASIA/AKIA), emails and the operator public IP. Redact with `redact.py --profile P --listed-values-file F`, keep the original local and out of git, share only the `-ipredacted` copy.
- **Shell.** Run calls in the background with a time guard (`perl -e 'alarm N; exec @ARGV'`; macOS has no `timeout`). Put options inline; zsh does not split an options variable. Probe no port with `nc`.
- **Spend.** Estimate before booking against profile `cap` in `currency`; record `spend` on the `before` line.
- **Capture redacts in memory.** `capture.py run` redacts each response before it writes it to `out/`: key IDs, tokens, secret keys, private-key blocks, emails, public IPs and person or session names. It keeps the session issuer's role name, source identity and role ARNs; every other session name is redacted; a tracked `keep_session_prefix` keeps session names with that prefix (`formats.md` § `Kept session prefix`). A Session Manager session ID keeps only its suffix (17 to 64 letters or digits); its sign-in-name prefix is redacted wherever it is labelled: a `sessionId` value or a `SessionId:`, `SessionId=`, table-cell `SessionId` or `--session-id` label, the path after `data-channel/` in a URL or in a JSON, YAML or key/value table-row `streamUrl` value (not a `streamUrl` value holding whitespace, a quote or an angle bracket, or with more than 2048 characters, indentation included, between the key and `data-channel/`, or a YAML block scalar, anchor or tag), a session ARN, and the `ResourceName` of an `AWS::SSM::Session` resource. A kept prefix never keeps a session ID. An unlabelled ID has the same shape as an EC2 instance ID and is not found. The plan text and each call's `argv` are the owner's own words and are not redacted: read a plan for names (for example a `Username` filter value) before you freeze it. Stderr is never written and nothing derived from it is kept. The runner adds `--debug` to each plan call and holds both pipes in memory (stdout 64 MiB, stderr 16 MiB; over a limit the call is refused as `output-limit` and the run stops; the debug stream repeats the response body, so a response over about 16 MiB trips the stderr limit first). From the debug stream it keeps only the values of the `x-amzn-RequestId` and `x-amz-request-id` headers in the CLI's own `Response headers:` log records (never text from the response body that follows), and only values shaped like a request ID (a UUID, or 16 to 24 upper-case letters and digits), as `request_ids` on the call row, because the stream also carries the session token and signature. A plan still may not carry `--debug`. The S3 owner display name (`DisplayName`), a plain `LastModifiedUser` and the name part of a `get-caller-identity` `UserId` are redacted, and so are user and session names inside a URL-encoded ARN (as in an encoded policy document) and the `ResourceName` of an `AWS::STS::AssumedRole` resource. Each name in a comma-joined ARN list (an SSM `StringList`) is redacted on its own, and an email-shaped name in an ARN is redacted from the account onward, taking the role name or user path with it. A secret key or session token is redacted also when it is wrapped as a DynamoDB typed attribute (`{"S": "..."}`). Names that sit in free text, tags or descriptions are not found by any tool. A response that holds a private-key header is withheld whole (cutting it would leave damaged JSON that still seals). `redact.py` on an owner file removes a key block, and to the end of the text when it has no END line: a `<redacted-private-key>` that ends a file is missing evidence, not a clean file. A response that is not UTF-8 or still holds credential text after redaction is withheld, recorded as `refused` with reason `unredactable-output`, and the run stops and is invalid. The call row's `stdout_sha256` and `bytes` describe the redacted file, and `redactions` counts the replacements.
- **Plan flags.** A step may use each flag once (`--x` and `--x=v` count the same), may not carry an unfilled `{UPPER_CASE}` placeholder, and may not use `--generate-cli-skeleton` or a prefix of it. The CLI accepts unique prefixes, so a repeat spelt with different prefixes (`--max` and `--max-items`) is not caught: an exact per-verb flag list is still open.
- **Refused on purpose.** CloudTrail Lake `start-query`, CloudWatch Logs Insights `start-query` and `logs filter-log-events` stay refused, and no profile can allow them. Lake and Logs Insights are billed per data scanned, so a read-only observer query would spend money; `filter-log-events` returns log content. The evidence source is `cloudtrail lookup-events`; evidence only Lake or Logs could give is recorded as not repeatable.
- **A withheld run.** If a run stops as `unredactable-output` because a tag, description or other value in the account holds a private-key header, narrow that step's filters to leave the resource out and capture again. The tag write is in CloudTrail.
- **Redaction values.** Put the operator public IP (IPv4 or IPv6) in a values file passed with `--listed-values-file` (the tools do not read `redact_value` lines). Never pass it as an argument. The file takes IP addresses only; any other line refuses.
- **File names are not scanned.** `redaction_scan.py` reads file contents; it does not look at the names of sealed files or the `SHA256SUMS` lines. Never put a person's name in a sealed file's name. The one skip: a seal's own `SEAL.json` `subject` key, when it is a tool-made name (`journal`, `decisions`, or plain characters with a record extension such as `.jsonl`, `.json`, `.md`, `.txt`) that exists beside it.
- **Never read-only by name.** `sts get-session-token`, `get-federation-token`, `ecr get-login-password`, `secretsmanager get-secret-value`, `s3api get-object`, `logs get-log-events` and similar mint credentials or return content. Treat them as gated.

## API gotchas
Each item is a provider behavior an earlier owner met. It stays `[owner]`-grade until a gated, journalled owner change, an observer seal or the AWS documentation confirms it; no role probes the API just to check one.
- **CloudTrail LookupEvents settles late.** It is eventually consistent and rate limited, so "no event yet" never means "no call". A plan that uses it as evidence repeats `lookup-events` after a settling delay and again after the window closes, each as its own step and record. A reviewer checks a LookupEvents plan for both repeats and treats a single early lookup as no evidence of absence. The settling delay is 15 minutes: a repeat counts only when its step started at least 15 minutes after the event window or the change it checks (`session_match.py` uses this number as `SETTLING_SECONDS`; the two change together). A step whose output exceeds the capture size cap makes the whole capture invalid, so split a long window into consecutive `lookup-events` steps whose `--start-time` and `--end-time` join without a gap. Both bounds are inclusive to the second, so the next step must start no later than one second after the previous step's end (`..:59` then `:00..`), leaving no whole second unread; the first step must start at or before the window start. This rests on CloudTrail event times being whole seconds: a sealed capture with an event time that has a fraction of a second shows the rule is unsafe, so report it rather than relying on that match.
- **Role trust and SourceIdentity.** Do not put a `RoleSessionName` condition in the same trust statement as `SetSourceIdentity`. Put the allow on `sts:AssumeRole` and `sts:SetSourceIdentity` (conditioned on `sts:SourceIdentity`) in one statement, and the `RoleSessionName` rule in a separate Deny statement with `StringNotLike`.
- **One private-DNS endpoint per service per VPC.** Private DNS on an interface endpoint answers for its service across the whole VPC, so a second endpoint for the same service in the VPC cannot have it on. Ask the user which endpoint keeps private DNS; the others use endpoint-specific names.
- **Redshift Serverless subnets.** A workgroup needs subnets in two AZs, or three AZs with Enhanced VPC Routing on. Read the price from the Pricing API before you book.
- **CloudTrail Lake selectors at creation.** A `CreateEventDataStore` call that already carried a data-only selector has been seen to ingest management events during creation and none after. Filter every query on `eventCategory`, `eventSource` and the table ARN prefix, and keep only the fields you need.
- **EventBridge Scheduler trust: set `aws:SourceArn`.** A Scheduler target role whose trust policy lacked the schedule's `aws:SourceArn` condition has failed a run. AWS documents the condition as recommended against cross-service confused-deputy access: set it before the first run.
- **EC2 grants KMS access for encrypted EBS.** Launching an instance or creating a volume with encrypted EBS storage makes EC2 call KMS `CreateGrant` as you: the event has `eventSource` `kms.amazonaws.com`, `readOnly` false, your own role as caller, `userIdentity.invokedBy` `ec2-frontend-api.amazonaws.com`, and the volume ID as `aws:ebs:id` in `requestParameters.constraints.encryptionContextSubset`. It never names the instance. Cite these grants on the launching or volume-creating action's `after` (`owner.md` § `Run one gated action`); a grant from any other action stays a finding.
- **Tag guards need tags.** When a role's update and delete rights are tag-conditioned, tag a resource right after create or restore, or the role cannot update or delete it.

## Capture allowlist

Only these exact pairs are allowed; names such as `get-*` grant no permission.

| Service | Verbs | Reason |
| --- | --- | --- |
| sts | get-caller-identity | Identify the caller. |
| ec2 | describe-instances, describe-security-groups, describe-vpcs, describe-subnets, describe-vpc-endpoints, describe-images, describe-snapshots, describe-volumes, describe-tags, describe-addresses, describe-key-pairs, describe-network-interfaces, describe-internet-gateways, describe-nat-gateways | Inspect compute, network and storage metadata. |
| iam | list-policies, list-roles, get-role, list-attached-role-policies, list-role-policies, get-role-policy, list-instance-profiles, get-instance-profile | Inspect role and policy configuration. |
| rds | describe-db-snapshots, describe-db-instance-automated-backups, describe-db-instances, describe-db-subnet-groups, describe-db-parameter-groups | Inspect database configuration. |
| logs | describe-log-groups, describe-log-streams | Inspect log metadata. |
| cloudtrail | lookup-events, list-event-data-stores, get-event-data-store | Inspect audit evidence and store configuration. |
| scheduler | list-schedule-groups, get-schedule-group | Inspect schedule groups. |
| dynamodb | describe-table, get-item, list-tables | Inspect table names, one table, or a selected evidence item; get-item requires --consistent-read. |
| s3api | list-buckets, get-bucket-location, get-bucket-tagging, head-bucket | Inspect bucket metadata. |
| ssm | describe-parameters | Inspect parameter metadata only. |
| redshift | describe-clusters | Inspect cluster configuration. |
| kms | describe-key, list-keys | Inspect key metadata. |
| cloudformation | list-stacks | Inspect stack names and states. |

## Capture denied near misses

Mirror these as explicit Deny statements in the observer IAM policy using their IAM action equivalents (S3 uses `s3`, not CLI service `s3api`). The runner's allowlist is only a recorder guard; IAM controls access.

| Service | Refused verbs | Reason |
| --- | --- | --- |
| sts | get-session-token, get-federation-token, assume-role | Mint credentials or change identity. |
| ecr | get-login-password | Return registry credentials. |
| secretsmanager | get-secret-value | Return secret content. |
| ssm | get-parameter, get-parameters, get-parameters-by-path | Return parameter content. |
| s3api | get-object | Return object content. |
| logs | get-log-events, filter-log-events | Return log content. |
| lambda | get-function | Return code access information. |
| kms | decrypt | Decrypt content. |
| cognito-identity | get-id, get-credentials-for-identity | Obtain identity or credentials. |
| codeartifact | get-authorization-token | Mint credentials. |
| rds | generate-db-auth-token | Mint an authentication token. |
| ec2 | get-password-data | Return password material. |

Plans may never carry `--profile`, `--region`, `--endpoint-url`, `--no-verify-ssl`, `--debug`, `--cli-input-json`, `--cli-input-yaml`, `--ca-bundle`, `--output`, `--no-sign-request`, or `--color`, including `--option=value` and any prefix of those names (the CLI accepts unique prefixes, so `--prof` is refused). `--no-consistent-read` and its prefixes are refused too. Values starting `file://` or `fileb://` are refused. `--query` is allowed. Shell metacharacters remain literal argv values.

## Reviewer inputs
- **Out-of-journal events.** Give `unexplained_events.py` the sealed observer captures of the window's `lookup-events` steps with `--capture`, the profile with `--profile`, and the window with `--start` and `--end`; `--events` takes a loose redacted CloudTrail extract instead, and then nothing checks that it covers the window. Reads (`Get*`, `List*`, `Describe*`) are ignored; any other event whose ID no journal line lists is a finding. A read the sweep checks (a sensitive verb) whose only citation is an `explain` line is listed under `explain_only`, not cleared. A write an `explain` line lists is cleared only under `--rebuild`, which rechecks the line and rebuilds its session report from the captures; see `formats.md` § `Rules the tools enforce`.
- **Tag coverage.** Build the input from sealed `describe-*` output: one object per resource with `id`, `type` and `tags`. Include snapshots and volumes created from an image.
- **Policy diff.** Compare canonical-JSON hashes of the before and after policy, then the statements: "adds exactly one, removes none, changes none" must hold.
- **Lookup-events shape.** `unexplained_events.py` reads `Events[]` (`EventId`, `EventName`, `ReadOnly`) and `Records[]` (`eventID`, `eventName`, `readOnly`). The tool never ignores a non-read-only event or any name on its fixed sensitive list (credential, secret, parameter, log and key-material reads); read the rest of the read events yourself, since a content-returning read it does not list would pass. The observer's own events are separated with `--observer-tag`.

## Lane isolation policy template (abac)
Use it only for a profile with `isolation: abac`. The role the lane session assumes carries the tags `environment` and `lane`. This identity policy lets it change a resource only when the resource has the same two tags, and lets it create only with those tags. Replace the placeholder actions with the exact verbs the booking needs. Keep the account-level guardrails (never-touch IDs, region) in the profile and in an organisation policy; this template does not replace them.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {"Sid": "ChangeOwnLaneOnly", "Effect": "Allow", "Action": ["<service>:<ChangeVerb>"], "Resource": "*",
     "Condition": {"StringEquals": {"aws:ResourceTag/lane": "${aws:PrincipalTag/lane}", "aws:ResourceTag/environment": "${aws:PrincipalTag/environment}"}}},
    {"Sid": "CreateWithOwnTags", "Effect": "Allow", "Action": ["<service>:<CreateVerb>"], "Resource": ["<ARN pattern of each NEW resource type the verb creates>"],
     "Condition": {"StringEquals": {"aws:RequestTag/lane": "${aws:PrincipalTag/lane}", "aws:RequestTag/environment": "${aws:PrincipalTag/environment}"},
                   "ForAllValues:StringEquals": {"aws:TagKeys": ["lane", "environment", "<tracking tag key>", "Name"]}}},
    {"Sid": "TagOnCreateOnly", "Effect": "Allow", "Action": "<service>:CreateTags", "Resource": "*",
     "Condition": {"StringEquals": {"<service>:CreateAction": "<CreateVerb>"}}},
    {"Sid": "NoIamUsers", "Effect": "Deny", "Action": ["iam:CreateUser", "iam:CreateAccessKey", "iam:CreateLoginProfile", "iam:UpdateLoginProfile", "iam:CreateServiceSpecificCredential", "iam:ResetServiceSpecificCredential", "iam:UploadSSHPublicKey", "iam:UploadSigningCertificate", "iam:AttachUserPolicy", "iam:PutUserPolicy", "iam:AddUserToGroup", "iam:UpdateAccessKey", "iam:AttachGroupPolicy", "iam:PutGroupPolicy", "iam:PutUserPermissionsBoundary", "iam:DeleteUserPermissionsBoundary", "iam:CreateVirtualMFADevice", "iam:EnableMFADevice", "iam:CreateGroup", "iam:UpdateSSHPublicKey", "iam:UpdateSigningCertificate", "iam:UpdateServiceSpecificCredential"], "Resource": "*"},
    {"Sid": "NoRetagOrUntag", "Effect": "Deny", "Action": ["<service>:DeleteTags", "<service>:CreateTags"], "Resource": "*",
     "Condition": {"StringNotEquals": {"<service>:CreateAction": "<CreateVerb>"}}}
  ]
}
```
A lane uses roles, never IAM users: the sweep cannot see users (capture redaction merges them), so `NoIamUsers` is a hard stop for `abac` lanes, `journal_append.py` refuses a lane `before` with `op: create` or `modify` whose ID is an IAM user ARN or whose `action` names one of the user verbs (`CreateUser`, `CreateAccessKey`, `CreateLoginProfile`, `UpdateLoginProfile`, `CreateServiceSpecificCredential`, `ResetServiceSpecificCredential`, `UploadSSHPublicKey`, `UploadSigningCertificate`, `AttachUserPolicy`, `PutUserPolicy`, `AddUserToGroup`, `UpdateAccessKey`, `AttachGroupPolicy`, `PutGroupPolicy`, `PutUserPermissionsBoundary`, `DeleteUserPermissionsBoundary`, `CreateVirtualMFADevice`, `EnableMFADevice`, `CreateGroup`, `UpdateSSHPublicKey`, `UpdateSigningCertificate`, `UpdateServiceSpecificCredential`; `create-user` and `create-group` count in action text only with an `iam` word or as the whole action, so `create-user-pool` and `elasticache create-user` are not refused, and the CloudTrail check below catches an IAM one), and any of those events from the IAM service (or with no `eventSource`) in a lane's CloudTrail extract is always a finding in `unexplained_events.py --profile` (`reason: lane-forbidden`), even when the journal cites it. Convention lanes rely on that last check.

**Limits (read before claiming `abac`).**
- A create verb often also reads an existing resource (a snapshot's source volume, an image's source instance, a launch's subnet, security group or image). `CreateWithOwnTags` must list only the new resource types in `Resource`. Give every existing resource the verb touches its own statement with the same-lane `aws:ResourceTag` condition, or name it as an allowed shared resource. A create allow with `Resource: "*"` lets one lane copy another lane's data.
- Principal tags are the whole basis. No lane principal may set or change them: refuse `sts:TagSession` in the trust policy (or limit it to keys other than `lane` and `environment`), and deny `iam:TagRole`, `iam:UntagRole` and the user equivalents. Identity-provider attribute tags need the same check. A session tag overrides a role tag with the same key.
- Identity-policy allows add up. Any other attached, inline, group or managed policy that grants the same verbs without these conditions defeats the template, so the role's full policy set and permission boundary must grant nothing beyond it.
- The `NoRetagOrUntag` deny shown is EC2-style (`CreateTags`, `DeleteTags`, `CreateAction`). Other services use `TagResource` and `UntagResource`; write the matching deny for each.
- Reads are not covered. Reads of another lane's data stay convention-grade.

Some services do not support `aws:ResourceTag` conditions or `CreateAction`; for those the lane falls back to convention and the profile must say so by not claiming `abac`. Check support in the service's authorization reference before you rely on a statement. The template is untested against a live account.

## Records bucket

Optional profile keys: `records_bucket`, `records_credential_ref`, `records_region` (default: the profile `region`) and `records_identity` (`account/role`, checked with `sts get-caller-identity` before any bucket call). The bucket is created by a steward with the user's direct go; these tools never create, delete, copy or overwrite anything in it, and the module's verbs are pinned to `put-object`, `head-object`, `get-object` and `list-objects-v2`.

- Keys are `<environment>/<lane>/<seal name>/<file>`; `SEAL.json` is written last.
- `records_push.py --profile P --seal DIR` needs a verified seal, and a CLI whose `put-object` help lists `--if-none-match` and `--checksum-sha256` (`--check` tests that and the identity). Each file is written with `--if-none-match '*'` and a SHA-256 checksum, then read back with `head-object`. An existing key is accepted only when its stored checksum is identical; otherwise the push stops.
- `records_pull.py --profile P --dest D [--lane L]` lists the prefix, refuses any key off the layout or over the size limits, downloads with checksum checks, verifies each seal, and leaves `D` read-only (`0500` folders, `0400` files). On any failure `D` is removed.
- `journal_start.py` with a records bucket needs `--records-check`. Without `--archive` it refuses when any sealed journal or decisions record whose line 1 names this environment and lane is stored (the file name does not matter, and every file of a seal counts, not only its subject); with `--archive` it refuses when a stored journal started later than the archive or names the archive as its own.
- `preflight.py` for a lane other than `shared` needs `--shared-pull DIR`, the folder `records_pull.py --lane shared` made at most an hour ago (by its modified time). Every seal in it must verify, and every sealed file whose line 1 names this environment and the `shared` lane must be a journal that verifies (a broken one refuses the pull; it is never skipped). The journals must form one line of chains: each is a byte prefix of the newest journal of its chain, and inside a chain every journal is a byte prefix of the chain's longest (a fork is refused), and a rotated chain's line 1 `archive_sha256` names a journal of the previous chain, and the chain it rotates from must hold no open hold (an open hold survives a rotation: release it in the old chain first, otherwise `shared journals do not form one chain`). The newest journal of the newest chain must hold no open hold. A hold written with `hold_append.py` in the `shared` journal, sealed and pushed, therefore stops every lane. The check cannot tell a pull that is missing the newest seal (for example a stale listing) from a complete one. `get-object` writes the whole object before its size is compared with the listing, so pull into a folder on a disk with room for the largest allowed object (64 MiB per file, 512 MiB in all).
- Calls that exit 0 with no request IDs are marked `request_ids_missing` in the capture chain, and `capture_verify.py` reports the count.
- A records-bucket lane profile must list a `shared` lane (`- lane: shared | <ceiling>`); preflight refuses otherwise. Any observer or reviewer session writes the account-wide hold into the `shared` journal with `hold_append.py`, seals it and pushes it.
- An interrupted push leaves a folder without `SEAL.json` (it is written last). `records_pull.py` skips such folders and lists them as `incomplete`; run `records_push.py` again with the same local seal to finish it. The tools never delete, so a folder that cannot be completed stays until a steward removes it.

## Sweep families

A sweep is an observer capture of a frozen plan that lists a whole account region by resource family, never filtered by tag. One plan per region; pass each sealed sweep to `inventory_diff.py --sweep`. List calls for these families (add `--owner-ids self` or `--owners self` to snapshot and image calls, and `--scope Local` to `iam list-policies`):

- compute and storage: `ec2 describe-instances`, `describe-volumes` (includes `available`), `describe-snapshots`, `describe-images`;
- network: `describe-network-interfaces`, `describe-addresses`, `describe-security-groups`, `describe-key-pairs`, `describe-vpcs`, `describe-subnets`, `describe-internet-gateways`;
- data: `logs describe-log-groups`, `rds describe-db-instances`, `describe-db-snapshots`, `describe-db-instance-automated-backups`, `s3api list-buckets`, `kms list-keys` (add `kms describe-key` for a key you need to class as AWS-managed);
- identity and stacks: `iam list-roles`, `list-policies`, `cloudformation list-stacks`. IAM users are not swept: capture redaction replaces every user name, user ID and user ARN, so users cannot be told apart.

A family the plan leaves out is `not-covered`: the diff never calls its IDs ghosts, and `inventory.json` lists the `families` it did read. A sweep call may carry no option that narrows the listing: the diff refuses a call with anything other than `--owner-ids self`, `--owners self` or `--scope Local` (so `--query`, `--filters`, `--max-items`, `--page-size`, `--no-paginate` and the rest are refused), and a reply that carries a paging marker (`NextToken`, `Marker`, `IsTruncated` and the like). A swept ID that capture redaction replaced refuses the diff. A sweep whose `begin` line names another environment, or another lane than the diff's (an account-wide sweep with no lane serves any lane), refuses the diff; `inventory.json` records each sweep's observer identity in `sweep_observer`. A call that did not exit 0 adds nothing, so check `capture_verify.py` first.

**`inventory_diff.py`** puts every ID in exactly one class. Findings are `ghost`, `derived`, `ambiguous`, `deleted-but-present` and `unexplained`; the exit code is 1 when any exists.

| Class | Meaning |
| --- | --- |
| `live-journalled` | Created with an `after` ok, or adopted, not deleted, and present. |
| `gone-ok` | Deleted with an `after` ok and absent. |
| `ghost` | The journal says it is live, its kind was swept, and it is absent. |
| `derived` | Present, not journalled, with a journalled parent: a snapshot of a journalled volume, a DB snapshot or automated backup of a journalled DB instance, or a log group `/aws/lambda/<name>` for a journalled function. Adopt or delete it. |
| `protected` | Equal to, or an ARN or path ending in, a `never_touch` value. |
| `provider-default` | Default VPC, default subnets, default security group, `AWSServiceRole*` and `/aws-service-role/` roles, AWS-managed KMS keys (seen through `describe-key`). |
| `other-lane` | Live in another lane's journal (`--other-journal`, repeatable; omit it for an account-wide diff over every lane's journal in turn). |
| `deleted-but-present` | The journal records an ok delete and the ID is still there. |
| `not-covered` | A journalled ID the sweep cannot judge: its kind was not listed, or it is a bare name with no ARN (so its kind is unknown). |
| `ambiguous` | A bare name the journal holds that two kinds of swept item share (a role and a bucket both named `e-l-app`). Nothing is judged live: journal the ARN, which names its kind. |
| `unexplained` | Everything else: the orphan finder. Tags play no part. |

Items are keyed by kind and ID. A journalled ID matches a swept item when equal, or when it is an ARN (IAM role, user or policy, S3 bucket, log group, RDS instance or snapshot, stack, KMS key, EC2 resource) naming that item's kind and name; an ARN for another kind never matches. An ID that is an ARN of a swept kind and absent is a `ghost`. A bare journalled name (no ARN) matches any one swept item of that name: if the journalled resource is gone and a different kind carries the name, it reads as live. Journal ARNs for resources named by a bare name. Terminated instances and `DELETE_COMPLETE` stacks count as absent. The diff verifies the journal and the sweep seal itself. It does not check decision rows (`journal_verify.py --decisions` does) and does not apply `protect` journal lines: exact protected IDs come from the profile's `never_touch` values only, pass each with `--never-touch`.

`--out inventory.json` writes `format`, `environment`, `lane`, `sweep_seal_sha256` (sorted list), `journal_head_sha256` and `classes` as one canonical line, a new `0600` file. Seal it with `seal_write.py` into `seals_dir` as a reviewer seal named for what it covers. Anyone can rerun the diff on the same inputs and must get the same bytes.

**Freshness.** With the tracked profile key `inventory_max_age_hours` (24 recommended; a number above 0 and at most 744; an unfilled `<local>` refuses), `journal_append.py` refuses every `before` unless `seals_dir` holds a verifying seal whose subject is `inventory.json` for this environment and lane, whose named sweep seals are all in `seals_dir` and verify, and whose oldest sweep began within that age and not in the future. The age is the sweep time, read from each named sweep seal's own `begin` line (which must name this environment and this lane or none), not from `inventory.json` and not from the sealing time. `preflight.py` reports `inventory_age_hours` and the same refusals. Sweep before the first `before` of a takeover, after every teardown and at booking close. No scheduled sweep runs while the environment is idle. The age gate checks that a recent sweep exists, not that it was free of findings: the reviewer reads the findings (`review.md` § `Inventory`).
