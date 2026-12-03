"""Offline, issue-backed delivery reporting with explicit assistance evidence.

Snapshot input and Jira search plus flow JSONL input share one normalization
path. Stable identities own totals, while memberships own the drill-downs.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import stat
from datetime import date, datetime
from pathlib import Path
from typing import Any

from . import ValidationError, _resolve_generated_at, validate_local_path
from .render import _md_escape
from .write import derive_sidecar_path, write_outputs

MAX_INPUT_BYTES = 32 * 1024 * 1024
MAX_STORIES = 100_000


def _object(value: Any, name: str) -> dict[str, Any]:
    """Require a JSON object at an input boundary."""
    if not isinstance(value, dict):
        raise ValidationError(f"{name} must be an object")
    return value


def _text(value: Any, name: str) -> str:
    """Require a nonempty, bounded string without control characters."""
    if not isinstance(value, str) or not value.strip() or len(value) > 4096:
        raise ValidationError(f"{name} must be a nonempty string of at most 4096 characters")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValidationError(f"{name} contains control characters")
    return value


def _strings(value: Any, name: str) -> list[str]:
    """Validate and deduplicate a string array."""
    if not isinstance(value, list):
        raise ValidationError(f"{name} must be an array")
    return sorted({_text(item, name) for item in value})


def _number(value: Any, name: str) -> float | None:
    """Accept finite nonnegative measurements, preserving absent evidence."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{name} must be a finite nonnegative number or null")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValidationError(f"{name} must be a finite nonnegative number or null") from exc
    if not math.isfinite(number) or number < 0:
        raise ValidationError(f"{name} must be a finite nonnegative number or null")
    return number


def _bool(value: Any, name: str) -> bool:
    """Require a real JSON boolean."""
    if not isinstance(value, bool):
        raise ValidationError(f"{name} must be a boolean")
    return value


def _timestamp(value: Any, name: str) -> str:
    """Validate a timezone-aware timestamp."""
    text = _text(value, name)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("timezone required")
    except ValueError as exc:
        raise ValidationError(f"{name} must be a timezone-aware ISO timestamp") from exc
    return text


def _read(path: str, *, lines: bool = False) -> Any:
    """Read bounded regular files through directory descriptors without links."""
    target = validate_local_path(path, role="input")
    requested = Path(path)
    if not requested.is_absolute():
        requested = Path.cwd() / requested
    try:
        parts = requested.relative_to(Path.cwd()).parts
    except ValueError as exc:
        raise ValidationError("input must be within the working directory") from exc
    if not parts or ".." in parts:
        raise ValidationError("input path must not traverse parent directories")
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        raise ValidationError("safe delivery input reads require POSIX directory descriptors")
    directory = -1
    try:
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        directory = os.open(Path.cwd(), directory_flags)
        for component in parts[:-1]:
            child = os.open(component, directory_flags, dir_fd=directory)
            os.close(directory)
            directory = child
        before = os.stat(parts[-1], dir_fd=directory, follow_symlinks=False)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise ValidationError("input must be a regular file with one link")
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        descriptor = os.open(parts[-1], flags, dir_fd=directory)
        with os.fdopen(descriptor, "rb") as stream:
            opened = os.fstat(stream.fileno())
            if not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
                raise ValidationError("input must remain a regular file with one link")
            if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
                raise ValidationError("input identity changed during open")
            raw = stream.read(MAX_INPUT_BYTES + 1)
            after = os.fstat(stream.fileno())
        if (opened.st_size, opened.st_mtime_ns, opened.st_nlink) != (
            after.st_size,
            after.st_mtime_ns,
            after.st_nlink,
        ):
            raise ValidationError("input changed during read")
        if len(raw) > MAX_INPUT_BYTES:
            raise ValidationError("input exceeds 32 MiB")
        text = raw.decode("utf-8")
        if lines:
            return [json.loads(line) for line in text.splitlines() if line.strip()]
        return json.loads(text)
    except (OSError, UnicodeError, ValueError) as exc:
        raise ValidationError(f"{target.name}: cannot read a safe JSON file") from exc
    finally:
        if directory >= 0:
            os.close(directory)


def _field_text(value: Any) -> Any:
    """Extract configured Jira option and relationship values."""
    if isinstance(value, dict):
        for key in ("key", "value", "name", "id"):
            if key in value:
                return value[key]
        return None
    return value


