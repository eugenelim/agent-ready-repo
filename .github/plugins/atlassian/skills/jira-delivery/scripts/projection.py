"""Preview, create, link and reconcile repository-backed Jira feature work."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import copy
import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


def _load(name: str, path: Path) -> Any:
    """Load only a fixed sibling source under its own identity."""
    if path.resolve(strict=True) != path:
        raise ValueError("installed helper path changed")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError("installed helper unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


cluster = _load("atlassian_projection_cluster", Path(__file__).with_name("cluster.py"))
safety = _load("atlassian_projection_safety", Path(__file__).with_name("projection_safety.py"))
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9:._-]{0,119}")
_PROJECT = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_INTERNAL = {"spec", "plan", "wave", "task", "subagent-job", "retry"}
_UPPER = {"product-vision", "product-strategy", "capability", "intervening-intent"}
_START = "<!-- agent-projection:"
_END = "<!-- /agent-projection -->"


class ProjectionRefusal(ValueError):
    """A safe reason and validated issue keys for operator reconciliation."""

    def __init__(self, reason: str, issues: list[str]) -> None:
        super().__init__(reason)
        self.reason = reason
        self.issues = issues


class CreateUnknown(RuntimeError):
    """The shared dispatcher cannot establish whether the remote effect completed."""


class CreateNotSent(ValueError):
    """The shared gate proved that no handler was invoked."""


def _text(value: Any, name: str, limit: int = 16000) -> str:
    """Require bounded printable text, allowing line breaks in descriptions."""
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"invalid {name}")
    safety.reject_sensitive(value)
    if not value.replace("\n", " ").isprintable():
        raise ValueError(f"invalid {name}")
    return value


def _profile() -> dict:
    """Load the provider's installed, closed create capability declaration."""
    path = Path(__file__).resolve().parents[1] / "references/projection-profile.json"
    if path.resolve(strict=True) != path or path.stat().st_size > 16000:
        raise ValueError("untrusted projection profile")
    profile = json.loads(path.read_text(encoding="utf-8"))
    if (
        profile.get("id") != "jira-default"
        or profile.get("version") != "1.0"
        or profile.get("capabilities") != ["create"]
        or set(profile.get("create_fields", []))
        != {"project", "issuetype", "summary", "description"}
        or set(profile.get("upper_levels", [])) != _UPPER
        or profile.get("native_carrier") != "Epic"
        or profile.get("upper_carrier") != "description-rollup"
    ):
        raise ValueError("unsupported projection profile")
    return profile


