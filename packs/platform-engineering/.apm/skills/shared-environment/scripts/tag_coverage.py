"""Report escaped resource identities missing required tags, or whose tags were withheld."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--json", action="store_true")
    p.add_argument("--resources", required=True)
    p.add_argument("--tag", action="append", default=[])
    p.add_argument("--environment")
    p.add_argument("--lane")
    args = p.parse_args()
    required = [value.split("=", 1) for value in args.tag]
    if (
        any(len(pair) != 2 or not pair[0] for pair in required)
        or any(pair[1:] == [e.WITHHELD_MARKER] for pair in required)
        or args.environment == e.WITHHELD_MARKER
        or (args.lane is None) != (args.environment is None)
        or (not required and args.lane is None)
    ):
        p.error("invalid usage")
    prefix = None
    if args.lane is not None:
        # A lane's resources carry the environment and lane tags and a Name starting
        # <environment>-<lane>-.
        if not e.LANE_ID.fullmatch(args.lane) or not e._text(args.environment):
            p.error("invalid usage")
        required += [["environment", args.environment], ["lane", args.lane]]
        prefix = args.environment + "-" + args.lane + "-"
    try:
        data = e.read_bytes(e.safe_path(args.resources))
        rows = e.load_json_line(b'{"rows":' + data + b"}")["rows"]
        if not isinstance(rows, list):
            raise ValueError()
        missing, withheld = [], []
        for row in rows:
            if not isinstance(row, dict) or not all(
                isinstance(row.get(k), str) and row[k] != e.WITHHELD_MARKER for k in ("id", "type")
            ):
                raise ValueError()  # a withheld ID or type cannot be checked against the journal
            tags = row.get("tags", {})
            if tags == e.WITHHELD_MARKER:
                withheld.append({"id": row["id"], "type": row["type"]})
                continue
            if isinstance(tags, list):
                if any(
                    not isinstance(tag, dict)
                    or not all(isinstance(tag.get(k), str) for k in ("Key", "Value"))
                    for tag in tags
                ):
                    raise ValueError()
                tags = {tag["Key"]: tag["Value"] for tag in tags}
            if not isinstance(tags, dict) or not all(isinstance(v, str) for v in tags.values()):
                raise ValueError()
            # A withheld value can be neither confirmed nor refuted, so it is reported apart from
            # a value that is absent or wrong.
            name = tags.get("Name", "")
            hidden = [tags.get(key) == e.WITHHELD_MARKER for key, _ in required]
            if prefix is not None:
                hidden.append(name == e.WITHHELD_MARKER)
            if any(
                tags.get(key) not in (value, e.WITHHELD_MARKER) for key, value in required
            ) or (
                prefix is not None
                and name != e.WITHHELD_MARKER
                and not name.startswith(prefix)
            ):
                missing.append({"id": row["id"], "type": row["type"]})
            elif any(hidden):
                withheld.append({"id": row["id"], "type": row["type"]})
        report = e.Report(
            errors=(["missing tags"] if missing else []) + (["withheld tags"] if withheld else []),
            info={"missing": missing, "withheld": withheld},
        )
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        report = e.Report(errors=["invalid input"])
    print(
        json.dumps(
            {
                "ok": report.ok,
                "errors": report.errors,
                "warnings": report.warnings,
                "info": report.info,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
    )
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
