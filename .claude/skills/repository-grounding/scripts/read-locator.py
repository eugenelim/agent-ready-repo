#!/usr/bin/env python3
"""Read a provider-returned file locator through confined filesystem access.

This is the one route by which a provider-returned file locator is read.
The locator arrives as the standard base64 encoding of its UTF-8 bytes so
no locator text ever appears raw on a command line. The alphabet
(A-Z, a-z, 0-9, +, /, =) means nothing to a POSIX shell, PowerShell, or
cmd.exe: no locator text can end a quote, run a command, or expand a variable.

Usage::

    read-locator.py --root <repo> [--approved-root <dir>]... --locator-b64 <base64>
                    [--lines N-M | --lines N-] [--max-output-bytes B]

Exit codes:
  0  locator read; stdout: received: / root: / source: lines, then the file as
     numbered lines under --max-output-bytes (65536-200000, default 65536),
     ending with a ``# status=`` line and, when more exists, a ``# next:`` line
     whose arguments (pasted after this script's path) return the next part;
     a located line starts the window 40 lines above it, and --lines N-M picks
     a range after every locator check
  2  usage error (missing or repeated --locator-b64, a locator over 2048
     base64 characters, roots over 1024 bytes in total, a budget out of range,
     or a malformed --lines); usage on stderr, nothing on stdout
  3  locator refused; stdout: received: / refused: lines (a resolved root or
     source over 4096 bytes is refused as unsafe-file)
"""

from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import os
import re
import sys
import urllib.parse
from pathlib import Path
from typing import NamedTuple

# ── co-located scripts directory ────────────────────────────────────────────

_SCRIPTS = Path(__file__).resolve().parent


# ── lazy-loaded dependencies ─────────────────────────────────────────────────

def _load_explore_grounding():
    """Load explore-grounding.py once; cached in sys.modules after first call."""
    name = "packs_core_repository_grounding_explore_grounding"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(
        name, _SCRIPTS / "explore-grounding.py"
    )
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    sys.modules[name] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def _load_file_safety():
    """Load the co-located file_safety.py once; cached in sys.modules."""
    name = "packs_core_repository_grounding_file_safety"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(
        name, _SCRIPTS / "file_safety.py"
    )
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    sys.modules[name] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


# MAX_READ_BYTES is loaded from explore-grounding.py; not copied here.
MAX_READ_BYTES: int = _load_explore_grounding().MAX_READ_BYTES


def _load_bounded_output():
    """Load the co-located answer renderer once; cached in sys.modules."""
    name = "packs_core_repository_grounding_bounded_output"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS / "_bounded_output.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    sys.modules[name] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


# The body budget covers every printed line. Its floor fits the largest fixed
# lines the caps below allow: received (2048 base64 characters decode to at
# most 1536 bytes, each at most 6 bytes once JSON-escaped), root and source
# (resolved paths of at most 4096 bytes), the next line and the status line.
OUTPUT_MIN = 65_536
OUTPUT_MAX = 200_000
LOCATOR_B64_CAP = 2048
ROOTS_CAP = 1024
RESOLVED_PATH_CAP = 4096
WINDOW_ABOVE = 40
_LOCATED_HASH = re.compile(r"#L(\d+)$")
_LOCATED_COLON = re.compile(r":(\d+)(?::\d+)?$")
_LINES_ARG = re.compile(r"^(\d+)-(\d*)$")

# ── result type ──────────────────────────────────────────────────────────────


class LocatorResult(NamedTuple):
    """Outcome of reading or refusing one locator.

    Fields:
        status: "read" or "refused"
        reason: refusal reason string, or None when status is "read"
        root:   absolute root Path that served the file, or None
        path:   path relative to root on success, or None
        data:   raw file bytes on success, or None
    """

    status: str
    reason: str | None
    root: Path | None
    path: Path | None
    data: bytes | None


# ── internal helpers ─────────────────────────────────────────────────────────

_DRIVE_LETTER_PATH = re.compile(r"^[A-Za-z]:[/\\]")
_SCHEME_PREFIX = re.compile(r"^([A-Za-z][A-Za-z0-9+\-.]*):(.*)$", re.DOTALL)
_LINE_SUFFIX = re.compile(r":(\d+)(?::\d+)?$")
_HASH_L_SUFFIX = re.compile(r"#L\d+$")
_DIGIT_AFTER_COLON = re.compile(r"^\d+(?::\d+)?$")