def preview(plan: dict) -> dict:
    """Build a closed Jira create payload with represented ancestry and trace links."""
    _profile()
    keys = "site project issue_type repository revision actor nodes"
    if "source_revisions" in plan:
        keys += " source_revisions"
    cluster._fields(plan, keys)
    cluster._matches(plan["site"], cluster._SITE, "site")
    cluster._matches(plan["project"], _PROJECT, "project")
    cluster._matches(plan["issue_type"], cluster._NUMBER, "issue type")
    cluster._matches(plan["actor"], cluster._ACCOUNT, "actor")
    if "source_revisions" in plan:
        if not isinstance(plan["source_revisions"], dict):
            raise ValueError("invalid source revisions")
        for origin, commit in plan["source_revisions"].items():
            _text(origin, "source origin", 500)
            _text(commit, "source revision", 100)
    for field in ("repository", "revision"):
        _text(plan[field], field, 500)
    if not isinstance(plan["nodes"], list) or not 1 <= len(plan["nodes"]) <= 250:
        raise ValueError("expected 1 to 250 tree nodes")
    nodes = {}
    for node in plan["nodes"]:
        cluster._fields(node, "id level parent repository path summary description")
        cluster._matches(node["id"], _ID, "node identity")
        for field in ("repository", "path", "summary", "description"):
            _text(node[field], field, 255 if field == "summary" else 16000)
        path = Path(node["path"])
        if path.is_absolute() or ".." in path.parts or "\\" in node["path"]:
            raise ValueError("invalid source path")
        if node["level"] not in _UPPER | _INTERNAL | {"feature", "delivery-brief"}:
            raise ValueError("unmapped level")
        if node["id"] in nodes:
            raise ValueError("duplicate node identity")
        nodes[node["id"]] = node
    chains = {}
    for key, node in nodes.items():
        chain = [key]
        while node["parent"] is not None:
            parent = node["parent"]
            if not isinstance(parent, str) or parent not in nodes or parent in chain:
                raise ValueError("missing parent or cyclic hierarchy")
            chain.insert(0, parent)
            node = nodes[parent]
        chains[key] = chain
    rows = []
    for key, node in nodes.items():
        chain = [nodes[identity] for identity in chains[key]]
        cross = node["level"] == "delivery-brief" and any(
            ancestor["level"] == "feature" and ancestor["repository"] != node["repository"]
            for ancestor in chain[:-1]
        )
        if node["repository"] != plan["repository"] or not (node["level"] == "feature" or cross):
            continue
        marker = (
            "projection-"
            + cluster._digest([plan["site"], plan["project"], node["repository"], key])[:32]
        )
        rollup = [
            n["id"]
            for n in chain
            if n["level"] in _UPPER | {"feature", "delivery-brief"}
            and not (n["level"] == "delivery-brief" and n["id"] != key)
        ]
        traces = [
            n["path"] for n in nodes.values() if n["level"] in _INTERNAL and key in chains[n["id"]]
        ]
        content = "\n".join([
            f"{_START}{marker} -->",
            node["description"],
            f"Origin {node['repository']} {node['path']} @ {plan['revision']}",
            "Rollup " + " > ".join(rollup),
            "Trace " + ", ".join(sorted(traces)),
            _END,
        ])
        if len(content) > 30000:
            raise ValueError("projected description too large")
        rows.append({
            "id": key,
            "marker": marker,
            "rollup": rollup,
            "fields": {
                "project": {"key": plan["project"]},
                "issuetype": {"id": plan["issue_type"]},
                "summary": node["summary"],
                "description": content,
            },
        })
    for row in rows:
        fields = copy.deepcopy(row["fields"])
        fields["description"] = {
            "type": "doc",
            "version": 1,
            "content": [
                {"type": "paragraph", "content": [{"type": "text", "text": fields["description"]}]}
            ],
        }
        row["payload"] = {"fields": fields}
    if not rows:
        raise ValueError("no managed work in target repository")
    return {
        "digest": cluster._digest(plan),
        "items": rows,
        "plan_tier": "standard Epic carrier; upper rungs represented in description",
    }


