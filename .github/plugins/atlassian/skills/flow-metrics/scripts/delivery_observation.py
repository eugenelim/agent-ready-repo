"""Read Jira issue facts into delivery observations for one reporting window."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path
from typing import Any

MAX_BYTES = 16 * 1024 * 1024


class ObservationError(ValueError):
    """Safe diagnostic selected by the provider adapter."""


def read_json(path: Path) -> dict[str, Any]:
    """Read a bounded regular local configuration or cached provider response."""
    from importlib.util import module_from_spec, spec_from_file_location

    helper = (
        Path(__file__).resolve().parents[2]
        / "ai-adoption-report/scripts/ai_adoption_report/file_safety.py"
    )
    spec = spec_from_file_location("jira_delivery_file_safety", helper)
    if spec is None or spec.loader is None:
        raise ObservationError("installed filesystem helper unavailable")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    read_confined_regular_file = module.read_confined_regular_file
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
) -> list[dict[str, Any]]:
    """Map Jira facts, retaining unknown state and absent coverage explicitly."""
    if not isinstance(snapshot.get("issues"), list):
        raise ObservationError("invalid issue collection")
    scope = {"provider": "jira", "site": snapshot.get("site"), "project": snapshot.get("project")}
    if provenance and provenance.get("scope") != scope:
        raise ObservationError("provenance scope differs")
    origins = (provenance or {}).get("items", {})
    fields = fields or {}
    rows = []
    for issue in snapshot["issues"]:
        if not isinstance(issue, dict) or not isinstance(issue.get("fields"), dict):
            raise ObservationError("invalid Jira issue")
        key = issue["key"]
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*-[1-9][0-9]*", key):
            raise ObservationError("invalid Jira issue key")
        if snapshot.get("project") and not key.startswith(snapshot["project"] + "-"):
            raise ObservationError("issue belongs to another project")
        value = issue["fields"]
        origin = origins.get(key, {})
        if origin.get("issue_id") and str(origin["issue_id"]) != str(issue.get("id")):
            raise ObservationError("immutable issue identity differs")
        projected = "<!-- agent-projection:" in json.dumps(value.get("description"))
        disposition = origin.get(
            "disposition", "native" if native_scope and not projected else "unresolved"
        )
        if disposition not in {"native", "at-or-above", "below", "unresolved"}:
            raise ObservationError("invalid projection disposition")
        category = value.get("status", {}).get("statusCategory", {}).get("key")
        state = {"new": "open", "indeterminate": "active", "done": "done"}.get(category, "unknown")
        non_delivery = value.get("_non_delivery") or str(
            (value.get("resolution") or {}).get("name", "")
        ).casefold() in {"won't do", "won't fix", "cancelled", "canceled", "duplicate"}
        if non_delivery:
            state = "unknown"
        assignee = value.get("assignee")
        blocked = None
        blocker_ids = []
        links = value.get("issuelinks")
        if isinstance(links, list):
            dependencies = [
                link["inwardIssue"]
                for link in links
                if link.get("type", {}).get("inward", "").casefold() == "is blocked by"
                and isinstance(link.get("inwardIssue"), dict)
            ]
            categories = [
                d.get("fields", {}).get("status", {}).get("statusCategory", {}).get("key")
                for d in dependencies
            ]
            blocker_ids = [
                d["key"]
                for d, category in zip(dependencies, categories, strict=True)
                if category in {"new", "indeterminate"} and isinstance(d.get("key"), str)
            ]
            blocked = (
                True
                if any(c in {"new", "indeterminate"} for c in categories)
                else (None if any(c is None for c in categories) else False)
            )
        labels = value.get("labels")
        if labels is not None and (
            not isinstance(labels, list) or any(not isinstance(label, str) for label in labels)
        ):
            raise ObservationError("invalid label evidence")
        started = value.get(fields.get("started_at", "started_at"))
        kind = value.get("issuetype", {}).get("name", "").casefold()
        item_kind = {"story": "story", "epic": "feature"}.get(kind, "other" if kind else "unknown")
        row = {
            "id": f"jira:{snapshot.get('site', 'unspecified')}:{key}",
            "canonical_id": origin.get("canonical_id"),
            "state": state,
            "item_kind": item_kind,
            "assignees": [assignee.get("accountId") or assignee["name"]]
            if isinstance(assignee, dict) and (assignee.get("accountId") or assignee.get("name"))
            else []
            if "assignee" in value
            else None,
            "blocked": blocked,
            "blocker_ids": blocker_ids,
            "blocker_evidence_at": snapshot.get("acquired_at") if blocked is not None else None,
            "created_at": value.get("created"),
            "started_at": started,
            "completed_at": value.get("first_completed_at")
            or (value.get("resolutiondate") if state == "done" else None),
            "disposition": disposition,
            "intent_backed": origin.get("intent_backed"),
            "ai_assisted": "ai-assisted" in labels if isinstance(labels, list) else None,
            "board_status": value.get("status", {}).get("name"),
            "reported_waiting": value.get(fields.get("reported_waiting", "reported_waiting")),
            "evidence_at": value.get(fields.get("evidence_at", "evidence_at")),
            "coverage_gaps": list(snapshot.get("coverage_gaps", [])),
        }
        for grouping in ("value_team", "team", "epic"):
            observed = value.get(fields.get(grouping, grouping))
            if isinstance(observed, dict):
                observed = observed.get("name") or observed.get("value") or observed.get("key")
            row[grouping] = observed if isinstance(observed, str) else None
        rows.append(row)
    return rows


def acquire(project: str, site: str) -> dict[str, Any]:
    """Read the Jira search stream through the installed read-only wrapper."""
    from flow_metrics.changelog import iter_issue_changelog
    from flow_metrics.config import ConfigError, load_state_config
    from flow_metrics.upstream import JiraClient, discover_skill_path

    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", project):
        raise ObservationError("invalid project key")
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+", site):
        raise ObservationError("invalid Jira site identity")
    deadline = time.monotonic() + 180
    requests = 0
    captured_bytes = 0

    class BoundedJiraClient(JiraClient):
        """Retain the incumbent read allowlist with a whole-acquisition budget."""

        def _capture(self, arguments: list[str]) -> bytes:
            nonlocal requests, captured_bytes
            requests += 1
            if requests > 200 or time.monotonic() >= deadline:
                raise ObservationError("Jira report acquisition budget exceeded")
            with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
                process = subprocess.Popen(arguments, stdout=output, stderr=errors)
                try:
                    while process.poll() is None:
                        if (
                            time.monotonic() >= deadline
                            or output.tell() + errors.tell() > MAX_BYTES
                        ):
                            raise ObservationError("Jira report acquisition budget exceeded")
                        time.sleep(0.02)
                    if process.returncode or output.tell() > MAX_BYTES:
                        raise ObservationError("Jira acquisition failed")
                    captured_bytes += output.tell() + errors.tell()
                    if captured_bytes > MAX_BYTES:
                        raise ObservationError("Jira report byte budget exceeded")
                    output.seek(0)
                    return output.read(MAX_BYTES + 1)
                finally:
                    if process.poll() is None:
                        process.kill()
                    process.wait()

        def _invoke(self, sub_argv: list[str]) -> Any:
            self._validate_verb(sub_argv[0])
            return json.loads(self._capture(self._argv(sub_argv, fmt="json")))

        def _stream(self, sub_argv: list[str]):
            self._validate_verb(sub_argv[0])
            payload = self._capture(self._argv(sub_argv, fmt="jsonl", output="-"))
            for line in payload.splitlines():
                if line.strip():
                    yield json.loads(line)

    try:
        config = load_state_config()
    except ConfigError:
        raise ObservationError("Jira state configuration unavailable or invalid") from None
    client = BoundedJiraClient(discover_skill_path("jira"))
    project_info = client.get_project(project)
    if not str(project_info.get("self", "")).startswith(site + "/rest/"):
        raise ObservationError("Jira credential site differs from selected site")
    issues = []
    acquired_bytes = 0
    for issue in client.search(f'project = "{project}"', fields="*all", expand="changelog"):
        current = issue.get("fields", {}).get("status", {}).get("name")
        if config.canonical_for(current) in config.terminal_non_delivery_states:
            issue["fields"]["_non_delivery"] = True
        acquired_bytes += len(json.dumps(issue).encode())
        if acquired_bytes > MAX_BYTES or time.monotonic() >= deadline:
            raise ObservationError("Jira report acquisition budget exceeded")
        history = list(
            iter_issue_changelog(
                client,
                issue["key"],
                issue.get("changelog"),
                kept_fields=frozenset({"status", "resolution"}),
            )
        )
        starts = [
            entry.timestamp.isoformat()
            for entry in history
            if entry.field == "status"
            and config.canonical_for(entry.to_value) == config.commitment_state
        ]
        resolution_events = sorted(
            (entry for entry in history if entry.field == "resolution"),
            key=lambda entry: entry.timestamp,
        )
        current_resolution = (issue["fields"].get("resolution") or {}).get("name", "")
        resolution = resolution_events[0].from_value if resolution_events else current_resolution
        completed = []
        non_delivery_resolutions = {"won't do", "won't fix", "cancelled", "canceled", "duplicate"}
        for timestamp, events in groupby(
            sorted(history, key=lambda entry: entry.timestamp), key=lambda entry: entry.timestamp
        ):
            simultaneous = list(events)
            for entry in simultaneous:
                if entry.field == "resolution":
                    resolution = entry.to_value
            delivered = any(
                entry.field == "status"
                and config.canonical_for(entry.to_value) == config.delivery_state
                for entry in simultaneous
            )
            rejected = str(resolution).casefold() in non_delivery_resolutions
            resolution_known = bool(resolution) or (
                not resolution_events and not issue["fields"].get("_non_delivery")
            )
            if delivered and not rejected and resolution_known:
                completed.append(timestamp.isoformat())
        if starts:
            issue["fields"]["started_at"] = min(starts)
        if completed:
            issue["fields"]["first_completed_at"] = min(completed)
        issues.append(issue)
        if len(issues) > 10000:
            raise ObservationError("issue budget exceeded")
    return {
        "site": site,
        "project": project,
        "issues": issues,
        "acquired_at": datetime.now(UTC).isoformat(),
        "coverage_gaps": [],
    }


def main(argv: list[str] | None = None) -> int:
    """Render a cached response or acquire one current read-only Jira snapshot."""

    from flow_metrics.upstream import AllowlistError, UpstreamNotFoundError

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="strict")
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--snapshot", type=Path)
    source.add_argument("--project")
    parser.add_argument("--site")
    parser.add_argument("--provenance", type=Path)
    parser.add_argument("--fields", type=Path)
    parser.add_argument("--native-scope", action="store_true")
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

        snapshot = read_json(args.snapshot) if args.snapshot else acquire(args.project, args.site)
        rows = normalize(
            snapshot,
            provenance=read_json(args.provenance) if args.provenance else None,
            fields=read_json(args.fields) if args.fields else None,
            native_scope=args.native_scope,
        )
        report = delivery_report.build_report(
            rows,
            acquired_at=snapshot["acquired_at"],
            window_start=args.start,
            window_end=args.end,
            intent_only=args.intent_only,
            scope={
                "provider": "jira",
                "site": snapshot.get("site"),
                "project": snapshot.get("project"),
                "effective_scope": "project",
            },
            coverage_gaps=snapshot.get("coverage_gaps", []),
        )
        print(delivery_report.render_html(report) if args.format == "html" else json.dumps(report))
        return 0
    except (ObservationError, delivery_report.ReportError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        subprocess.SubprocessError,
        AllowlistError,
        UpstreamNotFoundError,
    ):
        print("Jira delivery report refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
