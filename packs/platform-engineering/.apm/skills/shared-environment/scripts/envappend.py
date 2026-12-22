"""Locked append core. Call with python -B to avoid bytecode writes."""

from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import re
import stat

import envlib as e


def _read(fd):
    os.lseek(fd, 0, os.SEEK_SET)
    chunks = []
    while True:
        chunk = os.read(fd, 1 << 20)
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)


def _identity(path, fd):
    # os.stat, not Path.stat: Path.stat(follow_symlinks=) needs Python 3.10;
    # these tools run on 3.9.
    a, b = os.stat(path, follow_symlinks=False), os.fstat(fd)  # noqa: PTH116
    if (
        not stat.S_ISREG(b.st_mode)
        or not stat.S_ISREG(a.st_mode)
        or (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino)
    ):
        raise ValueError("invalid input")


def _token(token_file, digest):
    if not token_file or not digest or e.sha256_hex(e.read_bytes(token_file)) != digest:
        raise ValueError("invalid input")


def _write(fd, raw):
    os.lseek(fd, 0, os.SEEK_END)
    # A short write cannot be retried as a second logical append.
    start = os.lseek(fd, 0, os.SEEK_CUR)
    try:
        if os.write(fd, raw) != len(raw):
            raise OSError("invalid input")
        os.fsync(fd)
    except OSError:
        os.ftruncate(fd, start)
        os.fsync(fd)
        raise


def _check_release_evidence(row, profile, data):
    """A verdict pin must name a seal under seals_dir/verdicts/ for this scope, made after the
    hold; a deadline pin must be a profile deadline."""
    if "verdict_sha256" in row:
        scope = row["scope"]
        held = ""
        for raw in data.split(b"\n")[:-1]:
            line = e.load_json_line(raw)
            if line.get("kind") == "hold" and line.get("scope") == scope:
                held = line["utc"]
        # safe_path takes a str; Path("") would become '.'.
        root = e.safe_path(os.path.expanduser(profile["seals_dir"])) / "verdicts"  # noqa: PTH111
        found = False
        for child in sorted(root.iterdir()):
            if (
                not child.is_dir()
                or child.is_symlink()
                or not re.fullmatch(re.escape(scope) + r"(-[0-9]+)?", child.name)
            ):
                continue
            checked = e.verify_seal(child)
            if checked.ok and checked.info.get("seal_sha256") == row["verdict_sha256"]:
                created = e.load_json_line(e.read_bytes(child / "SEAL.json")).get("created_utc")
                found = bool(held) and isinstance(created, str) and created > held
                break
        if not found:
            raise ValueError("invalid input")
    if "after_utc" in row:
        deadlines = [d.split("|", 1)[0].strip() for d in profile.get("deadline", ())]
        if row["after_utc"] not in deadlines:
            raise ValueError("invalid input")


FREE_MODIFY_SCOPES = ("iam", "modify", "delete")


def _free_modify(row, checked, profile, data) -> bool:
    # A modify that costs nothing needs no booking window, which a cap of 0 can never open.
    # Booking mode only. It needs the user's own decisions row (scope iam, modify or delete)
    # whose question names every id, spend 0, ids the journal currently holds as created or
    # adopted, and a row no earlier free modify used.
    if (
        profile.get("cap_window") != "booking"
        or row.get("op") != "modify"
        or row.get("spend") != 0
        or type(row.get("decision_row")) is not int
        or not row.get("ids")
        or "window" in row
    ):
        return False
    d = e.verify_decisions(profile["decisions_path"])
    n = row["decision_row"]
    if not d.ok or d.info["scopes"].get(n) not in FREE_MODIFY_SCOPES:
        return False
    if not all(isinstance(x, str) and e.token_in(d.info["questions"][n], x) for x in row["ids"]):
        return False
    if not all(x in checked.info["adopted_or_created"] for x in row["ids"]):
        return False
    for line in data.splitlines():
        prior = json.loads(line)
        if (
            prior.get("kind") == "before"
            and prior.get("op") == "modify"
            and prior.get("spend") == 0
            and prior.get("decision_row") == n
        ):
            return False
    return True


