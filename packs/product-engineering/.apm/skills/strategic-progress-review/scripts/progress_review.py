"""Render a local strategic progress review as JSON or offline HTML."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tomllib
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from html import escape
from pathlib import Path
from typing import Any

from file_safety import (
    UnsafeContentError,
    list_confined_regular_files,
    read_confined_regular_file,
    validate_confined_directory,
)

MAX_BYTES = 4 * 1024 * 1024
MAX_INTENTS = 1000
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
OBSERVATION_FIELDS = {"measure", "baseline", "observed_value", "source", "observed_at", "owner"}


class ReviewError(ValueError):
    """An input failure whose message is safe to display."""


def instant(value: Any) -> datetime:
    """Parse an explicit offset-aware instant."""
    if not isinstance(value, str):
        raise ReviewError("invalid evidence timestamp")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ReviewError("invalid evidence timestamp") from None
    if result.tzinfo is None:
        raise ReviewError("evidence timestamp requires an offset")
    try:
        return result.astimezone(UTC)
    except (ValueError, OverflowError):
        raise ReviewError("evidence timestamp is outside the supported range") from None


def text(value: Any) -> bool:
    """Recognize a bounded nonempty supplied text value."""
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 65536


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject duplicate JSON keys before evidence can be overwritten."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ReviewError("duplicate JSON key in review input")
        result[key] = value
    return result


def finite_number(value: str) -> float:
    """Reject JSON numeric spellings that cannot be represented as finite values."""
    result = float(value)
    if not math.isfinite(result):
        raise ReviewError("non-finite JSON number")
    return result


def read_json(root: Path, path: Path) -> dict[str, Any]:
    """Read one confined, bounded JSON object with unique keys."""
    value = json.loads(
        read_confined_regular_file(root, path, max_bytes=MAX_BYTES),
        object_pairs_hook=unique_object,
        parse_constant=finite_number,
        parse_float=finite_number,
    )
    if not isinstance(value, dict):
        raise ReviewError("review input must be an object")
    return value


def product_directory(repo: Path, external_root: Path | None) -> tuple[Path, Path]:
    """Resolve product output relative to its configuration's own location."""
    config = repo / "agentbundle-layout.toml"
    config_root = repo
    configured = None
    if config.exists() or config.is_symlink():
        data = tomllib.loads(read_confined_regular_file(repo, config, max_bytes=65536).decode())
        product = data.get("product", {})
        if not isinstance(product, dict):
            raise ReviewError("invalid product layout table")
        configured = product.get("output_dir")
    if configured is None:
        config_root = Path.home() / ".agentbundle"
        config = config_root / "agentbundle-layout.toml"
        if config.exists() or config.is_symlink():
            data = tomllib.loads(
                read_confined_regular_file(config_root, config, max_bytes=65536).decode()
            )
            product = data.get("product", {})
            if not isinstance(product, dict):
                raise ReviewError("invalid product layout table")
            configured = product.get("output_dir")
    if not text(configured):
        raise ReviewError("missing [product] output_dir in agentbundle-layout.toml")
    path = Path(configured).expanduser()
    if ".." in path.parts:
        raise ReviewError("product output_dir contains a parent segment")
    if not path.is_absolute():
        if config_root != repo:
            raise ReviewError("user-profile product output_dir requires an absolute path")
        path = repo / path
    boundary = repo
    if not path.is_relative_to(repo):
        if external_root is None:
            raise ReviewError("external product output_dir requires --product-root")
        boundary = external_root
    validate_confined_directory(boundary, path)
    return boundary, path / "intents"


def unfenced_lines(content: str) -> Iterator[tuple[int, str]]:
    """Yield literal Markdown lines outside fenced code with original offsets."""
    offset = 0
    fence = ""
    for line in content.splitlines(keepends=True):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            token = marker[1]
            if not fence:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = ""
        elif not fence:
            yield offset, line
        offset += len(line)


