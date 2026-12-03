"""Connect the installed cluster admission helper to the authenticated Jira client."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import importlib.util
import json
import re
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


def _jira_cli() -> Any:
    """Load the fixed sibling Jira CLI with its relative imports isolated."""
    path = Path(__file__).resolve().parents[2] / "jira" / "scripts" / "jira.py"
    if path.resolve(strict=True) != path:
        raise ValueError("expected installed Jira skill")
    name = "atlassian_delivery_jira_cli"
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[str(path.parent)]
    )
    if spec is None or spec.loader is None:
        raise ValueError("Jira client unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


jira = _jira_cli()
JiraClient = jira.JiraClient
JiraError = jira.JiraError

_MAX_PLAN_BYTES = 1024 * 1024


def _admission() -> Callable[..., dict]:
    """Load only the fixed companion helper bundled beside this installed skill."""
    path = Path(__file__).resolve().with_name("cluster.py")
    if path.resolve(strict=True) != path:
        raise ValueError("cluster admission must use the installed skill directory")
    spec = importlib.util.spec_from_file_location("atlassian_jira_delivery_cluster", path)
    if spec is None or spec.loader is None:
        raise ValueError("cluster admission unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.process


def _read_plan() -> dict:
    """Read a bounded UTF-8 plan from stdin before touching Jira."""
    payload = sys.stdin.buffer.read(_MAX_PLAN_BYTES + 1)
    if len(payload) > _MAX_PLAN_BYTES:
        raise ValueError("cluster plan too large")
    return json.loads(payload.decode("utf-8"))


async def run_cluster_ticket(
    client: JiraClient,
    args: argparse.Namespace,
    writer: Any,
    *,
    plan: dict | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    """Reserve one approved item, create once and verify it, or recover it read-only."""
    def refuse(code: str, recovery: str) -> int:
        """Emit only locally defined instructions, never upstream errors or identities."""
        print(f"{code}: {recovery}", file=sys.stderr)
        return 2

    failure = ("helper_unavailable", "check the installed cluster admission helper")
    try:
        process = _admission()
        failure = ("invalid_plan", "correct the plan and preview it again")
        plan = _read_plan() if plan is None else plan
        preview = process("preview", plan, now=clock())
        if preview["digest"] != args.approved_digest:
            return refuse("approval_mismatch", "preview this plan and approve its current digest")
        site = urlsplit(client.base_url)
        if (
            plan["site"] != client.base_url
            or site.scheme != "https"
            or not site.hostname
            or site.username is not None
            or site.password is not None
            or site.path
            or site.query
            or site.fragment
        ):
            return refuse("origin_mismatch", "verify the configured HTTPS site and approved plan")
        failure = ("account_unverified", "check the token connection and its account permissions")
        if await client.cluster_actor() != plan["actor"]:
            return refuse("account_mismatch", "select the approved Jira account and retry")
        project_key = re.compile(re.escape(plan["project"]) + r"-[1-9][0-9]{0,19}")
        key = getattr(args, "reconcile_key", None)
        if key is not None and not project_key.fullmatch(key):
            return refuse("invalid_issue_key", "select an issue key within the approved project")
        binding = {
            "repository": Path(args.repository),
            "approved_digest": args.approved_digest,
            "ticket": args.item,
        }
        failure = ("claim_refused", "verify the repository, batch and ticket with cluster status")
        claim = process("recover" if key else "claim", plan, **binding, now=clock())
        if claim["action"] == "verified" or (claim["action"] == "reconcile" and not key):
            writer.emit_single(claim)
            return 0 if claim["action"] == "verified" else 2
    except (OSError, KeyError, TypeError, ValueError, JiraError) as exc:
        if getattr(exc, "code", None) == "claim_busy":
            return refuse("claim_busy", "retry the same approved batch and ticket")
        return refuse(*failure)

    # Beyond the claim, every error is an uncertain effect. Keep the reservation.
    # A subsequent call without an independently located key must never issue a POST.
    try:
        recovering = key is not None
        created_id = None
        if claim["action"] == "create" and key is None:
            created = await client.create_cluster_issue(claim["fields"])
            key, created_id = created.get("key"), created.get("id")
            if not isinstance(created_id, str) or not re.fullmatch(
                r"[1-9][0-9]{0,31}", created_id
            ):
                raise ValueError("missing created issue identity")
        elif claim["action"] != "reconcile" or key is None:
            raise ValueError("unknown cluster decision")
        if not isinstance(key, str) or not project_key.fullmatch(key):
            raise ValueError("unknown issue key")
        issue = await client.get_cluster_issue(key)
        if issue.get("key") != key or (created_id is not None and issue.get("id") != created_id):
            raise ValueError("issue readback identity changed")
        if (
            recovering
            and issue.get("fields", {}).get("creator", {}).get("accountId") != plan["actor"]
        ):
            raise ValueError("the recovered issue was created by another account")
        receipt = process("verify", plan, issue=issue, **binding, now=clock())
    except (OSError, KeyError, TypeError, ValueError, AttributeError, JiraError):
        writer.emit_single({"action": "reconcile", "ticket": args.item, "marker": claim["marker"]})
        return 2
    writer.emit_single(receipt)
    return 0


def main(argv: list[str] | None = None) -> int:
    """Publish one approved ticket using the installed Jira token connection."""
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8")
    args = list(sys.argv[1:] if argv is None else argv)
    jira._reject_token_on_cli(args)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--approved-digest", required=True)
    parser.add_argument("--item", required=True)
    parser.add_argument("--reconcile-key")
    selection = parser.parse_args(args)

    async def publish() -> int:
        """Use the broker and TLS defaults shared with the Jira CLI."""
        if jira._select_auth_path()[0] != "token":
            print("cluster publication requires token authentication", file=sys.stderr)
            return 2
        async with jira.JiraClient(jira.load_credentials(), verify_tls=True) as client:
            return await run_cluster_ticket(client, selection, jira.OutputWriter("json", None))

    try:
        return asyncio.run(publish())
    except Exception:
        print("check the Jira credentials and configuration", file=sys.stderr)
        return 2


if __name__ == "__main__":
    floor = Path("~/.agentbundle/lib").expanduser()
    if floor.is_dir():
        sys.path.append(str(floor))
    raise SystemExit(main())
