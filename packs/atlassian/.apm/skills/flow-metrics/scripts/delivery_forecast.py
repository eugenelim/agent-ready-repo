"""Derive one unit's empirical date range from a saved delivery report."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from datetime import UTC, date, datetime, timedelta
from html import escape
from pathlib import Path
from typing import Any

SUPPORT = (
    "Eleven measurable completions support sampling the p75 tail at least once "
    "under the inherited 95% rule. Historical ranks have unvalidated future coverage."
)


class ForecastError(ValueError):
    """A safe, fixed diagnostic for an invalid forecast input."""


def _instant(value: Any) -> datetime:
    """Require an offset-aware ISO instant and normalize it to UTC."""
    if not isinstance(value, str):
        raise ForecastError("invalid forecast timestamp")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.utcoffset() is None:
            raise ValueError
        return result.astimezone(UTC)
    except (ValueError, OverflowError):
        raise ForecastError("invalid forecast timestamp") from None


def _strings(value: Any) -> list[str]:
    """Validate an explicitly enumerated identity or gap list."""
    if not isinstance(value, list) or any(not isinstance(v, str) or not v for v in value):
        raise ForecastError("invalid forecast evidence list")
    return value


def build_forecast(report: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    """Validate one saved selection and derive an as-of-start reference range."""
    acquired, start, end = (
        _instant(report.get(k)) for k in ("acquired_at", "window_start", "window_end")
    )
    if not start < end <= acquired:
        raise ForecastError("invalid historical window")
    scope = report.get("scope")
    if not isinstance(scope, dict) or scope.get("provider") not in {"jira", "github"}:
        raise ForecastError("invalid provider selection")
    required = (
        ("site", "project", "effective_scope")
        if scope["provider"] == "jira"
        else ("repository", "effective_scope")
    )
    if any(not isinstance(scope.get(k), str) or not scope[k].strip() for k in required):
        raise ForecastError("incomplete provider selection")
    if scope["provider"] == "github" and "project_id" not in scope:
        raise ForecastError("incomplete provider selection")
    if scope["provider"] == "jira" and (
        not re.fullmatch(r"https://[A-Za-z0-9.-]+", scope["site"])
        or not re.fullmatch(r"[A-Z][A-Z0-9_]*", scope["project"])
        or scope["effective_scope"] != "project"
    ):
        raise ForecastError("invalid Jira selection")
    if scope["provider"] == "github" and (
        not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", scope["repository"])
        or scope["effective_scope"] not in {"repository", "project", "repository-fallback"}
        or (scope["project_id"] is not None and not isinstance(scope["project_id"], str))
    ):
        raise ForecastError("invalid GitHub selection")
    if target.get("scope") != scope:
        raise ForecastError("target selection differs from report")
    if type(report.get("intent_only")) is not bool:
        raise ForecastError("invalid intent filter")
    gaps = _strings(report.get("coverage_gaps"))
    if not isinstance(report.get("excluded"), list) or not isinstance(report.get("rows"), list):
        raise ForecastError("invalid report population")
    if any(
        not isinstance(v, dict)
        or not isinstance(v.get("id"), str)
        or not isinstance(v.get("reason"), str)
        for v in report["excluded"]
    ):
        raise ForecastError("invalid excluded population")
    rows: dict[str, dict[str, Any]] = {}
    for row in report["rows"]:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
            raise ForecastError("invalid report identity")
        if row.get("disposition") not in {"native", "at-or-above", "below", "unresolved"}:
            raise ForecastError("invalid counting disposition")
        if row.get("state") not in {"open", "active", "done", "unknown"}:
            raise ForecastError("invalid observed state")
        for key in ("started_at", "completed_at"):
            if row.get(key) is not None:
                _instant(row[key])
        began = _instant(row["started_at"]) if row.get("started_at") else None
        finished = _instant(row["completed_at"]) if row.get("completed_at") else None
        if (began and began > acquired) or (finished and finished > acquired):
            raise ForecastError("report event follows acquisition")
        if began and finished and began > finished:
            raise ForecastError("report events are reversed")
        if row["id"] in rows and rows[row["id"]] != row:
            raise ForecastError("conflicting duplicate identity")
        rows[row["id"]] = row
    identity = target.get("target_id")
    if not isinstance(identity, str) or identity not in rows:
        raise ForecastError("target is absent from report")
    observed = rows[identity]
    for key in ("value_team", "team", "item_kind", "disposition", "intent_backed"):
        if key not in target or target[key] != observed.get(key):
            raise ForecastError("target contradicts report")
    if type(target.get("remaining_units")) is not int or target["remaining_units"] < 1:
        raise ForecastError("invalid remaining unit count")
    request = target.get("request_kind")
    if request not in {"as_of_start", "planned_start", "remaining_time"}:
        raise ForecastError("invalid forecast request")
    permitted_anchors = {
        "as_of_start": {"active_start_at"},
        "planned_start": {"planned_start_at"},
        "remaining_time": {"active_start_at", "as_of_at"},
    }
    if any(
        k in target
        for k in {"active_start_at", "planned_start_at", "as_of_at"} - permitted_anchors[request]
    ):
        raise ForecastError("conflicting forecast anchors")
    description = target.get("comparison_class")
    if not isinstance(description, str) or not description.strip():
        raise ForecastError("missing comparison assumption")
    comparable = _strings(target.get("comparable_ids"))
    if len(comparable) != len(set(comparable)) or any(i not in rows for i in comparable):
        raise ForecastError("invalid comparison membership")
    exclusions = target.get("comparison_exclusions", {})
    if (
        not isinstance(exclusions, dict)
        or any(
            k not in rows or not isinstance(v, str) or not v.strip() for k, v in exclusions.items()
        )
        or set(exclusions).intersection(comparable)
    ):
        raise ForecastError("invalid comparison exclusions")
    deadline = target.get("fixed_business_date")
    if deadline is not None:
        try:
            if (
                not isinstance(deadline, str)
                or date.fromisoformat(deadline).isoformat() != deadline
            ):
                raise ValueError
        except ValueError:
            raise ForecastError("invalid fixed business date") from None
    result: dict[str, Any] = {
        "envelope_version": 1,
        "status": "unavailable",
        "target_id": identity,
        "scope": scope,
        "value_team": target["value_team"],
        "team": target["team"],
        "item_kind": target["item_kind"],
        "request_kind": request,
        "acquired_at": report["acquired_at"],
        "window_start": report["window_start"],
        "window_end": report["window_end"],
        "rendered_at": datetime.now(UTC).isoformat(),
        "intent_only": report["intent_only"],
        "included_ids": [],
        "excluded": list(report["excluded"]),
        "n": 0,
        "required_n": 11,
        "comparison_class": description,
        "assumptions": [description, SUPPORT],
        "coverage_gaps": gaps,
        "observations": {
            k: report[k] for k in ("items", "throughput", "story_count") if k in report
        },
    }
    if deadline:
        result["fixed_business_date"] = deadline

    def unavailable(reason: str, remedy: str) -> dict[str, Any]:
        result.update(reason=reason, remedy=remedy)
        return result

    durations = []
    missing_duration = False
    matching = set()
    for row in rows.values():
        finished = _instant(row["completed_at"]) if row.get("completed_at") else None
        same_class = all(row.get(k) == target[k] for k in ("value_team", "team", "item_kind"))
        if row["id"] != identity and same_class and finished and start <= finished < end:
            matching.add(row["id"])
        if row["id"] not in comparable:
            continue
        reason = None
        if not same_class:
            reason = "incompatible_group_or_kind"
        elif not finished or not start <= finished < end:
            reason = "outside_completion_window"
        elif row["disposition"] in {"below", "unresolved"}:
            reason = row["disposition"]
        elif report["intent_only"] and row.get("intent_backed") is not True:
            reason = "outside_intent_filter"
        elif not row.get("started_at"):
            missing_duration = True
            reason = "missing_start"
        if reason:
            result["excluded"].append({"id": row["id"], "reason": reason})
        else:
            durations.append((finished - _instant(row["started_at"])).total_seconds() / 86400)
            result["included_ids"].append(row["id"])
    result["excluded"].extend({"id": k, "reason": v} for k, v in exclusions.items())
    result["n"] = len(durations)
    if target["remaining_units"] != 1:
        return unavailable("multiple_units", "Supply one comparable managed unit.")
    if target["item_kind"] in {"unknown", "other"} or any(
        not isinstance(target[k], str) or not target[k].strip()
        for k in ("value_team", "team", "item_kind")
    ):
        return unavailable("unknown_grouping", "Supply evidenced team, value team and unit kind.")
    if observed["disposition"] in {"below", "unresolved"} or (
        report["intent_only"] and observed.get("intent_backed") is not True
    ):
        return unavailable(
            "incompatible_history", "Supply an eligible target at its counting floor."
        )
    if target.get("comparison_complete") is not True or matching - set(comparable) - set(
        exclusions
    ):
        return unavailable(
            "incomplete_history", "Enumerate every matching class member and exclusion."
        )
    material_gaps = [
        g
        for g in gaps
        if not any(
            label in g.casefold() for label in ("board status", "project fields unavailable")
        )
    ]
    if material_gaps or missing_duration:
        return unavailable("incomplete_history", "Resolve membership and timestamp coverage gaps.")
    anchor_key = "active_start_at"
    if request == "remaining_time":
        as_of = _instant(target.get("as_of_at"))
        if (
            not observed.get("started_at")
            or not _instant(observed["started_at"]) < as_of <= acquired
        ):
            raise ForecastError("invalid remaining-time observation")
        return unavailable(
            "in_progress_requires_residual_model",
            "Supply a separately validated age-conditioned remaining-duration model.",
        )
    if request == "planned_start":
        anchor_key = "planned_start_at"
        if (
            observed["state"] != "open"
            or observed.get("started_at")
            or observed.get("completed_at")
        ):
            raise ForecastError("planned target already started")
        anchor = _instant(target.get(anchor_key))
        if anchor < acquired:
            raise ForecastError("planned start precedes acquisition")
    else:
        if not observed.get("started_at") or not target.get(anchor_key):
            return unavailable("missing_start", "Supply the target's evidenced active start.")
        anchor = _instant(target[anchor_key])
        if anchor != _instant(observed["started_at"]):
            raise ForecastError("start anchor contradicts report")
    if end > anchor:
        raise ForecastError("history follows forecast anchor")
    if any(rows[i].get("coverage_gaps") for i in comparable):
        return unavailable("incomplete_history", "Resolve historical row coverage gaps.")
    if any(i == identity for i in comparable):
        raise ForecastError("target cannot supply its own history")
    if len(durations) < 11:
        return unavailable(
            "insufficient_sample", "Supply eleven measurable comparable completions."
        )
    durations.sort()
    p50, p75 = (durations[math.ceil(p * len(durations)) - 1] for p in (0.5, 0.75))
    try:
        earlier = (anchor + timedelta(days=p50)).isoformat()
        later = (anchor + timedelta(days=p75)).isoformat()
    except OverflowError:
        raise ForecastError("forecast date exceeds supported range") from None
    result.update(
        status="available",
        p50_days=p50,
        p75_days=p75,
        earlier_at=earlier,
        later_at=later,
        **{anchor_key: anchor.isoformat()},
        method="single-unit-empirical-nearest-rank-p50-p75",
    )
    return result


def render_html(result: dict[str, Any]) -> str:
    """Render the range and its evidence as readable offline HTML."""

    def text(value: Any) -> str:
        return escape(str(value))

    if result["status"] == "available":
        headline = f"{text(result['earlier_at'])} – {text(result['later_at'])}"
        answer = (
            f"<p>Historical median (p50) {text(result['p50_days'])} days · "
            f"Historical p75 {text(result['p75_days'])} days</p>"
        )
    else:
        headline = "Forecast unavailable"
        answer = f"<p>{text(result['reason'])}</p><p>{text(result['remedy'])}</p>"
    label = (
        "Conditional planned-start scenario"
        if result["request_kind"] == "planned_start"
        else (
            "As-of-start historical range"
            if result["request_kind"] == "as_of_start"
            else "Remaining-time request"
        )
    )
    deadline = result.get("fixed_business_date")
    scope = " · ".join(str(v) for v in result["scope"].values() if v is not None)
    anchor = result.get("active_start_at") or result.get("planned_start_at") or "Unavailable"
    gaps = " · ".join(result["coverage_gaps"]) or "No coverage gap reported."
    details = text(
        json.dumps(
            {
                "included_ids": result["included_ids"],
                "excluded": result["excluded"],
                "observations": result.get("observations", {}),
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    deadline_text = text(deadline) if deadline else "No fixed date supplied"
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Delivery forecast</title>
<style>
body{{font:17px/1.55 system-ui,sans-serif;margin:0;background:#f4f6f8;color:#172331}}
main{{max-width:1000px;margin:auto;padding:32px 24px}}
h1{{font-size:clamp(1.5rem,4vw,2.5rem);overflow-wrap:anywhere}}
section{{padding:24px;background:white;border:1px solid #cbd5df;border-radius:8px;margin:20px 0}}
dt{{font-weight:700;margin-top:16px}}dd{{margin:4px 0;overflow-wrap:anywhere}}
pre{{white-space:pre-wrap;overflow-wrap:anywhere}}summary{{cursor:pointer}}
</style><main><header><p>{text(label)}</p><h1>{headline}</h1>{answer}
<p>{result["n"]} comparable completions · requires 11</p></header>
<section><h2>Work and business date</h2><dl>
<dt>Target</dt><dd>{text(result["target_id"])}</dd>
<dt>Value team · team · kind</dt>
<dd>{text(result["value_team"])} · {text(result["team"])} · {text(result["item_kind"])}</dd>
<dt>Provider selection</dt><dd>{text(scope)}</dd>
<dt>Fixed business date</dt><dd>{deadline_text}</dd></dl></section>
<section><h2>Evidence and assumptions</h2><dl>
<dt>Reference start</dt><dd>{text(anchor)}</dd>
<dt>History window (end excluded)</dt>
<dd>{text(result["window_start"])} to {text(result["window_end"])}</dd>
<dt>Acquired</dt><dd>{text(result["acquired_at"])}</dd>
<dt>Comparison assumption</dt><dd>{text(result["comparison_class"])}</dd>
<dt>Sample support</dt><dd>{text(SUPPORT)}</dd>
<dt>Coverage</dt><dd>{text(gaps)}</dd></dl>
<details><summary>Sample identities and exclusions</summary><pre>{details}</pre></details>
</section></main></html>"""


def main(argv: list[str] | None = None, *, expected_provider: str | None = None) -> int:
    """Read two bounded local artifacts and print one forecast result."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="strict")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--format", choices=("json", "html"), default="json")
    args = parser.parse_args(argv)
    try:
        from delivery_observation import read_json

        report = read_json(args.report)
        if expected_provider and (
            not isinstance(report.get("scope"), dict)
            or report["scope"].get("provider") != expected_provider
        ):
            raise ForecastError("report belongs to another provider")
        result = build_forecast(report, read_json(args.target))
        print(render_html(result) if args.format == "html" else json.dumps(result))
        return 0
    except ForecastError as exc:
        print(str(exc), file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, ImportError, OverflowError):
        print("forecast input could not be validated", file=sys.stderr)
    return 2