def declarations(root: Path, directory: Path, slugs: list[str]) -> list[dict[str, Any]]:
    """Read every selected declaration, retaining absent and malformed members."""
    indexed: dict[str, list[str]] = {slug: [] for slug in slugs}
    if directory.exists() or directory.is_symlink():
        paths = list_confined_regular_files(
            root, directory, max_files=10000, max_depth=8, max_entries=12000
        )
        if len(paths) > 10000:
            raise ReviewError("intent tree exceeds file limit")
        total = 0
        for path in paths:
            if path.suffix != ".md":
                continue
            raw = read_confined_regular_file(root, path, max_bytes=MAX_BYTES)
            total += len(raw)
            if total > 32 * MAX_BYTES:
                raise ReviewError("intent tree exceeds byte limit")
            content = raw.decode("utf-8")
            preamble = []
            for _, line in unfenced_lines(content):
                if line.startswith("## "):
                    break
                preamble.append(line)
            found = re.findall(
                r"^- \*\*Slug:\*\*\s*\x60?([a-z0-9-]+)\x60?\s*$",
                "".join(preamble),
                re.M,
            )
            for slug in found:
                if slug in indexed:
                    indexed[slug].append(content)
    result = []
    for slug in slugs:
        matches = indexed[slug]
        item: dict[str, Any] = {"slug": slug}
        if len(matches) != 1:
            item["declaration_error"] = (
                "Intent unavailable" if not matches else "Ambiguous intent slug"
            )
        else:
            sections = [
                (line.strip(), offset, offset + len(line))
                for offset, line in unfenced_lines(matches[0])
                if line.startswith("## ")
            ]
            outcomes = [i for i, section in enumerate(sections) if section[0] == "## Outcome"]
            if len(outcomes) != 1:
                item["declaration_error"] = "Outcome section unavailable"
            else:
                index = outcomes[0]
                start = sections[index][2]
                end = sections[index + 1][1] if index + 1 < len(sections) else len(matches[0])
                body = matches[0][start:end]
                if body.strip():
                    item["declared_outcome"] = body
                else:
                    item["declaration_error"] = "Outcome section unavailable"
        result.append(item)
    return result


def calendar_date(value: Any) -> str:
    """Validate a calendar business date without assigning a timezone."""
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ReviewError("invalid fixed business date")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ReviewError("invalid fixed business date") from None
    return value


def valid_scope(value: Any) -> bool:
    """Recognize a complete selection emitted by either independent provider."""
    if not isinstance(value, dict):
        return False
    if value.get("provider") == "jira":
        return (
            set(value) == {"provider", "site", "project", "effective_scope"}
            and text(value["site"])
            and text(value["project"])
            and value["effective_scope"] == "project"
        )
    if value.get("provider") == "github":
        return (
            set(value) == {"provider", "repository", "project_id", "effective_scope"}
            and text(value["repository"])
            and (value["project_id"] is None or text(value["project_id"]))
            and value["effective_scope"] in {"project", "repository", "repository-fallback"}
        )
    return False


