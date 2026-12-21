"""Verify local records. Run with python -B to avoid bytecode writes."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e


def _raise(error):
    raise error


# A tool-made file name: the lane journal and decisions files, or plain characters with a record
# extension (no space, no slash, no dot-file). Anything else, for example `pat.smith`, is still a
# name field. Sealed file names are not name-scanned.
SUBJECT_FILE = re.compile(
    r"journal|decisions|[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}\.(?:jsonl|json|md|txt|log|csv|yaml|yml|tsv)"
)


def _scan_text(path, listed, keep=None):
    """Scan one file.

    In a seal's own SEAL.json the `subject` value is the sealed file's name, not a person: it is
    skipped only when it is a tool-made file name (see SUBJECT_FILE) and names a file beside it.
    """
    text = e.read_bytes(path).decode("utf-8")
    if path.name == "SEAL.json":
        try:
            subject = json.loads(text).get("subject")
        except (ValueError, AttributeError):
            subject = None
        if (
            isinstance(subject, str)
            and SUBJECT_FILE.fullmatch(subject)
            and subject != "SEAL.json"
            and (path.parent / subject).is_file()
        ):
            text = re.sub(
                r'"subject"(\s*:\s*"' + re.escape(json.dumps(subject)[1:-1]) + '")',
                r'"subject_file"\1',
                text,
                count=1,
            )
    return e.scan_text(text, listed, keep)


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.error = lambda message: parser.exit(2, json.dumps("invalid usage") + "\n")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--in", dest="input", required=True)
    parser.add_argument("--listed-values-file")
    parser.add_argument("--profile", help="read the tracked keep_session_prefix from this profile")
    args = parser.parse_args()
    try:
        listed = e.load_listed_values(args.listed_values_file) if args.listed_values_file else ()
        keep, digest = e.prefix_and_digest(args.profile)
        root = Path(args.input)
        if root.is_symlink():
            raise ValueError()
        if root.is_dir():
            # A folder: every regular file below it; a link or other file type refuses the whole
            # scan.
            names = []
            for folder, dirs, files in os.walk(root, followlinks=False, onerror=_raise):
                for name in dirs + files:
                    path = Path(folder) / name
                    if path.is_symlink() or not (path.is_dir() or path.is_file()):
                        raise ValueError()
                names += [Path(folder) / name for name in files]
            files = sorted(names)
        else:
            files = [root]
        found = [
            (str(path.relative_to(root)) if root.is_dir() else args.input, n, kind)
            for path in files
            for n, kind in _scan_text(path, listed, keep)
        ]
        report = e.Report(
            errors=["redaction findings"] if found else [],
            info={
                **(
                    {"kept_session_prefix": keep, "profile_sha256": digest}
                    if keep is not None
                    else {}
                ),
                "hits": [
                    dict(line=n, kind=k, **({"file": f} if root.is_dir() else {}))
                    for f, n, k in found
                ],
            },
        )
        if not args.json:
            for f, n, kind in found:
                print(json.dumps(f, ensure_ascii=True) + ":" + str(n) + ":" + kind)
            return int(bool(found))
    except (OSError, ValueError, TypeError, OverflowError, UnicodeError, RecursionError):
        report = e.Report(errors=["invalid input"])
    print(report.to_json())
    return int(not report.ok)


if __name__ == "__main__":
    raise SystemExit(main())
