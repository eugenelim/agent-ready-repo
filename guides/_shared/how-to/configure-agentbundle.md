---
title: "Configure agentbundle"
summary: "Set a default agent and catalogue, and sign in to a protected catalogue."
pack: _shared
kind: how-to
aliases:
  - guides/_shared/how-to/configure-adapter
---

# Configure agentbundle

Save the agent and catalogue you use, so you stop passing them on every install.

## Set your agent

Save a default agent:

```bash
agentbundle config set adapter cursor
```

Every new install now targets Cursor unless you pass `--adapter`. An upgrade keeps the agent a pack was installed with.

## Set your catalogue

Install from your own catalogue by default:

```bash
agentbundle config set source git+https://github.com/<owner>/<catalogue>
```

For a private catalogue on GitHub.com, GitLab.com, or Bitbucket Cloud, prefix its HTTPS clone URL with `git+`. Include the full group path for a GitLab subgroup. The same URL works as the source argument to `agentbundle install`. Append `@<branch>`, `@<tag>`, or `@<full-commit-SHA>` to select a revision. The default is `main`.

Private sources use your existing Git credentials. To check which account has access, run `git ls-remote <https-clone-url> HEAD` with the same URL, omitting `git+`. If Git reports “repository not found,” check the URL and the active account. If you use GitHub CLI for HTTPS credentials, `gh auth setup-git` connects Git to your GitHub CLI login.

Leave this unset to use your organization's default or the public catalogue.

## Check your settings

See each setting and where it comes from:

```bash
agentbundle config get
```

`agentbundle config unset adapter` removes a setting, and `agentbundle config path` shows where the file lives.

## Sign in to a protected catalogue

For a protected HTTP catalogue or archive, set a token for the session:

```bash
export AGENTBUNDLE_HTTP_BEARER_TOKEN=<token>
```

`agentbundle` also uses a JFrog CLI profile or a `~/.netrc` entry when it finds one.

The [command reference](../reference/agentbundle.md#environment-variables) lists every setting, environment variable, and sign-in rule.