def _acquire(args: argparse.Namespace) -> dict[str, Any]:
    """Join a bounded Jira search export with per-issue flow measurements."""
    config = _object(_read(args.config), "config")
    source = _read(args.jira_input)
    if isinstance(source, list):
        if config.get("jira_export_complete") is not True:
            raise ValidationError(
                "a Jira CLI array export requires jira_export_complete=true "
                "after a successful search without --limit"
            )
        source = {"issues": source, "total": len(source)}
    source = _object(source, "Jira search")
    issues = source.get("issues")
    if not isinstance(issues, list) or len(issues) > MAX_STORIES:
        raise ValidationError("Jira search issues must be an array of at most 100000 entries")
    # The Jira search command must exhaust its bounded scope before reporting.
    if source.get("isLast") is False or source.get("nextPageToken"):
        raise ValidationError("Jira search is incomplete; fetch the remaining pages")
    if "total" not in source and source.get("isLast") is not True:
        raise ValidationError("Jira export needs total or isLast=true to establish completeness")
    if "total" in source and source["total"] != len(issues):
        raise ValidationError("Jira search total does not match the exported issue count")
    fields = _object(config.get("fields"), "config.fields")
    for name in ("team", "epic"):
        _text(fields.get(name), f"config.fields.{name}")
    for name in ("assistance", "blocker", "impact"):
        if name in fields:
            _text(fields[name], f"config.fields.{name}")
    measurements: dict[str, dict[str, Any]] = {}
    if args.flow_input:
        if config.get("flow_window") != config.get("window"):
            raise ValidationError("flow_window must explicitly match the reporting window")
        for item in _read(args.flow_input, lines=True):
            flow_row = _object(item, "flow row")
            key = _text(flow_row.get("key"), "flow key")
            if key in measurements and measurements[key] != flow_row:
                raise ValidationError(f"conflicting flow rows for {key}")
            measurements[key] = flow_row
    stories = []
    for issue in issues:
        issue = _object(issue, "Jira issue")
        raw = _object(issue.get("fields"), "Jira fields")
        key = _text(issue.get("key"), "Jira key")
        team = raw.get(fields["team"])
        team_items = team if isinstance(team, list) else [team]
        teams = [_field_text(item) for item in team_items if item is not None]
        flow = measurements.get(key)
        status_field = raw.get("status")
        status = _field_text(status_field) or "unknown"
        category = status_field.get("statusCategory") if isinstance(status_field, dict) else None
        category_key = category.get("key") if isinstance(category, dict) else None
        is_open = (
            category_key != "done" if category_key in ("new", "indeterminate", "done") else None
        )
        row: dict[str, Any] = {
            "id": issue.get("id"),
            "key": key,
            "epic": _field_text(raw.get(fields["epic"])),
            "teams": teams,
            "labels": raw.get("labels"),
            "classification": _field_text(raw.get(fields.get("assistance", ""))),
            "status": status,
            "is_open": is_open,
            "cycle_days": None,
            "rework_count": None,
            "blocker": _field_text(raw.get(fields.get("blocker", ""))),
            "impact": raw.get(fields.get("impact", "")),
            "provenance": {
                "jira": Path(args.jira_input).name,
                "flow": Path(args.flow_input).name if flow else None,
            },
        }
        if flow is not None:
            row["delivered_in_window"] = flow.get("delivered_in_window")
            row["wip_at_to"] = flow.get("wip_at_to")
            hours = _number(flow.get("cycle_time_hours"), "cycle_time_hours")
            if flow.get("cycle_eligible") is True and hours is not None:
                row["cycle_days"] = hours / 24
            row["rework_count"] = (
                flow.get("rework_count") if flow.get("delivered_in_window") else None
            )
        else:
            # A current status cannot establish delivery within a past window.
            row["delivered_in_window"] = None
            row["wip_at_to"] = None
        stories.append(row)
    unmatched = sorted(set(measurements) - {row["key"] for row in stories})
    if unmatched:
        raise ValidationError("flow input includes keys outside the Jira export")
    return {**config, "stories": stories, "acquisition": "jira-search-and-flow-jsonl"}


