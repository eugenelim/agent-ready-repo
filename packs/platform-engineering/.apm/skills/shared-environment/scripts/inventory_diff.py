"""Classify every ID in a sealed sweep against the journal: live-journalled, gone-ok, ghost,
derived, protected, provider-default, unexplained. Offline."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e
import inventory as inv


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--json", action="store_true")
    p.add_argument(
        "--sweep",
        action="append",
        required=True,
        help="sealed observer capture of a sweep plan; repeat per region",
    )
    p.add_argument("--journal", required=True)
    p.add_argument("--environment", required=True)
    p.add_argument("--lane")
    p.add_argument(
        "--other-journal",
        action="append",
        default=[],
        help="another lane's journal: its live IDs are `other-lane`",
    )
    p.add_argument("--never-touch", action="append", default=[])
    p.add_argument(
        "--out",
        help=(
            "write inventory.json here (new file, mode 0600); "
            "seal it with seal_write.py as a reviewer seal"
        ),
    )
    args = p.parse_args()
    try:
        if args.lane is not None and not e.LANE_ID.fullmatch(args.lane):
            raise ValueError()
        data = e.read_bytes(e.safe_path(args.journal))
        checked = e.verify_journal_bytes(
            data, environment=args.environment, lane=args.lane, never_touch=tuple(args.never_touch)
        )
        if not checked.ok:
            raise inv.InventoryError("journal does not verify")
        others = []
        for path in args.other_journal:
            other = e.read_bytes(e.safe_path(path))
            if not e.verify_journal_bytes(other, environment=args.environment).ok:
                raise inv.InventoryError("other journal does not verify")
            others.append(other)
        doc = inv.build(args.sweep, data, args.environment, args.lane, others, args.never_touch)
        found = inv.findings(doc)
        report = e.Report(
            errors=["findings"] if found else [],
            info={
                "counts": {k: len(v) for k, v in doc["classes"].items()},
                "findings": found,
                "sweep_seal_sha256": doc["sweep_seal_sha256"],
                "journal_head_sha256": doc["journal_head_sha256"],
            },
        )
        if args.out:
            if Path(args.out).is_symlink():
                raise ValueError()
            fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(e.canonical(doc) + b"\n")
    except inv.InventoryError as error:
        report = e.Report(errors=[str(error)])
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError):
        report = e.Report(errors=["invalid input"])
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
