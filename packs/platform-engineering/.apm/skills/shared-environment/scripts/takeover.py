"""Report ownership state or claim the next ownership epoch."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e
import envwrite as w


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--json", action="store_true")
    p.add_argument("operation", choices=("report", "claim"))
    p.add_argument("--journal", required=True)
    p.add_argument("--profile")
    p.add_argument("--token-out")
    p.add_argument("--decision-row", type=int)
    p.add_argument("--actor", choices=("owner",))
    args = p.parse_args()
    if args.operation == "claim" and any(
        getattr(args, key) is None for key in ("profile", "token_out", "decision_row", "actor")
    ):
        p.error("invalid usage")
    try:
        if args.operation == "report":
            report = w.takeover_report(args.journal)
        else:
            profile = w.profile_paths(args.profile)
            if e.safe_path(args.journal) != e.safe_path(profile["journal_path"]):
                raise ValueError()
            report = w.claim_takeover(
                args.journal, args.token_out, args.decision_row, args.actor, profile
            )
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        report = w.refused()
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