def _plain(value: Any) -> str:
    """Read Jira's plain text or the text nodes of its document format."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if value.get("type") == "text":
            return str(value.get("text", ""))
        return "\n".join(_plain(child) for child in value.get("content", []))
    raise ValueError("invalid issue description")


def _identity(issue: dict, project: str) -> tuple[str, str]:
    """Validate an issue identity before using it as a target."""
    cluster._matches(
        issue.get("key"), re.compile(re.escape(project) + r"-[1-9][0-9]*"), "issue key"
    )
    cluster._matches(issue.get("id"), cluster._NUMBER, "issue id")
    if issue.get("fields", {}).get("project", {}).get("key") != project:
        raise ValueError("issue is outside target project")
    return issue["key"], issue["id"]


def _region(value: str, marker: str) -> str:
    """Extract exactly one region owned by this projection."""
    start = f"{_START}{marker} -->"
    if value.count(start) != 1 or value.count(_END) != 1:
        raise ValueError("projection region absent or ambiguous")
    a = value.index(start)
    b = value.index(_END, a) + len(_END)
    return value[a:b]


def _replace_document(value: Any, marker: str, expected: str, *, append: bool = False) -> Any:
    """Keep human-authored ADF blocks byte-equivalent while replacing the owned block."""
    if value is None and append:
        return expected
    if isinstance(value, str):
        return (
            value + "\n\n" + expected
            if append
            else value.replace(_region(value, marker), expected, 1)
        )
    if not isinstance(value, dict) or value.get("type") != "doc":
        raise ValueError("unsupported description format")
    document = copy.deepcopy(value)
    blocks = document.get("content")
    if not isinstance(blocks, list):
        raise ValueError("invalid description document")
    paragraph = {"type": "paragraph", "content": [{"type": "text", "text": expected}]}
    if append:
        blocks.append(paragraph)
    else:
        indices = [i for i, block in enumerate(blocks) if marker in _plain(block)]
        if len(indices) != 1 or _plain(blocks[indices[0]]) != _region(
            _plain(blocks[indices[0]]), marker
        ):
            raise ValueError("projected region shares a human-authored document block")
        blocks[indices[0]] = paragraph
    return document


async def apply(
    plan: dict,
    repository: Path,
    item: str,
    approved_digest: str,
    backend: Any,
    *,
    link_key: str | None = None,
    update: bool = False,
) -> dict:
    """Reserve before a create and require verified, locally bound identities on recovery."""
    view = preview(plan)
    if view["digest"] != approved_digest:
        raise ValueError("approved digest differs")
    row = next((row for row in view["items"] if row["id"] == item), None)
    if row is None:
        raise ValueError("unknown managed item")
    _, common = cluster.launch._worktree(repository)
    state_key = "working-view:" + row["marker"]
    board = await backend.search(plan["project"])
    if not isinstance(board, list) or len(board) > 100000:
        raise ValueError("incomplete board acquisition")
    matches = []
    collisions = []
    for issue in board:
        _identity(issue, plan["project"])
        description = _plain(issue.get("fields", {}).get("description", ""))
        if row["marker"] in description:
            matches.append(issue)
        elif issue.get("fields", {}).get("summary") == row["fields"]["summary"]:
            collisions.append(issue)
    if len(matches) > 1:
        raise ProjectionRefusal("duplicate_projection_claim", [issue["key"] for issue in matches])
    with cluster.launch._transaction(common, clustered=True) as store:
        prior = store.get(state_key)
        if prior is not None and prior["repository"] != plan["repository"]:
            raise ValueError("repository binding changed")
        if link_key:
            if prior is not None:
                raise ValueError("mapping already exists")
            linked = [issue for issue in board if issue["key"] == link_key]
            if len(linked) != 1:
                raise ValueError("link target unavailable")
            if matches and matches[0]["key"] != link_key:
                raise ValueError("competing projection claim")
            prior = {
                "repository": plan["repository"],
                "state": "linked",
                "key": link_key,
                "issue_id": linked[0]["id"],
                "region": None,
                "summary": None,
            }
            store[state_key] = prior
        if prior is None:
            if matches:
                raise ProjectionRefusal(
                    "unreserved_projection_claim", [issue["key"] for issue in matches]
                )
            if collisions:
                raise ProjectionRefusal(
                    "unlinked_counterpart", [issue["key"] for issue in collisions]
                )
            prior = {
                "repository": plan["repository"],
                "state": "pending",
                "digest": view["digest"],
                "fields": row["fields"],
            }
            store[state_key] = prior
            create = True
        else:
            create = False
    if create:
        try:
            created = await backend.create(plan["project"], row["payload"])
            key, identifier = _identity(created, plan["project"])
            observed = await backend.get(key)
            if observed.get("id") != identifier:
                raise ValueError("created identity differs on readback")
        except CreateNotSent:
            with cluster.launch._transaction(common, clustered=True) as store:
                if store.get(state_key) == prior:
                    del store[state_key]
            return {"action": "approval-required", "marker": row["marker"], "code": 2}
        except Exception:
            return {"action": "reconcile", "marker": row["marker"], "code": 2}
    elif prior["state"] == "pending":
        if prior["digest"] != view["digest"] or len(matches) != 1:
            return {"action": "reconcile", "marker": row["marker"], "code": 2}
        observed = matches[0]
        if observed.get("fields", {}).get("creator", {}).get("accountId") != plan["actor"]:
            raise ValueError("recovery creator differs")
    else:
        observed = await backend.get(prior["key"])
        if observed.get("id") != prior["issue_id"]:
            raise ValueError("mapped identity differs")
    key, identifier = _identity(observed, plan["project"])
    if create or prior["state"] == "pending":
        fields = observed["fields"]
        if (
            fields.get("summary") != row["fields"]["summary"]
            or fields.get("issuetype", {}).get("id") != plan["issue_type"]
            or _plain(fields.get("description", "")) != row["fields"]["description"]
        ):
            raise ValueError("created content differs on readback")
    current = _plain(observed.get("fields", {}).get("description", ""))
    expected = row["fields"]["description"]
    if prior["state"] == "linked" and row["marker"] not in current:
        proposed = _replace_document(
            observed["fields"]["description"], row["marker"], expected, append=True
        )
        safety.reject_sensitive(proposed)
        return {
            "action": "update-preview",
            "key": key,
            "fields": {"description": proposed},
            "prior_fields": {"description": observed["fields"]["description"]},
            "code": 0,
        }

    existing_region = _region(current, row["marker"])
    if not create and prior["state"] not in {"pending", "linked"}:
        if existing_region not in (prior["region"], prior.get("proposed_region")):
            raise ValueError("projection drift requires reconciliation")
        if prior.get("summary") is not None and observed["fields"].get("summary") not in (
            prior["summary"],
            prior.get("proposed_summary"),
        ):
            raise ValueError("projected summary drift requires reconciliation")
    if existing_region != expected or (
        prior.get("summary") is not None
        and observed["fields"].get("summary") != row["fields"]["summary"]
    ):
        if prior["state"] == "pending":
            raise ValueError("pending effect differs from approved content")
        fields = {
            "description": _replace_document(
                observed["fields"]["description"], row["marker"], expected
            )
        }
        if prior.get("summary") is not None:
            fields["summary"] = row["fields"]["summary"]
        with cluster.launch._transaction(common, clustered=True) as store:
            store[state_key]["proposed_region"] = expected
            store[state_key]["proposed_summary"] = row["fields"]["summary"]
        safety.reject_sensitive(fields)
        prior_fields = {name: observed["fields"].get(name) for name in fields}
        safety.reject_sensitive(prior_fields)
        return {
            "action": "update-preview",
            "key": key,
            "fields": fields,
            "prior_fields": prior_fields,
            "code": 0,
        }
    with cluster.launch._transaction(common, clustered=True) as store:
        record = store[state_key]
        record.update({
            "state": "verified",
            "key": key,
            "issue_id": identifier,
            "region": expected,
            "summary": (None if prior["state"] == "linked" else row["fields"]["summary"]),
        })
    return {"action": "verified", "key": key, "issue_id": identifier, "code": 0}


def main(argv: list[str] | None = None, *, plan: dict | None = None, backend: Any = None) -> int:
    """Read a bounded plan and invoke the configured Jira projection once."""
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            reconfigure = getattr(stream, "reconfigure", None)
            if reconfigure is not None:
                reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["export", "preview", "apply", "report-evidence"])
    parser.add_argument("--repository", type=Path)
    parser.add_argument("--item")
    parser.add_argument("--approved-digest")
    parser.add_argument("--link-key")
    parser.add_argument("--authority")
    parser.add_argument("--confirmation")
    parser.add_argument("--write-plan", type=Path)
    parser.add_argument("--write-digest")
    parser.add_argument("--source", action="append", default=[])
    parser.add_argument("--source-repository", type=Path, action="append", default=[])
    parser.add_argument("--site")
    parser.add_argument("--project")
    parser.add_argument("--issue-type")
    parser.add_argument("--actor")
    args = parser.parse_args(argv)
    try:
        if args.action in {"export", "report-evidence"}:
            if args.repository is None or not all((
                args.site,
                args.project,
                args.issue_type,
                args.actor,
            )):
                raise ValueError("export requires repository, site, project, issue type and actor")
            result = export_tree(
                args.repository,
                args.source,
                site=args.site,
                project=args.project,
                issue_type=args.issue_type,
                actor=args.actor,
                source_repositories=args.source_repository,
            )
            if args.action == "report-evidence":
                view = preview(result)
                _, common = cluster.launch._worktree(args.repository)
                items = {}
                with cluster.launch._transaction(common, clustered=True, read_only=True) as store:
                    for row in view["items"]:
                        record = store.get("working-view:" + row["marker"], {})
                        if record.get("state") != "verified":
                            continue
                        if (record.get("repository") != result["repository"]
                                or record["key"] in items):
                            raise ValueError("ambiguous verified mapping")
                        items[record["key"]] = {
                            "issue_id": record["issue_id"], "canonical_id": row["id"],
                            "disposition": "at-or-above", "intent_backed": True,
                        }
                result = {"scope": {"provider": "jira", "site": result["site"],
                                    "project": result["project"]}, "items": items}
            print(json.dumps(result, ensure_ascii=True))
            return 0
        if plan is None:
            raw = sys.stdin.buffer.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("input exceeds 1 MiB")
            plan = json.loads(raw)
        if args.action == "preview":
            result = preview(plan)
        else:
            if args.repository is None or not args.item or not args.approved_digest:
                raise ValueError("apply requires repository, item and approved digest")
            if backend is None:
                result = asyncio.run(_live(plan, args))
            else:
                result = asyncio.run(
                    apply(
                        plan,
                        args.repository,
                        args.item,
                        args.approved_digest,
                        backend,
                        link_key=args.link_key,
                    )
                )
        print(json.dumps(result, ensure_ascii=True))
        return result.get("code", 0)
    except ProjectionRefusal as exc:
        print(
            json.dumps({
                "action": "refused",
                "reason": exc.reason,
                "issues": exc.issues,
                "code": 2,
            })
        )
        return 2
    except Exception:
        print(json.dumps({"action": "refused", "code": 2}))
        return 2


def _git(root: Path, *arguments: str) -> str:
    """Read the selected Git checkout without invoking a shell."""
    result = subprocess.run(
        ["git", "-C", str(root), *arguments],
        env={key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    return result.stdout.strip()


def _canonical_node(content: str, path: str, origin: str) -> dict:
    """Derive identity and behavior from the selected artifact's structural fields."""

    def field(name: str) -> str | None:
        match = re.search(r"^[-*] \*\*" + re.escape(name) + r":\*\*\s*`?([^`\n]+)", content, re.M)
        return match[1].split("<!--", 1)[0].strip() if match else None

    slug = field("Slug")
    level = field("Level")
    is_brief = path.startswith("docs/product/briefs/")
    if not slug or (not is_brief and not level):
        raise ValueError("canonical artifact needs slug and level")
    identity = ("brief:" if is_brief else "intent:") + slug
    parent = field("Parent intent")
    if parent == "none":
        parent = None
    if parent:
        if ":" not in parent:
            raise ValueError("canonical parent needs a typed identity")
        kind, _, name = parent.partition(":")
        parent = ("brief:" if kind == "brief" else "intent:") + name
    heading = re.search(r"^# (.+)$", content, re.M)
    if not heading:
        raise ValueError("canonical artifact needs a title")
    title = re.sub(r"^(?:Intent|Brief):\s*", "", heading[1]).strip()
    wanted = {
        "Outcome",
        "Scope / Non-goals",
        "Non-Goals",
        "Boundary",
        "Constraints / Appetite",
        "Coordinator handoff",
    }
    sections = re.split(r"^## (.+)\n", content, flags=re.M)
    description = "\n\n".join(
        "## " + sections[i] + "\n" + sections[i + 1].strip()
        for i in range(1, len(sections) - 1, 2)
        if sections[i] in wanted
    )
    if not description:
        raise ValueError("canonical artifact has no outcome or scope")
    return {
        "id": identity,
        "level": "delivery-brief" if is_brief else level,
        "parent": parent,
        "repository": origin,
        "path": path,
        "summary": title,
        "description": description,
    }


