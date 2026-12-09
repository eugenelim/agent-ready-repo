"""Preview and record a bounded Jira Cloud backlog derived from completed design work."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

# Installed skills are standalone directories, including when a sibling imports this module.
_spec = importlib.util.spec_from_file_location(
    "atlassian_jira_delivery_launch", Path(__file__).with_name("launch.py")
)
assert _spec is not None and _spec.loader is not None
launch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(launch)
_MAX_INPUT = 1024 * 1024
_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}")
_ACCOUNT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9:._-]{0,127}")
_PROJECT = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_SITE = re.compile(r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}")
_NUMBER = re.compile(r"[1-9][0-9]{0,31}")


def _fields(value: object, keys: str) -> dict:
    """Require exactly the named fields."""
    if not isinstance(value, dict) or set(value) != set(keys.split()):
        raise ValueError("unexpected or missing input fields")
    return value


def _matches(value: object, pattern: re.Pattern, field: str) -> None:
    """Check a bounded identifier using its complete grammar."""
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"invalid {field}")


def _text(value: object, limit: int, multiline: bool = False) -> None:
    """Allow reviewable text, including paragraph breaks in descriptions."""
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("invalid text length")
    if not (value.replace("\n", " ") if multiline else value).isprintable():
        raise ValueError("unsupported control character")


def _time(value: str) -> datetime:
    """Read an explicit, timezone-aware observation time."""
    _text(value, 48)
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("timestamp needs a timezone")
    return parsed.astimezone(UTC)


def _digest(value: object) -> str:
    """Compute the canonical JSON fingerprint used in preview and execution."""
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def preview(plan: dict) -> dict:
    """Validate the whole selection, resolve cluster assignments, and build exact create bodies."""
    _fields(
        plan, "batch research design handoff_at site project issue_type actor clusters tickets"
    )
    if not isinstance(plan["batch"], str) or str(UUID(plan["batch"])) != plan["batch"]:
        raise ValueError("expected a canonical batch UUID")
    _matches(plan["site"], _SITE, "Jira HTTPS origin")
    _matches(plan["project"], _PROJECT, "project")
    _matches(plan["issue_type"], _NUMBER, "issue type")
    _matches(plan["actor"], _ACCOUNT, "acting account ID")
    for ref in (plan["research"], plan["design"]):
        _text(ref, 500)
    _time(plan["handoff_at"])
    clusters = plan["clusters"]
    if not isinstance(clusters, dict) or not 1 <= len(clusters) <= 64:
        raise ValueError("expected 1 to 64 clusters")
    for cluster, person in clusters.items():
        _matches(cluster, _ID, "cluster")
        _matches(person, _ACCOUNT, "assignee account ID")
    if not isinstance(plan["tickets"], list) or not 1 <= len(plan["tickets"]) <= 250:
        raise ValueError("expected 1 to 250 tickets")
    if len(json.dumps(plan, ensure_ascii=False).encode()) > _MAX_INPUT:
        raise ValueError("plan exceeds 1 MiB")
    rows = {}
    for ticket in plan["tickets"]:
        _fields(ticket, "id cluster summary description")
        key, cluster = ticket["id"], ticket["cluster"]
        _matches(key, _ID, "ticket ID")
        _matches(cluster, _ID, "cluster")
        if key in rows or cluster not in clusters:
            raise ValueError("duplicate ticket ID or unknown cluster")
        _text(ticket["summary"], 255)
        _text(ticket["description"], 16000, multiline=True)
        marker = "delivery-" + _digest([plan["site"], plan["project"], plan["batch"], key])[:32]
        fields = {
            "project": {"key": plan["project"]},
            "issuetype": {"id": plan["issue_type"]},
            "assignee": {"accountId": clusters[cluster]},
            "summary": ticket["summary"],
            "description": ticket["description"],
            "labels": [marker],
        }
        rows[key] = {
            "id": key,
            "cluster": cluster,
            "marker": marker,
            "fields": fields,
            "body_digest": _digest({"fields": fields}),
        }
    return {
        "digest": _digest(plan),
        "site": plan["site"],
        "actor": plan["actor"],
        "batch": plan["batch"],
        "research": plan["research"],
        "design": plan["design"],
        "handoff_at": plan["handoff_at"],
        "tickets": list(rows.values()),
    }


def _verify(issue: dict, row: dict) -> tuple[str, str]:
    """Require stable issue identity, expected project, owner, type, content and marker."""
    expected = row["fields"]
    if not isinstance(issue, dict) or not isinstance(issue.get("fields"), dict):
        raise ValueError("issue readback unavailable")
    _matches(issue.get("id"), _NUMBER, "Jira issue ID")
    _matches(
        issue.get("key"),
        re.compile(re.escape(expected["project"]["key"]) + r"-[1-9][0-9]*"),
        "issue key",
    )
    fields = issue["fields"]
    for field, identity in (("project", "key"), ("issuetype", "id"), ("assignee", "accountId")):
        if (
            not isinstance(fields.get(field), dict)
            or fields[field].get(identity) != expected[field][identity]
        ):
            raise ValueError(f"readback mismatch: {field}")
    text = expected["description"]
    adf = {
        "version": 1,
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}],
    }
    if (
        fields.get("description") not in (text, adf)
        or fields.get("summary") != expected["summary"]
        or not isinstance(fields.get("labels"), list)
        or row["marker"] not in fields["labels"]
    ):
        raise ValueError("readback mismatch: content or correlation label")
    return issue["id"], issue["key"]


def process(
    action: str,
    plan: dict,
    repository: Path | None = None,
    approved_digest: str | None = None,
    ticket: str | None = None,
    issue: dict | None = None,
    now: datetime | None = None,
) -> dict:
    """Claim once, record readback, or measure a selected handoff from durable receipts."""
    view = preview(plan)
    if action == "preview":
        return view
    if action not in {"claim", "recover", "verify", "status"} or repository is None:
        raise ValueError("expected a repository and a known action")
    if action != "status" and approved_digest != view["digest"]:
        raise ValueError("approved plan digest does not match")
    _, common = launch._worktree(Path(repository))
    observed = now if now is not None else datetime.now(UTC)
    start = _time(plan["handoff_at"])
    if observed.tzinfo is None or observed < start:
        raise ValueError("handoff must precede observation")
    with launch._transaction(common, clustered=True) as batches:
        batch = batches.get(plan["batch"])
        if batch is not None and batch["digest"] != view["digest"]:
            raise ValueError("batch already bound to a different plan")
        records = {} if batch is None else batch["tickets"]
        if action == "status":
            times = [
                _time(record["verified_at"])
                for record in records.values()
                if "verified_at" in record
            ]
            return {
                "tickets": [
                    {"id": row["id"], **records.get(row["id"], {"state": "unstarted"})}
                    for row in view["tickets"]
                ],
                "first_verified_ms": int((min(times) - start).total_seconds() * 1000)
                if times
                else None,
                "fully_assigned_ms": (
                    int((max(times) - start).total_seconds() * 1000)
                    if len(times) == len(view["tickets"])
                    else None
                ),
            }
        row = next((item for item in view["tickets"] if item["id"] == ticket), None)
        if row is None:
            raise ValueError("unknown ticket ID")
        record = records.get(ticket)
        result = {**row, "site": plan["site"], "actor": plan["actor"]}
        if action in {"claim", "recover"}:
            if record is None:
                if action == "recover":
                    raise ValueError("no local create claim to reconcile")
                records[ticket] = {"state": "pending"}
                batches[plan["batch"]] = {"digest": view["digest"], "tickets": records}
                return {**result, "action": "create"}
            if record["state"] == "pending":
                return {**result, "action": "reconcile"}
            return {**result, **record, "action": "verified"}
        if record is None or issue is None:
            raise ValueError("verification requires an existing claim and Jira readback")
        issue_id, key = _verify(issue, row)
        if record.get("issue_id", issue_id) != issue_id:
            raise ValueError("different issue already bound to this ticket")
        if any(k != ticket and r.get("issue_id") == issue_id for k, r in records.items()):
            raise ValueError("issue already bound to another ticket")
        record.update(state="verified", issue_id=issue_id, key=key)
        record.setdefault("verified_at", observed.isoformat())
        return {**result, **record, "action": "verified"}


def main() -> int:
    """Read a bounded JSON plan from standard input; write the decision as JSON."""
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preview", "claim", "recover", "verify", "status"))
    parser.add_argument("--repository", type=Path)
    parser.add_argument("--approved-digest")
    parser.add_argument("--ticket")
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(_MAX_INPUT + 1)
        if len(raw) > _MAX_INPUT:
            raise ValueError("input exceeds 1 MiB")
        data = json.loads(raw)
        if args.action == "verify":
            _fields(data, "plan issue")
        result = process(
            args.action,
            data["plan"] if args.action == "verify" else data,
            args.repository,
            args.approved_digest,
            args.ticket,
            data.get("issue") if args.action == "verify" else None,
        )
        print(json.dumps(result))
        return 0
    except (ValueError, TypeError, KeyError, RecursionError, OSError, TimeoutError) as exc:
        print(f"cluster: refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
