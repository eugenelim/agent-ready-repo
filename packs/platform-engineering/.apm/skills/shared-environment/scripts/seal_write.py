"""Create an exclusive evidence seal from scanned files."""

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
    p.add_argument("--dest", required=True)
    p.add_argument("--subject")
    p.add_argument("--capture-plan-sha256")
    p.add_argument("--expectations-sha256")
    p.add_argument("--allow-unscanned", action="store_true")
    p.add_argument("--listed-values-file")
    p.add_argument("--profile", help="read the tracked keep_session_prefix from this profile")
    p.add_argument("files", nargs="+")
    args = p.parse_args()
    try:
        listed = e.load_listed_values(args.listed_values_file) if args.listed_values_file else ()
        report = w.write_seal(
            args.dest,
            args.files,
            args.subject,
            args.allow_unscanned,
            listed,
            args.capture_plan_sha256,
            args.expectations_sha256,
            *e.prefix_and_digest(args.profile),
        )
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
        report = w.refused()
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