def forecast_result(value: Any, subject: dict[str, Any]) -> dict[str, Any]:
    """Validate the portable forecast boundary and preserve the supplied evidence."""
    if value is None:
        return {"status": "unavailable", "reason": "No delivery forecast supplied"}
    if (
        not isinstance(value, dict)
        or type(value.get("envelope_version")) is not int
        or value["envelope_version"] != 1
    ):
        return {"status": "unavailable", "reason": "Unsupported forecast result version"}
    if value.get("scope") != subject["scope"] or value.get("target_id") != subject["target_id"]:
        return {"status": "unavailable", "reason": "Forecast subject mismatch"}
    required = {
        "value_team",
        "team",
        "item_kind",
        "request_kind",
        "acquired_at",
        "window_start",
        "window_end",
        "rendered_at",
        "intent_only",
        "included_ids",
        "excluded",
        "n",
        "required_n",
        "comparison_class",
        "assumptions",
        "coverage_gaps",
    }
    if (
        not required <= value.keys()
        or not isinstance(value.get("status"), str)
        or value["status"] not in {"available", "unavailable"}
    ):
        return {"status": "unavailable", "reason": "Invalid forecast result"}
    try:
        if value["request_kind"] not in {"as_of_start", "planned_start", "remaining_time"}:
            raise ReviewError("invalid forecast request")
        acquired = instant(value["acquired_at"])
        if instant(value["rendered_at"]) < acquired:
            raise ReviewError("invalid forecast render time")
        if "fixed_business_date" in value:
            calendar_date(value["fixed_business_date"])
        window_start, window_end = instant(value["window_start"]), instant(value["window_end"])
        if not window_start < window_end <= acquired:
            raise ReviewError("invalid forecast history")
        for key in ("included_ids", "excluded", "assumptions", "coverage_gaps"):
            if not isinstance(value[key], list):
                raise ReviewError("invalid forecast evidence")
        for key in ("included_ids", "assumptions", "coverage_gaps"):
            if any(not text(item) for item in value[key]):
                raise ReviewError("invalid forecast evidence text")
        if type(value["intent_only"]) is not bool or not text(value["comparison_class"]):
            raise ReviewError("invalid forecast comparison")
        if (
            type(value["n"]) is not int
            or value["n"] < 0
            or type(value["required_n"]) is not int
            or value["required_n"] != 11
        ):
            raise ReviewError("invalid forecast sample")
        if (
            len(value["included_ids"]) != value["n"]
            or len(set(value["included_ids"])) != value["n"]
        ):
            raise ReviewError("invalid forecast sample identities")
        if value["status"] == "available":
            earlier, later = instant(value["earlier_at"]), instant(value["later_at"])
            if earlier > later or value["n"] < 11:
                raise ReviewError("invalid forecast range")
            if value.get("method") != "single-unit-empirical-nearest-rank-p50-p75":
                raise ReviewError("invalid forecast method")
            anchor_key = (
                "planned_start_at"
                if value["request_kind"] == "planned_start"
                else "active_start_at"
            )
            if value["request_kind"] == "remaining_time":
                raise ReviewError("remaining-time forecast unsupported")
            anchor = instant(value[anchor_key])
            if window_end > anchor:
                raise ReviewError("forecast history follows anchor")
            if value["request_kind"] == "planned_start" and anchor < acquired:
                raise ReviewError("planned start precedes acquisition")
            for key in ("p50_days", "p75_days"):
                if (
                    type(value.get(key)) not in (int, float)
                    or not math.isfinite(value[key])
                    or value[key] < 0
                ):
                    raise ReviewError("invalid forecast duration")
            if (
                anchor + timedelta(days=value["p50_days"]) != earlier
                or anchor + timedelta(days=value["p75_days"]) != later
            ):
                raise ReviewError("forecast endpoints disagree with durations")
        elif (
            not text(value.get("reason"))
            or not text(value.get("remedy"))
            or {"earlier_at", "later_at", "p50_days", "p75_days"} & value.keys()
        ):
            raise ReviewError("invalid forecast refusal")
    except (KeyError, TypeError, ValueError, OverflowError):
        return {"status": "unavailable", "reason": "Invalid forecast result"}
    return value


