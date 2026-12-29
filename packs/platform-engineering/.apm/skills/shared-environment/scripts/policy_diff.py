"""Compare canonical policy statements and flag newly widened grants."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e


def unwrap(doc: object) -> dict:
    """Accept a bare policy, or the observer's read wrappers (GetRolePolicy, GetRole, endpoint
    policy); strings may be URL-encoded JSON."""
    for _ in range(4):
        if isinstance(doc, str):
            doc = e.load_json_line(urllib.parse.unquote(doc).encode("utf-8"))
        if not isinstance(doc, dict) or "Statement" in doc:
            break
        for key in ("PolicyDocument", "AssumeRolePolicyDocument"):
            if key in doc:
                doc = doc[key]
                break
        else:
            for key in ("Role", "Policy"):
                if isinstance(doc.get(key), dict):
                    doc = doc[key]
                    break
            else:
                break
    if not isinstance(doc, dict):
        raise ValueError()
    return doc


def values(row: dict, key: str) -> set:
    value = row.get(key)
    if isinstance(value, str):
        return {value}
    if isinstance(value, list):
        return {x if isinstance(x, str) else e.canonical(x).decode() for x in value}
    return set() if value is None else {e.canonical(value).decode()}


def loosened(old: dict, new: dict) -> bool:
    """A change that grants more or restrains less (Sid pair, or a Sid-less statement that
    overlaps)."""
    if old.get("Effect") == "Deny":
        if new.get("Effect") != "Deny":
            return True
        if any(
            old.get(k) != new.get(k)
            for k in ("Condition", "NotAction", "NotResource", "NotPrincipal", "Principal")
        ):
            return True
        return bool(
            values(old, "Action") - values(new, "Action")
            or values(old, "Resource") - values(new, "Resource")
        )
    if new.get("Effect") != "Allow":
        return False
    if any(values(new, k) - values(old, k) for k in ("Action", "Resource", "Principal")):
        return True
    if any(
        values(old, k) - values(new, k) or (k in new and k not in old)
        for k in ("NotAction", "NotResource", "NotPrincipal")
    ):
        return True
    return "Condition" in old and new.get("Condition") != old["Condition"]


def overlaps(a: dict, b: dict) -> bool:
    return a.get("Effect") == b.get("Effect") and any(
        values(a, k) & values(b, k)
        for k in ("Action", "NotAction", "Resource", "NotResource", "Principal", "NotPrincipal")
    )


def grants(row: dict) -> set:
    if row.get("Effect") != "Allow":
        return set()
    result = {key for key in ("NotAction", "NotResource", "NotPrincipal") if key in row}

    def star(value: object) -> bool:
        if isinstance(value, dict):
            return any(star(v) for v in value.values())
        if isinstance(value, str):
            return "*" in value
        return isinstance(value, list) and any(star(v) for v in value)

    result.update(key for key in ("Action", "Resource", "Principal") if star(row.get(key)))
    return result


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--json", action="store_true")
    p.add_argument("--before", required=True)
    p.add_argument("--after", required=True)
    p.add_argument("--expect")
    p.add_argument("--allow-widening", action="store_true")
    args = p.parse_args()
    expected = None
    if args.expect is not None:
        try:
            parts = [part.split("=") for part in args.expect.split(",")]
            if len(parts) != 3 or any(len(part) != 2 for part in parts):
                raise ValueError()
            expected = {key: int(value) for key, value in parts}
            if set(expected) != {"added", "removed", "changed"} or any(
                v < 0 for v in expected.values()
            ):
                raise ValueError()
        except ValueError:
            p.error("invalid usage")
    try:
        docs = [
            unwrap(e.load_json_line(e.read_bytes(e.safe_path(path))))
            for path in (args.before, args.after)
        ]
        rows = [doc["Statement"] for doc in docs]
        if any(
            not isinstance(group, list) or not all(isinstance(row, dict) for row in group)
            for group in rows
        ):
            raise ValueError()
        if any(
            "Sid" in row and not isinstance(row["Sid"], str) for group in rows for row in group
        ):
            raise ValueError()
        left, right = [Counter(e.canonical(row) for row in group) for group in rows]
        removed = [e.load_json_line(raw) for raw in sorted((left - right).elements())]
        added = [e.load_json_line(raw) for raw in sorted((right - left).elements())]
        changed = []
        for old in removed[:]:
            match = next(
                (new for new in added if "Sid" in old and new.get("Sid") == old["Sid"]), None
            )
            if match is not None:
                changed.append({"before": old, "after": match})
                removed.remove(old)
                added.remove(match)
        # Sid-less rows are not counted as changed, but an added row that overlaps a removed one is
        # still compared.
        unpaired = any(loosened(r, a) for r in removed for a in added if overlaps(r, a))
        counts = {"added": len(added), "removed": len(removed), "changed": len(changed)}
        widening = (
            unpaired
            or any(grants(row) for row in added)
            or any(row.get("Effect") == "Deny" for row in removed)
            or any(loosened(pair["before"], pair["after"]) for pair in changed)
            or any(
                grants(pair["after"]) - grants(pair["before"])
                or (
                    "Condition" in pair["before"]
                    and pair["after"].get("Condition") != pair["before"]["Condition"]
                    and pair["after"].get("Effect") == "Allow"
                )
                for pair in changed
            )
        )
        report = e.Report(
            info={
                "before_sha256": e.sha256_hex(e.canonical(docs[0])),
                "after_sha256": e.sha256_hex(e.canonical(docs[1])),
                "counts": counts,
                "added": added,
                "removed": removed,
                "changed": changed,
                "widening": bool(widening),
            }
        )
        if widening and not args.allow_widening:
            report.errors.append("WIDENING")
        if expected is not None and expected != counts:
            report.errors.append("expect mismatch")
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
            allow_nan=False,
        )
    )
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