def _origin(value: str) -> str:
    """Normalize common read/write Git URLs without retaining a credential or user name."""
    scp = re.fullmatch(r"git@([A-Za-z0-9.-]+):(.+)", value)
    if scp:
        value = "https://" + scp[1] + "/" + scp[2]
    parts = urlsplit(value)
    if parts.scheme == "ssh" and parts.username == "git" and parts.password is None:
        value = "https://" + str(parts.hostname) + parts.path
        parts = urlsplit(value)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
    ):
        raise ValueError("repository origin must identify an HTTPS or Git SSH repository")
    return value.rstrip("/").removesuffix(".git")


def export_tree(
    repository: Path,
    sources: list[str],
    *,
    site: str,
    project: str,
    issue_type: str,
    actor: str,
    source_repositories: list[Path] | None = None,
) -> dict:
    """Export canonical intent and brief records plus ancestors from one selected revision."""
    root, _ = cluster.launch._worktree(repository)
    revision = _git(root, "rev-parse", "HEAD")
    origin = _origin(_git(root, "remote", "get-url", "origin"))
    records: dict[str, list[tuple[str, str, str]]] = {}
    by_path: dict[str, list[str]] = {}
    revisions: dict[str, str] = {}
    for checkout in [root, *(source_repositories or [])]:
        checkout, _ = cluster.launch._worktree(checkout)
        source_revision = _git(checkout, "rev-parse", "HEAD")
        source_origin = _origin(_git(checkout, "remote", "get-url", "origin"))
        if source_origin in revisions and revisions[source_origin] != source_revision:
            raise ValueError("source repository has conflicting revisions")
        revisions[source_origin] = source_revision
        paths = _git(
            checkout,
            "ls-tree",
            "-r",
            "--name-only",
            source_revision,
            "--",
            "docs/product/intents",
            "docs/product/briefs",
        ).splitlines()
        for path in paths:
            if not path.endswith(".md"):
                continue
            content = _git(checkout, "show", f"{source_revision}:{path}")
            if len(content.encode()) > 1024 * 1024:
                raise ValueError("source artifact exceeds 1 MiB")
            if re.search(r"^[-*] \*\*Tombstone:", content, re.M):
                # Retired names record provenance and do not own a live identity.
                continue
            if not re.search(r"^[-*] \*\*Slug:", content, re.M):
                continue
            match = re.search(r"^[-*] \*\*Slug:\*\*\s*`?([^`\n]+)", content, re.M)
            if match is None:
                continue
            prefix = "brief:" if path.startswith("docs/product/briefs/") else "intent:"
            identity = prefix + match[1].strip()
            record = (content, path, source_origin)
            if record not in records.get(identity, []):
                records.setdefault(identity, []).append(record)
            by_path.setdefault(path, []).append(identity)
            by_path[source_origin + "#" + path] = [identity]
    selected = set()
    selected_nodes: dict[str, dict] = {}
    for path in sources:
        if path not in by_path or len(set(by_path[path])) != 1:
            raise ValueError("selected source is absent or ambiguous")
        identity = by_path[path][0]
        visited = set()
        while identity is not None:
            if identity in visited or identity not in records:
                raise ValueError("canonical parent is missing or cyclic")
            visited.add(identity)
            if len(records[identity]) != 1:
                raise ValueError("selected canonical identity is ambiguous")
            node = _canonical_node(*records[identity][0])
            selected.add(identity)
            selected_nodes[identity] = node
            identity = node["parent"]
    if not selected:
        raise ValueError("select an intent or brief")
    result = {
        "site": site,
        "project": project,
        "issue_type": issue_type,
        "repository": origin,
        "revision": revision,
        "actor": actor,
        "nodes": [selected_nodes[key] for key in sorted(selected)],
        "source_revisions": revisions,
    }
    preview(result)
    return result