def _has_splitlines_char(text: str) -> bool:
    """Return True if text contains any character str.splitlines treats as a boundary.

    str.splitlines() strips those characters; joining the result and comparing
    to the original detects any of them: LF, CR, VT, FF, FS, GS, RS, U+0085,
    U+2028, and U+2029.
    """
    return "".join(text.splitlines()) != text


def _segments(path_text: str) -> list[str]:
    """Split a path on both / and \\, the separators any platform may honour."""
    return path_text.replace("\\", "/").split("/")


def _has_parent_segment(path_text: str) -> bool:
    """Return True if path_text contains an exact '..' segment."""
    return ".." in _segments(path_text)


def _has_trimmable_segment(path_text: str) -> bool:
    """Return True if a segment ends in a dot or a space, other than a lone '.'.

    Windows can trim trailing dots and spaces, so such a segment might open as
    '..' or '.'. The check runs only on the part of a locator below its matched
    root: the root is trusted input, and only provider-supplied segments can be
    shaped to exploit trimming.
    """
    return any(
        segment != "." and segment.endswith((".", " "))
        for segment in _segments(path_text)
    )


def _strip_line_suffix(text: str) -> str:
    """Strip a trailing :<line>, :<line>:<col>, or #L<line> suffix from a path string."""
    m = _HASH_L_SUFFIX.search(text)
    if m:
        return text[: m.start()]
    m = _LINE_SUFFIX.search(text)
    if m:
        return text[: m.start()]
    return text


def _strip_uri_line_suffix(text: str) -> str:
    """Strip a trailing :<line> or :<line>:<col> suffix from a URI string."""
    m = _LINE_SUFFIX.search(text)
    if m:
        return text[: m.start()]
    return text


# ── public API ───────────────────────────────────────────────────────────────


