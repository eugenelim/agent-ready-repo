"""Append one validated journal entry using a profile and token file."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envappend as a
import envlib as e
import envwrite as w


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--json", action="store_true")
    for key in ("journal", "profile", "token-file", "kind", "action", "actor"):
        p.add_argument("--" + key, required=True)
    for key in (
        "op",
        "ids",
        "event-ids",
        "request-ids",
        "result",
        "client-token",
        "window",
        "scope",
        "note",
        "report-seal",
    ):
        p.add_argument("--" + key)
    for key in ("decision-row", "ref"):
        p.add_argument("--" + key, type=int)
    p.add_argument("--spend", type=float)
    p.add_argument("--verdict-sha256")
    p.add_argument("--report-sha256")
    p.add_argument("--after-utc")
    args = p.parse_args()
    try:
        profile = w.profile_paths(args.profile)
        if e.safe_path(args.journal) != e.safe_path(profile["journal_path"]):
            raise ValueError()
        rows, bindings = w.decision_context(profile)
        checked = e.verify_journal(
            args.journal,
            environment=profile["environment"],
            lane=profile.get("lane"),
            never_touch=profile["never_touch"],
            decision_rows=rows,
            bindings=bindings,
        )
        if not checked.ok:
            report = checked
        else:
            keys = [
                "kind",
                "action",
                "actor",
                "op",
                "ids",
                "event_ids",
                "request_ids",
                "result",
                "client_token",
                "window",
                "scope",
                "note",
                "decision_row",
                "ref",
                "spend",
                "verdict_sha256",
                "after_utc",
                "report_sha256",
                "report_seal",
            ]
            row = {key: getattr(args, key) for key in keys if getattr(args, key) is not None}
            for key in ("ids", "event_ids", "request_ids"):
                if key in row:
                    row[key] = row[key].split(",") if row[key] else []
            row["epoch"] = checked.info["epoch"]
            report = a.append_journal(
                args.journal,
                row,
                allowed_kinds={
                    "before",
                    "after",
                    "resolve",
                    "hold",
                    "release",
                    "note",
                    "adopt",
                    "explain",
                },
                token_file=args.token_file,
                profile=profile,
                decision_rows=rows,
                bindings=bindings,
            )
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        report = w.refused()
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
