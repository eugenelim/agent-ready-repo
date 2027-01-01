"""Bounded, self-describing answers for the repository-reading scripts.

Every answer these scripts print is assembled here, so one place enforces the
byte budget over the whole answer -- header, content, the ``# next:`` line and
the ``# status=`` line alike. Content is added in whole blocks (one source line,
one match group, one row, one hunk); a block that does not fit is never cut.

The answer grammar, shared by ``inspect-repo.py``, ``git-context.py`` and the
body ``read-locator.py`` prints:

- the last line is ``# status=<status>`` plus ``key=value`` fields, optionally
  preceded by ``# next: <shell-quoted arguments>``;
- only the script writes a line starting ``@ `` or ``# ``;
- source lines are ``<n>:<text>`` (context ``<n>-<text>``); a line holding an
  escaped character uses ``~`` (context ``=``) and writes the character as a
  ``\\xNN`` or ``\\uNNNN`` escape, so file text cannot forge a grammar line.

This module also owns the isolated Git invocation both Git-reading scripts use:
system and global config switched off (carrying only a few of the user's value
settings), no lazy fetch, no optional locks, no hooks, fsmonitor, external diff,
textconv or colour, and a timeout on every call.

Standard library only. Python 3.11+.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import tempfile
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BUDGET_MIN = 2048
BUDGET_MAX = 200_000
BUDGET_DEFAULT = 12_000
# Caller arguments a ``next`` line repeats, measured once shell-quoted. With the
# 2048-byte floor this leaves room for the longest header and status line.
ARGS_CAP = 1024
# Room for the arguments the script itself adds to ``next`` (--skip, --expect,
# --max-bytes, full commit ids, a continuation range) and for the status line.
GENERATED_RESERVE = 200
STATUS_RESERVE = 400
MAX_READ_BYTES = 2_000_000
GIT_TIMEOUT_SECONDS = 60.0
GIT_FLOOR = (2, 32)
GIT_LAZY_FETCH_FLOOR = (2, 44)

EXIT_CODES = {"complete": 0, "no-match": 1, "incomplete": 3, "unavailable": 4, "stale": 5}
EXIT_USAGE = 2

# C0 and C1 controls other than tab, DEL, line and paragraph separators, and the
# bidirectional marks, embeddings, overrides and isolates.
_ESCAPED = re.compile(
    "[\x00-\x08\x0a-\x1f\x7f-\x9f\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]"
)


class UsageError(Exception):
    """A request the script refuses before doing any work (exit 2)."""


def has_escaped(text: str) -> bool:
    """Return True when *text* holds a character the grammar escapes."""
    return _ESCAPED.search(text) is not None


def escape(text: str) -> tuple[str, bool]:
    """Write every escaped character as ``\\xNN`` or ``\\uNNNN``; report whether any was."""
    changed = False

    def one(match: re.Match[str]) -> str:
        nonlocal changed
        changed = True
        code = ord(match.group(0))
        return f"\\x{code:02x}" if code < 0x100 else f"\\u{code:04x}"

    return _ESCAPED.sub(one, text), changed


def source_line(number: int, text: str, *, context: bool = False) -> str:
    """Render one source line with its number and the exact-or-escaped marker."""
    shown, changed = escape(text)
    marker = _MARKERS[(context, changed)]
    return f"{number}{marker}{shown}"


# (context?, escaped?) -> the character between the line number and the text.
_MARKERS = {(False, False): ":", (False, True): "~", (True, False): "-", (True, True): "="}


def show_path(path: str) -> str:
    """A path as printed: itself, or ``json:`` plus an ASCII JSON literal when unsafe.

    Unsafe means holding an escaped character, or starting with ``#``, ``@`` or
    ``json:``: a bare path row must never read as a grammar line or a literal.
    """
    if has_escaped(path) or path.startswith(("#", "@", "json:")):
        return "json:" + json.dumps(path, ensure_ascii=True)
    return path


def unsafe_path_argument(text: str) -> bool:
    """A caller path that is not a plain repository-relative POSIX path.

    Refused forms: empty, absolute, a drive letter, a backslash, a leading ``-``
    (which Git or a shell could read as an option), an escaped character, and
    empty, ``.`` or ``..`` segments other than a lone ``.`` meaning the root.
    """
    if not text or text.startswith(("/", "-")) or "\\" in text or has_escaped(text):
        return True
    if re.match(r"^[A-Za-z]:", text):
        return True
    if text == ".":
        return False
    if text.endswith("/") and len(text) > 1:
        text = text[:-1]  # a directory scope may end in one slash
    return any(part in ("", ".", "..") for part in text.split("/"))


def quote_args(args: Sequence[str]) -> str:
    """POSIX shell-quote *args* so pasting them reproduces exactly this argv."""
    return " ".join(shlex.quote(arg) for arg in args)


def check_budget(value: int, low: int = BUDGET_MIN, high: int = BUDGET_MAX) -> int:
    """Return *value* when it lies in the allowed budget range, else raise UsageError."""
    if not low <= value <= high:
        raise UsageError(f"--max-bytes must be between {low} and {high}")
    return value


def check_args_cap(args: Sequence[str]) -> None:
    """Refuse caller arguments a ``next`` would repeat when they exceed ARGS_CAP."""
    if len(quote_args(args).encode("utf-8")) > ARGS_CAP:
        raise UsageError(
            f"arguments exceed {ARGS_CAP} bytes once quoted; narrow the request"
        )


def _size(line: str) -> int:
    return len(line.encode("utf-8")) + 1


@dataclass
class Answer:
    """One budgeted answer: blocks are accepted whole while the fixed lines still fit."""

    budget: int
    reserve: int
    lines: list[str] = field(default_factory=list)
    used: int = 0
    base: int = 0

    @classmethod
    def for_args(cls, budget: int, repeated_args: Sequence[str], *, extra: int = 0) -> Answer:
        """An answer reserving room for a ``next`` that repeats *repeated_args*."""
        next_room = len("# next: ") + len(quote_args(repeated_args).encode("utf-8"))
        return cls(budget, next_room + GENERATED_RESERVE + STATUS_RESERVE + extra)

    def room(self) -> int:
        """Bytes still available to content blocks."""
        return self.budget - self.reserve - self.used

    def fits(self, block: Sequence[str]) -> bool:
        """Return True when *block* fits in the room left."""
        return sum(_size(line) for line in block) <= self.room()

    def add(self, block: Sequence[str]) -> bool:
        """Append *block* whole and return True, or leave the answer unchanged."""
        if not self.fits(block):
            return False
        self.lines.extend(block)
        self.used += sum(_size(line) for line in block)
        return True

    def mark_base(self) -> None:
        """Record the fixed header lines added so far; content starts after them."""
        self.base = self.used

    def capacity(self) -> int:
        """Content bytes an otherwise empty page can hold."""
        return self.budget - self.reserve - self.base

    def block_size(self, block: Sequence[str]) -> int:
        """Encoded size of *block* as printed."""
        return sum(_size(line) for line in block)

    def finish(
        self,
        status: str,
        *,
        next_args: Sequence[str] | None = None,
        fields: dict[str, object] | None = None,
    ) -> tuple[str, int]:
        """Return the rendered answer and its exit code; the budget is a hard bound."""
        out = list(self.lines)
        if next_args:
            out.append("# next: " + quote_args(next_args))
        parts = [f"status={status}"]
        for key, value in (fields or {}).items():
            if value is None or value == "":
                continue
            parts.append(f"{key}={value}")
        head = "\n".join(out)
        prefix_size = len(head.encode("utf-8")) + (1 if out else 0)
        base = "# " + " ".join(parts) + " bytes="
        used = 0
        for _ in range(3):  # the byte count's own digits change the count
            status_line = f"{base}{used}/{self.budget}"
            used = prefix_size + len(status_line.encode("utf-8")) + 1
        status_line = f"{base}{used}/{self.budget}"
        text = (head + "\n" if out else "") + status_line + "\n"
        if len(text.encode("utf-8")) > self.budget:
            # A fixed line outgrew its reservation: a defect, never a silent overrun.
            raise RuntimeError("answer exceeded its budget")
        return text, EXIT_CODES[status]


def split_lines(text: str) -> tuple[list[str], int]:
    """Split on line feed only, drop the final empty piece, strip CR before LF.

    Returns the lines and how many carried a trailing carriage return, so line
    numbers match ``git diff`` and ``grep -n``.
    """
    pieces = text.split("\n")
    if pieces and pieces[-1] == "":
        pieces.pop()
    crlf = 0
    lines = []
    for piece in pieces:
        if piece.endswith("\r"):
            crlf += 1
            piece = piece[:-1]
        lines.append(piece)
    return lines, crlf


@dataclass
class RangeResult:
    """Where a source range stopped, and why."""

    next_line: int | None  # first unshown line, or None when the range finished
    oversize: tuple[int, int] | None = None  # (line, bytes) of a line too big to show


def add_source_range(
    answer: Answer, header: str, label: str, lines: list[str], first: int, last: int
) -> RangeResult:
    """Add lines *first*..*last* (1-based, inclusive) under *header*, whole lines only.

    A line that cannot fit even on an otherwise empty page is named with
    ``@ <label>:<n> oversize bytes=<size>`` instead of being cut.
    """
    number = first
    header_pending = True
    while number <= last:
        row = source_line(number, lines[number - 1])
        block = [header, row] if header_pending else [row]
        if answer.add(block):
            header_pending = False
            number += 1
            continue
        size = answer.block_size([row])
        if answer.block_size(block) > answer.capacity() or (
            header_pending and answer.used == answer.base
        ):
            answer.add([f"@ {label}:{number} oversize bytes={size}"])
            return RangeResult(number, (number, size))
        return RangeResult(number)
    if header_pending:
        answer.add([header])
    return RangeResult(None)


# ── isolated Git ─────────────────────────────────────────────────────────────


class GitUnavailable(Exception):
    """Git could not answer; ``reason`` is the status-line reason."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason


class NoGit(Exception):
    """The ``git`` program is absent or the root is not a Git work tree."""


_USER_VALUES: dict[str, dict[str, list[str]]] = {}
_CARRIED = ("core.excludesfile", "core.autocrlf", "core.eol")
_CONFIG_LOCATION_ENV = ("HOME", "XDG_CONFIG_HOME", "GIT_CONFIG_GLOBAL",
                        "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM")


def git_env(index_file: Path | None = None) -> dict[str, str]:
    """The isolated environment: no ``GIT_*`` from the caller, no system or global config."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_NO_LAZY_FETCH": "1",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
    })
    if index_file is not None:
        env["GIT_INDEX_FILE"] = str(index_file)
    return env


def _user_config(
    scope: str | None, key: str, *, all_values: bool = False, cwd: Path | None = None,
) -> list[str]:
    """Read one config value without following includes; *scope* None means effective."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GIT_") or k in _CONFIG_LOCATION_ENV}
    flag = "--get-all" if all_values else "--get"
    env["LC_ALL"] = "C"
    argv = ["git", "config", *([scope] if scope else []), "--no-includes", flag, key]
    try:
        done = subprocess.run(
            argv, capture_output=True, check=False, timeout=GIT_TIMEOUT_SECONDS, env=env,
            cwd=str(cwd) if cwd is not None else tempfile.gettempdir(),
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        return []  # no Git program: the caller walks instead
    except subprocess.TimeoutExpired as exc:
        raise GitUnavailable("git-timeout", f"reading {key}") from exc
    except OSError as exc:
        raise GitUnavailable("git-failed", f"reading {key}: {exc}") from exc
    if done.returncode == 1:
        return []  # unset
    if done.returncode != 0:
        # Outside a repository the effective read fails like an unset key.
        if b"not in a git directory" in done.stderr or b"not a git repository" in done.stderr:
            return []
        raise GitUnavailable("git-failed", f"reading {key}: "
                             + done.stderr.decode("utf-8", "replace")[:160])
    return [v for v in done.stdout.decode("utf-8", "replace").split("\n") if v]


def _safe_override_path(value: str | None) -> Path | None:
    """An environment folder override, or None unless it is absolute with no ``..`` part.

    The XDG base-directory rules ignore a relative value, and Git does the same.
    """
    if not value or "\0" in value or not os.path.isabs(value):
        return None
    path = Path(value)
    return None if ".." in path.parts else path


def user_values(root: Path) -> dict[str, list[str]]:
    """The effective line-ending and ignore values, and the user's safe directories.

    The ``core.*`` values are read in *root* across every scope, so a
    repository's own setting wins exactly as it does in native Git; they are
    then carried as ``-c`` flags because the isolated calls switch off system
    and global config. ``safe.directory`` is honoured by Git only from system,
    global or command-line config, so the user's values are carried too.
    """
    cached = _USER_VALUES.get(str(root))
    if cached is None:
        values: dict[str, list[str]] = {}
        for key in _CARRIED:
            found = _user_config(None, key, cwd=root)
            if found:
                values[key] = found[-1:]
        if "core.excludesfile" not in values:
            base = (_safe_override_path(os.environ.get("XDG_CONFIG_HOME"))
                    or Path.home() / ".config")
            default = base / "git" / "ignore"
            if default.is_file():
                values["core.excludesfile"] = [str(default)]
        safe = _user_config("--system", "safe.directory", all_values=True)
        safe += _user_config("--global", "safe.directory", all_values=True)
        if safe:
            values["safe.directory"] = safe
        _USER_VALUES[str(root)] = cached = values
    return cached


def git_flags(root: Path) -> list[str]:
    """Fixed flags for every isolated Git call."""
    settings = {
        "core.fsmonitor": "false",
        # No hook can exist under the null device, and nothing is left behind.
        "core.hooksPath": os.devnull,
        "core.attributesFile": os.devnull,
        "core.untrackedCache": "false",
        "core.splitIndex": "false",
        "color.ui": "never",
        "diff.ignoreSubmodules": "dirty",
        "submodule.recurse": "false",
        # "diff" or "log" would start Git inside a submodule with its own config.
        "diff.submodule": "short",
        "status.submoduleSummary": "false",
    }
    flags = ["--no-pager", "--no-replace-objects", "--literal-pathspecs"]
    for key, value in settings.items():
        flags += ["-c", f"{key}={value}"]
    for key, values in user_values(root).items():
        for value in values:
            flags += ["-c", f"{key}={value}"]
    return flags


DIFF_FLAGS = ["--no-ext-diff", "--no-textconv", "--no-color", "--ignore-submodules=dirty"]


def run_git(
    root: Path, args: Sequence[str], *, index_file: Path | None = None,
    check: bool = True, timeout: float | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run one isolated Git call in *root*.

    Raises ``NoGit`` when the program is missing or *root* is not a work tree,
    ``GitUnavailable('git-timeout')`` past the timeout, and, with *check*,
    ``GitUnavailable('git-failed')`` on any other non-zero exit.
    """
    argv = ["git", *git_flags(root), *args]
    try:
        done = subprocess.run(
            argv, cwd=str(root), env=git_env(index_file), capture_output=True,
            check=False, timeout=GIT_TIMEOUT_SECONDS if timeout is None else timeout,
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError as exc:
        raise NoGit("git program not found") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitUnavailable("git-timeout") from exc
    except OSError as exc:
        raise GitUnavailable("git-failed", str(exc)) from exc
    if check and done.returncode != 0:
        raise GitUnavailable("git-failed", done.stderr.decode("utf-8", "replace")[:200])
    return done


def hash_git_output(
    root: Path, args: Sequence[str], digest: Any, *, index_file: Path | None = None,
) -> None:
    """Feed one isolated Git call's stdout into *digest* in chunks, never holding it whole."""
    argv = ["git", *git_flags(root), *args]
    try:
        process = subprocess.Popen(
            argv, cwd=str(root), env=git_env(index_file), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    except FileNotFoundError as exc:
        raise NoGit("git program not found") from exc
    except OSError as exc:
        raise GitUnavailable("git-failed", str(exc)) from exc
    expired = threading.Event()

    def stop() -> None:
        expired.set()
        process.kill()

    timer = threading.Timer(GIT_TIMEOUT_SECONDS, stop)
    timer.start()
    try:
        assert process.stdout is not None
        while chunk := process.stdout.read(1 << 20):
            digest.update(chunk)
        process.wait()
    finally:
        timer.cancel()
        if process.poll() is None:
            process.kill()
            process.wait()
    if expired.is_set():
        raise GitUnavailable("git-timeout")
    if process.returncode != 0:
        raise GitUnavailable("git-failed", f"git {args[0]} exited {process.returncode}")


def require_work_tree(root: Path) -> None:
    """Raise ``NoGit`` unless *root* is inside a Git work tree (exit status, not message text)."""
    done = run_git(root, ["rev-parse", "--is-inside-work-tree"], check=False)
    if done.returncode == 0 and done.stdout.strip() == b"true":
        return
    # Only Git's own (untranslated, LC_ALL=C) statement selects the walk; every
    # other failure is reported, never silently replaced by a wider scan.
    if done.returncode != 0 and b"not a git repository" in done.stderr:
        raise NoGit("not a git work tree")
    if done.returncode == 0:
        raise NoGit("not inside a work tree")
    raise GitUnavailable("git-failed", done.stderr.decode("utf-8", "replace")[:200])


def git_version(root: Path) -> tuple[int, ...]:
    """The running Git's version as integers, e.g. ``(2, 44, 0)``."""
    done = run_git(root, ["version"])
    match = re.search(rb"git version (\d+)\.(\d+)(?:\.(\d+))?", done.stdout)
    if match is None:
        raise GitUnavailable("git-version")
    return tuple(int(part or 0) for part in match.groups())


def require_git_floor(root: Path) -> tuple[int, ...]:
    """Refuse a Git older than the floor the isolation depends on."""
    version = git_version(root)
    if version < GIT_FLOOR:
        raise GitUnavailable("git-version")
    return version


CONFIG_CAP = 1024 * 1024
_INCLUDE_KEY = re.compile(r"^(?:include\.path|includeif\..+)$")
ReadFile = Callable[[Path, Path, int], bytes]


def _valid_git_dir(path: Path) -> bool:
    """What Git itself accepts as a repository directory: HEAD plus objects or a common dir."""
    return (path / "HEAD").is_file() and (
        (path / "objects").is_dir() or (path / "commondir").is_file())


def find_git_dir(root: Path, read_file: ReadFile) -> Path | None:
    """Find the Git directory for *root* the way Git does, without running Git.

    A ``.git`` directory Git would reject is skipped, as Git skips it, so the
    config checked here belongs to the repository Git will use.
    """
    found = find_git(root, read_file)
    return None if found is None else found[1]


def find_git(root: Path, read_file: ReadFile) -> tuple[Path, Path] | None:
    """The folder holding *root*'s ``.git`` and the Git directory it names."""
    for base in (root, *root.parents):
        dot = base / ".git"
        if not os.path.lexists(dot):
            continue
        if dot.is_dir():
            if _valid_git_dir(dot):
                return base, dot
            continue
        try:
            text = read_file(base, dot, 4096).decode("utf-8")
        except (OSError, ValueError):
            return None
        if not text.startswith("gitdir: "):
            return None
        target = Path(text[len("gitdir: "):].strip())
        return base, (target if target.is_absolute() else base / target)
    return None


def repository_config_keys(root: Path, read_file: ReadFile) -> tuple[Path, list[str]]:
    """The Git directory and the keys of its own config files, read without includes.

    Git follows ``include.path`` on every command that reads config, even
    ``git config --no-includes``, so an include naming a FIFO would block every
    call in the root. The files are copied and listed from a temporary
    directory, before any Git call runs in the repository. *read_file* is the
    caller's confined reader; it raises on anything but a regular file.
    """
    git_dir = find_git_dir(root, read_file)
    if git_dir is None:
        raise NoGit("not a git work tree")
    files = [git_dir / "config", git_dir / "config.worktree"]
    common = git_dir / "commondir"
    if os.path.lexists(common):
        try:
            text = read_file(git_dir, common, 4096)
        except (OSError, ValueError) as exc:
            raise GitUnavailable("git-config", "commondir unreadable") from exc
        common_dir = Path(os.fsdecode(text.strip()))
        files.append((common_dir if common_dir.is_absolute() else git_dir / common_dir)
                     / "config")
    keys: list[str] = []
    with tempfile.TemporaryDirectory(prefix="bounded-git-config-") as tmp:
        for path in files:
            if not os.path.lexists(path):
                continue
            try:
                data = read_file(path.parent, path, CONFIG_CAP)
            except (OSError, ValueError) as exc:
                raise GitUnavailable("git-config", f"{path.name} unreadable") from exc
            copy = Path(tmp) / "config"
            copy.write_bytes(data)
            try:
                done = subprocess.run(
                    ["git", "config", "--file", str(copy), "--list", "-z", "--no-includes"],
                    cwd=tmp, env=git_env(), capture_output=True, check=False,
                    timeout=GIT_TIMEOUT_SECONDS, stdin=subprocess.DEVNULL)
            except FileNotFoundError as exc:
                raise NoGit("git program not found") from exc
            except subprocess.TimeoutExpired as exc:
                raise GitUnavailable("git-timeout", "listing config") from exc
            if done.returncode != 0:
                raise GitUnavailable("git-failed", f"{path.name} does not parse")
            keys += [entry.split(b"\n", 1)[0].decode("utf-8", "replace").lower()
                     for entry in done.stdout.split(b"\0") if entry]
    return git_dir, keys


def has_include(keys: Sequence[str]) -> bool:
    """Whether repository config pulls in another file Git would follow."""
    return any(_INCLUDE_KEY.match(key) for key in keys)


def require_same_git_dir(root: Path, git_dir: Path) -> None:
    """Refuse when Git resolves a different repository than the one checked."""
    done = run_git(root, ["rev-parse", "--absolute-git-dir"])
    resolved = os.fsdecode(done.stdout.rstrip(b"\n"))
    if os.path.realpath(resolved) != os.path.realpath(git_dir):
        raise GitUnavailable("git-config", "Git resolves a different repository")


# Room an oversize block needs beyond its own bytes and the reserved fixed lines:
# one ``@`` header or oversize line, whose longest form is a path shown as JSON.
OVERSIZE_LINE_ROOM = 256


def raised_budget(answer: Answer, block_bytes: int, ceiling: int = BUDGET_MAX) -> int | None:
    """The smallest budget whose empty page holds *block_bytes*, or None past *ceiling*."""
    needed = block_bytes + answer.reserve + answer.base + OVERSIZE_LINE_ROOM
    needed = max(needed, answer.budget + 1)
    return needed if needed <= ceiling else None


def report_cause(program: str, exc: GitUnavailable) -> None:
    """Print a Git refusal's cause on stderr, escaped and at most 200 characters."""
    import sys

    detail = str(exc)
    if detail and detail != exc.reason:
        shown, _ = escape(detail[:200])
        print(f"{program}: {exc.reason}: {shown}", file=sys.stderr)


def reconfigure_streams() -> None:
    """Switch stdout and stderr to UTF-8 before the first write (pack rule)."""
    import sys

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