def build_review(
    repo: Path, data: dict[str, Any], now: datetime, product_root: Path | None = None
) -> dict[str, Any]:
    """Validate supplied observations and compose an enumerable review."""
    allowed = {
        "version",
        "intent_slugs",
        "delivery_scope",
        "forecast",
        "fixed_business_date",
        "risks",
        "observations",
    }
    if set(data) - allowed or type(data.get("version")) is not int or data["version"] != 1:
        raise ReviewError("unsupported review input fields or version")
    slugs = data.get("intent_slugs")
    if (
        not isinstance(slugs, list)
        or not 0 < len(slugs) <= MAX_INTENTS
        or any(not isinstance(s, str) or not SLUG.fullmatch(s) for s in slugs)
        or len(set(slugs)) != len(slugs)
    ):
        raise ReviewError("intent scope requires unique valid slugs")
    subject = data.get("delivery_scope")
    if (
        not isinstance(subject, dict)
        or set(subject) != {"target_id", "scope"}
        or not text(subject["target_id"])
        or not valid_scope(subject["scope"])
    ):
        raise ReviewError("invalid delivery scope")
    observations = data.get("observations", {})
    if not isinstance(observations, dict) or set(observations) - set(slugs):
        raise ReviewError("observation outside intent scope")
    for record in observations.values():
        if (
            not isinstance(record, dict)
            or set(record) != OBSERVATION_FIELDS
            or not all(text(v) for v in record.values())
        ):
            raise ReviewError("invalid outcome observation fields")
        if instant(record["observed_at"]) > now:
            raise ReviewError("outcome observation is after review time")
    risks = data.get("risks", [])
    if not isinstance(risks, list) or any(not text(risk) for risk in risks):
        raise ReviewError("invalid review risks")
    fixed = calendar_date(data["fixed_business_date"]) if "fixed_business_date" in data else None
    delivery = forecast_result(data.get("forecast"), subject)
    if "fixed_business_date" in delivery:
        forecast_date = calendar_date(delivery["fixed_business_date"])
        if fixed and forecast_date != fixed:
            raise ReviewError("conflicting fixed business dates")
        fixed = forecast_date
    boundary, directory = product_directory(repo, product_root)
    outcomes = declarations(boundary, directory, slugs)
    for item in outcomes:
        item["observation"] = observations.get(item["slug"])
    return {
        "version": 1,
        "generated_at": now.isoformat(),
        "intent_slugs": slugs,
        "delivery_scope": subject,
        "delivery": delivery,
        "fixed_business_date": fixed,
        "risks": risks,
        "outcomes": outcomes,
    }


def render_html(report: dict[str, Any]) -> str:
    """Render both answers as one offline, escaped, responsive document."""

    def plain(value: Any) -> str:
        return escape(str(value))

    delivery = report["delivery"]
    if delivery["status"] == "available":
        delivery_body = (
            '<h3>Forecast range</h3><p class="range">'
            f"p50 {plain(delivery['earlier_at'])} — p75 {plain(delivery['later_at'])}</p>"
        )
    else:
        delivery_body = (
            "<h3>Delivery forecast unavailable</h3><p>" + plain(delivery["reason"]) + "</p>"
        )
    if "envelope_version" in delivery:
        evidence_keys = (
            "target_id",
            "value_team",
            "team",
            "item_kind",
            "n",
            "required_n",
            "request_kind",
            "active_start_at",
            "planned_start_at",
            "acquired_at",
            "window_start",
            "window_end",
            "comparison_class",
            "method",
            "remedy",
        )
        delivery_body += (
            "<dl>"
            + "".join(
                "<dt>"
                + plain(key.replace("_", " ").capitalize())
                + "</dt><dd>"
                + plain(delivery[key])
                + "</dd>"
                for key in evidence_keys
                if key in delivery
            )
            + "</dl>"
        )
        for field in ("assumptions", "coverage_gaps"):
            delivery_body += "<h3>" + plain(field.replace("_", " ").capitalize()) + "</h3>"
            values = delivery[field]
            delivery_body += (
                "<ul>" + "".join("<li>" + plain(v) + "</li>" for v in values) + "</ul>"
                if values
                else "<p>None supplied</p>"
            )
        delivery_body += (
            "<p>The sample floor concerns support for sampling a historical tail. "
            "Future delivery coverage and forecast calibration remain unvalidated.</p>"
        )
    delivery_body += (
        "<details><summary>Full delivery evidence</summary><pre>"
        + plain(json.dumps(delivery, ensure_ascii=False, indent=2))
        + "</pre></details>"
    )
    outcome_body = ""
    for item in report["outcomes"]:
        declaration = item.get("declared_outcome")
        body = (
            "<pre>" + plain(declaration) + "</pre>"
            if declaration
            else "<p>" + plain(item["declaration_error"]) + "</p>"
        )
        record = item["observation"]
        if record:
            body += (
                "<h4>Supplied outcome observation</h4><dl>"
                + "".join(
                    "<dt>"
                    + plain(key.replace("_", " ").capitalize())
                    + "</dt><dd>"
                    + plain(value)
                    + "</dd>"
                    for key, value in record.items()
                )
                + "</dl>"
            )
        else:
            body += '<p class="absence">No outcome observation supplied</p>'
        outcome_body += (
            "<article><h3>"
            + plain(item["slug"])
            + "</h3><h4>Declared outcome</h4>"
            + body
            + "</article>"
        )
    risks = (
        "<ul>" + "".join("<li>" + plain(r) + "</li>" for r in report["risks"]) + "</ul>"
        if report["risks"]
        else "<p>No risks supplied</p>"
    )
    scope = plain(json.dumps(report["delivery_scope"], ensure_ascii=False))
    fixed = (
        plain(report["fixed_business_date"])
        if report["fixed_business_date"]
        else "No fixed date supplied"
    )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Strategic progress review</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;