def _ground_repository(
    plan: dict, repository: Path, source_repositories: list[Path] | None = None
) -> None:
    """Require the supplied tree to equal a fresh export from its exact canonical revision."""
    exported = export_tree(
        repository,
        [node["repository"] + "#" + node["path"] for node in plan["nodes"]],
        site=plan["site"],
        project=plan["project"],
        issue_type=plan["issue_type"],
        actor=plan["actor"],
        source_repositories=source_repositories,
    )
    normalized = {**plan, "nodes": sorted(plan["nodes"], key=lambda node: node["id"])}
    if exported != normalized:
        raise ValueError("projection differs from the selected canonical records")


async def _live(plan: dict, args: argparse.Namespace) -> dict:
    """Compose token credentials, the installed Jira client and shared confirmation gate."""
    _ground_repository(plan, args.repository, args.source_repository)
    publish = _load("atlassian_projection_publish", Path(__file__).with_name("publish.py"))
    jira = publish.jira
    if jira._select_auth_path()[0] != "token":
        raise ValueError("token authentication required")
    async with jira.JiraClient(jira.load_credentials(), verify_tls=True) as client:
        if client.base_url != plan["site"] or await client.cluster_actor() != plan["actor"]:
            raise ValueError("origin or acting account differs")
        transport = JiraProjection(client, jira, args, plan)
        if args.write_plan:
            if not args.write_digest:
                raise ValueError("update requires the approved write digest")
            candidate = await apply(
                plan, args.repository, args.item, args.approved_digest, transport
            )
            if candidate["action"] != "update-preview":
                raise ValueError("no projected update is pending")
            expected = jira._adf_wrap_fields({"fields": candidate["fields"]})["fields"]
            saved = jira.pw.load_plan(args.write_plan, base_url=client.base_url)
            if (
                saved.target != candidate["key"]
                or {name: field.proposed for name, field in saved.fields.items()} != expected
            ):
                raise ValueError("write plan differs from selected projection update")
            if set(saved.fields) - {"summary", "description"}:
                raise ValueError("update names a protected field")
            selected = argparse.Namespace(
                issue_key=saved.target,
                plan=args.write_plan,
                approved_digest=args.write_digest,
                allow_lossy=False,
            )
            with contextlib.redirect_stdout(sys.stderr):
                code = await jira._cmd_update_issue(client, selected)
            if code:
                raise ValueError("guarded update was not verified")
        result = await apply(
            plan,
            args.repository,
            args.item,
            args.approved_digest,
            transport,
            link_key=args.link_key,
        )
        if result["action"] == "update-preview":
            fields = jira._adf_wrap_fields({"fields": result["fields"]})["fields"]
            current = await jira._read_fields(client, result["key"], list(fields))
            safety.reject_sensitive(current)
            if current != result["prior_fields"]:
                raise ValueError("issue changed while constructing the write preview")
            update_plan = jira.pw.build_plan(
                target=result["key"],
                flavor=client.flavor,
                base_url=client.base_url,
                method="PUT",
                notify=True,
                fields={
                    name: {"current": current[name], "proposed": value, "disposition": "replace"}
                    for name, value in fields.items()
                },
            )
            result["write_plan"] = str(jira.pw.write_plan_file(update_plan))
            result["write_digest"] = update_plan.digest
            result["preview"] = jira.pw.render_preview(update_plan)
        return result


