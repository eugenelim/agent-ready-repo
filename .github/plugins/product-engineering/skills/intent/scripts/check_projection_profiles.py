"""Validate the classified tracker projection table shipped beside this runner."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from file_safety import UnsafeContentError, read_confined_regular_file

REQUIRED_ROWS = {
    "product-vision", "product-strategy", "capability", "feature",
    "intervening-intent", "cross-repository-brief",
    "spec", "plan", "wave", "task", "retry", "story-as-trace",
}
FLOORS = {"feature", "cross-repository-brief"}
BELOW_FLOOR = {"spec", "plan", "wave", "task", "retry", "story-as-trace"}
CELL = re.compile(r"(managed|trace|none):([a-z][a-z0-9]*(?:-[a-z0-9]+)*)")


def validate_table(text: str) -> list[str]:
    """Check every provider cell without interpreting its display prose."""
    lines = [line for line in text.splitlines() if line.startswith("|")]
    if len(lines) < 3:
        return ["missing profile table"]
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]
    header, separator, *data = rows
    errors: list[str] = []
    if len(header) < 3 or header[0] != "Canonical":
        errors.append("table must name canonical rows and provider columns")
    if len(set(header)) != len(header) or any(not name for name in header):
        errors.append("provider columns must have distinct nonempty names")
    if "Jira Software" not in header:
        errors.append("missing Jira Software profile")
    if len(separator) != len(header) or any(
        not re.fullmatch(r":?-+:?", cell) for cell in separator
    ):
        errors.append("invalid table separator")
    seen_rows: set[str] = set()
    token_classes: dict[str, str] = {}
    for row in data:
        name = row[0]
        if name in seen_rows:
            errors.append(f"duplicate canonical row {name}")
        seen_rows.add(name)
        if name not in REQUIRED_ROWS:
            errors.append(f"unsupported canonical row {name}")
        if len(row) != len(header):
            errors.append(f"{name}: cell count differs from provider columns")
            continue
        for provider, cell in zip(header[1:], row[1:], strict=True):
            match = CELL.fullmatch(cell)
            if not match:
                errors.append(f"{name}/{provider}: invalid classification or object")
                continue
            classification, token = match.groups()
            prior = token_classes.setdefault(token, classification)
            if prior != classification:
                errors.append(f"{name}/{provider}: object {token} changes classification")
            if (classification == "none") != (token == "none"):
                errors.append(f"{name}/{provider}: none requires object none")
            if name in FLOORS and classification != "managed":
                errors.append(f"{name}/{provider}: floor must be managed")
            if name in BELOW_FLOOR and classification == "managed":
                errors.append(f"{name}/{provider}: managed object below the floor")
            if name not in BELOW_FLOOR and classification == "none":
                errors.append(f"{name}/{provider}: canonical ancestor has no carrier")
    missing = REQUIRED_ROWS - seen_rows
    if missing:
        errors.append("missing canonical rows: " + ", ".join(sorted(missing)))
    return errors


def self_test(text: str) -> list[str]:
    """Prove malformed and extended profiles are checked from table content."""
    failures = []
    mutations = [
        ("unclassified", text.replace("managed:epic", "epic", 1)),
        ("object spelling", text.replace("managed:epic", "managed:Epic", 1)),
        ("classification drift", text.replace("trace:link", "managed:link", 1)),
        ("below floor", text.replace("| spec | trace:link", "| spec | managed:issue", 1)),
        ("missing ancestor", text.replace("trace:label", "none:none", 1)),
        ("same repository brief", text.replace("| retry |", "| same-repository-brief |", 1)),
        ("missing floor", text.replace("| feature |", "| unknown |", 1)),
    ]
    for label, changed in mutations:
        if changed == text or not validate_table(changed):
            failures.append(f"self-test missed {label}")
    extended = "\n".join(
        line.rstrip() + (" extra |" if line.startswith("| Canonical |") else
                         " --- |" if line.startswith("| --- |") else
                         " unclassified |")
        if line.startswith("|") else line
        for line in text.splitlines()
    )
    if not validate_table(extended):
        failures.append("self-test skipped added provider column")
    return failures


def main(argv: list[str] | None = None) -> int:
    """Validate the shipped profile and optional mutation fixtures."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parent.parent
    try:
        text = read_confined_regular_file(
            root, root / "references/tracker-projection.md", max_bytes=64 * 1024
        ).decode("utf-8")
    except (UnsafeContentError, OSError, UnicodeError) as exc:
        print(f"projection profiles: cannot read table: {exc}", file=sys.stderr)
        return 2
    errors = validate_table(text)
    if not errors and args.self_test:
        errors = self_test(text)
    if errors:
        for error in errors:
            print(f"projection profiles: {error}", file=sys.stderr)
        return 1
    suffix = "; mutation fixtures rejected" if args.self_test else ""
    print("projection profiles: valid" + suffix)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
