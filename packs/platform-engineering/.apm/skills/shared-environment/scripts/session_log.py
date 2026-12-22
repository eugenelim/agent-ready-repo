"""Record a Session Manager session in the owner's ledger. The raw session ID comes on standard
input and never reaches a file or a screen."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e

RAW_ID = re.compile(r"([A-Za-z0-9+=,.@_-]{1,256})-([A-Za-z0-9]{17,64})")
LEDGER_KEYS = {"kind", "start_utc", "end_utc", "purpose", "id_suffix"}


def read_ledger(data):
    """The ledger lines of `data` (one canonical JSON object per line); ValueError on anything
    else."""
    rows = []
    for raw in e._lines(data):
        row = e.load_json_line(raw)
        if (
            raw != e.canonical(row) + b"\n"
            or not LEDGER_KEYS - {"end_utc"} <= set(row) <= LEDGER_KEYS
            or row["kind"] not in e.SESSION_KINDS
            or not e.valid_time(row["start_utc"])
            or (
                "end_utc" in row
                and (not e.valid_time(row["end_utc"]) or row["end_utc"] < row["start_utc"])
            )
            or not e._text(row["purpose"])
            or not re.fullmatch(r"[A-Za-z0-9]{17,64}", row["id_suffix"])
            or any(r["id_suffix"] == row["id_suffix"] for r in rows)
        ):
            raise ValueError()
        rows.append(row)
    return rows


def _replace(path, data):
    temp = path.with_name(path.name + ".tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        Path(temp).replace(path)
    except BaseException:
        if temp.exists():
            temp.unlink()
        raise


def record(ledger, raw_id, *, kind=None, purpose=None, start=None, end=None, close=False):
    """Append one line, or with `close` set the `end_utc` of the open line of this session. One
    lock on a stable lock file covers
    every read, append and close, because a close replaces the ledger file and a lock on the file
    itself would not follow it."""
    match = RAW_ID.fullmatch(raw_id)
    if not match:
        raise ValueError()
    prefix, suffix = match.groups()
    path = Path(ledger)
    lock = os.open(
        path.with_name(path.name + ".lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600
    )
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            data = b""
        else:
            with os.fdopen(fd, "rb") as stream:
                data = stream.read()
        rows = read_ledger(data)
        if close:
            if not e.valid_time(end):
                raise ValueError()
            hit = [r for r in rows if r["id_suffix"] == suffix and "end_utc" not in r]
            if len(hit) != 1 or end < hit[0]["start_utc"]:
                raise ValueError()
            hit[0]["end_utc"] = end
            new = b"".join(e.canonical(r) + b"\n" for r in rows)
            if path.read_bytes() != data:
                raise ValueError()
            _replace(path, new)
            return
        if (
            kind not in e.SESSION_KINDS
            or not e.valid_time(start)
            or (end is not None and (not e.valid_time(end) or end < start))
            or not e._text(purpose)
            or len(purpose) > 200
            or e.scan_text(purpose)
            or raw_id in purpose
            or prefix.lower() in purpose.lower()
            or any(r["id_suffix"] == suffix for r in rows)
        ):
            raise ValueError()
        row = dict(
            kind=kind,
            start_utc=start,
            purpose=purpose,
            id_suffix=suffix,
            **({} if end is None else {"end_utc": end}),
        )
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "ab") as stream:
            stream.write(e.canonical(row) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
    finally:
        os.close(lock)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--ledger", required=True)
    p.add_argument("--close", action="store_true")
    for key in ("kind", "purpose", "start", "end"):
        p.add_argument("--" + key)
    args = p.parse_args()
    if args.close and (
        args.end is None or any(getattr(args, k) is not None for k in ("kind", "purpose", "start"))
    ):
        p.error("invalid usage")
    if not args.close and any(getattr(args, k) is None for k in ("kind", "purpose", "start")):
        p.error("invalid usage")
    try:
        raw_id = sys.stdin.readline().strip()
        record(
            args.ledger,
            raw_id,
            kind=args.kind,
            purpose=args.purpose,
            start=args.start,
            end=args.end,
            close=args.close,
        )
        print(json.dumps({"ok": True}))
        return 0
    except (OSError, ValueError, TypeError, UnicodeError, KeyError):
        print(json.dumps({"ok": False, "errors": ["invalid input"]}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