def read_locator(
    root: Path | str,
    locator: str,
    approved_roots: tuple[Path | str, ...] | list[Path | str] = (),
    *,
    max_bytes: int = MAX_READ_BYTES,
) -> LocatorResult:
    """Read a provider-returned locator against confined filesystem roots.

    Parameters
    ----------
    root:
        Repository root. Made absolute with os.path.abspath; only the root's
        own spelling is ever resolved, never a component inside it.
    locator:
        Decoded locator text. The CLI decodes it from base64+UTF-8; callers
        pass the already-decoded string.
    approved_roots:
        Additional roots the user or calling workflow explicitly approved. Never
        populated from provider output.
    max_bytes:
        Byte ceiling for the file read. Defaults to MAX_READ_BYTES. A caller
        can supply its own ceiling; the grounding default is unchanged when no
        caller ceiling is supplied.

    Returns
    -------
    LocatorResult with status "read" or "refused" and supporting fields.
    """
    fs = _load_file_safety()
    UnsafeContentError = fs.UnsafeContentError
    BoundExceeded = fs.BoundExceeded
    read_confined_regular_file = fs.read_confined_regular_file

    # ── step 0: line-boundary check on the locator ──────────────────────────
    # Refuse any character str.splitlines treats as a line boundary (LF, CR,
    # VT, FF, FS, GS, RS, U+0085, U+2028, U+2029).
    if _has_splitlines_char(locator):
        return LocatorResult("refused", "line-break", None, None, None)

    # ── step 1: classify the locator form ───────────────────────────────────
    # Priority: drive-letter path > file URI > digit-suffix path > scheme > plain path
    is_drive_path = False
    form: str  # "path" or "uri"

    if _DRIVE_LETTER_PATH.match(locator):
        # C:\ or C:/ — a drive-letter path
        form = "path"
        is_drive_path = True
    else:
        m = _SCHEME_PREFIX.match(locator)
        if m:
            scheme = m.group(1)
            after_colon = m.group(2)
            if scheme.lower() == "file":
                form = "uri"
            elif _DIGIT_AFTER_COLON.match(after_colon):
                # e.g. src.py:3 or Makefile:12:4 — colon is a line suffix
                form = "path"
            else:
                return LocatorResult("refused", "scheme", None, None, None)
        else:
            form = "path"

    # ── step 2: split before decoding ───────────────────────────────────────
    if form == "uri":
        # Remove fragment (first raw #)
        raw = locator
        frag_idx = raw.find("#")
        if frag_idx != -1:
            raw = raw[:frag_idx]

        # Strip trailing :<line> or :<line>:<col>
        raw = _strip_uri_line_suffix(raw)

        # Parse authority from "file://[authority]/..."
        # Anything after "file:" is the hier-part.
        hier = raw[len("file:"):]
        if hier.startswith("//"):
            rest = hier[2:]  # drop "//"
            slash_pos = rest.find("/")
            if slash_pos == -1:
                authority = rest
                path_str = ""
            else:
                authority = rest[:slash_pos]
                path_str = rest[slash_pos:]  # retains leading /
        else:
            # "file:/path" or "file:relative" — no authority section
            authority = ""
            path_str = hier

        if authority.lower() not in ("", "localhost"):
            return LocatorResult("refused", "authority", None, None, None)

        # Percent-decode the path exactly once
        path_str = urllib.parse.unquote(path_str)

        # On Windows, a URI path of the form /C:/... drops its leading /
        if os.name == "nt" and re.match(r"^/[A-Za-z]:[/\\]", path_str):
            path_str = path_str[1:]

    else:
        # Plain path form: strip line suffix, never percent-decode
        path_str = _strip_line_suffix(locator)

    # ── step 3: check the final path ────────────────────────────────────────
    if "\x00" in path_str:
        return LocatorResult("refused", "nul", None, None, None)
    if _has_splitlines_char(path_str):
        return LocatorResult("refused", "line-break", None, None, None)
    if _has_parent_segment(path_str):
        return LocatorResult("refused", "parent-segment", None, None, None)

    # ── step 4: place the path ──────────────────────────────────────────────
    # abspath follows no link, so no component inside a root is ever resolved.
    abs_root = os.path.abspath(root)  # noqa: PTH100
    all_roots: list[str] = [abs_root] + [
        os.path.abspath(r) for r in approved_roots  # noqa: PTH100
    ]

    # On POSIX, a drive-letter path or a drive-letter URI path (e.g. /C:/x
    # that was not stripped because we are not on Windows) can name no file
    # under any real POSIX root.
    if is_drive_path and os.name != "nt":
        return LocatorResult("refused", "outside-roots", None, None, None)

    # Build the absolute candidate path
    candidate = os.path.normpath(
        path_str if Path(path_str).is_absolute() else str(Path(abs_root) / path_str)
    )

    # Match the candidate against each root's absolute spelling, then its
    # realpath spelling. Only the root's own prefix is translated: the remainder
    # is re-joined onto the root as given, so the helper sees one consistent
    # spelling and no component inside the root is resolved.
    fold = os.path.normcase if os.name == "nt" else (lambda text: text)
    folded = fold(candidate)
    matched: tuple[str, str] | None = None
    for r in all_roots:
        for spelling in (r, os.path.realpath(r)):
            prefix = fold(spelling)
            if folded == prefix:
                matched = (r, "")
            elif folded.startswith(prefix.rstrip(os.sep) + os.sep):
                matched = (r, candidate[len(spelling.rstrip(os.sep)) + 1:])
            if matched:
                break
        if matched:
            break

    if matched is None:
        return LocatorResult("refused", "outside-roots", None, None, None)
    if _has_trimmable_segment(matched[1]):
        return LocatorResult("refused", "parent-segment", None, None, None)

    # ── step 5: read through the co-located file_safety helper ──────────────
    # The helper refuses a root that is itself a link, so it receives the
    # root's real spelling; the remainder inside the root stays unresolved.
    root_path = Path(os.path.realpath(matched[0]))
    file_path = root_path / matched[1]

    try:
        data = read_confined_regular_file(
            root_path, file_path, max_bytes=max_bytes
        )
    except BoundExceeded:
        # ── step 6: classify refusal ────────────────────────────────────────
        return LocatorResult("refused", "oversize", root_path, file_path, None)
    except UnsafeContentError as exc:
        cause = exc.__cause__
        reason = "missing" if isinstance(cause, FileNotFoundError) else "unsafe-file"
        return LocatorResult("refused", reason, root_path, file_path, None)

    rel_path = file_path.relative_to(root_path)
    return LocatorResult("read", None, root_path, rel_path, data)


# ── CLI ──────────────────────────────────────────────────────────────────────


class _OnceAction(argparse.Action):
    """Argparse action that rejects a second occurrence of an option (exit 2)."""

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: object,
        option_string: str | None = None,
    ) -> None:
        if getattr(namespace, self.dest, None) is not None:
            parser.error(
                f"{option_string or '--' + self.dest} may only appear once"
            )
        setattr(namespace, self.dest, values)


