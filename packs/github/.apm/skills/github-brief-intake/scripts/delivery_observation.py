"""Read GitHub Issues and an optional Project into delivery observations."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_BYTES = 16 * 1024 * 1024


class ObservationError(ValueError):
    """Safe diagnostic selected by the provider adapter."""


def read_json(path: Path) -> dict[str, Any]:
    """Read a bounded regular local configuration or snapshot."""
    from file_safety import read_confined_regular_file

    path = path.absolute()
    value = json.loads(read_confined_regular_file(Path(path.anchor), path, max_bytes=MAX_BYTES))
    if not isinstance(value, dict):
        raise ObservationError("report input must be an object")
    return value


def normalize(
    snapshot: dict[str, Any],
    *,
    provenance: dict[str, Any] | None = None,
    fields: dict[str, str] | None = None,
    native_scope: bool = False,
    repository_fallback: bool = False,
) -> list[dict[str, Any]]:
    """Map observed issue facts without deriving feature completion from a PR."""
    repository = snapshot["repository"]
    if not isinstance(repository, str) or not re.fullmatch(
        r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository
    ):
        raise ObservationError("invalid repository scope")
    if not isinstance(snapshot.get("issues"), list):
        raise ObservationError("invalid issue collection")
    scope = {"provider": "github", "repository": repository}
    if provenance and provenance.get("scope") != scope:
        raise ObservationError("provenance scope differs")
    origins = (provenance or {}).get("items", {})
    fields = fields or {}
    project_items = snapshot.get("project_items", [])
    issues = snapshot["issues"]
    rows = []
    for issue in issues:
        if not isinstance(issue, dict):
            raise ObservationError("invalid issue observation")
        if "pull_request" in issue:
            continue
        number = issue["number"]
        if type(number) is not int or number < 1:
            raise ObservationError("invalid issue number")
        if issue.get("repository_url") not in {None, f"https://api.github.com/repos/{repository}"}:
            raise ObservationError("issue belongs to another repository")
        identity = f"github:{repository}#{number}"
        origin = origins.get(identity, {})
        if origin.get("issue_id") and origin["issue_id"] != issue.get("node_id"):
            raise ObservationError("immutable issue identity differs")
        projected = "<!-- working-view:" in str(issue.get("body", ""))
        disposition = origin.get(
            "disposition", "native" if native_scope and not projected else "unresolved"
        )
        if disposition not in {"native", "at-or-above", "below", "unresolved"}:
            raise ObservationError("invalid projection disposition")
        memberships = [
            item
            for item in project_items
            if isinstance(item.get("content"), dict)
            and item["content"].get("id") == issue.get("node_id")
        ]
        if snapshot.get("project_id") and not memberships:
            unavailable = "Project fields unavailable" in snapshot.get("coverage_gaps", [])
            if not (repository_fallback and unavailable):
                continue
        gaps = list(snapshot.get("coverage_gaps", []))
        if any(not isinstance(item.get("content"), dict) for item in project_items):
            gaps.append("Some selected Project items are inaccessible")
        values: dict[str, str] = {}
        conflicts: set[str] = set()
        for member in memberships:
            for value in (member.get("fieldValues") or {}).get("nodes", []):
                if not isinstance(value, dict) or not isinstance(value.get("field"), dict):
                    gaps.append("Some Project fields are inaccessible")
                    continue
                name = value.get("field", {}).get("name")
                if name:
                    observed = value.get("name") or value.get("text") or value.get("date")
                    if name in conflicts:
                        continue
                    if name in values and values[name] != observed:
                        conflicts.add(name)
                        gaps.append(f"Conflicting Project field {name}")
                        values.pop(name, None)
                    elif isinstance(observed, str):
                        values[name] = observed
        closed = issue.get("state") == "closed"
        completed = closed and issue.get("state_reason") == "completed"
        labels = issue.get("labels")
        if labels is not None and (
            not isinstance(labels, list)
            or any(not isinstance(label, (str, dict)) for label in labels)
        ):
            raise ObservationError("invalid label evidence")
        names = {x if isinstance(x, str) else x.get("name") for x in labels or []}
        blocked = issue.get("blocked")
        if blocked is not None and not isinstance(blocked, bool):
            raise ObservationError("invalid blocker evidence")
        kind = (issue.get("type") or {}).get("name", "").casefold()
        story_label = fields.get("story_label")
        item_kind = (
            "story"
            if kind == "story" or (story_label and story_label in names)
            else ("feature" if kind in {"epic", "feature"} else "other" if kind else "unknown")
        )
        started = values.get(fields.get("started_at", "Started at")) or issue.get("started_at")
        if started:
            try:
                if datetime.fromisoformat(started.replace("Z", "+00:00")).utcoffset() is None:
                    raise ObservationError("date-only start")
            except (ValueError, AttributeError):
                gaps.append("Start date lacks an offset-aware time")
                started = None
        row = {
            "id": identity,
            "canonical_id": origin.get("canonical_id"),
            "item_kind": item_kind,
            "state": "done" if completed else "unknown" if closed else "open",
            "assignees": [a["login"] for a in issue["assignees"]]
            if isinstance(issue.get("assignees"), list)
            else None,
            "blocked": blocked,
            "blocker_ids": issue.get("blocker_ids", []),
            "created_at": issue.get("created_at"),
            "started_at": started,
            "completed_at": issue.get("first_completed_at")
            or (issue.get("closed_at") if completed else None),
            "disposition": disposition,
            "intent_backed": origin.get("intent_backed"),
            "ai_assisted": ("ai-assisted" in names) if isinstance(labels, list) else None,
            "board_status": values.get(fields.get("status", "Status")),
            "reported_waiting": issue.get("reported_waiting"),
            "evidence_at": issue.get("evidence_at"),
            "blocker_evidence_at": snapshot.get("acquired_at") if blocked is not None else None,
            "coverage_gaps": gaps,
        }
        for grouping in ("value_team", "team", "epic"):
            row[grouping] = values.get(fields.get(grouping, grouping))
        rows.append(row)
    return rows


def acquire(
    repository: str,
    project_id: str | None = None,
    *,
    repository_fallback: bool = False,
    fields: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Acquire fixed-host read-only responses with bounded pipes and pagination."""
    import intake_adapter

    fields = fields or {}
    profile = intake_adapter.load_profile()
    intake_adapter.validate_configured_target("github.com", repository, profile)

    request_count = 0
    deadline = time.monotonic() + 180
    total_bytes = 0

    def budget() -> None:
        nonlocal request_count
        request_count += 1
        if request_count > 200 or time.monotonic() >= deadline:
            raise ObservationError("GitHub report acquisition budget exceeded")

    def get(path: str, *, optional: bool = False) -> Any:
        nonlocal total_bytes
        budget()
        command = [
            "gh",
            "api",
            "--hostname",
            "github.com",
            "--method",
            "GET",
            path,
            "--paginate",
            "--slurp",
        ]
        try:
            result = intake_adapter._run_gh_bounded(
                command,
                timeout=min(60, max(0.01, deadline - time.monotonic())),
                max_bytes=MAX_BYTES,
            )
        except subprocess.CalledProcessError as exc:
            detail = str(exc.stderr or "")
            permission_gap = any(code in detail for code in ("HTTP 403", "HTTP 404", "HTTP 410"))
            if optional and permission_gap:
                return None
            raise ObservationError("GitHub issue acquisition failed") from None
        if result.returncode and optional:
            return None
        if result.returncode:
            raise ObservationError("GitHub issue acquisition failed")
        total_bytes += len(result.stdout.encode())
        if total_bytes > MAX_BYTES:
            raise ObservationError("GitHub report byte budget exceeded")
        pages = json.loads(result.stdout)
        return [item for page in pages for item in page]

    result = {
        "repository": repository,
        "issues": get(f"repos/{repository}/issues?state=all&per_page=100"),
        "acquired_at": datetime.now(UTC).isoformat(),
        "coverage_gaps": [],
    }
    if project_id:
        if not re.fullmatch(r"PVT_[A-Za-z0-9_]+", project_id):
            raise ObservationError("invalid Project identity")
        # This operation reads a caller-selected immutable node, never an issue-supplied target.
        query = """query($id:ID!,$cursor:String){
          node(id:$id){... on ProjectV2{
            id items(first:100,after:$cursor){
              nodes{
                id content{... on Issue{id}}
                fieldValues(first:100){
                  nodes{
                    ... on ProjectV2ItemFieldSingleSelectValue{
                      name field{... on ProjectV2SingleSelectField{name}}
                    }
                    ... on ProjectV2ItemFieldTextValue{
                      text field{... on ProjectV2Field{name}}
                    }
                    ... on ProjectV2ItemFieldDateValue{
                      date field{... on ProjectV2Field{name}}
                    }
                  }
                  pageInfo{hasNextPage}
                }
              }
              pageInfo{hasNextPage endCursor}
            }
          }}
        }"""
        cursor = None
        items = []
        while True:
            payload = {"query": query, "variables": {"id": project_id, "cursor": cursor}}
            budget()
            try:
                response = intake_adapter._run_gh_bounded(
                    [
                        "gh",
                        "api",
                        "--hostname",
                        "github.com",
                        "--method",
                        "POST",
                        "graphql",
                        "--input",
                        "-",
                    ],
                    input=json.dumps(payload).encode(),
                    timeout=min(60, max(0.01, deadline - time.monotonic())),
                    max_bytes=MAX_BYTES,
                )
                total_bytes += len(response.stdout.encode())
                if total_bytes > MAX_BYTES:
                    raise ObservationError("GitHub report byte budget exceeded")
                document = json.loads(response.stdout)
            except subprocess.CalledProcessError as exc:
                if not any(code in str(exc.stderr or "") for code in ("HTTP 403", "HTTP 404")):
                    raise ObservationError("GitHub Project acquisition failed") from None
                document = {}
            node = document.get("data", {}).get("node")
            if document.get("errors") and node and node.get("id") == project_id:
                result["coverage_gaps"].append("Partial Project field access")
            if not node or node.get("id") != project_id or not node.get("items"):
                result["coverage_gaps"].append("Project fields unavailable")
                break
            page = node["items"]
            if any(
                (item.get("fieldValues") or {}).get("pageInfo", {}).get("hasNextPage")
                for item in page["nodes"]
            ):
                result["coverage_gaps"].append("Project field coverage truncated")
            items.extend(page["nodes"])
            if len(items) > 10000:
                raise ObservationError("Project item budget exceeded")
            info = page["pageInfo"]
            if not info["hasNextPage"]:
                break
            if not info["endCursor"] or info["endCursor"] == cursor:
                raise ObservationError("Project pagination did not advance")
            cursor = info["endCursor"]
        result.update(project_id=project_id, project_items=items)
    if len(result["issues"]) > 10000:
        raise ObservationError("GitHub issue budget exceeded")
    if project_id:
        selected = {
            item.get("content", {}).get("id")
            for item in result.get("project_items", [])
            if isinstance(item.get("content"), dict)
        }
        if not (repository_fallback and "Project fields unavailable" in result["coverage_gaps"]):
            result["issues"] = [
                issue for issue in result["issues"] if issue.get("node_id") in selected
            ]
    for issue in result["issues"]:
        if "pull_request" in issue:
            continue
        number = issue["number"]
        if type(number) is not int or number < 1:
            raise ObservationError("invalid acquired issue number")
        blockers = get(
            f"repos/{repository}/issues/{number}/dependencies/blocked_by?per_page=100",
            optional=True,
        )
        if blockers is not None:
            issue["blocker_ids"] = [
                b["html_url"]
                for b in blockers
                if b.get("state") == "open" and isinstance(b.get("html_url"), str)
            ]
            issue["blocked"] = (
                True
                if any(item.get("state") == "open" for item in blockers)
                else False
                if all(
                    item.get("state") == "closed" and item.get("state_reason") == "completed"
                    for item in blockers
                )
                else None
            )
        else:
            result["coverage_gaps"].append(f"Blocker access unavailable for issue {number}")
        comments = get(f"repos/{repository}/issues/{number}/comments?per_page=100", optional=True)
        if comments is not None:
            notes = [
                comment
                for comment in comments
                if isinstance(comment.get("body"), str)
                and comment["body"].startswith("Reported waiting: ")
            ]
            if notes:
                latest = max(notes, key=lambda comment: comment.get("updated_at", ""))
                reporter = latest.get("user", {}).get("login", "unknown reporter")
                issue["reported_waiting"] = f"{reporter} reported: " + latest["body"][18:][:2048]
                issue["evidence_at"] = latest.get("updated_at")
                issue["waiting_reporter"] = latest.get("user", {}).get("login")
        else:
            result["coverage_gaps"].append(f"Progress notes unavailable for issue {number}")
        timeline = get(f"repos/{repository}/issues/{number}/timeline?per_page=100", optional=True)
        if timeline is None:
            issue["closed_at"] = None
            result["coverage_gaps"].append(f"Completion history unavailable for issue {number}")
        else:
            commitment = fields.get("commitment_label")
            starts = [
                event.get("created_at")
                for event in timeline
                if event.get("event") == "labeled"
                and commitment
                and (event.get("label") or {}).get("name") == commitment
                and isinstance(event.get("created_at"), str)
            ]
            if starts:
                issue["started_at"] = min(starts)
            closures = [event for event in timeline if event.get("event") == "closed"]
            if (
                len(closures) == 1
                and issue.get("state_reason") == "completed"
                and not any(event.get("event") == "reopened" for event in timeline)
            ):
                issue["first_completed_at"] = closures[0].get("created_at")
                issue["closed_at"] = None
            else:
                issue["closed_at"] = None
                if issue.get("state") == "closed":
                    result["coverage_gaps"].append(
                        f"First accepted completion unresolved for issue {number}"
                    )
    result["acquired_at"] = datetime.now(UTC).isoformat()
    return result