def _check_explain(row, checked, profile, data):
    """An `explain` line stands only on a sealed session-match report that the tool made for this
    booking and that found nothing unmatched.

    The append check confirms only the sealed report's own fields; the match itself rests on the
    reviewer's rerun. Only a booking recorded before its window opened can be explained.
    """
    if checked.info["in_doubt"]:
        raise ValueError()
    d = e.verify_decisions(profile["decisions_path"])
    n = row["decision_row"]
    book = d.info["bookings"].get(n) if d.ok else None
    if book is None or "expected_events" not in book or d.info["rows"][n] >= book["starts_utc"]:
        raise ValueError()
    for raw in data.splitlines():
        prior = json.loads(raw)
        if (
            prior.get("kind") == "before"
            and prior.get("window") == book["window"]
            and prior["utc"] <= d.info["rows"][n]
        ):
            raise ValueError()
    seal = (
        e.safe_path(os.path.expanduser(profile["seals_dir"]))  # noqa: PTH111
        / "session-reports"
        / row["report_seal"]
    )
    if seal.parent.name != "session-reports" or not seal.is_dir() or seal.is_symlink():
        raise ValueError()
    checked_seal = e.verify_seal(seal)
    if not checked_seal.ok:
        raise ValueError()
    named = [
        line.split("  ", 1)[1]
        for line in e.read_bytes(seal / "SHA256SUMS").decode("utf-8").split("\n")
        if line.startswith(row["report_sha256"] + "  ")
    ]
    if len(named) != 1:
        raise ValueError()
    body = e.read_bytes(seal / named[0])
    report = e.load_json_line(body)
    created = e.load_json_line(e.read_bytes(seal / "SEAL.json")).get("created_utc")
    if (
        e.sha256_hex(body) != row["report_sha256"]
        or created <= report["window"]["end"]
        or report["booking_row"] != n
        or report["counts"]["unmatched"]
        or report["counts"]["void"]
        or sorted(set(row["event_ids"]))
        != sorted(x["event_id"] for x in report["events"] if x["status"] == "matched")
        or len(set(row["event_ids"])) != len(row["event_ids"])
    ):
        raise ValueError()


def _check_inventory_age(profile) -> None:
    """With `inventory_max_age_hours` set, a `before` needs a sealed inventory of this environment
    and lane at most that old."""
    import inventory

    hours = float(profile["inventory_max_age_hours"])
    if not 0 < hours <= 24 * 31:
        raise ValueError("invalid input")
    newest = inventory.newest_inventory_utc(profile)
    if newest is None or not inventory.age_ok(newest, hours):
        raise ValueError("invalid input")


def append_journal(
    path,
    record,
    *,
    allowed_kinds,
    token_file=None,
    profile=None,
    decision_rows=None,
    bindings=None,
    init_environment=None,
    archive_sha256=None,
    lane=None,
):
    fd = None
    try:
        profile = profile or {}
        if init_environment is not None:
            row = {
                "format": 1,
                "seq": 1,
                "prev": "0" * 64,
                "utc": e.utc_now(),
                "epoch": 0,
                "kind": "note",
                "action": "start",
                "actor": "owner",
                "environment": init_environment,
                "archive_sha256": archive_sha256 or "none",
            }
            if lane is not None:
                row["lane"] = lane
            raw = e.canonical(row) + b"\n"
            checked = e.verify_journal_bytes(raw)
            if not checked.ok:
                return checked
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
            _identity(path, fd)
        else:
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError()
            fcntl.flock(fd, fcntl.LOCK_EX)
            data = _read(fd)
            _identity(path, fd)
            if decision_rows is None and profile.get("decisions_path"):
                decision_rows, bindings = e.decisions_context(
                    profile["decisions_path"], lane=profile.get("lane")
                )
            kwargs = {
                "environment": profile.get("environment"),
                "lane": profile.get("lane"),
                "decision_rows": decision_rows,
                "bindings": bindings,
                "never_touch": profile.get("never_touch", ()),
            }
            checked = e.verify_journal_bytes(data, **kwargs)
            if not checked.ok:
                return checked
            row = dict(record)
            if row.get("kind") not in allowed_kinds:
                raise ValueError()
            if row.get("kind") == "epoch":
                # A takeover cannot present the old token (its session may be dead).
                # Its authority is the user's role-binding decision row; the new token
                # file must match the digest it records.
                _token(token_file, row.get("token_sha256"))
            elif row.get("kind") != "hold":
                _token(token_file, checked.info["token_sha256"])
            row.update(
                format=1,
                seq=checked.info["head_seq"] + 1,
                prev=checked.info["head_hash"],
                utc=e.utc_now(),
            )
            raw = e.canonical(row) + b"\n"
            proposed = e.verify_journal_bytes(data + raw, **kwargs)
            if not proposed.ok:
                return proposed
            if row.get("kind") == "release":
                _check_release_evidence(row, profile, data)
            if row.get("kind") == "explain":
                _check_explain(row, checked, profile, data)
            if row.get("kind") == "before" and profile.get("inventory_max_age_hours") not in (
                None,
                "",
            ):
                _check_inventory_age(profile)
            if row.get("kind") == "before":
                cap = profile.get("cap")
                if not e._money(cap) or profile.get("cap_window") not in ("all-time", "booking"):
                    raise ValueError()
                # Every delete is exempt, even one that records a cost (a final snapshot), so a low
                # cap or an ended window cannot strand running resources. Any other op needs its
                # booking row.
                # The cost of a delete must stay visible against a booked window (not capped,
                # not time-checked).
                if (
                    row.get("op") == "delete"
                    and row["spend"] > 0
                    and profile["cap_window"] == "booking"
                    and (
                        not e._text(row.get("window"))
                        or not any(
                            b["window"] == row["window"]
                            for b in e
                            .verify_decisions(profile["decisions_path"])
                            .info["bookings"]
                            .values()
                        )
                    )
                ):
                    raise ValueError()
                if row.get("op") != "delete" and not _free_modify(row, checked, profile, data):
                    if profile["cap_window"] == "booking":
                        if not e._text(row.get("window")):
                            raise ValueError()
                        booked = [
                            b
                            for _, b in sorted(
                                e
                                .verify_decisions(profile["decisions_path"])
                                .info["bookings"]
                                .items()
                            )
                            if b["window"] == row["window"]
                        ]
                        if (
                            not booked
                            or booked[-1]["cap"] > cap
                            or booked[-1]["currency"] != profile.get("currency")
                        ):
                            raise ValueError()
                        if not booked[-1]["starts_utc"] <= row["utc"] <= booked[-1]["ends_utc"]:
                            raise ValueError()
                        spend, limit = (
                            proposed.info["spend_by_window"][row["window"]],
                            booked[-1]["cap"],
                        )
                    else:
                        spend, limit = proposed.info["spend_total"], cap
                    if spend > limit:
                        raise ValueError()
            _identity(path, fd)
        _write(fd, raw)
        return e.Report(info={"seq": row["seq"], "head_hash": e.sha256_hex(raw)})
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return e.Report(errors=["invalid input"])
    finally:
        if fd is not None:
            os.close(fd)