def main(argv: list[str] | None = None, *, max_bytes: int = MAX_READ_BYTES) -> int:
    """CLI entry point: decode --locator-b64, run read_locator, emit output.

    Stdout output contract:
      - Every run that parses its arguments prints ``received: <json>`` first.
        On encoding failure ``received: null`` (JSON null) is printed.
      - Exit 0: ``root: <json>`` then ``source: <json>`` then raw file bytes.
      - Exit 3: ``refused: <reason>``.
      - Exit 2: usage error, usage on stderr only, nothing on stdout.

    Parameters
    ----------
    max_bytes:
        Byte ceiling forwarded to read_locator. Defaults to MAX_READ_BYTES.
    """
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]

    parser = argparse.ArgumentParser(
        prog="read-locator.py",
        description="Read a provider-returned file locator through confined access.",
    )
    parser.add_argument(
        "--root",
        required=True,
        help="Repository root.",
    )
    parser.add_argument(
        "--approved-root",
        action="append",
        dest="approved_root",
        default=[],
        metavar="DIR",
        help="Additional approved root (repeatable).",
    )
    parser.add_argument(
        "--locator-b64",
        required=True,
        action=_OnceAction,
        dest="locator_b64",
        metavar="BASE64",
        help="Standard base64 encoding of the locator's UTF-8 bytes.",
    )
    parser.add_argument(
        "--lines",
        metavar="N-M",
        help="Print this line range (N- for to the end) instead of the default window.",
    )
    # Carried only by ``next``: where a located window started, so the last page
    # can still offer the lines above it.
    parser.add_argument("--window-start", type=int, help=argparse.SUPPRESS)
    parser.add_argument(
        "--max-output-bytes",
        type=int,
        default=OUTPUT_MIN,
        help=f"Byte budget for everything printed ({OUTPUT_MIN}-{OUTPUT_MAX}).",
    )
    args = parser.parse_args(argv)
    if not OUTPUT_MIN <= args.max_output_bytes <= OUTPUT_MAX:
        parser.error(f"--max-output-bytes must be between {OUTPUT_MIN} and {OUTPUT_MAX}")
    if len(args.locator_b64) > LOCATOR_B64_CAP:
        parser.error(f"--locator-b64 must be at most {LOCATOR_B64_CAP} characters")
    if sum(len(os.fsencode(r)) for r in [args.root, *args.approved_root]) > ROOTS_CAP:
        parser.error(f"--root and --approved-root must total at most {ROOTS_CAP} bytes")
    lines_range: tuple[int, int | None] | None = None
    if args.lines is not None:
        match = _LINES_ARG.match(args.lines)
        if match is None or int(match[1]) < 1 or (match[2] and int(match[2]) < int(match[1])):
            parser.error("--lines must be N-M or N- with 1 <= N <= M")
        lines_range = (int(match[1]), int(match[2]) if match[2] else None)
    if args.window_start is not None and (args.window_start < 1 or lines_range is None):
        parser.error("--window-start is carried by next with --lines")

    # Decode base64, then UTF-8; both failures are refused as "encoding".
    raw_b64: str = args.locator_b64
    try:
        raw_bytes = base64.b64decode(raw_b64, validate=True)
    except Exception:
        print("received: null")
        print("refused: encoding")
        return 3
    try:
        locator_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        print("received: null")
        print("refused: encoding")
        return 3

    # Print the decoded locator as an ASCII-only JSON string so every
    # non-ASCII character, U+0085, U+2028, and U+2029 appears only as a
    # \u escape.  No hostile text can forge a later output line.
    received = f"received: {json.dumps(locator_text, ensure_ascii=True)}"

    root = Path(args.root)
    approved_roots = [Path(r) for r in args.approved_root]
    result = read_locator(root, locator_text, approved_roots, max_bytes=max_bytes)

    if result.status == "read":
        assert result.root is not None
        assert result.path is not None
        assert result.data is not None
        if (len(os.fsencode(str(result.root))) > RESOLVED_PATH_CAP
                or len(os.fsencode(result.path.as_posix())) > RESOLVED_PATH_CAP):
            print(received)
            print("refused: unsafe-file")
            return 3
        headers = [
            received,
            f"root: {json.dumps(str(result.root), ensure_ascii=True)}",
            f"source: {json.dumps(result.path.as_posix(), ensure_ascii=True)}",
        ]
        # The ``--flag=value`` form keeps a value that starts with "-" a value.
        repeated = [f"--root={args.root}"]
        repeated += [f"--approved-root={approved}" for approved in args.approved_root]
        repeated.append(f"--locator-b64={raw_b64}")
        body = _render_body(
            headers, result.path.as_posix(), result.data, repeated,
            args.max_output_bytes, lines_range, _located_line(locator_text),
            args.window_start,
        )
        if body is None:
            # The escaped header lines alone leave no room for the file.
            print(received)
            print("refused: unsafe-file")
            return 3
        sys.stdout.write(body)
        return 0
    print(received)
    print(f"refused: {result.reason}")
    return 3


