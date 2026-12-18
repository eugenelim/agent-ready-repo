#!/usr/bin/env python3
"""Print a bounded digest of a large log instead of reading it whole.

The digest names the total and matching line counts, the first matching line
with the lines after it, and the last lines of the log. Every line is cut to
300 characters and the whole digest fits within ``--max-lines``.

Exit codes: 0 digest printed, 2 refused.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import deque
from pathlib import Path
from typing import BinaryIO, Iterator, NoReturn

MAX_WIDTH = 300
DEFAULT_PATTERN = r"error|fail|traceback|exception"
FOLLOWING_LINES = 5
MAX_TAIL = 200
LINE_KEEP_BYTES = 4 * MAX_WIDTH
MATCH_OVERLAP_BYTES = 64 * 1024
READ_CHUNK_BYTES = 1024 * 1024


class _Refusal(Exception):
    """A usage error reported as one line with exit 2."""


class _Parser(argparse.ArgumentParser):
    """An argument parser whose errors are one line instead of usage text."""

    def error(self, message: str) -> NoReturn:
        raise _Refusal(message)


def clip(line: str) -> str:
    """Return ``line`` as one output line of at most the output width.

    Every character Python treats as a line break becomes a space, so a
    carriage-return progress bar cannot split one digest line into several.
    """
    line = " ".join(line.rstrip("\r\n").splitlines())
    return line if len(line) <= MAX_WIDTH else line[: MAX_WIDTH - 1] + "…"


class _Line:
    """One input line: a bounded head for printing and whether it matched."""

    def __init__(self, pattern: re.Pattern[str]) -> None:
        self.pattern = pattern
        self.head = b""
        self.carry = b""
        self.matched = False

    def feed(self, segment: bytes) -> None:
        """Add bytes of this line; search them with an overlap from the last segment."""
        if len(self.head) < LINE_KEEP_BYTES:
            self.head += segment[: LINE_KEEP_BYTES - len(self.head)]
        if not self.matched:
            window = self.carry + segment
            self.matched = bool(self.pattern.search(window.decode("utf-8", errors="replace")))
            self.carry = window[-MATCH_OVERLAP_BYTES:]

    def text(self) -> str:
        return self.head.decode("utf-8", errors="replace")


def iter_lines(stream: BinaryIO, pattern: re.Pattern[str]) -> Iterator[tuple[str, bool]]:
    """Yield each line's bounded head and whether the pattern matched anywhere in it.

    Memory stays bounded for any line length; a match is found anywhere in a
    line unless the matched text itself is longer than the overlap window.
    """
    current = _Line(pattern)
    started = False
    while True:
        chunk = stream.read(READ_CHUNK_BYTES)
        if not chunk:
            break
        parts = chunk.split(b"\n")
        for index, part in enumerate(parts):
            current.feed(part)
            started = True
            if index < len(parts) - 1:
                yield current.text(), current.matched
                current, started = _Line(pattern), False
    if started and (current.head or current.carry):
        yield current.text(), current.matched


def digest(stream: BinaryIO, pattern: re.Pattern[str], tail: int, max_lines: int) -> list[str]:
    """Return the digest lines for ``stream``, already bounded."""
    total = matches = 0
    first: list[str] = []
    after = 0
    last: deque[str] = deque(maxlen=tail) if tail else deque(maxlen=1)
    for line, matched in iter_lines(stream, pattern):
        total += 1
        if after:
            first.append(clip(line))
            after -= 1
        if matched:
            matches += 1
            if not first:
                first.append(clip(line))
                after = FOLLOWING_LINES
        last.append(clip(line))
    out = [f"lines: {total}", f"matching: {matches}"]
    if first:
        out.append("first match:")
        out.extend(first)
    else:
        out.append("first match: none")
    room = max_lines - len(out) - (1 if tail else 0)
    kept = list(last)[-room:] if tail and room > 0 else []
    if kept:
        out.append(f"last {len(kept)} lines:")
        out.extend(kept)
    return out[:max_lines]


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse and range-check the command line."""
    parser = _Parser(prog="log_digest.py")
    parser.add_argument("path", help="log file, or - for standard input")
    parser.add_argument("--pattern", default=DEFAULT_PATTERN)
    parser.add_argument("--tail", type=int, default=20)
    parser.add_argument("--max-lines", type=int, default=60)
    args = parser.parse_args(argv)
    if not 10 <= args.max_lines <= 500:
        raise _Refusal("--max-lines must be 10 to 500")
    if not 0 <= args.tail <= MAX_TAIL:
        raise _Refusal(f"--tail must be 0 to {MAX_TAIL}")
    return args


def main(argv: list[str] | None = None) -> int:
    """Print the digest; map refusals to exit 2."""
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        try:
            pattern = re.compile(args.pattern, re.IGNORECASE)
        except re.error as exc:
            raise _Refusal(f"--pattern is not a valid expression: {exc}") from exc
        if args.path == "-":
            lines = digest(sys.stdin.buffer, pattern, args.tail, args.max_lines)
        else:
            try:
                with Path(args.path).open("rb") as handle:
                    lines = digest(handle, pattern, args.tail, args.max_lines)
            except OSError as exc:
                raise _Refusal(f"cannot read the log: {exc.strerror}") from exc
    except _Refusal as exc:
        print(clip(f"refused: {exc}"), file=sys.stderr)
        return 2
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
