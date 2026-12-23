"""Report unexplained state-changing or sensitive CloudTrail events."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e
import session_match

SENSITIVE = {
    "GetSessionToken",
    "GetFederationToken",
    "GetAuthorizationToken",
    "GetSecretValue",
    "GetPasswordData",
    "GetObject",
    "GetCredentialsForIdentity",
    "GetId",
    "GetLogEvents",
    "Decrypt",
    "GetFunction",
    "FilterLogEvents",
    "GetParameter",
    "GetParameters",
    "GetParametersByPath",
    "GetConsoleOutput",
    "GetQueryResults",
    "GetSnapshotBlock",
    "GetBucketPolicy",
    "BatchGetSecretValue",
    "GenerateDataKey",
    "GenerateDataKeyWithoutPlaintext",
    "GetParameterHistory",
}


def principal_strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in principal_strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in principal_strings(v)]
    return []


MAX_EVENTS_FILES = 64
MAX_CAPTURES = 64


def read_events(path: str) -> list:
    """Return the event rows of one events file, read under the per-file size limit."""
    raw = e.read_bytes(e.safe_path(path))
    events = e.load_json_line(b'{"data":' + raw + b"}")["data"]
    if isinstance(events, dict):
        events = events.get("Records", events.get("Events"))
    if not isinstance(events, list):
        raise ValueError()
    return events


def capture_events(captures: list, start: str, end: str, profile: dict) -> tuple[list, list]:
    """(events, seal digests) of the captures' `lookup-events` steps, events in argument order then
    chain order, refusing unless the steps cover `start`..`end` and repeat it after the settling
    delay.

    A gap would hide every event inside it, and a step outside the window would stand in for the
    window it does not read, so both refuse rather than report a quiet sweep.
    """
    if not (e.valid_time(start) and e.valid_time(end)) or start >= end:
        raise ValueError()
    win_start, win_end = session_match._time(start), session_match._time(end)
    steps, seals = [], []
    for folder in captures:
        sealed, _, found = session_match.lookup_steps(folder, profile)
        steps += found
        seals.append(sealed.info["seal_sha256"])
    settled = win_end + dt.timedelta(seconds=session_match.SETTLING_SECONDS)
    if (
        not steps
        or any(b < win_start or a > win_end for a, b, _, _ in steps)
        or not session_match.covers(
            [(a, b) for a, b, began, _ in steps if began >= settled], win_start, win_end
        )
    ):
        raise ValueError()
    return [event for _, _, _, events in steps for event in events], seals


def unique_events(events: list) -> list[tuple[dict, dict, str]]:
    """Pair each row with its inner event and ID, keeping the first of equal rows by ID.

    Rows sharing an ID that differ as parsed JSON raise ``ValueError``.
    """
    seen: dict[str, str] = {}
    result = []
    for row in events:
        if not isinstance(row, dict):
            raise ValueError()
        inner = (
            e.load_json_line(row["CloudTrailEvent"].encode("utf-8"))
            if "CloudTrailEvent" in row
            else {}
        )
        identity = row.get("eventID", row.get("EventId", inner.get("eventID")))
        if not isinstance(identity, str):
            raise ValueError()
        canonical = json.dumps(row, sort_keys=True)
        if identity in seen:
            if seen[identity] != canonical:
                raise ValueError()
            continue
        seen[identity] = canonical
        result.append((row, inner, identity))
    return result


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--json", action="store_true")
    p.add_argument("--events", action="append")
    p.add_argument("--capture", action="append")
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--journal", required=True)
    p.add_argument("--observer-tag")
    p.add_argument("--profile")
    args = p.parse_args()
    if args.capture is not None:
        # A capture is read against a window; loose events files carry none.
        bad = (
            args.events is not None
            or args.profile is None
            or args.start is None
            or args.end is None
            or len(args.capture) > MAX_CAPTURES
        )
    else:
        bad = (
            args.events is None
            or args.start is not None
            or args.end is not None
            or len(args.events) > MAX_EVENTS_FILES
        )
    if bad:
        p.error("")
    try:
        profile = e.parse_profile(args.profile) if args.profile else {}
        if "lane" in profile.get("missing_required", ()):
            raise ValueError()  # a lane profile with no valid lane checks nothing about the lane
        data = e.read_bytes(e.safe_path(args.journal))
        rows = bindings = None
        if profile.get("decisions_path"):
            path = Path(profile["decisions_path"])
            if not path.is_absolute():
                path = e.safe_path(args.profile).parent / path
            rows, bindings = e.decisions_context(path, lane=profile.get("lane"))
        checked = e.verify_journal(
            args.journal,
            environment=profile.get("environment"),
            lane=profile.get("lane"),
            never_touch=profile.get("never_touch", ()),
            decision_rows=rows,
            bindings=bindings,
        )
        if (
            not checked.ok
            or not e.verify_journal_bytes(
                data,
                environment=profile.get("environment"),
                lane=profile.get("lane"),
                never_touch=profile.get("never_touch", ()),
                decision_rows=rows,
                bindings=bindings,
            ).ok
        ):
            raise ValueError()
        # An `explain` line rests on a report this tool does not recheck, so its IDs are kept
        # apart: a read it covers is listed, never silently cleared, and a write still needs its
        # own `after` or `resolve`.
        known, by_explain = set(), set()
        for raw in data.split(b"\n")[:-1]:
            row = e.load_json_line(raw)
            if row["kind"] in ("after", "resolve", "explain"):
                target = by_explain if row["kind"] == "explain" else known
                target.update(row.get("event_ids", []))
                target.update(row.get("request_ids", []))
        seals = None
        if args.capture is not None:
            if not isinstance(profile.get("observer_identity"), str) or profile.get(
                "local_profile_mismatch"
            ):
                raise ValueError()
            events, seals = capture_events(args.capture, args.start, args.end, profile)
        else:
            events = [row for path in args.events for row in read_events(path)]
        findings, explain_only, observers = [], [], 0
        for row, inner, identity in unique_events(events):
            name = row.get("eventName", row.get("EventName", inner.get("eventName")))
            request = row.get("requestID", inner.get("requestID"))
            if (
                not isinstance(name, str)
                or request is not None
                and not isinstance(request, str)
                or e.WITHHELD_MARKER in (name, request, identity)
            ):
                raise ValueError()  # a withheld field the sweep classifies on cannot be judged
            principals = [
                row.get("userIdentity"),
                inner.get("userIdentity"),
                row.get("Username"),
                row.get("principal"),
                row.get("userName"),
                row.get("arn"),
            ]
            observer = bool(args.observer_tag) and any(
                ":assumed-role/" + args.observer_tag + "/" in s
                for s in principal_strings(principals)
            )
            absent = object()
            flag = next(
                (
                    obj[key]
                    for obj, key in ((row, "readOnly"), (row, "ReadOnly"), (inner, "readOnly"))
                    if key in obj
                ),
                absent,
            )
            if flag is absent:
                readonly = name.startswith(("Get", "List", "Describe", "Head"))
            else:
                if type(flag) is not bool and flag not in ("true", "false"):
                    raise ValueError()
                readonly = flag is True or flag == "true"
            sensitive = name in SENSITIVE or name.startswith("AssumeRole")
            if observer and readonly and not sensitive:
                observers += 1
                continue
            source = next(
                (
                    x
                    for x in (
                        row.get("eventSource"),
                        inner.get("eventSource"),
                        row.get("EventSource"),
                    )
                    if x is not None
                ),
                None,
            )
            if source is not None and not isinstance(source, str) or source == e.WITHHELD_MARKER:
                raise ValueError()
            if (
                name in e.IAM_USER_VERBS
                and profile.get("lane")
                and source in (None, "iam.amazonaws.com")
            ):
                findings.append({
                    "event_id": identity,
                    "event_name": name,
                    "reason": "lane-forbidden",
                    "event_source": source,
                })  # a lane uses roles: even a journalled one is a finding
            elif identity not in known and request not in known and (sensitive or not readonly):
                if not readonly:
                    findings.append({"event_id": identity, "event_name": name})
                elif identity in by_explain or request in by_explain:
                    explain_only.append({"event_id": identity, "event_name": name})
                else:
                    findings.append({"event_id": identity, "event_name": name})
        report = e.Report(
            errors=["unexplained events"] if findings else [],
            info={
                "findings": findings,
                "explain_only": explain_only,
                "observer_events": observers,
                **({} if seals is None else {"capture_seals": seals}),
            },
        )
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        OverflowError,
        RecursionError,
        UnicodeError,
        MemoryError,
    ):
        report = e.Report(errors=["invalid input"])
    print(
        json.dumps(
            {
                "ok": report.ok,
                "errors": report.errors,
                "warnings": report.warnings,
                "info": report.info,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
    )
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
