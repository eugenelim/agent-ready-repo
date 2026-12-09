"""Reserve and reconcile one foreground host dispatch per admitted Jira request."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import stat
import subprocess
import sys
import time
from collections.abc import Generator
from pathlib import Path
from uuid import UUID, uuid4


class LaunchError(ValueError):
    """A launch binding or trusted runtime location could not be verified."""


class ClaimBusy(LaunchError):
    """Another writer still holds the shared claim lock after its deadline."""

    code = "claim_busy"


def _worktree(path: Path) -> tuple[Path, Path]:
    """Verify an exact checkout root and derive its shared metadata directory."""
    root = path.resolve(strict=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    result = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "rev-parse",
            "--path-format=absolute",
            "--show-toplevel",
            "--git-common-dir",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    lines = result.stdout.splitlines()
    if result.returncode or len(lines) != 2 or Path(lines[0]).resolve() != root:
        raise LaunchError("expected a Git worktree root")
    common = Path(lines[1])
    if not common.is_absolute() or ".." in common.parts:
        raise LaunchError("expected an absolute Git metadata directory")
    return root, common


_MAX_STORE_BYTES = 16 * 1024 * 1024
_LOCK_WAIT_SECONDS = 2.0


def _identity(parent: int, name: str, fd: int) -> None:
    """Check that the directory entry still names the inode opened without following links."""
    named = os.stat(name, dir_fd=parent, follow_symlinks=False)
    if not os.path.samestat(named, os.fstat(fd)):
        raise LaunchError("claim store identity changed")


@contextlib.contextmanager
def _transaction(
    common: Path, *, clustered: bool = False, read_only: bool = False
) -> Generator[dict, None, None]:
    """Lock the Git directory, read via a pinned fd and publish by relative atomic rename."""
    store = "clusters.json" if clustered else "claims.json"
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        raise LaunchError("manual handoff required: POSIX claim storage unavailable")
    import fcntl

    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with contextlib.ExitStack() as stack:

        def open_fd(name: str, mode: int, parent: int | None = None) -> int:
            """Keep each verified descriptor pinned for the entire transaction."""
            fd = os.open(name, mode, 0o600, dir_fd=parent)
            stack.callback(os.close, fd)
            return fd

        common_fd = open_fd("/", flags)
        ancestry = []
        for part in common.parts[1:]:
            child = open_fd(part, flags, common_fd)
            ancestry.append((common_fd, part, child))
            common_fd = child
        deadline = time.monotonic() + _LOCK_WAIT_SECONDS
        while True:
            try:
                fcntl.flock(common_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ClaimBusy("claim store busy; retry with the same request ID") from None
                time.sleep(min(remaining, 0.05))
        if not read_only:
            with contextlib.suppress(FileExistsError):
                os.mkdir("jira-delivery", 0o700, dir_fd=common_fd)
        try:
            directory = open_fd("jira-delivery", flags, common_fd)
        except FileNotFoundError:
            if not read_only:
                raise
            yield {}
            return
        ancestry.append((common_fd, "jira-delivery", directory))
        info = os.fstat(directory)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise LaunchError("untrusted claim directory")

        def verify_ancestry() -> None:
            """Reject a renamed ancestor before publication and before returning a permit."""
            for parent, component, fd in ancestry:
                _identity(parent, component, fd)

        verify_ancestry()
        try:
            old = open_fd(store, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, directory)
        except FileNotFoundError:
            old = None
            original = b"{}"
        else:
            info = os.fstat(old)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or info.st_uid != os.getuid()
                or info.st_mode & 0o077
                or info.st_size > _MAX_STORE_BYTES
            ):
                raise LaunchError("untrusted claim file")
            with os.fdopen(old, "rb", closefd=False) as stream:
                original = stream.read(_MAX_STORE_BYTES + 1)
            if len(original) != info.st_size:
                raise LaunchError("claim store changed during read")
        data = json.loads(original)
        if not isinstance(data, dict):
            raise LaunchError("invalid claim store")
        yield data
        verify_ancestry()
        if old is not None:
            _identity(directory, store, old)
        if read_only:
            return
        payload = json.dumps(data, separators=(",", ":")).encode()
        if payload == original:
            return
        if len(payload) > _MAX_STORE_BYTES:
            raise LaunchError("claim store is full")
        temporary = "pending-" + uuid4().hex
        output = open_fd(
            temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, directory
        )
        try:
            with os.fdopen(output, "wb", closefd=False) as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(output)
            _identity(directory, temporary, output)
            if old is None:
                # Exclusive linking refuses a destination inserted after our read.
                os.link(
                    temporary,
                    store,
                    src_dir_fd=directory,
                    dst_dir_fd=directory,
                    follow_symlinks=False,
                )
                os.unlink(temporary, dir_fd=directory)
            else:
                _identity(directory, store, old)
                os.replace(temporary, store, src_dir_fd=directory, dst_dir_fd=directory)
            _identity(directory, store, output)
            os.fsync(directory)
            os.fsync(common_fd)
            verify_ancestry()
        finally:
            with contextlib.suppress(FileNotFoundError):
                _identity(directory, temporary, output)
                os.unlink(temporary, dir_fd=directory)


def _text(value: str, field: str) -> str:
    """Accept bounded printable host metadata for exact binding comparisons."""
    if not value or len(value) > 256 or not value.isprintable() or value != value.strip():
        raise LaunchError(f"invalid {field}")
    return value


def prepare(
    *,
    request: str,
    site: str,
    issue_id: str,
    revision: str,
    host: str,
    repository: Path,
    workspace: Path,
    admitted: bool,
    writer_available: bool,
) -> dict[str, str]:
    """Return a single dispatch permit, a reconciliation instruction or a handoff."""
    request = str(UUID(request))
    site = site.lower()
    if not re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", site):
        raise LaunchError("expected a Jira site hostname")
    if not re.fullmatch(r"[1-9][0-9]{0,31}", issue_id):
        raise LaunchError("expected an immutable numeric Jira issue ID")
    root, common = _worktree(repository)
    work, work_common = _worktree(workspace)
    if common != work_common:
        raise LaunchError("workspace belongs to another repository")
    binding = {
        "site": site,
        "issue": issue_id,
        "revision": _text(revision, "revision"),
        "host": _text(host, "host"),
        "repository": str(root),
        "workspace": str(work),
    }
    with _transaction(common) as claims:
        claim = claims.get(request)
        if claim:
            if claim["binding"] != binding:
                raise LaunchError("request identity already bound to different inputs")
            action = {"dispatching": "lookup", "acknowledged": "resume", "finished": "finished"}[
                claim["state"]
            ]
            return {"action": action, "request": request, "session": claim["session"] or ""}
        if not admitted or not writer_available:
            return {
                "action": "manual",
                "request": request,
                "reason": "admission or host unavailable",
            }
        for owner, row in claims.items():
            other = row["binding"]
            if row["state"] != "finished" and (
                (site, issue_id) == (other["site"], other["issue"])
                or str(work) == other["workspace"]
            ):
                return {"action": "occupied", "request": request, "owner_request": owner}
        claims[request] = {"binding": binding, "state": "dispatching", "session": None}
        return {"action": "dispatch", "request": request}


def observe(action: str, request: str, repository: Path, session: str) -> dict[str, str]:
    """Bind a verified host acknowledgment or release the confirmed ended writer."""
    request = str(UUID(request))
    session = _text(session, "session ID")
    root, common = _worktree(repository)
    with _transaction(common) as claims:
        claim = claims.get(request)
        if not claim or claim["binding"]["repository"] != str(root):
            raise LaunchError("unknown request binding")
        if claim["session"] is not None and claim["session"] != session:
            raise LaunchError("host session identity mismatch")
        if action == "acknowledge" and claim["state"] != "finished":
            state = "acknowledged"
        elif action == "finish" and claim["session"] == session:
            state = "finished"
        else:
            raise LaunchError("invalid claim transition")
        claim.update(state=state, session=session)
        return {"action": state, "request": request, "session": session}


def main(argv: list[str] | None = None) -> int:
    """Operate the claim before dispatch and after authoritative host observations."""
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for name in ("prepare", "acknowledge", "finish"):
        sub = modes.add_parser(name)
        sub.add_argument("--request", required=True)
        sub.add_argument("--repository", required=True, type=Path)
        if name == "prepare":
            for field in ("site", "issue-id", "revision", "host"):
                sub.add_argument("--" + field, required=True)
            sub.add_argument("--workspace", required=True, type=Path)
            sub.add_argument("--admitted", action="store_true")
            sub.add_argument("--writer-available", action="store_true")
        else:
            sub.add_argument("--session", required=True)
    args = vars(parser.parse_args(argv))
    mode = args.pop("mode")
    try:
        result = prepare(**args) if mode == "prepare" else observe(mode, **args)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({"action": "refused", "reason": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