background:#f4f2ec;
color:#202d37;
font:17px/1.6 system-ui,sans-serif}}

main{{max-width:1100px;
margin:auto;
padding:clamp(18px,4vw,56px)}}
header{{border-bottom:3px solid #236b65;
padding-bottom:24px}}

h1{{font-size:clamp(2rem,5vw,3.4rem);
line-height:1.1}}
h2{{font-size:1.8rem}}
h3{{margin-top:0}}

section{{margin-top:36px}}
article{{padding:24px;
background:white;
border:1px solid #c7d0cd;
margin:20px 0}}

p,li,dd,pre,h1,h2,h3,h4{{overflow-wrap:anywhere}}
pre{{white-space:pre-wrap;
font:inherit;
background:#edf1ef;
padding:18px;
max-width:100%}}

dl{{display:grid;
grid-template-columns:minmax(100px,1fr) minmax(0,3fr);
gap:8px 20px}}
dt{{font-weight:650}}
dd{{margin:0}}

.range{{font-size:1.2rem;
font-weight:650}}
.absence{{background:#fff0ce;
padding:14px;
border-left:4px solid #855b00}}

summary{{cursor:pointer}}
@media(max-width:520px){{dl{{display:block}}
dd{{margin:0 0 12px}}
article{{padding:16px}}
}}

</style><main><header><h1>Strategic progress review</h1>
<p>Generated {plain(report["generated_at"])}</p>
<p>Intent scope · {plain(", ".join(report["intent_slugs"]))}</p></header>
<section><h2>Delivery</h2><p>{scope}</p>
<h3>Fixed business date</h3><p>{fixed}</p>{delivery_body}<h3>Known risks</h3>{risks}</section>
<section><h2>Outcomes</h2>{outcome_body}</section></main></html>"""


def main(argv: list[str] | None = None) -> int:
    """Validate local inputs and emit a review without persistent state."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="strict")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", required=True, type=Path)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--input-root", required=True, type=Path)
    parser.add_argument("--product-root", type=Path)
    parser.add_argument("--format", choices=("json", "html"), default="json")
    parser.add_argument("--now", help="Explicit review instant for a reproducible local report.")
    args = parser.parse_args(argv)
    try:
        repo = args.repo_root.absolute()
        validate_confined_directory(repo, repo)
        root = args.input_root.absolute()
        validate_confined_directory(root, root)
        input_path = args.input if args.input.is_absolute() else root / args.input
        data = read_json(root, input_path)
        now = instant(args.now) if args.now else datetime.now(UTC)
        report = build_review(
            repo, data, now, args.product_root.absolute() if args.product_root else None
        )
        print(
            render_html(report)
            if args.format == "html"
            else json.dumps(report, ensure_ascii=False)
        )
        return 0
    except ReviewError as exc:
        print(str(exc), file=sys.stderr)
    except (
        OSError,
        UnicodeError,
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
        UnsafeContentError,
    ):
        print("Unable to read valid confined review inputs", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
