"""Push a verified sealed folder to the records bucket, write-once, and read each file back by
checksum."""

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
    p.add_argument("--seal")
    p.add_argument(
        "--check",
        action="store_true",
        help="only check that the installed AWS CLI documents conditional writes",
    )
    args = p.parse_args()
    if args.check == bool(args.seal):
        p.exit(2, json.dumps("invalid usage") + "\n")
    if args.check:
        ok = records.check_cli()
        print(e.Report(errors=[] if ok else ["aws cli lacks conditional writes"]).to_json())
        return int(not ok)
    try:
        report = records.push(e.parse_profile(args.profile), args.seal)
    except (OSError, ValueError, TypeError):
        report = e.Report(errors=["invalid input"])
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
