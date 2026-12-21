"""Pull the sealed folders of this environment and lane (or the `shared` lane) from the records
bucket and verify each seal."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e
import records


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--json", action="store_true")
    p.add_argument("--profile", required=True)
    p.add_argument("--dest", required=True)
    p.add_argument(
        "--lane", help="another lane of this environment to read; only `shared` is meant for this"
    )
    args = p.parse_args()
    try:
        report = records.pull(e.parse_profile(args.profile), args.dest, lane=args.lane)
    except (OSError, ValueError, TypeError):
        report = e.Report(errors=["invalid input"])
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