def _located_line(locator_text: str) -> int | None:
    """The line a locator points at (``#L<n>`` or ``:<n>[:<col>]``), if any."""
    match = _LOCATED_HASH.search(locator_text) or _LOCATED_COLON.search(locator_text)
    return int(match[1]) if match else None


def _render_body(
    headers: list[str], label: str, data: bytes, repeated: list[str], budget: int,
    lines_range: tuple[int, int | None] | None, located: int | None,
    window_start: int | None = None,
) -> str | None:
    """Render the header lines and the file as a bounded, numbered answer.

    Returns None when the header lines do not fit the budget.
    """
    bo = _load_bounded_output()
    answer = bo.Answer.for_args(budget, repeated)
    if not answer.add(headers):
        return None
    answer.mark_base()
    shown = bo.show_path(label)
    fields = {"budget": "output"}
    text: str | None
    if b"\0" in data:
        text, reason = None, "binary"
    else:
        try:
            text, reason = data.decode("utf-8"), ""
        except UnicodeDecodeError:
            text, reason = None, "not-utf8"
    if text is None:
        answer.add([f"@ {shown} unavailable {reason}"])
        return answer.finish("unavailable", fields=fields)[0]
    lines, crlf = bo.split_lines(text)
    total = len(lines)
    if lines_range is not None:
        first, last_wanted = lines_range
    else:
        first, last_wanted = (max(1, located - WINDOW_ABOVE) if located else 1), None
    if total == 0:
        answer.add([f"@ {shown} empty 0/0"])
        return answer.finish("complete", fields=fields)[0]
    if first > total:
        answer.add([f"@ {shown} unavailable past-end"])
        return answer.finish("unavailable", fields=fields)[0]
    last = total if last_wanted is None else min(last_wanted, total)
    header = f"@ {shown} {first}-{last}/{total}" + (f" crlf={crlf}" if crlf else "")
    result = bo.add_source_range(answer, header, shown, lines, first, last)
    tail = "" if last_wanted is None else str(last_wanted)
    budget_args = ["--max-output-bytes", str(budget)]
    # A located window skipped the lines above it; every forward page carries its
    # start so the final page offers those lines.
    start = first if lines_range is None and first > 1 else window_start
    above = min(start, total + 1) - 1 if start else 0
    carry = ["--window-start", str(start)] if above else []

    def offer_above(reason: str) -> str:
        if not above:
            if reason == "complete":
                return answer.finish("complete", fields=fields)[0]
            return answer.finish("incomplete", fields={"reason": reason, **fields})[0]
        return answer.finish("incomplete", fields={"reason": "window", **fields},
                             next_args=[*repeated, "--lines", f"1-{above}",
                                        *budget_args])[0]

    if result.next_line is None:
        return offer_above("complete")
    if result.oversize is not None:
        line, size = result.oversize
        needed = bo.raised_budget(answer, size + len(header.encode()) + 1, OUTPUT_MAX)
        if needed is not None:
            return answer.finish("incomplete", fields={"reason": "budget", **fields},
                                 next_args=[*repeated, "--lines", f"{line}-{tail}", *carry,
                                            "--max-output-bytes", str(needed)])[0]
        if line >= last:
            return offer_above("oversize")
        return answer.finish("incomplete", fields={"reason": "oversize", **fields},
                             next_args=[*repeated, "--lines", f"{line + 1}-{tail}", *carry,
                                        *budget_args])[0]
    return answer.finish("incomplete", fields={"reason": "budget", **fields},
                         next_args=[*repeated, "--lines", f"{result.next_line}-{tail}",
                                    *carry, *budget_args])[0]


if __name__ == "__main__":
    raise SystemExit(main())
