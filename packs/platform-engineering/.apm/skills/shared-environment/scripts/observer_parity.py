"""Read-only CloudTrail comparison; run capture_verify separately."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e


def principal_strings(value: object) -> list[str]:
    """Every string inside a nested JSON value."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in principal_strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in principal_strings(v)]
    return []


def _read_events(path: Path) -> bytes | None:
    """The events file's bytes, or None when it is larger than `CAPTURE_FILE_LIMIT`. It is opened
    without following a link, and never read past the limit."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("invalid input")
        if info.st_size > e.CAPTURE_FILE_LIMIT:
            return None
        chunks, total = [], 0
        while total <= e.CAPTURE_FILE_LIMIT:
            chunk = os.read(fd, min(1 << 20, e.CAPTURE_FILE_LIMIT + 1 - total))
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
            total += len(chunk)
        return None
    finally:
        os.close(fd)


def parity(events_path: str | Path, run_dir: str | Path, observer_tag: str) -> e.Report:
    """Compare a CloudTrail events file with a run's chain: events by the observer tag that the
    chain does not explain are findings; calls with no event are lag warnings."""
    try:
        if not observer_tag:
            raise ValueError()
        rows = [
            e.load_json_line(raw)
            for raw in e.read_bytes(e.safe_path(run_dir) / "chain.jsonl").splitlines()
        ]
        names = {
            "".join(part.capitalize() for part in row["verb"].split("-")).lower()
            for row in rows
            if row.get("kind") == "call"
        }
        if any(row.get("kind") == "identity" for row in rows):
            names.add("getcalleridentity")
        raw = _read_events(e.safe_path(events_path))
        if raw is None:
            return e.Report(errors=["events file too large"])
        wrapped = b'{"data":' + raw + b"}"
        events = e.load_json_line(wrapped, limit=e.CAPTURE_FILE_LIMIT + len(b'{"data":}'))["data"]
        if isinstance(events, dict):
            events = events.get("Records", events.get("Events"))
        if not isinstance(events, list):
            raise ValueError()
        # The tag is a whole path segment (the role name after `assumed-role/`), never a substring.
        tag_segment = re.compile("/" + re.escape(observer_tag) + "(?:/|$)")
        findings, seen, matched = [], set(), False
        for row in events:
            if not isinstance(row, dict):
                raise ValueError()
            inner = (
                e.load_json_line(row["CloudTrailEvent"].encode("utf-8"))
                if "CloudTrailEvent" in row
                else {}
            )
            identity = row.get("eventID", row.get("EventId", inner.get("eventID")))
            name = row.get("eventName", row.get("EventName", inner.get("eventName")))
            if not isinstance(identity, str) or not isinstance(name, str):
                raise ValueError()
            principals = [
                row.get("userIdentity"),
                inner.get("userIdentity"),
                row.get("Username"),
                row.get("principal"),
                row.get("userName"),
                row.get("arn"),
            ]
            if any(tag_segment.search(s) for s in principal_strings(principals)):
                matched = True
                seen.add(name.lower())
                if name.lower() not in names and name != "AssumeRole":
                    findings.append({"event_id": identity, "event_name": name})
        errors = ["observer events outside capture"] if findings else []
        if names and not matched:
            errors.append("no event matches the observer tag")
        return e.Report(
            errors=errors,
            warnings=["CloudTrail lag: " + name for name in sorted(names - seen)],
            info={"findings": findings},
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return e.Report(errors=["invalid input"])


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--events", required=True)
    p.add_argument("--run-dir", required=True)
    p.add_argument("--observer-tag", required=True)
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    r = parity(args.events, args.run_dir, args.observer_tag)
    print(r.to_json())
    return int(not r.ok)


if __name__ == "__main__":
    raise SystemExit(main())