def append_decision(
    path,
    record,
    *,
    token_file,
    init_environment=None,
    archive_sha256=None,
    journal_path=None,
    ceiling=None,
    currency=None,
    lane=None,
):
    fd = journal_fd = None
    try:
        # Hold the journal lock as well, so takeover cannot race authorization.
        journal_fd = os.open(journal_path, os.O_RDONLY | os.O_NOFOLLOW)
        fcntl.flock(journal_fd, fcntl.LOCK_SH)
        _identity(journal_path, journal_fd)
        journal = e.verify_journal_bytes(_read(journal_fd), lane=lane)
        if not journal.ok:
            return journal
        # A role-binding row records the user's takeover answer before the new
        # session holds a token, so it is the one row that needs none.
        # Before any owner epoch exists nobody holds a fence, so rows need no token
        # (the cut-over go and the first role binding are recorded this way).
        if record.get("scope") != "role-binding" and journal.info["token_sha256"] is not None:
            _token(token_file, journal.info["token_sha256"])
        if init_environment is not None:
            row = {
                "format": 1,
                "row": 0,
                "environment": init_environment,
                "archive_sha256": archive_sha256 or "none",
                "utc": e.utc_now(),
            }
            if lane is not None:
                row["lane"] = lane
            data = b""
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        else:
            flags = os.O_RDWR | os.O_NOFOLLOW
        fd = os.open(path, flags, 0o600)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError()
        fcntl.flock(fd, fcntl.LOCK_EX)
        _identity(path, fd)
        if init_environment is None:
            data = _read(fd)
            checked = e.verify_decisions_bytes(data, lane=lane)
            if not checked.ok:
                return checked
            if (
                checked.info["environment"] != journal.info["environment"]
                or checked.info["lane"] != journal.info["lane"]
            ):
                raise ValueError()
            row = dict(record)
            if row.get("scope") == "booking" and not (
                e._money(ceiling)
                and row.get("cap", 0) <= ceiling
                and row.get("currency") == currency
            ):
                raise ValueError()
            if row.get("scope") == "booking" and lane is not None:
                # A lane booking stays inside one UTC month. A month's bookings share the ceiling:
                # each window counts the larger of its latest cap and what the journal already
                # records as spent on it. A window that has spent cannot move to another month.
                def parse(t):
                    return dt.datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ")

                start, last = (
                    parse(row["starts_utc"]),
                    parse(row["ends_utc"]) - dt.timedelta(seconds=1),
                )
                if (start.year, start.month) != (last.year, last.month):
                    raise ValueError()
                spent = journal.info["spend_by_window"]
                latest = {b["window"]: b for _, b in sorted(checked.info["bookings"].items())}

                def month(b):
                    return b["starts_utc"][:7]

                old = latest.pop(row.get("window"), None)
                if (
                    old is not None
                    and month(old) != month(row)
                    and spent.get(row["window"], 0) > 0
                ):
                    raise ValueError()
                counted = sum(
                    max(b["cap"], spent.get(w, 0))
                    for w, b in latest.items()
                    if month(b) == month(row)
                )
                if counted + max(row["cap"], spent.get(row["window"], 0)) > ceiling:
                    raise ValueError()
            row.update(format=1, row=len(checked.info["rows"]) + 1, utc=e.utc_now())
        elif init_environment != journal.info["environment"]:
            raise ValueError()
        raw = e.canonical(row) + b"\n"
        checked = e.verify_decisions_bytes(data + raw, lane=lane)
        if not checked.ok:
            return checked
        _identity(path, fd)
        _write(fd, raw)
        report = e.Report(info={"row": row["row"], "head_hash": e.sha256_hex(raw)})
        if row.get("expected_events") and row["utc"] >= row["starts_utc"]:
            report.warnings.append(
                "expected_events row recorded at or after starts_utc: no explain line can cite it"
            )
        if row.get("cap_below_estimate"):
            report.warnings.append(
                "cap is below the estimate: the plan would stop at about the cap"
            )
        return report
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return e.Report(errors=["invalid input"])
    finally:
        if fd is not None:
            os.close(fd)
        if journal_fd is not None:
            os.close(journal_fd)
