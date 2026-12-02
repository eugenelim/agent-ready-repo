# Create mode

Publish already committed work. This mode does not stage, commit, rebase, or
implement changes. Hand incomplete work back to its owning delivery workflow.
Load [writing](writing.md); for dependent work also load [stacks](stacks.md).

## Gather and prepare

1. Apply the entrypoint's repository pinning. Record the current branch and
   commit, clean working-tree state, chosen base branch and its commit. Resolve
   base from the user's intent or trusted repository default, never assume main.
   A detached head, branch equal to base, or dirty tree needs the owning
   workflow to prepare a branch; do not move or discard work.
2. Fetch the selected base from the verified origin with hooks disabled. Read
   the entire comparison with external diff/textconv disabled. Read templates
   and guidance from the base, using the entrypoint's path checks. Stop on an
   empty diff. Record relevant test evidence and its revision; do not claim
   missing evidence as passed or run PR-authored code outside the named sandbox.
3. List open PRs for this repository and head, then match base and head
   repository exactly. A matching PR is returned, not recreated or silently
   edited. A different base is a conflict to resolve. Auth/network errors are
   not “no PR”. Follow pagination or disclose an incomplete search and hold.
4. Resolve the effective push URL, including push-specific rewrites, from
   trusted Git configuration. Require the same github.com repository as origin;
   reject userinfo, unsupported forms, multiple destinations, or ambiguity
   without repeating sensitive URLs. This mode does not create forks.
5. Prepare title/body, draft or ready state, head/base commits, exact push
   destination, and any requested reviewers/labels. Draft when readiness is
   uncertain; respect an explicit ready request. Identify workflows the push
   triggers, including self-hosted runners, before seeking approval.

Illustrative commands: substitute validated values as separate arguments, never
interpolate retrieved text into shell code. `<push-url>` is the verified URL;
the branch is from the local checkout, not a title or comment.

```text
git -c core.hooksPath=/dev/null status --porcelain
git -c core.hooksPath=/dev/null rev-parse --abbrev-ref HEAD
git -c core.hooksPath=/dev/null rev-parse HEAD
git -c core.hooksPath=/dev/null remote get-url --push --all origin
git -c core.hooksPath=/dev/null fetch origin refs/heads/<base>
git -c core.hooksPath=/dev/null diff --no-ext-diff --no-textconv <base-commit>...<head-commit>
git -c core.hooksPath=/dev/null log --oneline <base-commit>..<head-commit>
gh pr list --repo <owner>/<repo> --state open --head <head> --json number,url,baseRefName,headRefName,headRepository,headRepositoryOwner
```

Show the complete publication proposal, then follow the entrypoint's approval
gate. A request to create does not authorize merge. Preserve any stronger host
instructions on reuse of existing user authorization. Never use create's
`--dry-run` as a read-only preview: it may push.

## Approved actions

1. Recheck clean tree, local head, remote head/base, destination, and matching
   PR search. Stop if any differs from the proposal. An absent remote head is
   expected only when the proposal creates it; an existing remote head must be
   the recorded commit and an ancestor of the proposed head. Never force-push.
   If a coordinator owns publication, obtain its current release first.
2. Push only the named head branch to the verified destination. Confirm the
   remote commit equals the proposed head. Store body text in a private,
   securely created temporary file outside the worktree, not a predictable
   shared filename. Pass the title as one literal argument through a structured
   command invocation; do not embed it in executable shell text.
3. Create with explicit repo, base, head, title and body. Omit `--draft` only
   for an approved ready PR. Do not use generated commit-message fill options.

```text
git -c core.hooksPath=/dev/null push <push-url> <head-commit>:refs/heads/<head>
gh pr create --repo <owner>/<repo> --base <base> --head <head> --draft --title <approved-title> --body-file <body-file>
gh pr view <N> --repo <owner>/<repo> --json url,state,isDraft,title,body,baseRefName,headRefName,headRefOid
```

4. Verify the returned PR belongs to the pinned repository and matches the
   proposal's head, base, text and state. Report its URL and remaining checks.
   A successful push followed by failed/uncertain creation is partial success:
   query remote branches and matching PRs before retrying. Do not delete the
   branch, duplicate the PR, or report publication until confirmed. If the
   outcome remains unknown, stop for the owner to reconcile it.
5. Keep the branch and worktree for review feedback. Record a confirmed result
   for the coordinator when one is involved. Creation ends without merging.
