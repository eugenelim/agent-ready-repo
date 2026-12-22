"""Append one verbatim decision row under journal fencing."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envappend as a
import envlib as e


def _number(text):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if value == value and value not in (float("inf"), float("-inf")) else None


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--json", action="store_true")
    for key in ("record", "journal", "question-id", "question", "answer", "scope"):
        p.add_argument("--" + key, required=True)
    p.add_argument("--token-file")
    p.add_argument("--profile", required=True)
    p.add_argument("--init", action="store_true")
    p.add_argument("--environment")
    p.add_argument("--archive")
    p.add_argument("--role", choices=("owner", "observer", "reviewer"))
    p.add_argument("--binding")
    p.add_argument("--epoch", type=int)
    p.add_argument("--booking-file")
    args = p.parse_args()
    if args.init != (args.environment is not None):
        p.error("invalid usage")
    if args.scope == "role-binding":
        if (
            args.role is None
            or args.binding is None
            or (args.role == "owner") != (args.epoch is not None)
        ):
            p.error("invalid usage")
    elif any(value is not None for value in (args.role, args.binding, args.epoch)):
        p.error("invalid usage")
    if (args.scope == "booking") != (args.booking_file is not None):
        p.error("invalid usage")
    try:
        profile = e.parse_profile(args.profile)
        # A lane profile that is incomplete or inconsistent must never fall back to the tracked cap
        # or to no lane.
        if (
            profile.get("local_profile_mismatch")
            or {"lane", "budget", "isolation"} & set(profile["missing_required"])
            or (profile["lanes"] and "cap" in profile["missing_required"])
        ):
            raise ValueError()
        bound = Path(profile["journal_path"]).expanduser()
        if not bound.is_absolute():
            bound = e.safe_path(args.profile).parent / bound
        if e.safe_path(args.journal) != e.safe_path(bound):
            raise ValueError()
        row = {key: getattr(args, key) for key in ("question_id", "question", "answer", "scope")}
        row.update({
            key: getattr(args, key)
            for key in ("role", "binding", "epoch")
            if getattr(args, key) is not None
        })
        ceiling = currency = None
        if args.scope == "booking":
            booking = e.load_json_line(e.read_bytes(e.safe_path(args.booking_file)))
            if not isinstance(booking, dict) or set(booking) - {"expected_events"} != set(
                e.BOOKING_KEYS
            ) - {"cap_below_estimate"}:
                raise ValueError()
            row.update(
                booking,
                cap_below_estimate=bool(
                    type(booking.get("cap")) in (int, float)
                    and type(booking.get("estimate")) in (int, float)
                    and booking["cap"] < booking["estimate"]
                ),
            )
            cap_value, currency = profile.get("cap"), profile.get("currency")
            if (
                not e._money(_number(cap_value))
                or not e._text(currency)
                or currency == "<local>"
                or profile.get("local_profile_mismatch")
            ):
                raise ValueError()
            ceiling = float(cap_value)
        archive = e.sha256_hex(e.read_bytes(args.archive)) if args.archive else None
        report = a.append_decision(
            args.record,
            row,
            token_file=args.token_file,
            journal_path=args.journal,
            init_environment=args.environment if args.init else None,
            archive_sha256=archive,
            ceiling=ceiling,
            currency=currency,
            lane=profile.get("lane"),
        )
        if report.ok and args.init:
            report = a.append_decision(
                args.record,
                row,
                token_file=args.token_file,
                journal_path=args.journal,
                ceiling=ceiling,
                currency=currency,
                lane=profile.get("lane"),
            )
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        report = e.Report(errors=["invalid input"])
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