def main(argv: list[str] | None = None) -> int:
    """Render one explicitly selected snapshot and reporting window."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="strict")
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--snapshot", type=Path)
    source.add_argument("--repository")
    parser.add_argument("--project-id")
    parser.add_argument("--provenance", type=Path)
    parser.add_argument("--fields", type=Path)
    parser.add_argument("--native-scope", action="store_true")
    parser.add_argument("--repository-fallback", action="store_true")
    parser.add_argument("--from", dest="start", required=True)
    parser.add_argument("--to", dest="end", required=True)
    parser.add_argument("--intent-only", action="store_true")
    parser.add_argument("--format", choices=("json", "html"), default="json")
    arguments = list(argv) if argv is not None else sys.argv[1:]
    for option in ("--from", "--to"):
        if sum(a == option or a.startswith(option + "=") for a in arguments) != 1:
            parser.error("exactly one reporting window is required")
    args = parser.parse_args(arguments)
    try:
        import delivery_report

        field_config = read_json(args.fields) if args.fields else None
        snapshot = (
            read_json(args.snapshot)
            if args.snapshot
            else acquire(
                args.repository,
                args.project_id,
                repository_fallback=args.repository_fallback,
                fields=field_config,
            )
        )
        rows = normalize(
            snapshot,
            provenance=read_json(args.provenance) if args.provenance else None,
            fields=field_config,
            native_scope=args.native_scope,
            repository_fallback=args.repository_fallback,
        )
        report = delivery_report.build_report(
            rows,
            acquired_at=snapshot["acquired_at"],
            window_start=args.start,
            window_end=args.end,
            intent_only=args.intent_only,
            scope={
                "provider": "github",
                "repository": snapshot["repository"],
                "project_id": snapshot.get("project_id"),
                "effective_scope": "repository-fallback"
                if args.repository_fallback
                and "Project fields unavailable" in snapshot.get("coverage_gaps", [])
                else "project"
                if snapshot.get("project_id")
                else "repository",
            },
            coverage_gaps=snapshot.get("coverage_gaps", []),
        )
        print(delivery_report.render_html(report) if args.format == "html" else json.dumps(report))
        return 0
    except (ObservationError, delivery_report.ReportError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError):
        print("GitHub delivery report refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
