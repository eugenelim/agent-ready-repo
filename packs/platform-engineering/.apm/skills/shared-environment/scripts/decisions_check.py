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
    parser.add_argument("--live", required=True)
    parser.add_argument("--seal")
    parser.add_argument("--lane")
    args = parser.parse_args()
    try:
        report = e.verify_decisions(args.live, lane=args.lane)
        if args.seal:
            seal = e.verify_seal(args.seal, live=e.read_bytes(args.live))
            report.errors.extend(seal.errors)
            report.warnings.extend(seal.warnings)
            report.info.update(seal.info)
    except (OSError, ValueError, TypeError, OverflowError, UnicodeError, RecursionError):
        report = e.Report(errors=["invalid input"])
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
