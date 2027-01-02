"""Owner-only creation of seals, redactions, and ownership records."""

from __future__ import annotations

import datetime as dt
import errno
import json
import os
import secrets
import stat
from pathlib import Path

import envappend as a
import envlib as e

NOT_NEW_FOLDER = "destination is not a new private folder: write seals on a local disk"


def refused() -> e.Report:
    return e.Report(errors=["invalid input"])


def profile_paths(path: str) -> dict:
    p = e.safe_path(path)
    profile = e.parse_profile(p)
    if (
        profile["missing_required"]
        or profile.get("local_profile_missing")
        or profile.get("local_profile_mismatch")
    ):
        raise ValueError()
    for key in ("journal_path", "decisions_path", "seals_dir", "evidence_dir"):
        value = Path(profile[key])
        profile[key] = str(value if value.is_absolute() else p.parent / value)
    return profile


def decision_context(profile: dict) -> tuple:
    report = e.verify_decisions(profile["decisions_path"], lane=profile.get("lane"))
    if not report.ok or report.info["environment"] != profile["environment"]:
        raise ValueError()
    return e.decisions_context(profile["decisions_path"], lane=profile.get("lane"))


def _exclusive(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def _exclusive_at(dirfd: int, name: str, data: bytes) -> tuple[int, int]:
    """Create `name` inside the folder `dirfd` names, write `data`, and leave it read-only. The
    file is made and changed only through its own descriptor, never by path. Returns the file's
    device and inode."""
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dirfd)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view) :]
        os.fsync(fd)
        os.fchmod(fd, 0o400)
        made = os.fstat(fd)
        return (made.st_dev, made.st_ino)
    except BaseException:
        made = os.fstat(fd)
        now = os.stat(name, dir_fd=dirfd, follow_symlinks=False)
        # Still open, so the inode is ours; a second name means it is not only ours.
        if (now.st_dev, now.st_ino) == (made.st_dev, made.st_ino) and now.st_nlink == 1:
            os.unlink(name, dir_fd=dirfd)
        raise
    finally:
        os.close(fd)


