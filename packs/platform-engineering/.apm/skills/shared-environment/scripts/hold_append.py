"""Append only a reviewer hold through the shared append core."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envappend as a
import envlib as e


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--json", action="store_true")
    for key in ("journal", "profile", "scope"):
        p.add_argument("--" + key, required=True)
    p.add_argument("--actor", required=True, choices=("reviewer", "observer"))
    p.add_argument("--note")
    p.add_argument("--needs-verdict", action="store_true")
    args = p.parse_args()
    try:
        # A hold needs only the environment and the journal path, never the owner's private fields.
        full = e.parse_profile(args.profile)
        profile = {k: full.get(k) for k in ("environment", "journal_path")}
        if any(not v or v == "<local>" for v in profile.values()):
            print(e.Report(errors=["profile needs environment and journal_path"]).to_json())
            return 1
        path = Path(profile["journal_path"]).expanduser()
        if not path.is_absolute():
            path = e.safe_path(args.profile).parent / path
        if e.safe_path(args.journal) != e.safe_path(path):
            raise ValueError()
        checked = e.verify_journal(args.journal, environment=profile["environment"])
        if not checked.ok:
            report = checked
        else:
            row = {
                "kind": "hold",
                "action": "pause",
                "actor": args.actor,
                "scope": args.scope,
                "epoch": checked.info["epoch"],
            }
            if args.needs_verdict:
                row["needs_verdict"] = True
            if args.note is not None:
                row["note"] = args.note
            report = a.append_journal(args.journal, row, allowed_kinds={"hold"}, profile=profile)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        report = e.Report(errors=["invalid input"])
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
