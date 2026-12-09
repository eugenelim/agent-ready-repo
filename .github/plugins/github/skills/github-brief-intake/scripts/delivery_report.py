"""Compute and render one organization’s read-only delivery observations."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime
from html import escape
from typing import Any

Row = dict[str, Any]


class ReportError(ValueError):
    """Safe diagnostic for a known report validation failure."""


def _instant(value: str) -> datetime:
    """Require an unambiguous acquisition or event instant."""
    if not isinstance(value, str):
        raise ReportError("expected an offset-aware timestamp")
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ReportError("expected an offset-aware timestamp") from None
    if stamp.utcoffset() is None:
        raise ReportError("expected an offset-aware timestamp")
    return stamp


def _distribution(values: list[float]) -> Row:
    """Use nearest ranks only when the sample reaches the computed tail threshold."""
    sample = sorted(values)
    n = len(sample)
    return {
        "n": n,
        "range": [sample[0], sample[-1]] if n else [],
        "percentiles": {
            f"p{int(p * 100)}": sample[math.ceil(n * p) - 1]
            for p in (0.5, 0.75, 0.9)
            if n >= math.ceil(math.log1p(-0.95) / math.log(p))
        },
    }


def _cohort(item: Row) -> str:
    value = item.get("ai_assisted")
    if value is not None and type(value) is not bool:
        raise ReportError("invalid assistance evidence")
    return "unknown" if value is None else ("tagged" if value else "untagged")


def _summary(rows: list[Row]) -> Row:
    """Count unique deliverables and separate completed work from measurable durations."""
    completed = [row for row in rows if row["completed_in_window"]]
    cycle = _distribution([
        row["cycle_days"] for row in completed if row["cycle_days"] is not None
    ])
    teams = {
        (row.get("value_team"), row.get("team"))
        for row in completed
        if row["cycle_days"] is not None
    }
    if len(teams) > 1 or any(not team for _, team in teams):
        cycle["percentiles"] = {}
        cycle["qualification"] = "Multiple or unknown teams; see team-level samples"
    elif not cycle["percentiles"]:
        cycle["qualification"] = "Thin sample"
    else:
        cycle["qualification"] = "Sample-qualified"
    return {
        "items": len(rows),
        "done": sum(row["state"] == "done" for row in rows),
        "throughput": len(completed),
        "cycle_days": cycle,
        "missing_durations": len(completed) - cycle["n"],
    }


def _story_cohorts(rows: list[Row]) -> Row:
    """Keep each story and its duration in its observed assistance cohort."""
    return {
        name: _summary([r for r in rows if r.get("item_kind") == "story" and r["cohort"] == name])
        for name in ("tagged", "untagged", "unknown")
    }


def build_report(
    items: list[Row],
    *,
    acquired_at: str,
    window_start: str,
    window_end: str,
    intent_only: bool = False,
    scope: dict[str, str] | None = None,
    coverage_gaps: list[str] | None = None,
) -> Row:
    """Report a deduplicated scope as of acquisition and completions in one window."""
    acquired, start, end = map(_instant, (acquired_at, window_start, window_end))
    if start >= end or end > acquired:
        raise ReportError("window must end at or before acquisition and follow its start")
    seen: dict[str, Row] = {}
    rows: list[Row] = []
    excluded: list[Row] = []
    groups: dict[tuple[str, ...], list[Row]] = defaultdict(list)
    for item in items:
        identity = item["id"]
        if not isinstance(identity, str) or not identity:
            raise ReportError("missing work identity")
        if identity in seen:
            if seen[identity] != item:
                raise ReportError("conflicting observations for one identity")
            continue
        seen[identity] = item
        origin = item["disposition"]
        if origin not in {"native", "at-or-above", "below", "unresolved"}:
            raise ReportError("unknown counting disposition")
        if origin in {"unresolved", "below"} or (
            intent_only and item.get("intent_backed") is not True
        ):
            excluded.append({
                "id": identity,
                "reason": origin if origin in {"below", "unresolved"} else "outside intent filter",
            })
            continue
        state = item["state"]
        if state not in {"open", "active", "done", "unknown"}:
            raise ReportError("unknown lifecycle state")
        began = _instant(item["started_at"]) if item.get("started_at") else None
        finished = _instant(item["completed_at"]) if item.get("completed_at") else None
        if (
            (finished and finished > acquired)
            or (began and began > acquired)
            or (began and finished and began > finished)
        ):
            raise ReportError("event chronology contradicts acquisition")
        stop = finished if state == "done" else acquired
        elapsed = (stop - began).total_seconds() / 86400 if began and stop else None
        row = {
            **item,
            "cohort": _cohort(item),
            "elapsed_days": elapsed,
            "cycle_days": (finished - began).total_seconds() / 86400
            if began and finished
            else None,
            "completed_in_window": bool(finished and start <= finished < end),
        }
        rows.append(row)
        groups[
            tuple(row.get(key) or "Unspecified" for key in ("value_team", "team", "epic"))
        ].append(row)
    stories = [r for r in rows if r.get("item_kind") == "story"]
    team_rows: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for (value_team, team, _), group in groups.items():
        team_rows[value_team, team].extend(group)
    return {
        "scope": dict(scope or {}),
        "coverage_gaps": list(coverage_gaps or []),
        "story_count": len(stories),
        "acquired_at": acquired_at,
        "window_start": window_start,
        "window_end": window_end,
        "intent_only": intent_only,
        **_summary(rows),
        "rows": sorted(rows, key=lambda r: r["id"]),
        "excluded": sorted(excluded, key=lambda r: r["id"]),
        "groups": [
            {
                "value_team": key[0],
                "team": key[1],
                "epic": key[2],
                **_summary(group),
                "stories": sum(r.get("item_kind") == "story" for r in group),
                "ai_tagged": sum(
                    r.get("item_kind") == "story" and r["cohort"] == "tagged" for r in group
                ),
                "ai_unknown": sum(
                    r.get("item_kind") == "story" and r["cohort"] == "unknown" for r in group
                ),
            }
            for key, group in sorted(groups.items())
        ],
        "team_cohorts": [
            {"value_team": key[0], "team": key[1], "cohorts": _story_cohorts(group)}
            for key, group in sorted(team_rows.items())
        ],
        "ai_cohorts": _story_cohorts(stories),
    }


def _table(columns: tuple[str, ...], rows: list[list[Any]]) -> str:
    """Escape every provider-controlled cell and preserve table semantics."""
    header = "".join(f'<th scope="col">{escape(c)}</th>' for c in columns)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>" for row in rows
    )
    return (
        f'<div class="scroll"><table><thead><tr>{header}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def _cycles(dist: Row) -> str:
    n = dist["n"]
    if not n:
        return "No measured completions (n=0)"
    bounds = "–".join(f"{v:.2f}" for v in dist["range"])
    ranks = ", ".join(f"{k} {v:.2f}d" for k, v in dist["percentiles"].items())
    return f"{dist['qualification']} · {bounds}d range · n={n}" + (f" · {ranks}" if ranks else "")


def render_html(report: Row) -> str:
    """Render an offline report without scripts or third-party resources."""
    teams = _table(
        (
            "Value team",
            "Team",
            "Epic",
            "Done / scope",
            "Stories",
            "Tagged",
            "Tag unknown",
            "Cycle time",
        ),
        [
            [
                g["value_team"],
                g["team"],
                g["epic"],
                f"{g['done']} / {g['items']}",
                g["stories"],
                g["ai_tagged"],
                g["ai_unknown"],
                _cycles(g["cycle_days"]),
            ]
            for g in report["groups"]
        ],
    )
    cohorts = _table(
        (
            "Value team",
            "Team",
            "AI-assisted tag",
            "Stories",
            "Completed in window",
            "Missing duration",
            "Cycle time",
        ),
        [
            [
                group["value_team"],
                group["team"],
                name.title(),
                cohort["items"],
                cohort["throughput"],
                cohort["missing_durations"],
                _cycles(cohort["cycle_days"]),
            ]
            for group in report["team_cohorts"]
            for name, cohort in group["cohorts"].items()
        ],
    )
    details = []
    for r in report["rows"]:
        owners = r.get("assignees")
        block = {True: "Blocked", False: "Clear", None: "Unknown"}[r.get("blocked")]
        if r.get("blocked"):
            parts = [block, *r.get("blocker_ids", [])]
            if r.get("blocker_evidence_at"):
                parts.append(f"observed {r['blocker_evidence_at']}")
            block = " · ".join(parts)
        details.append([
            r["id"],
            r["state"],
            r.get("board_status") or "Unknown",
            "Unknown" if owners is None else ", ".join(owners) or "Unassigned",
            block,
            r.get("reported_waiting") or "—",
            r.get("evidence_at") or "—",
            "Unknown" if r["elapsed_days"] is None else f"{r['elapsed_days']:.2f}d",
            r["cohort"],
            ", ".join(r.get("coverage_gaps", [])) or "—",
        ])
    stories = _table(
        (
            "Work item",
            "State",
            "Board status",
            "Assignment",
            "Blocking",
            "Reported waiting",
            "Waiting note time",
            "Elapsed",
            "AI tag",
            "Coverage gaps",
        ),
        details,
    )
    exclusions = _table(("Item", "Reason"), [[r["id"], r["reason"]] for r in report["excluded"]])
    gaps = ", ".join(report.get("coverage_gaps", []))
    scope = " · ".join(str(v) for v in report.get("scope", {}).values() if v)
    scope_label = f"<p>{escape(scope)}</p>" if scope else ""
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Delivery and flow</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;background:#f4f6f4;color:#162c2b;font:16px/1.5 system-ui,sans-serif}}
main{{max-width:1380px;margin:auto;padding:clamp(18px,4vw,56px)}}
h1{{font-size:clamp(36px,5vw,60px);letter-spacing:-.045em;margin:0}}
h2{{margin:32px 0 8px;font-size:24px}}
p{{margin:6px 0 16px}}
header{{border-bottom:3px solid #13705a;padding-bottom:20px}}
.summary{{font-size:20px;font-weight:600}}
.scroll{{overflow-x:auto;background:white;border:1px solid #b9ccc4}}
table{{width:100%;border-collapse:collapse;text-align:left}}
th,td{{padding:10px 12px;border-bottom:1px solid #dbe3df}}
th{{background:#e1ede7;white-space:nowrap}}caption{{text-align:left}}
</style><main><header><h1>Delivery and flow</h1>{scope_label}
<p>Acquired {escape(report["acquired_at"])}</p>
<p>Window {escape(report["window_start"])} to {escape(report["window_end"])} (end excluded)</p>
</header>
<p class="summary">{report["items"]} in scope · {report["throughput"]} completed in window</p>
<p>Cycle time: {_cycles(report["cycle_days"])}.
Missing duration for {report["missing_durations"]} completions.</p>
<h2>Progress by team and epic</h2>{teams}
<h2>AI assistance</h2>
<p>{report["story_count"]} stories.
Tag coverage and observed cycle times do not measure time saved.</p>{cohorts}
<h2>Work items</h2>{stories}<h2>Coverage</h2><p>{escape(gaps) or "No scope-wide gap reported."}</p>
<p>{len(report["excluded"])} excluded from the counts.</p>
{exclusions if report["excluded"] else ""}</main></html>"""