def _still_ours(dirfd: int, name: str, identity: tuple[int, int], data: bytes) -> bool:
    """True when `name` in the folder `dirfd` is a regular file with the device and inode this
    call recorded, no other name, and exactly the bytes it wrote. On a file system that reuses
    freed inode numbers, the bytes keep a file made later under the same name unless it holds
    exactly the written bytes. The name is opened without following a link and without
    blocking on a FIFO; one file is open at a time."""
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dirfd)
    try:
        now = os.fstat(fd)
        if not stat.S_ISREG(now.st_mode) or (now.st_dev, now.st_ino) != identity:
            return False
        if now.st_nlink != 1 or now.st_size != len(data):  # a second name: not only ours
            return False
        chunks, total = [], 0
        while total <= len(data):
            chunk = os.read(fd, min(1 << 20, len(data) + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
        return b"".join(chunks) == data
    finally:
        os.close(fd)


def _seal_contents(
    files: list,
    subject: str | None,
    allow_unscanned: bool,
    listed: tuple,
    capture_plan_sha256: str | None,
    expectations_sha256: str | None,
    keep_prefix: str | None,
    profile_sha256: str | None,
) -> dict[str, bytes]:
    """Every file of the seal, `SEAL.json` and `SHA256SUMS` included, as name -> bytes. ValueError
    (or OSError) on any input the seal must refuse; nothing is written."""
    keep_prefix = e.check_keep_prefix(keep_prefix)
    if allow_unscanned:
        keep_prefix = None  # no scan runs, so no name is kept under the prefix
    elif keep_prefix is not None and not e._digest(profile_sha256):
        raise ValueError()  # a kept prefix is recorded with the profile it came from
    contents: dict[str, bytes] = {}
    paths = [e.safe_path(p) for p in files]
    subject_path = e.safe_path(subject) if subject is not None else None
    if subject_path is not None and subject_path not in paths:
        paths.append(subject_path)
    for path in paths:
        name = path.name
        if (
            name in contents
            or name in ("SEAL.json", "SHA256SUMS")
            or any(c in name for c in "\r\n")
        ):
            raise ValueError()
        data = e.read_bytes(path)
        if not allow_unscanned and e.scan_text(data.decode("utf-8"), listed, keep_prefix):
            raise ValueError()
        contents[name] = data
    data = contents[subject_path.name] if subject_path else b""
    if subject_path and (not data or not data.endswith(b"\n")):
        raise ValueError()
    meta = {
        "format": 1,
        "created_utc": e.utc_now(),
        "files": len(contents),
        "subject": subject_path.name if subject_path else None,
        "subject_bytes": len(data),
        "subject_sha256": e.sha256_hex(data),
        "subject_head_sha256": e.sha256_hex(data.split(b"\n")[-2] + b"\n")
        if data
        else e.sha256_hex(b""),
    }
    if allow_unscanned:
        meta["unscanned"] = True
    if keep_prefix is not None:
        meta["kept_session_prefix"] = keep_prefix
        meta["profile_sha256"] = profile_sha256
    for key, value in (
        ("capture_plan_sha256", capture_plan_sha256),
        ("expectations_sha256", expectations_sha256),
    ):
        if value is not None:
            if not e._digest(value):
                raise ValueError()
            meta[key] = value
    contents["SEAL.json"] = e.canonical(meta) + b"\n"
    contents["SHA256SUMS"] = "".join(
        e.sha256_hex(value) + "  " + name + "\n" for name, value in sorted(contents.items())
    ).encode("utf-8")
    return contents


def write_seal(
    dest: str,
    files: list,
    subject: str | None = None,
    allow_unscanned: bool = False,
    listed: tuple = (),
    capture_plan_sha256: str | None = None,
    expectations_sha256: str | None = None,
    keep_prefix: str | None = None,
    profile_sha256: str | None = None,
) -> e.Report:
    """Write a sealed folder at `dest` from `files`. A refusal leaves no folder behind, or says
    `seal folder may remain` when it cannot prove what it made is gone."""
    try:
        contents = _seal_contents(
            files,
            subject,
            allow_unscanned,
            listed,
            capture_plan_sha256,
            expectations_sha256,
            keep_prefix,
            profile_sha256,
        )
        return _write_checked(e.safe_path(dest), contents)
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
        return refused()


def _write_checked(root: Path, contents: dict[str, bytes]) -> e.Report:
    """Create the folder `root`, write `contents` into it, make it read-only and verify it. On a
    refusal after the folder exists, remove what this call made."""
    parentfd = os.open(root.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.mkdir(
            root.name, 0o700, dir_fd=parentfd
        )  # an existing destination fails here, untouched
        try:
            dirfd = os.open(
                root.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parentfd
            )
        except OSError as exc:
            report = _may_remain(refused())
            if exc.errno in (errno.ELOOP, errno.ENOTDIR):  # a link or file swapped in
                report.errors.append(NOT_NEW_FOLDER)
            return report
        try:
            try:
                made = os.fstat(dirfd)
            except OSError:
                return _may_remain(refused())
            identity = (made.st_dev, made.st_ino)
            # Residual gap: the name could be swapped between mkdir and open. Only a folder that
            # looks freshly made by this user (ours, empty, no group or other access) is used; a
            # swapped-in empty 0o700 folder of the same user cannot be told apart.
            if (
                not stat.S_ISDIR(made.st_mode)
                or made.st_uid != os.getuid()
                or made.st_mode & 0o077
            ):
                report = _may_remain(refused())
                report.errors.append(NOT_NEW_FOLDER)
                return report
            try:
                fresh = _is_empty(dirfd)
            except OSError:  # the folder looks like ours: remove it if it is still empty
                report = refused()
                if not _discard(parentfd, root.name, dirfd, identity, [], {}):
                    _may_remain(report)
                return report
            if not fresh:
                report = _may_remain(refused())
                report.errors.append(NOT_NEW_FOLDER)
                return report
            # The files this call created, with device and inode: the only ones it may remove.
            written: list[tuple[str, tuple[int, int]]] = []
            try:
                for name, value in contents.items():
                    written.append((name, _exclusive_at(dirfd, name, value)))
                os.fchmod(dirfd, 0o500)
                report = e.verify_seal(root)  # reads by path
            except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
                report = refused()
            if not report.ok and not _discard(
                parentfd, root.name, dirfd, identity, written, contents
            ):
                _may_remain(report)
            return report
        finally:
            os.close(dirfd)
    finally:
        os.close(parentfd)


def _is_empty(dirfd: int) -> bool:
    """True when the folder `dirfd` names holds no entry."""
    with os.scandir(dirfd) as entries:
        return next(entries, None) is None


def _may_remain(report: e.Report) -> e.Report:
    """Add the `seal folder may remain` refusal to `report` and return it."""
    report.errors.append("seal folder may remain")
    return report


def _discard(
    parentfd: int,
    name: str,
    dirfd: int,
    identity: tuple[int, int],
    written: list[tuple[str, tuple[int, int]]],
    contents: dict[str, bytes],
) -> bool:
    """Remove the folder `name` this call made and the files it wrote; True when the folder is
    gone. `written` pairs each written name with the device and inode it had; `contents` holds
    the bytes written under each name. A file goes by name through the folder's own descriptor,
    only while `_still_ours` holds. The folder name is removed only while it still shows the
    kept device and inode. Residual gap: it could be swapped between that check
    and the rmdir, but rmdir takes only an empty folder, so the worst case is an empty folder.
    With nothing written, the folder's mode and entries are never changed. A written name that no
    longer shows the file this call made is kept, and the folder with it."""
    try:
        kept = False
        if written:
            os.fchmod(dirfd, 0o700)
            for entry, made in written:
                try:
                    same = _still_ours(dirfd, entry, made, contents[entry])
                except FileNotFoundError:
                    continue
                except OSError:  # a link or other non-file now holds the name
                    same = False
                if not same:
                    kept = True
                    continue
                # Residual gap: the name could be swapped between `_still_ours` and this unlink.
                os.unlink(entry, dir_fd=dirfd)
        if kept:
            return False
        found = os.stat(name, dir_fd=parentfd, follow_symlinks=False)
        if not stat.S_ISDIR(found.st_mode) or (found.st_dev, found.st_ino) != identity:
            return False
        os.rmdir(name, dir_fd=parentfd)  # only an empty folder goes
        return True
    except OSError:
        return False


def redact_file(src: str, listed: tuple = (), keep_prefix: str | None = None) -> e.Report:
    temp = None
    published = False
    target = None
    try:
        path = e.safe_path(src)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > 64 * (1 << 20):
                raise ValueError()
            data = stream.read(64 * (1 << 20) + 1)
        if len(data) > 64 * (1 << 20):
            raise ValueError()
        target = Path(str(path) + "-ipredacted")
        text, count = e.redact_text(data.decode("utf-8"), listed, keep_prefix)
        candidate = path.parent / (".redact-" + secrets.token_hex(16))
        _exclusive(candidate, text.encode("utf-8"))
        temp = candidate
        if e.scan_text(e.read_bytes(temp).decode("utf-8"), listed, keep_prefix):
            raise ValueError()
        os.link(temp, target, follow_symlinks=False)
        published = True
        temp.unlink()
        temp = None
        return e.Report(info={"path": str(target), "redactions": count})
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
        if published and target is not None:
            target.unlink(missing_ok=True)
        return refused()
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def takeover_report(journal: str) -> e.Report:
    checked = e.verify_journal(journal)
    if not checked.ok:
        return checked
    i = checked.info
    return e.Report(
        info={
            "head": i["head_hash"],
            "epoch": i["epoch"],
            "in_doubt": i["in_doubt"],
            "holds": i["holds"],
            "spend": i["spend_total"],
        }
    )


def claim_takeover(
    journal: str, token_file_out: str, decision_row: int, actor: str, profile: dict
) -> e.Report:
    created = False
    try:
        path = e.safe_path(journal)
        target = e.safe_path(token_file_out)
        if target.is_relative_to(path.parent):
            raise ValueError()
        # The token must stay out of every folder that is sealed or shared, and out of the
        # repository.
        shared = [
            Path(profile[k]).expanduser()
            for k in ("decisions_path", "seals_dir", "evidence_dir")
            if profile.get(k)
        ]
        shared = [
            x.parent if k == "decisions_path" else x
            # No strict= argument: it needs Python 3.10 and these tools run on 3.9.
            for x, k in zip(  # noqa: B905
                shared,
                [k for k in ("decisions_path", "seals_dir", "evidence_dir") if profile.get(k)],
            )
        ]
        repo = Path(__file__).resolve().parents[4]
        if any(target.is_relative_to(x.resolve()) for x in shared) or target.is_relative_to(repo):
            raise ValueError()
        rows, bindings = decision_context(profile)
        checked = e.verify_journal(
            path,
            environment=profile["environment"],
            lane=profile.get("lane"),
            never_touch=profile["never_touch"],
            decision_rows=rows,
            bindings=bindings,
        )
        if not checked.ok:
            return checked
        token = secrets.token_hex(32).encode("ascii")
        _exclusive(target, token)
        created = True
        report = a.append_journal(
            path,
            {
                "kind": "epoch",
                "action": "takeover",
                "actor": actor,
                "epoch": checked.info["epoch"] + 1,
                "decision_row": decision_row,
                "token_sha256": e.sha256_hex(token),
                "in_doubt": checked.info["in_doubt"],
            },
            allowed_kinds={"epoch"},
            token_file=target,
            profile=profile,
            decision_rows=rows,
            bindings=bindings,
        )
        if report.ok:
            report.info.update(
                token_file=str(target),
                epoch=checked.info["epoch"] + 1,
                in_doubt=checked.info["in_doubt"],
            )
        else:
            target.unlink()
        return report
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        if created:
            target.unlink(missing_ok=True)
        return refused()


def _head(path: Path, environment: str, lane: str, decisions: bool = False) -> dict | None:
    """Line 1 when the file is a journal start (or, with `decisions`, a decisions header) for this
    environment and lane, else None."""
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode):
        raise ValueError(
            "invalid input"
        )  # fail closed: a linked seal file hides what it points to
    if not stat.S_ISREG(st.st_mode):
        return None
    try:
        fd = os.open(
            path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        )  # an unreadable regular file raises: fail closed
        with os.fdopen(fd, "rb") as stream:
            head = json.loads(stream.readline(65536))
    except ValueError:
        return None  # readable but not a journal start
    is_start = head.get("kind") == "note" if isinstance(head, dict) else False
    is_header = (
        isinstance(head, dict)
        and decisions
        and "kind" not in head
        and "question_id" not in head
        and "archive_sha256" in head
    )
    if (
        (is_start or is_header)
        and head.get("environment") == environment
        and head.get("lane") == lane
        and isinstance(head.get("utc"), str)
    ):
        return head
    return None


def sealed_heads(profile: dict, decisions: bool = False) -> list:
    """Line 1 of every journal (with `decisions`, also decisions record) under seals_dir for this
    environment and lane."""
    seals = Path(profile["seals_dir"])
    if seals.is_symlink():
        raise ValueError("invalid input")  # fail closed: a linked seals folder hides what is in it
    if not seals.exists():
        return []
    if not seals.is_dir():
        raise ValueError("invalid input")

    def fail(error):
        raise error

    found = []
    for parent, dirs, names in os.walk(seals, followlinks=False, onerror=fail):
        if any((Path(parent) / d).is_symlink() for d in dirs):
            raise ValueError("invalid input")
        found += [
            h
            for h in (
                _head(Path(parent) / n, profile["environment"], profile["lane"], decisions)
                for n in names
            )
            if h
        ]
    return found


def earlier_chain(profile: dict) -> bool:
    """True when the profile's journal or decisions path exists or any file under seals_dir starts
    a journal for this lane."""
    return (
        os.path.lexists(profile["journal_path"])
        or os.path.lexists(profile["decisions_path"])
        or bool(sealed_heads(profile, decisions=True))
    )


def _uncovered_spend(data: bytes, bookings: list) -> bool:
    """True when a journal `before` line with spend names no booked window, or (except a delete,
    which the append rule exempts from the time check) lies outside its booking times."""
    for raw in data.split(b"\n"):
        if not raw:
            continue
        row = json.loads(raw)
        if (
            row.get("kind") == "before"
            and row.get("spend", 0) > 0
            and not any(
                b["window"] == row.get("window")
                and (row.get("op") == "delete" or b["starts_utc"] <= row["utc"] <= b["ends_utc"])
                for b in bookings
            )
        ):
            return True
    return False


def _rotation_blocked(data: bytes, decisions_path: str | None, environment: str) -> str | None:
    """Why a rotation must wait, or None when it may go ahead.

    A lane chain may not rotate while a booking window of the current UTC month has an unexpired
    cap, or a window of this or a later UTC month has spend, nor without decisions that verify in
    full. The reason is the refusal text; the `rotate after` instant is the start of the next UTC
    month.
    """
    try:
        lane = json.loads(data.split(b"\n", 1)[0]).get("lane")
    except ValueError:
        return None
    if lane is None:
        return None
    if decisions_path is None:
        return "a lane archive needs --archive-decisions"
    decisions = e.verify_decisions(decisions_path, lane=lane)
    if not decisions.ok:
        return "a lane archive and its decisions must verify in full"
    journal = e.verify_journal_bytes(
        data,
        lane=lane,
        environment=environment,
        decision_rows=decisions.info["rows"],
        bindings=decisions.info["bindings"],
    )
    spent = journal.info["spend_by_window"]
    latest = {b["window"]: b for _, b in sorted(decisions.info["bookings"].items())}
    if (
        not journal.ok
        or decisions.info["environment"] != environment
        or any(w not in latest for w, s in spent.items() if s > 0)
        or _uncovered_spend(data, list(decisions.info["bookings"].values()))
    ):
        return "a lane archive and its decisions must verify in full"
    now = e.utc_now()
    for window, b in latest.items():
        month = b["starts_utc"][:7]
        if (month == now[:7] and b["ends_utc"] > now) or (
            month >= now[:7] and spent.get(window, 0) > 0
        ):
            first = (dt.datetime(int(now[:4]), int(now[5:7]), 1) + dt.timedelta(days=32)).replace(
                day=1
            )
            return "rotate after " + first.strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def start_journal(
    journal: str,
    environment: str,
    archive: str | None = None,
    lane: str | None = None,
    archive_decisions: str | None = None,
    profile: dict | None = None,
) -> e.Report:
    try:
        if profile is not None and archive is None and earlier_chain(profile):
            return e.Report(
                errors=["an earlier chain exists for this environment and lane: pass --archive"]
            )
        digest, legacy = "none", 0
        if archive is not None:
            data = e.read_bytes(e.safe_path(archive))
            if lane is not None:
                # The archive must be this environment's and this lane's own chain, or the rotation
                # guard could be skipped.
                head = json.loads(data.split(b"\n", 1)[0])
                if (
                    not isinstance(head, dict)
                    or head.get("environment") != environment
                    or head.get("lane") != lane
                ):
                    return e.Report(errors=["the archive is not this environment and lane"])
                # ...and the newest one: a sealed chain of this lane that started later means an
                # older archive was passed.
                if profile is not None:
                    sealed = sealed_heads(profile)
                    if any(h["utc"] > head.get("utc", "") for h in sealed) or any(
                        h.get("archive_sha256") == e.sha256_hex(data) for h in sealed
                    ):
                        return e.Report(
                            errors=["a newer sealed chain exists for this environment and lane"]
                        )
            checked = e.verify_journal(archive, archive=True)
            if not checked.ok:
                return checked
            checked = e.verify_journal_bytes(data, archive=True)
            if not checked.ok:
                return checked
            blocked = _rotation_blocked(data, archive_decisions, environment)
            if blocked:
                return e.Report(errors=[blocked])
            digest, legacy = e.sha256_hex(data), checked.info["legacy_intents"]
        report = a.append_journal(
            e.safe_path(journal),
            {},
            allowed_kinds=set(),
            init_environment=environment,
            archive_sha256=digest,
            lane=lane,
        )
        report.info["legacy_intents"] = legacy
        return report
    except (OSError, ValueError, TypeError):
        return refused()
