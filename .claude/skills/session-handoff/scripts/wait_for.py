#!/usr/bin/env python3
"""Block until a process exits, a file appears, or a log line matches.

One call replaces a turn-by-turn polling loop. The script polls inside its own
process and prints one status line plus a bounded tail of the watched file.

Exit codes: 0 the condition was met, 1 the timeout elapsed first, 2 refused.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from pathlib import Path
from typing import NoReturn

MAX_WIDTH = 300
MAX_TIMEOUT = 86400
MAX_TAIL = 200
TAIL_WINDOW_BYTES = 1024 * 1024
SCAN_CHUNK_BYTES = 1024 * 1024
MATCH_OVERLAP_BYTES = 64 * 1024
MAX_PID = 2**31 - 1


class _Refusal(Exception):
    """A usage error reported as one line with exit 2."""


class _Parser(argparse.ArgumentParser):
    """An argument parser whose errors are one line instead of usage text."""

    def error(self, message: str) -> NoReturn:
        raise _Refusal(message)


def clip(line: str) -> str:
    """Return ``line`` as one output line of at most the output width."""
    line = " ".join(line.rstrip("\r\n").splitlines())
    return line if len(line) <= MAX_WIDTH else line[: MAX_WIDTH - 1] + "…"


def tail_lines(path: Path, count: int) -> list[str]:
    """Return the last ``count`` lines of ``path``, reading at most 1 MiB."""
    if count == 0:
        return []
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - TAIL_WINDOW_BYTES))
            data = handle.read()
    except OSError:
        return []
    lines = data.decode("utf-8", errors="replace").splitlines()
    return [clip(line) for line in lines[-count:]]


def pid_running(pid: int) -> bool:
    """Return whether a process with ``pid`` exists on a POSIX host."""
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return False
    except PermissionError:
        return True
    return True


class _LogScanner:
    """Scan a growing log for a pattern, reading only bytes not yet seen.

    Each new segment of a line is searched with an overlap from the previous
    one, so a match is found anywhere in a line of any length unless the
    matched text itself is longer than the overlap window.
    """

    def __init__(self, path: Path, pattern: re.Pattern[str]) -> None:
        self.path = path
        self.pattern = pattern
        self.offset = 0
        self.carry = b""

    def matched(self) -> bool:
        """Return whether any line read so far matches."""
        try:
            with self.path.open("rb") as handle:
                size = handle.seek(0, os.SEEK_END)
                if size < self.offset:
                    self.offset, self.carry = 0, b""
                handle.seek(self.offset)
                while True:
                    chunk = handle.read(SCAN_CHUNK_BYTES)
                    if not chunk:
                        return False
                    self.offset += len(chunk)
                    parts = chunk.split(b"\n")
                    for index, part in enumerate(parts):
                        window = self.carry + part
                        if self.pattern.search(window.decode("utf-8", errors="replace")):
                            return True
                        last = index == len(parts) - 1
                        self.carry = window[-MATCH_OVERLAP_BYTES:] if last else b""
        except OSError:
            return False


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse and range-check the command line."""
    parser = _Parser(prog="wait_for.py", add_help=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pid", type=int)
    mode.add_argument("--file", type=Path)
    mode.add_argument("--log", type=Path)
    parser.add_argument("--pattern")
    parser.add_argument("--timeout", type=float, required=True)
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--tail", type=int, default=20)
    args = parser.parse_args(argv)
    if not 1 <= args.timeout <= MAX_TIMEOUT:
        raise _Refusal(f"--timeout must be 1 to {MAX_TIMEOUT} seconds")
    if not 0 <= args.tail <= MAX_TAIL:
        raise _Refusal(f"--tail must be 0 to {MAX_TAIL}")
    if not 0.05 <= args.interval <= 60:
        raise _Refusal("--interval must be 0.05 to 60 seconds")
    if args.log is not None and not args.pattern:
        raise _Refusal("--log needs --pattern")
    if args.log is None and args.pattern:
        raise _Refusal("--pattern needs --log")
    if args.pid is not None and not 1 <= args.pid <= MAX_PID:
        raise _Refusal(f"--pid must be a process id from 1 to {MAX_PID}")
    if args.pid is not None and os.name == "nt":
        raise _Refusal("--pid is not supported on Windows; use --file or --log")
    return args


def run(args: argparse.Namespace) -> int:
    """Wait for the condition and print the result; return the exit code."""
    if args.pattern is not None:
        try:
            scanner = _LogScanner(args.log, re.compile(args.pattern))
        except re.error as exc:
            raise _Refusal(f"--pattern is not a valid expression: {exc}") from exc
        condition, label = scanner.matched, "log pattern"
    elif args.file is not None:
        condition, label = args.file.exists, "file"
    else:
        condition, label = (lambda: not pid_running(args.pid)), f"process {args.pid} exit"

    started = time.monotonic()
    deadline = started + args.timeout
    met = condition()
    while not met and time.monotonic() < deadline:
        time.sleep(min(args.interval, max(0.0, deadline - time.monotonic())))
        met = condition()
    elapsed = time.monotonic() - started

    state = "met" if met else "timeout"
    print(clip(f"{state}: {label} after {elapsed:.0f}s"))
    watched = args.log if args.log is not None else args.file
    if watched is not None:
        for line in tail_lines(watched, args.tail):
            print(line)
    return 0 if met else 1


def main(argv: list[str] | None = None) -> int:
    """Run the command line and map refusals to exit 2."""
    try:
        return run(parse_args(sys.argv[1:] if argv is None else argv))
    except _Refusal as exc:
        print(clip(f"refused: {exc}"), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("refused: interrupted", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