class JiraProjection:
    """Adapter for bounded Jira reads and shared authorized creates."""

    def __init__(self, client: Any, jira: Any, args: argparse.Namespace, plan: dict) -> None:
        self.client, self.jira, self.args, self.plan = client, jira, args, plan

    async def search(self, project: str) -> list[dict]:
        """Acquire all pages in the approved project before deciding whether to create."""
        rows = []
        async for issue in self.client.iter_search(
            f'project = "{project}"', fields="project,issuetype,summary,description,creator"
        ):
            rows.append(issue)
            if len(rows) > 100000:
                raise ValueError("project exceeds bounded acquisition")
        return rows

    async def get(self, key: str) -> dict:
        """Read exact identity and content for create verification."""
        return await self.client.get_issue(
            key, fields="project,issuetype,summary,description,creator"
        )

    async def create(self, target: str, payload: dict) -> dict:
        """Distinguish a rejected preflight from a dispatched effect with unknown result."""
        try:
            return await self._dispatch_create(target, payload)
        except CreateUnknown:
            raise
        except Exception:
            raise CreateNotSent("create preflight refused") from None

    async def _dispatch_create(self, target: str, payload: dict) -> dict:
        """Dispatch the exact approved fields through the shared core receipt gate."""
        if not self.args.authority or not self.args.confirmation:
            raise ValueError("create requires authority ledger and fresh confirmation")
        root, _ = cluster.launch._worktree(self.args.repository)
        refresh_path = safety.trusted_core_runtime(root)
        refresh = _load("atlassian_projection_refresh", refresh_path)
        root, _ = cluster.launch._worktree(self.args.repository)
        authority = refresh._confined_existing_file(root, self.args.authority)
        policy_path = refresh._policy_file(root)
        policy_raw = policy_path.read_bytes()
        store = refresh.RemoteReceiptStore.open(
            repository_root=root,
            artifact_path=self.args.authority,
            expected_artifact_digest=refresh.digest_bytes(authority.read_bytes()),
            expected_policy_digest=refresh.digest_bytes(policy_raw),
        )
        policy = refresh.parse_refresh_authorization_policy(policy_raw.decode())
        binding = refresh.ConfirmationBinding(
            self.args.authority,
            self.plan["revision"],
            "jira-default",
            "1.0",
            self.plan["site"],
            "create",
            target,
            refresh.canonical_payload_digest(payload),
        )
        confirmation_file = refresh._confined_existing_file(root, self.args.confirmation)
        data = json.loads(confirmation_file.read_text())
        supplied = refresh.ConfirmationBinding(**data["binding"])
        approver = refresh.ApproverEvidence(**data["approver"])
        confirmation = refresh.RemoteConfirmation.issue(
            confirmation_id=data["confirmation_id"],
            binding=supplied,
            approver=approver,
            confirmed_at=datetime.fromisoformat(data["confirmed_at"].replace("Z", "+00:00")),
        )
        registry = refresh.RefreshProcessorRegistry()

        async def send(project: str, body: dict, receipt: Any) -> dict:
            """Create once and verify the returned issue before declaring success."""
            return await self.client.create_projection_issue(project, body, guarded_write=receipt)

        profile = _profile()
        registry.register(
            refresh.ProcessorRegistration(
                name="jira-working-view",
                profile_id="jira-default",
                profile_version="1.0",
                capabilities=frozenset(profile["capabilities"]),
                create=send,
            )
        )
        try:
            return await refresh.dispatch_remote_create(
                registry, binding, payload, confirmation, policy, store, datetime.now(UTC)
            )
        except refresh.RefreshRefusal as exc:
            if str(exc) != "remote_effect_unknown":
                raise CreateNotSent("confirmation refused before dispatch") from None
            raise CreateUnknown("remote create requires reconciliation") from None


if __name__ == "__main__":
    floor = Path("~/.agentbundle/lib").expanduser()
    if floor.is_dir():
        sys.path.append(str(floor))
    raise SystemExit(main())
