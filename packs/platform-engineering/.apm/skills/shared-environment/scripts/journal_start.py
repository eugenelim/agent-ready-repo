"""Start a fresh journal while preserving an optional verified archive."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e
import envwrite as w
import records


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--json", action="store_true")
    p.add_argument("--journal")
    p.add_argument("--environment")
    p.add_argument("--profile")
    p.add_argument("--archive")
    p.add_argument("--lane")
    p.add_argument("--archive-decisions")
    p.add_argument(
        "--records-check",
        action="store_true",
        help="also refuse when the records bucket holds a sealed journal for this lane",
    )
    args = p.parse_args()
    if (
        (args.archive_decisions and not args.archive)
        or (args.lane and not args.profile)
        or not (args.profile or (args.journal and args.environment))
    ):
        p.exit(2, json.dumps("invalid usage") + "\n")
    profile = None
    if args.profile:
        try:
            profile = w.profile_paths(args.profile)
            if (
                args.journal not in (None, profile["journal_path"])
                or args.environment not in (None, profile["environment"])
                or args.lane not in (None, profile["lane"])
            ):
                raise ValueError()
            if profile.get("default_folder"):
                folder = Path(profile["default_folder"])
                used = [k for k, name in e.DEFAULT_LANE_FILES if profile[k] == str(folder / name)]
                if used:  # create only what the profile actually defaults
                    e.ensure_private_dir(folder)
                    for k, name in e.DEFAULT_LANE_FILES:
                        if k in used and k in ("seals_dir", "evidence_dir"):
                            e.ensure_private_dir(folder / name)
        except (OSError, ValueError, TypeError):
            print(w.refused().to_json())
            return 1
        args.journal, args.environment, args.lane = (
            profile["journal_path"],
            profile["environment"],
            profile["lane"],
        )
        profile = profile if profile["lane"] else None
    if profile is not None and profile.get("records_bucket"):
        # With a records bucket the bucket is part of "earlier chain", with or without --archive.
        try:
            if not args.records_check:
                raise records.RecordsError("records bucket set: pass --records-check")
            if records.has_earlier_chain(profile, archive=args.archive):
                raise records.RecordsError(
                    "an earlier chain is sealed in the records bucket"
                    if not args.archive
                    else "the records bucket holds a newer chain than the archive"
                )
        except (records.RecordsError, OSError, ValueError, TypeError) as error:
            print(
                e.Report(
                    errors=[
                        str(error) if isinstance(error, records.RecordsError) else "invalid input"
                    ]
                ).to_json()
            )
            return 1
    elif args.records_check and not (profile is not None and profile.get("records_bucket")):
        p.exit(2, json.dumps("invalid usage") + "\n")
    report = w.start_journal(
        args.journal, args.environment, args.archive, args.lane, args.archive_decisions, profile
    )
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
