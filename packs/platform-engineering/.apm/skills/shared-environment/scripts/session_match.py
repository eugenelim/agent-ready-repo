"""Match the CloudTrail events of a booked window against the owner's session ledger and the
booking's expected events.

Offline and read-only: it reads sealed observer captures, a profile, the decisions record and the
ledger. It never prints a Session Manager session-ID prefix; the suffix (17 to 64 letters or
digits) is the only part of an ID it uses.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture_verify
import envlib as e
import session_log

# The settling delay: `references/aws.md` (LookupEvents) is its one home; this is the number it
# names, in seconds.
SETTLING_SECONDS = 15 * 60
SESSION_EVENTS = ("StartSession", "ResumeSession", "TerminateSession")
SUFFIX = re.compile(r".*-([A-Za-z0-9]{17,64})")
STAMP = "%Y-%m-%dT%H:%M:%SZ"
# Percent-decodings session_match makes when looking for the withheld marker.
MAX_DECODINGS = 16


def _time(text):
    return dt.datetime.strptime(text, STAMP).replace(tzinfo=dt.timezone.utc)  # noqa: UP017


def _event_time(value):
    """An event time from the CLI (ISO text with an offset, or epoch seconds) as an aware UTC
    datetime."""
    if type(value) in (int, float):
        return dt.datetime.fromtimestamp(value, dt.timezone.utc)  # noqa: UP017
    if not isinstance(value, str):
        raise ValueError()
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError()
    return parsed.astimezone(dt.timezone.utc)  # noqa: UP017


def _stamp(moment):
    return (
        moment.strftime(STAMP)
        if not moment.microsecond
        else moment.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    )


def covers(intervals, start, end):
    """True when closed intervals (a, b) together cover start..end with no gap.

    An interval that starts where the previous one ends, or one second after it, joins it:
    `lookup-events` bounds are inclusive at one-second resolution, so steps ending `..:59` and
    starting `:00..` leave no event out. The one-second join applies only after a step that
    reached the window start, never at the window start itself.
    """
    cursor, reached = start, False
    for a, b in sorted(intervals):
        slack = dt.timedelta(seconds=1) if reached else dt.timedelta(0)
        if a > cursor + slack:
            break
        cursor = max(cursor, b)
        reached = reached or b >= start
        if cursor >= end:
            return True
    return cursor >= end


def lookup_steps(folder, profile):
    """The `lookup-events` steps of one verified capture: (start, end, started_at, events).

    Any other option, a failed call or a paging marker refuses, and so does a capture taken by
    another observer, for another environment, or in another region than the profile names:
    `lookup-events` reads one account region, so a quiet capture of another proves nothing here.
    A lane is not bound: every lane of the environment shares that account region.
    Each output is read up to the capture's own output limit.
    """
    sealed = e.verify_seal(folder)
    chain = capture_verify.verify_capture(folder, sealing=True)
    if (
        not sealed.ok
        or not chain.ok
        or chain.info["end"].get("status") != "valid"
        or chain.info["begin"].get("observer_identity") != profile["observer_identity"]
        or chain.info["begin"].get("environment") != profile.get("environment")
    ):
        raise ValueError()
    rows, steps = chain.info["rows"], []
    for i, row in enumerate(rows):
        if row["kind"] != "call" or (row["service"], row["verb"]) != (
            "cloudtrail",
            "lookup-events",
        ):
            continue
        argv = row["argv"]
        if (
            row.get("exit_code") != 0
            or argv[3:7] != ["--region", profile.get("region"), "cloudtrail", "lookup-events"]
            or argv[-2:] != ["--output", "json"]
        ):
            raise ValueError()
        args = argv[7:-2]
        if len(args) != 4 or {args[0], args[2]} != {"--start-time", "--end-time"}:
            raise ValueError()
        given = {args[0]: args[1], args[2]: args[3]}
        if (
            not (e.valid_time(given["--start-time"]) and e.valid_time(given["--end-time"]))
            or given["--start-time"] >= given["--end-time"]
        ):
            raise ValueError()
        body = e.load_json_line(
            e.read_bytes(Path(folder) / row["stdout_file"]), limit=e.CAPTURE_FILE_LIMIT
        )
        if "NextToken" in body or not isinstance(body.get("Events"), list):
            raise ValueError()
        steps.append((
            _time(given["--start-time"]),
            _time(given["--end-time"]),
            _time(rows[i - 1]["utc"]),
            body["Events"],
        ))
    return sealed, chain, steps


def _inner(event):
    inner = event.get("CloudTrailEvent")
    parsed = e.load_json_line(inner.encode("utf-8")) if isinstance(inner, str) else {}
    return parsed if isinstance(parsed, dict) else {}


def _suffix(*values):
    for value in values:
        match = SUFFIX.fullmatch(value) if isinstance(value, str) else None
        if match:
            return match[1]
    return None


def _facts(event):
    """(id, name, time, searchable text, issuer role name, session suffix) of one event."""
    inner = _inner(event)
    ident, name = event.get("EventId"), event.get("EventName")
    if not isinstance(ident, str) or not isinstance(name, str):
        raise ValueError()
    when = _event_time(event.get("EventTime"))
    request, response = inner.get("requestParameters") or {}, inner.get("responseElements") or {}
    resources = [r.get("ARN") for r in inner.get("resources") or [] if isinstance(r, dict)]
    arns = [
        x.rsplit("session/", 1)[1]
        for x in resources
        if isinstance(x, str) and ":ssm:" in x and "session/" in x
    ]
    stream = response.get("streamUrl") if isinstance(response, dict) else None
    stream_id = (
        stream.split("data-channel/", 1)[1].split("?", 1)[0]
        if isinstance(stream, str) and "data-channel/" in stream
        else None
    )
    suffix = _suffix(
        request.get("sessionId") if isinstance(request, dict) else None,
        response.get("sessionId") if isinstance(response, dict) else None,
        stream_id,
        *arns,
    )
    text = json.dumps([event.get("Resources"), inner.get("resources"), request], sort_keys=True)
    issuer = ((inner.get("userIdentity") or {}).get("sessionContext") or {}).get(
        "sessionIssuer"
    ) or {}
    # Scope rests on these fields: a withheld one could hide the booked resource, the issuer or
    # the session, and the event would count as out of scope with nothing to show for it.
    judged = json.dumps(
        [ident, name, event.get("EventTime"), text, issuer, response, resources],
        sort_keys=True,
        default=str,
    )
    # The marker also counts inside percent-encoded hops, which a path may nest to any depth:
    # decode until nothing changes, and refuse text still changing after MAX_DECODINGS.
    for _ in range(MAX_DECODINGS + 1):
        if e.WITHHELD_MARKER in judged:
            raise ValueError()
        decoded = unquote(judged)
        if decoded == judged:
            break
        judged = decoded
    else:
        raise ValueError()
    return ident, name, when, text, issuer.get("userName"), suffix


def _has(text, token):
    return (
        re.search(r"(?<![A-Za-z0-9_-])" + re.escape(token) + r"(?![A-Za-z0-9_-])", text)
        is not None
    )


def match(captures, profile, ledger_bytes, decisions_path, booking_row, start, end):
    """The deterministic report (a dict) for one booked window, or ValueError when the inputs do
    not hold together."""
    decided = e.verify_decisions(decisions_path)
    book = decided.info["bookings"].get(booking_row) if decided.ok else None
    if (
        book is None
        or "expected_events" not in book
        or not (e.valid_time(start) and e.valid_time(end))
    ):
        raise ValueError()
    if start > book["starts_utc"] or end < book["ends_utc"] or start >= end:
        raise ValueError()
    declared = book["expected_events"]
    win_start, win_end = _time(start), _time(end)
    steps, files = [], []
    for folder in captures:
        sealed, chain, found = lookup_steps(folder, profile)
        steps += found
        root = Path(e.safe_path(folder))
        files += [
            {"file": root.name + "/" + n, "sha256": sha}
            for n, sha in (
                line.split("  ", 1)[::-1]
                for line in e.read_bytes(root / "SHA256SUMS").decode("utf-8").split("\n")
                if line
            )
        ]
    if not steps or not covers([(a, b) for a, b, _, _ in steps], win_start, win_end):
        raise ValueError()
    settled = win_end + dt.timedelta(seconds=SETTLING_SECONDS)
    if not covers([(a, b) for a, b, began, _ in steps if began >= settled], win_start, win_end):
        raise ValueError()
    merged = {}
    for _, _, _, events in steps:
        for event in events:
            if not isinstance(event, dict) or not isinstance(event.get("EventId"), str):
                raise ValueError()
            if merged.setdefault(event["EventId"], event) != event:
                raise ValueError()
    ledger = session_log.read_ledger(ledger_bytes)
    by_suffix = {row["id_suffix"]: row for row in ledger}
    facts = sorted((_facts(ev) for ev in merged.values()), key=lambda f: (f[2], f[0]))
    inside = [f for f in facts if win_start <= f[2] <= win_end]
    resources = declared["resources"]
    in_scope = {f[0] for f in inside if any(_has(f[3], r) for r in resources) or f[4] in resources}
    started = {f[5] for f in inside if f[0] in in_scope and f[1] == "StartSession" and f[5]}
    in_scope |= {f[0] for f in inside if f[5] and f[5] in started}
    listed, counts = [], {"matched": 0, "unmatched": 0, "void": 0, "out_of_scope": 0}
    for ident, name, when, _, _, suffix in inside:
        if ident not in in_scope:
            counts["out_of_scope"] += 1
            continue
        if name in declared["voids"]:
            status = "void"
        elif name in SESSION_EVENTS:
            line = by_suffix.get(suffix)
            status = (
                "matched"
                if line
                and line["kind"] in declared["session_kinds"]
                and "end_utc" in line
                and _time(line["start_utc"]) <= when <= _time(line["end_utc"])
                else "unmatched"
            )
        else:
            status = "matched" if name in declared["expected"] else "unmatched"
        counts[status] += 1
        listed.append({
            "event_id": ident,
            "name": name,
            "time": _stamp(when),
            "status": status,
            "id_suffix": suffix,
        })
    counts["out_of_scope"] += sum(1 for f in facts if f not in inside)
    lines = e._lines(e.read_bytes(decisions_path))
    return {
        "format": 1,
        "booking_row": booking_row,
        "booking_row_sha256": e.sha256_hex(lines[booking_row]),
        "window": {"start": start, "end": end},
        "files": sorted(files, key=lambda x: x["file"]),
        "ledger_sha256": e.sha256_hex(ledger_bytes),
        "counts": counts,
        "events": listed,
    }


def report_bytes(report):
    return e.canonical(report) + b"\n"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--capture", action="append", required=True)
    for key in ("profile", "ledger", "decisions", "start", "end", "report"):
        p.add_argument("--" + key, required=key != "report")
    p.add_argument("--booking-row", type=int, required=True)
    args = p.parse_args()
    try:
        profile = e.parse_profile(args.profile)
        if not isinstance(profile.get("observer_identity"), str) or profile.get(
            "local_profile_mismatch"
        ):
            raise ValueError()
        try:
            ledger = e.read_bytes(args.ledger)
        except FileNotFoundError:
            ledger = b""
        report = match(
            args.capture, profile, ledger, args.decisions, args.booking_row, args.start, args.end
        )
        raw = report_bytes(report)
        if args.report is None:
            sys.stdout.write(raw.decode("utf-8"))
        else:
            fd = os.open(args.report, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
            print(
                json.dumps(
                    {"counts": report["counts"], "report_sha256": e.sha256_hex(raw)},
                    sort_keys=True,
                )
            )
        return int(bool(report["counts"]["unmatched"] or report["counts"]["void"]))
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        OverflowError,
        RecursionError,
        UnicodeError,
    ):
        print(json.dumps({"ok": False, "errors": ["invalid input"]}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