def _assistance(row: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    """Interpret positive, negative, absent, and conflicting evidence."""
    labels = row.get("labels")
    if labels is not None:
        labels = _strings(labels, "story.labels")
    tag = _text(config.get("assistance_label", "ai-assisted"), "assistance_label")
    classification = row.get("classification")
    if classification is not None and not isinstance(classification, bool):
        _text(classification, "classification")
    field_values = _object(config.get("assistance_field_values", {}), "assistance_field_values")
    positive_value = field_values.get(
        "assisted", config.get("explicit_assisted_field", "assisted")
    )
    negative_value = field_values.get(
        "unassisted", config.get("explicit_unassisted_field", "unassisted")
    )
    for value in (positive_value, negative_value):
        if not isinstance(value, bool):
            _text(value, "configured assistance field value")
    if positive_value == negative_value:
        raise ValidationError("assisted and unassisted field values must differ")
    positive = classification == positive_value
    negative = classification == negative_value
    present = None if labels is None else tag in labels
    assisted = positive or present is True
    state = "unknown"
    reason = "nothing recorded"
    if assisted and negative:
        reason = "conflicting assistance evidence"
    elif assisted:
        state, reason = (
            "assisted",
            "configured assistance label" if present else "explicit assistance field",
        )
    elif negative:
        state, reason = "unassisted", "explicit assistance field"
    return {
        "state": state,
        "source": reason,
        "label": tag,
        "label_present": present,
        "field_value": classification,
    }


def _impact(value: Any) -> dict[str, Any] | None:
    """Require traceable paired outcome measurements when present."""
    if value is None:
        return None
    impact = _object(value, "impact")
    if impact.get("baseline") is None or impact.get("later") is None:
        raise ValidationError("impact requires baseline and later measurements")
    return {
        "measure": _text(impact.get("measure"), "impact.measure"),
        "baseline": _number(impact.get("baseline"), "impact.baseline"),
        "later": _number(impact.get("later"), "impact.later"),
        "unit": _text(impact.get("unit"), "impact.unit"),
        "source": _text(impact.get("source"), "impact.source"),
    }


def _story(value: Any, config: dict[str, Any]) -> dict[str, Any]:
    """Normalize a story while retaining absence of delivery evidence."""
    row = _object(value, "story")
    identity = _text(row.get("id"), "story.id")
    site = _text(row.get("site", config["site"]), "story.site")
    if site != config["site"]:
        raise ValidationError("story.site must match the configured site")
    status = _text(row.get("status"), "story.status")
    delivered = row.get("delivered_in_window", status.lower() == "done")
    if delivered is not None:
        _bool(delivered, "delivered_in_window")
    is_open = row.get("is_open", status.lower() not in ("done", "closed", "cancelled", "canceled"))
    if is_open is not None:
        _bool(is_open, "is_open")
    wip = row.get("wip_at_to", status.lower() == "in progress")
    if wip is not None:
        _bool(wip, "wip_at_to")
    rework = row.get("rework_count")
    if "reopened" in row and rework is None:
        rework = int(_bool(row["reopened"], "reopened"))
    rework = _number(rework, "rework_count")
    if rework is not None and not rework.is_integer():
        raise ValidationError("rework_count must be an integer")
    epic = row.get("epic")
    if epic is not None:
        _text(epic, "story.epic")
    blocker = row.get("blocker")
    if blocker is not None:
        _text(blocker, "story.blocker")
    return {
        "site": site,
        "id": identity,
        "key": _text(row.get("key", identity), "story.key"),
        "epic": epic,
        "teams": _strings(row.get("teams"), "story.teams"),
        "status": status,
        "is_open": is_open,
        "delivered_in_window": delivered,
        "wip_at_to": wip,
        "cycle_days": _number(row.get("cycle_days"), "cycle_days") if delivered else None,
        "rework_count": int(rework) if delivered and rework is not None else None,
        "blocker": blocker,
        "assistance": _assistance(row, config),
        "impact": _impact(row.get("impact")),
        "provenance": {
            name: _text(value, f"provenance.{name}")
            for name, value in _object(row.get("provenance", {}), "provenance").items()
            if name in ("jira", "flow", "source") and value is not None
        },
    }


def _distribution(values: list[float]) -> dict[str, Any]:
    """Expose percentiles only when their sample floors are met."""
    values = sorted(values)
    output: dict[str, Any] = {"n": len(values), "p50": None, "p75": None, "p90": None}
    for name, quantile, floor in [("p50", 0.5, 5), ("p75", 0.75, 11), ("p90", 0.9, 29)]:
        if len(values) >= floor:
            # Linear interpolation matches the flow metrics percentile convention.
            position = (len(values) - 1) * quantile
            lower = math.floor(position)
            upper = math.ceil(position)
            output[name] = values[lower] + (values[upper] - values[lower]) * (position - lower)
    return output


def _summary(rows: list[dict[str, Any]], *, partial: bool) -> dict[str, Any]:
    """Reconcile story counts and completed-only cohort samples."""
    assisted = sum(row["assistance"]["state"] == "assisted" for row in rows)
    unassisted = sum(row["assistance"]["state"] == "unassisted" for row in rows)
    classified = assisted + unassisted
    completed = [row for row in rows if row["delivered_in_window"] is True]
    cohorts = {}
    for state in ("assisted", "unassisted", "unknown"):
        cohort = [row for row in completed if row["assistance"]["state"] == state]
        cycles = [row["cycle_days"] for row in cohort if row["cycle_days"] is not None]
        reworks = [row["rework_count"] for row in cohort if row["rework_count"] is not None]
        cohorts[state] = {
            "completed": len(cohort),
            "cycle_days": _distribution(cycles),
            "rework_samples": len(reworks),
            "reopened_stories": sum(value > 0 for value in reworks),
            "rework_events": sum(reworks) if reworks else None,
        }
    return {
        "total": len(rows),
        "completed": len(completed),
        "open": sum(row["is_open"] is True for row in rows),
        "open_state_unknown": sum(row["is_open"] is None for row in rows),
        "delivery_unknown": sum(row["delivered_in_window"] is None for row in rows),
        "work_in_progress": sum(row["wip_at_to"] is True for row in rows),
        "blocked": sum(bool(row["blocker"]) for row in rows),
        "assisted": assisted,
        "unassisted": unassisted,
        "unknown": len(rows) - classified,
        "classified": classified,
        "coverage": {"numerator": classified, "denominator": len(rows)},
        "assisted_of_all": {"numerator": assisted, "denominator": len(rows)},
        "assisted_of_classified": {"numerator": assisted, "denominator": classified},
        "comparison_available": not partial
        and all(cohorts[s]["cycle_days"]["n"] >= 5 for s in ("assisted", "unassisted")),
        "cohorts": None if partial else cohorts,
    }


def build_report(
    snapshot: Any,
    *,
    value_team: str | None = None,
    team: str | None = None,
    epic: str | None = None,
) -> dict[str, Any]:
    """Validate, select, deduplicate, and reconcile a complete report."""
    data = _object(snapshot, "snapshot")
    _text(data.get("site"), "site")
    window = data.get("window")
    if not isinstance(window, list) or len(window) != 2:
        raise ValidationError("window must contain start and end ISO dates")
    try:
        parsed = [date.fromisoformat(value) for value in window]
        if parsed[0] > parsed[1] or any(len(value) != 10 for value in window):
            raise ValueError("invalid window")
    except (TypeError, ValueError) as exc:
        raise ValidationError("window must contain ordered ISO dates") from exc
    snapshot_at = _timestamp(data.get("snapshot_at"), "snapshot_at")
    mappings = data.get("value_teams")
    if mappings is None:
        mappings = {
            _text(data.get("value_team"), "value_team"): _strings(
                data.get("member_teams_at_snapshot"), "member_teams_at_snapshot"
            )
        }
    mappings = _object(mappings, "value_teams")
    mappings = {
        _text(name, "value team"): _strings(teams, "member teams")
        for name, teams in mappings.items()
    }
    value_team = value_team or data.get("value_team")
    if value_team is None and len(mappings) == 1:
        value_team = next(iter(mappings))
    if value_team not in mappings:
        raise ValidationError("select a value team present in value_teams")
    selected_teams = mappings[value_team]
    if team:
        if team not in selected_teams:
            raise ValidationError("selected team is outside the value team mapping")
        selected_teams = [team]
    current = _strings(
        data.get("teams_with_current_mapping", mappings[value_team]), "teams_with_current_mapping"
    )
    missing = sorted(set(selected_teams) - set(current))
    mapping_at = data.get("mapping_snapshot_at", snapshot_at)
    _timestamp(mapping_at, "mapping_snapshot_at")
    if datetime.fromisoformat(mapping_at.replace("Z", "+00:00")) != datetime.fromisoformat(
        snapshot_at.replace("Z", "+00:00")
    ):
        missing = list(selected_teams)
    raw_rows = data.get("stories")
    if not isinstance(raw_rows, list) or len(raw_rows) > MAX_STORIES:
        raise ValidationError("stories must be an array of at most 100000 entries")
    identities: dict[tuple[str, str], dict[str, Any]] = {}
    keys: dict[str, str] = {}
    for raw in raw_rows:
        row = _story(raw, data)
        identity = (row["site"], row["id"])
        previous = identities.get(identity)
        if previous is not None:
            # Permit repeated membership exports with identical issue facts.
            if {k: v for k, v in previous.items() if k != "teams"} != {
                k: v for k, v in row.items() if k != "teams"
            }:
                raise ValidationError(f"conflicting snapshots for issue {row['id']}")
            row["teams"] = sorted(set(previous["teams"]) | set(row["teams"]))
        if row["key"] in keys and keys[row["key"]] != row["id"]:
            raise ValidationError("one issue key refers to multiple immutable identities")
        keys[row["key"]] = row["id"]
        identities[identity] = row
    rows = [
        row
        for row in identities.values()
        if set(row["teams"]) & set(selected_teams) and (epic is None or row["epic"] == epic)
    ]
    rows.sort(key=lambda row: (row["site"], row["id"]))
    unmapped = sorted(row["id"] for row in identities.values() if not row["teams"])
    partial = bool(missing or unmapped)
    groups = []
    for member in selected_teams:
        team_rows = [row for row in rows if member in row["teams"]]
        epics = sorted({row["epic"] for row in team_rows if row["epic"] is not None})
        if any(row["epic"] is None for row in team_rows):
            epics.append(None)
        for parent in epics:
            included = [row for row in team_rows if row["epic"] == parent]
            groups.append({
                "value_team": value_team,
                "team": member,
                "epic": parent,
                "issue_ids": [row["id"] for row in included],
                "summary": _summary(included, partial=partial),
            })
    affected = sorted(row["id"] for row in rows if set(row["teams"]) & set(missing))
    return {
        "schema_version": "1.0",
        "mode": "delivery",
        "site": data["site"],
        "window": window,
        "snapshot_at": snapshot_at,
        "scope": {
            "value_team": value_team,
            "team": team,
            "epic": epic,
            "member_teams": selected_teams,
            "membership_basis": _text(
                data.get("membership_basis", "membership at snapshot"), "membership_basis"
            ),
            "mapping_snapshot_at": mapping_at,
        },
        "partial": partial,
        "missing_mapping_teams": missing,
        "unmapped_issue_ids": unmapped,
        "affected_issue_ids": affected,
        "summary": _summary(rows, partial=partial),
        "teams": [
            {
                "team": member,
                "summary": _summary(
                    [row for row in rows if member in row["teams"]], partial=partial
                ),
                "issue_ids": [row["id"] for row in rows if member in row["teams"]],
            }
            for member in selected_teams
        ],
        "groups": groups,
        "stories": rows,
        "shared_membership": [
            {"id": row["id"], "teams": sorted(set(row["teams"]) & set(selected_teams))}
            for row in rows
            if len(set(row["teams"]) & set(selected_teams)) > 1
        ],
        "notes": [
            "Observed cohort differences describe associations.",
            "Distribution floors require 5 samples for p50, 11 for p75, and 29 for p90.",
            "Business impact requires its own baseline, later measurement, unit, and source.",
            "Membership reflects the declared snapshot basis.",
        ],
    }


def _cell(value: Any) -> str:
    """Escape untrusted text for a Markdown table cell."""
    if value is None:
        return "nothing recorded"
    return _md_escape(html.escape(str(value), quote=False)).replace("\n", " ")


def render_markdown(report: dict[str, Any], *, title: str) -> str:
    """Render drill-downs and their story-level evidence."""
    summary = report["summary"]
    affected = ", ".join(report["affected_issue_ids"] + report["unmapped_issue_ids"]) or "none"
    comparison = (
        "available"
        if summary["comparison_available"]
        else ("withheld due to incomplete mapping or insufficient samples")
    )
    lines = [
        f"# {_cell(title)}",
        "",
        f"Snapshot {_cell(report['snapshot_at'])}. Window {' to '.join(report['window'])}.",
        "",
        f"Value team {_cell(report['scope']['value_team'])}. "
        f"Membership basis {_cell(report['scope']['membership_basis'])}.",
        "",
        f"{'Partial' if report['partial'] else 'Complete'} mapping. "
        f"Missing teams {_cell(', '.join(report['missing_mapping_teams']) or 'none')}. "
        f"Affected issues {_cell(affected)}.",
        "",
        f"{summary['total']} distinct stories. {summary['completed']} completed. "
        f"{summary['open']} open. {summary['delivery_unknown']} delivery dates unknown. "
        f"{summary['work_in_progress']} in progress. {summary['blocked']} blocked.",
        "",
    ]
    for label, key in [
        ("Known assistance coverage", "coverage"),
        ("Assisted share of all stories", "assisted_of_all"),
        ("Assisted share of classified stories", "assisted_of_classified"),
    ]:
        ratio = summary[key]
        share = (
            f"{100 * ratio['numerator'] / ratio['denominator']:.1f}%"
            if ratio["denominator"]
            else "unavailable"
        )
        lines.append(f"{label} {ratio['numerator']}/{ratio['denominator']} ({share}).")
    lines += [
        "",
        f"Cohort comparison {comparison}.",
        "",
        "| Value team | Team | Epic | Total | Completed | WIP | Blocked | Issue IDs |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for group in report["groups"]:
        total = group["summary"]
        values = [
            group["value_team"],
            group["team"],
            group["epic"],
            total["total"],
            total["completed"],
            total["work_in_progress"],
            total["blocked"],
            ", ".join(group["issue_ids"]),
        ]
        lines.append("| " + " | ".join(_cell(value) for value in values) + " |")
    lines += [
        "",
        "| Assistance | Completed | Cycle samples | Cycle p50 days | Cycle p75 days "
        "| Cycle p90 days | Rework samples | Rework events |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    if summary["cohorts"] is None:
        lines += ["| withheld for incomplete mapping | | | | | | | |"]
    else:
        for state, cohort in summary["cohorts"].items():
            distribution = cohort["cycle_days"]
            values = [
                state,
                cohort["completed"],
                distribution["n"],
                distribution["p50"],
                distribution["p75"],
                distribution["p90"],
                cohort["rework_samples"],
                cohort["rework_events"],
            ]
            lines.append("| " + " | ".join(_cell(value) for value in values) + " |")
    lines += [
        "",
        "| Key | Epic | Teams | Tag | Tag present | Assistance | Source "
        "| Status | Blocker | Cycle days | Rework | Business impact |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in report["stories"]:
        assistance = row["assistance"]
        impact = row["impact"]
        impact_text = None
        if impact:
            impact_text = (
                f"{impact['measure']} {impact['baseline']} to {impact['later']} "
                f"{impact['unit']} ({impact['source']})"
            )
        values = [
            row["key"],
            row["epic"],
            ", ".join(row["teams"]),
            assistance["label"],
            assistance["label_present"],
            assistance["state"],
            assistance["source"],
            row["status"],
            row["blocker"],
            row["cycle_days"],
            row["rework_count"],
            impact_text,
        ]
        lines.append("| " + " | ".join(_cell(value) for value in values) + " |")
    if report["shared_membership"]:
        lines += ["", "Shared memberships count once in the combined total."]
        lines.extend(
            f"- {_cell(item['id'])} belongs to {_cell(', '.join(item['teams']))}."
            for item in report["shared_membership"]
        )
    if report.get("provenance"):
        lines += [
            "",
            "Input provenance "
            + _cell(", ".join(f"{name}={value}" for name, value in report["provenance"].items()))
            + ".",
        ]
    lines += ["", *[f"- {note}" for note in report["notes"]], ""]
    return "\n".join(lines)


def run_delivery(args: argparse.Namespace) -> int:
    """Run the offline delivery mode through existing output conventions."""
    if args.input:
        if args.config or args.flow_input:
            raise ValidationError("--input cannot be combined with --config or --flow-input")
        data = _read(args.input)
    else:
        if not args.config:
            raise ValidationError("--jira-input requires --config")
        data = _acquire(args)
    report = build_report(data, value_team=args.value_team, team=args.team, epic=args.epic)
    report["generated_at"] = _resolve_generated_at()
    report["provenance"] = {
        name: Path(value).name
        for name, value in (
            ("snapshot_input", args.input),
            ("jira_input", args.jira_input),
            ("config_input", args.config),
            ("flow_input", args.flow_input),
        )
        if value
    }
    title = args.title or "AI assistance and delivery"
    output = validate_local_path(args.output, role="output")
    targets = []
    if args.format in ("markdown", "both"):
        targets.append((output, render_markdown(report, title=title)))
    if args.format in ("json", "both"):
        targets.append((
            derive_sidecar_path(output),
            json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
        ))
    sources = {
        validate_local_path(value, role="input")
        for value in (args.input, args.jira_input, args.config, args.flow_input)
        if value
    }
    if any(path in sources for path, _ in targets):
        raise ValidationError("output must not replace an input file")
    write_outputs(targets, overwrite=args.overwrite)
    return 0
