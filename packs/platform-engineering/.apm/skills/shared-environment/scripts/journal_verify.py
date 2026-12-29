"""Verify local records. Run with python -B to avoid bytecode writes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.error = lambda message: parser.exit(2, json.dumps("invalid usage") + "\n")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--journal", required=True)
    parser.add_argument("--archive", action="store_true")
    parser.add_argument("--environment")
    parser.add_argument("--lane")
    parser.add_argument("--decisions")
    args = parser.parse_args()
    try:
        rows = bindings = None
        if args.decisions:
            decisions = e.verify_decisions(args.decisions, lane=args.lane)
            if not decisions.ok:
                print(decisions.to_json())
                return 1
            rows, bindings = e.decisions_context(args.decisions, lane=args.lane)
        report = e.verify_journal(
            args.journal,
            archive=args.archive,
            environment=args.environment,
            lane=args.lane,
            decision_rows=rows,
            bindings=bindings,
        )
        if args.decisions and report.ok and decisions.info.get("lane") != report.info.get("lane"):
            report.errors.append("lane differs between the journal and the decisions record")
    except (OSError, ValueError, TypeError, OverflowError, UnicodeError, RecursionError):
        report = e.Report(errors=["invalid input"])
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
