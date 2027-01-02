"""Read-only format-1 validation. No mutation belongs in this module."""

from __future__ import annotations

import datetime as dt
import hashlib
import ipaddress
import json
import math
import os
import re
import stat
from bisect import bisect_right
from dataclasses import dataclass, field
from html import unescape
from pathlib import Path
from urllib.parse import quote, unquote

MAX_LINE = 1 << 20
# The most stdout one capture call may keep. Withholding and redaction can lengthen what is
# stored, so a reader of a capture's outputs allows twice that before it refuses.
CAPTURE_STDOUT_LIMIT = 64 << 20
CAPTURE_FILE_LIMIT = 2 * CAPTURE_STDOUT_LIMIT
HEX = re.compile(r"[0-9a-f]{64}")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{2,255}")


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def utc_now():
    # timezone.utc, not dt.UTC: dt.UTC needs Python 3.11 and these tools run on 3.9.
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: UP017


def valid_time(s):
    try:
        return (
            isinstance(s, str)
            and dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%dT%H:%M:%SZ") == s
        )
    except (ValueError, OverflowError):
        return False


def load_json_line(raw, limit=MAX_LINE):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError()
            result[key] = value
        return result

    def constant(value):
        raise ValueError()

    try:
        if not isinstance(raw, bytes) or len(raw) > limit:
            raise ValueError()
        obj = json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
        if not isinstance(obj, dict):
            raise ValueError()
        return obj
    except (ValueError, UnicodeError, RecursionError, TypeError, OverflowError):
        raise ValueError("invalid input") from None


ENV_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
DEFAULT_LANE_FILES = (
    ("journal_path", "journal"),
    ("decisions_path", "decisions"),
    ("seals_dir", "seals"),
    ("evidence_dir", "evidence"),
)


def default_lane_dir(environment, lane):
    """`~/.agentbundle/shared-environment/<environment>/<lane>/`, or None when either name is not a
    plain id."""
    if not (
        isinstance(environment, str)
        and isinstance(lane, str)
        and ENV_ID.fullmatch(environment)
        and LANE_ID.fullmatch(lane)
    ):
        return None
    return Path.home() / ".agentbundle" / "shared-environment" / environment / lane


def ensure_private_dir(path):
    """Create each missing folder from `~/.agentbundle` down as 0700; refuse a link, a non-folder,
    a foreign owner or any group or other access."""
    # resolve() would follow a link; the lstat walk below must see it and refuse it.
    home, target = Path.home(), Path(os.path.abspath(path))  # noqa: PTH100
    if not target.is_relative_to(home / ".agentbundle"):
        raise ValueError("invalid input")
    current = home
    for depth, part in enumerate(target.relative_to(home).parts):
        current /= part
        try:
            st = current.lstat()
        except FileNotFoundError:
            Path(current).mkdir(mode=0o700)
            st = current.lstat()
        # `~/.agentbundle` itself may belong to other tools but must not be writable by group or
        # other; every folder below it must be ours and private.
        if (
            not stat.S_ISDIR(st.st_mode)
            or st.st_uid != os.getuid()
            or (st.st_mode & (0o077 if depth >= 1 else 0o022))
        ):
            raise ValueError("invalid input")


def safe_path(p, root=None):
    # resolve() would follow a link that the is_symlink check below must see.
    lex = Path(os.path.abspath(p))  # noqa: PTH100
    if root is None:
        if lex.is_symlink():
            raise ValueError("invalid input")
        return lex.resolve()
    # resolve() would follow links in the containment base that the walk below must see.
    base = Path(os.path.abspath(root))  # noqa: PTH100
    if not lex.is_relative_to(base):
        raise ValueError("invalid input")
    current = base
    for part in lex.relative_to(base).parts:
        current /= part
        if current.is_symlink():
            raise ValueError("invalid input")
    resolved = lex.resolve()
    if not resolved.is_relative_to(base.resolve()):
        raise ValueError("invalid input")
    return resolved


def read_bytes(path):
    fd = os.open(
        os.fspath(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    )  # NONBLOCK: a FIFO must not hang the open
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("invalid input")
        chunks = []
        while True:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
    finally:
        os.close(fd)


@dataclass
class Report:
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    info: dict = field(default_factory=dict)

    @property
    def ok(self):
        return not self.errors

    def to_json(self):
        return canonical({
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "info": self.info,
        }).decode()


def _lines(data):
    parts = data.split(b"\n")
    return [p + b"\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def _archive_time(s):
    try:
        value = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return value.utcoffset() == dt.timedelta(0)
    except (ValueError, TypeError, AttributeError, OverflowError):
        return False


def _digest(s):
    return isinstance(s, str) and HEX.fullmatch(s) is not None


def _text(s):
    return isinstance(s, str) and bool(s.strip())


def _money(s):
    return type(s) in (int, float) and s >= 0 and (type(s) is int or math.isfinite(s))


LANE_ID = re.compile(r"[a-z][a-z0-9-]{1,15}")


def verify_journal_bytes(
    data,
    *,
    environment=None,
    decision_rows=None,
    bindings: dict | None = None,
    never_touch=(),
    archive=False,
    lane=None,
):
    r = Report(
        info={
            "head_seq": 0,
            "head_hash": "0" * 64,
            "epoch": 0,
            "token_sha256": None,
            "in_doubt": [],
            "holds": [],
            "spend_total": 0,
            "spend_by_window": {},
            "environment": None,
            "lane": None,
            "archive_sha256": None,
            "lines": 0,
            "owner_attested": {"epoch_lines": []},
        }
    )
    opened, holds, tokens, deletable = {}, set(), set(), set()
    deleted = set()  # ids a delete closed ok: still deletable again, never free-modifiable
    gated = set()
    if archive:
        r.info.update(legacy_intents=0, archive_sha256=sha256_hex(data))
    if not data:
        r.errors.append("empty journal")
    for number, raw in enumerate(_lines(data), 1):

        def err(message, number=number):
            r.errors.append(f"line {number}: {message}")

        try:
            row = load_json_line(raw)
        except ValueError:
            err("invalid input")
            r.info.update(head_hash=sha256_hex(raw), head_seq=number, lines=number)
            continue
        if type(row.get("seq")) is not int or row["seq"] != number:
            err("sequence gap or repeat")
        if row.get("prev") != r.info["head_hash"]:
            err("chain break")
        if not (_archive_time(row.get("utc")) if archive else valid_time(row.get("utc"))):
            err("invalid utc")
        if archive:
            r.info["legacy_intents"] += row.get("phase") == "intent"
        else:
            if not raw.endswith(b"\n"):
                err("missing final newline")
            if type(row.get("format")) is not int or row["format"] != 1:
                err("invalid format")
            kind, epoch = row.get("kind"), row.get("epoch")
            if number == 1:
                if (
                    kind != "note"
                    or type(epoch) is not int
                    or epoch != 0
                    or not _text(row.get("environment"))
                    or not (
                        row.get("archive_sha256") == "none" or _digest(row.get("archive_sha256"))
                    )
                ):
                    err("invalid initial note")
                if environment is not None and row.get("environment") != environment:
                    err("environment mismatch")
                if "lane" in row and not (
                    isinstance(row["lane"], str) and LANE_ID.fullmatch(row["lane"])
                ):
                    err("invalid lane")
                if lane is not None and row.get("lane") != lane:
                    err("lane mismatch")
                r.info.update(
                    environment=row.get("environment"),
                    lane=row.get("lane"),
                    archive_sha256=row.get("archive_sha256"),
                )
            required = {
                "note": (),
                "before": ("op", "ids", "decision_row", "spend"),
                "after": ("ref", "result"),
                "resolve": ("ref", "decision_row", "result"),
                "hold": ("scope",),
                "release": ("scope", "decision_row"),
                "epoch": ("decision_row", "token_sha256"),
                "adopt": ("ids", "decision_row", "note"),
                "explain": ("decision_row", "spend", "report_sha256", "report_seal", "event_ids"),
            }
            if not isinstance(kind, str) or kind not in required:
                err("invalid kind")
                kind = ""
            for key in required.get(kind, ()):
                if key not in row:
                    err("missing " + key)
            for key in ("action", "actor"):
                if not _text(row.get(key)):
                    err("invalid " + key)
            if row.get("actor") not in ("owner", "reviewer", "observer"):
                err("invalid actor")
            elif kind != "hold" and row["actor"] != "owner":
                err("owner-only kind")
            if type(epoch) is not int or epoch < 0:
                err("invalid epoch")
            elif kind == "epoch":
                r.info["owner_attested"]["epoch_lines"].append(number)
                if decision_rows is not None and (
                    type(row.get("decision_row")) is not int
                    or (bindings or {}).get(row["decision_row"])
                    != {"role": "owner", "epoch": epoch}
                ):
                    err("epoch requires matching owner binding")
                if epoch != r.info["epoch"] + 1 or type(row.get("decision_row")) is not int:
                    err("epoch must increment by one with decision_row")
                else:
                    r.info["epoch"] = epoch
                if not _digest(row.get("token_sha256")):
                    err("invalid token_sha256")
                else:
                    r.info["token_sha256"] = row["token_sha256"]
                if row.get("in_doubt") != sorted(opened):
                    err("invalid takeover in_doubt")
            elif (kind == "hold" and epoch > r.info["epoch"]) or (
                kind != "hold" and epoch != r.info["epoch"]
            ):
                err("stale or invalid epoch")
            if "decision_row" in row:
                decision = row["decision_row"]
                if type(decision) is not int or decision < 1:
                    err("invalid decision_row")
                elif decision_rows is not None:
                    if decision not in decision_rows:
                        err("unknown decision_row")
                    elif not valid_time(row.get("utc")) or decision_rows[decision] > row["utc"]:
                        err("future decision_row")
                    elif kind != "epoch" and decision in (bindings or {}):
                        err("role-binding row authorises only an epoch")
            if kind == "explain":
                # An explanation is a record, not a change: it costs nothing, holds no window and
                # opens no before.
                if (
                    row.get("spend") != 0
                    or type(row.get("spend")) not in (int, float)
                    or "window" in row
                ):
                    err("invalid explain")
                if (
                    not _digest(row.get("report_sha256"))
                    or not isinstance(row.get("report_seal"), str)
                    or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", row["report_seal"])
                ):
                    err("invalid explain")
                if not isinstance(row.get("event_ids"), list) or not row["event_ids"]:
                    err("invalid explain")
            ids = row.get("ids", [])
            ids_ok = isinstance(ids, list) and all(
                isinstance(x, str) and ID.fullmatch(x) and not x.startswith("tag:") for x in ids
            )
            if not ids_ok:
                err("invalid ids")
            else:
                if any(
                    x in never_touch or any(t in never_touch for t in re.split(r"[:/]", x))
                    for x in ids
                ):
                    err("never_touch id")
                if (
                    kind == "before"
                    and row.get("op") in ("create", "modify")
                    and r.info.get("lane") is not None
                    and (
                        any(IAM_USER_ARN.match(x) for x in ids)
                        or (isinstance(row.get("action"), str) and iam_user_action(row["action"]))
                    )
                ):
                    err("a lane touches no IAM user: use a role")
                if (
                    kind == "before"
                    and row.get("op") == "delete"
                    and any(x not in deletable for x in ids)
                ):
                    err("unjournalled delete id")
                # In a lane journal a lane changes only what it created (closed by an ok after) or
                # adopted.
                if (
                    kind == "before"
                    and row.get("op") == "modify"
                    and r.info.get("lane") is not None
                    and any(x not in deletable for x in ids)
                ):
                    err("modify of an id this lane did not create or adopt")
            if kind == "adopt":
                if holds:
                    err("active hold blocks adopt")
                if not ids or not _text(row.get("note")):
                    err("invalid adopt")
                if ids_ok:
                    deletable.update(ids)
                    deleted.difference_update(ids)
            if kind == "before":
                if opened:
                    err("in-doubt before blocks new before")
                if holds:
                    err("active hold blocks before")
                if row.get("op") not in ("create", "modify", "delete") or not ids:
                    err("invalid before")
                token = row.get("client_token")
                if "client_token" in row:
                    if not _text(token) or token in tokens:
                        err("invalid or duplicate client_token")
                    if isinstance(token, str):
                        tokens.add(token)
                spend = row.get("spend")
                if not _money(spend):
                    err("invalid spend")
                else:
                    try:
                        total = r.info["spend_total"] + spend
                        if not _money(total):
                            raise ValueError()
                        r.info["spend_total"] = total
                    except (OverflowError, ValueError):
                        err("invalid spend total")
                    window = row.get("window")
                    if window is not None and not _text(window):
                        err("invalid window")
                    elif window is not None:
                        windows = r.info["spend_by_window"]
                        try:
                            total = windows.get(window, 0) + spend
                            if not _money(total):
                                raise ValueError()
                            windows[window] = total
                        except (OverflowError, ValueError):
                            err("invalid window spend total")
                opened[number] = row
            elif kind in ("after", "resolve"):
                ref = row.get("ref")
                if type(ref) is not int or ref not in opened:
                    err("ref must point to an open before")
                else:
                    if (
                        kind == "after"
                        and row.get("result") == "ok"
                        and opened[ref].get("op") == "create"
                    ):
                        deletable.update(opened[ref]["ids"])
                    if (
                        kind == "after"
                        and row.get("result") == "ok"
                        and opened[ref].get("op") == "delete"
                    ):
                        deleted.update(opened[ref]["ids"])
                    if (
                        kind == "after"
                        and row.get("result") == "ok"
                        and not (row.get("event_ids") or row.get("request_ids"))
                    ):
                        err("missing provider event or request ids")
                    del opened[ref]
                if row.get("result") not in ("ok", "error", "unknown"):
                    err("invalid result")
            for key in ("event_ids", "request_ids"):
                if key in row and (
                    not isinstance(row[key], list) or not all(_text(x) for x in row[key])
                ):
                    err("invalid " + key)
            if kind in ("hold", "release"):
                scope = row.get("scope")
                if not _text(scope):
                    err("invalid scope")
                elif kind == "hold":
                    if "needs_verdict" in row and type(row["needs_verdict"]) is not bool:
                        err("invalid needs_verdict")
                    elif row.get("needs_verdict") is True:
                        gated.add(scope)
                    holds.add(scope)
                elif scope not in holds:
                    err("release requires open hold")
                else:
                    if scope in gated and not (
                        _digest(row.get("verdict_sha256"))
                        or (
                            valid_time(row.get("after_utc"))
                            and valid_time(row.get("utc"))
                            and row["after_utc"] <= row["utc"]
                        )
                    ):
                        err("verdict-gated release needs verdict_sha256 or a passed after_utc")
                    gated.discard(scope)
                    holds.remove(scope)
        r.info.update(head_seq=number, head_hash=sha256_hex(raw), lines=number)
    r.info.update(
        in_doubt=sorted(opened),
        holds=sorted(holds),
        adopted_or_created=sorted(deletable - deleted),
    )
    return r


def verify_journal(path, **kwargs):
    try:
        return verify_journal_bytes(read_bytes(path), **kwargs)
    except (OSError, ValueError, TypeError, RecursionError):
        return Report(errors=["invalid input"])


SESSION_KINDS = ("user", "owner", "copy")
# The agent writes a booking may name in `expected_writes`: the only writes a host basis clears.
AGENT_WRITES = ("UpdateInstanceInformation", "RegisterManagedInstance")


def token_in(text, token):
    """True when `token` stands in `text` as a whole ID: not glued to a word, path or ID character
    on
    either side.
    """
    return (
        re.search(r"(?<![\w:/.-])" + re.escape(token) + r"(?![\w:/-])(?!\.\w)", text) is not None
    )


def _check_expected_events(ev, question):
    """A booking's `expected_events`: what a window's accounting expects, each entry named in the
    user's verbatim question.
    """

    def names(x, empty):
        return (
            isinstance(x, list)
            and (empty or x)
            and len(x) <= 200
            and all(_text(t) and len(t) <= 200 and t == t.strip() for t in x)
        )

    base = {"resources", "expected", "voids", "session_kinds"}
    optional = {"session_callers", "expected_writes"}
    if not (
        isinstance(ev, dict)
        and base <= set(ev) <= base | optional
        and names(ev["resources"], False)
        and names(ev["expected"], False)
        and names(ev["voids"], True)
        and isinstance(ev["session_kinds"], list)
        and ev["session_kinds"]
        and len(set(ev["session_kinds"])) == len(ev["session_kinds"])
        and all(k in SESSION_KINDS for k in ev["session_kinds"])
        and not set(ev["voids"]) & set(ev["expected"])
        and ("session_callers" not in ev or names(ev["session_callers"], False))
    ):
        raise ValueError()
    writes = ev.get("expected_writes", [])
    if "expected_writes" in ev and not (
        names(writes, False)
        and len(set(writes)) == len(writes)
        and set(writes) <= set(AGENT_WRITES)
        and not set(writes) & (set(ev["expected"]) | set(ev["voids"]))
    ):
        raise ValueError()
    callers = ev.get("session_callers", [])
    listed = ev["resources"] + ev["expected"] + ev["voids"] + writes + callers
    if not all(token_in(question, t) for t in listed):
        raise ValueError()


BOOKING_KEYS = (
    "window",
    "currency",
    "cap",
    "starts_utc",
    "ends_utc",
    "estimate",
    "estimate_items",
    "unpriced",
    "price_source",
    "price_as_of",
    "cap_below_estimate",
)


def _check_booking(row):
    """A booking row stands alone: the cap the user settled on, the estimate shown, and its
    arithmetic."""

    def number(x):
        return type(x) in (int, float) and math.isfinite(x) and x >= 0

    if "expected_events" in row:
        _check_expected_events(row["expected_events"], row.get("question"))
    if not (
        _text(row.get("window"))
        and _text(row.get("currency"))
        and number(row.get("cap"))
        and row["cap"] > 0
        and number(row.get("estimate"))
        and valid_time(row.get("starts_utc"))
        and valid_time(row.get("ends_utc"))
        and row["starts_utc"] < row["ends_utc"]
        and valid_time(row.get("price_as_of"))
        and row.get("price_source") in ("pricing-api", "repo-table", "user-supplied")
        and isinstance(row.get("unpriced"), list)
        and all(_text(x) for x in row["unpriced"])
        and isinstance(row.get("estimate_items"), list)
        and len(row["estimate_items"]) <= 500
        and type(row.get("cap_below_estimate")) is bool
        and row["cap_below_estimate"] == (row["cap"] < row["estimate"])
    ):
        raise ValueError()
    total = 0
    for item in row["estimate_items"]:
        if not (
            isinstance(item, dict)
            and _text(item.get("item"))
            and all(number(item.get(k)) for k in ("qty", "hours", "unit_price", "subtotal"))
            and ("unit" not in item or (_text(item["unit"]) and len(item["unit"]) <= 40))
        ):
            raise ValueError()
        if abs(item["qty"] * item["hours"] * item["unit_price"] - item["subtotal"]) > 0.005:
            raise ValueError()
        total += item["subtotal"]
    if abs(total - row["estimate"]) > 0.005:
        raise ValueError()


def verify_decisions_bytes(data, lane=None):
    r = Report(
        info={
            "rows": {},
            "scopes": {},
            "questions": {},
            "bindings": {},
            "bookings": {},
            "role_binding_rows": [],
            "head_hash": "0" * 64,
            "environment": None,
            "lane": None,
            "archive_sha256": None,
        }
    )
    if not data:
        r.errors.append("empty decisions")
    owner_bindings, sub_bindings, plain_others, current_owner = set(), set(), {}, None
    for n, raw in enumerate(_lines(data)):
        try:
            row = load_json_line(raw)
            if row.get("scope") == "role-binding" and n > 0:
                role = row.get("role")
                if (
                    role not in ("owner", "observer", "reviewer")
                    or not _text(row.get("binding"))
                    or len(row["binding"]) > 200
                ):
                    raise ValueError()
                if role == "owner":
                    if (
                        type(row.get("epoch")) is not int
                        or row["epoch"] < 1
                        or "#" in row["binding"]
                    ):
                        raise ValueError()
                    if row["binding"] in plain_others:
                        raise ValueError()  # one session holds one role
                    owner_bindings.add(row["binding"])
                    current_owner = row["binding"]
                elif "epoch" in row:
                    raise ValueError()
                if role != "owner":
                    # A subagent the owner session starts: '<owner binding>#<role>-<n>', each label
                    # used once.
                    if row["binding"] in sub_bindings:
                        raise ValueError()
                    if "#" in row["binding"]:
                        owner, _, label = row["binding"].rpartition("#")
                        if owner != current_owner or not re.fullmatch(
                            role + r"-[1-9][0-9]{0,8}", label
                        ):
                            raise ValueError()
                        sub_bindings.add(row["binding"])
                    else:
                        if (
                            row["binding"] in owner_bindings
                            or plain_others.get(row["binding"], role) != role
                        ):
                            raise ValueError()  # one session holds one role
                        plain_others[row["binding"]] = role
                r.info["bindings"][n] = {"role": role, "epoch": row.get("epoch")}
                r.info["role_binding_rows"].append(n)
            elif any(key in row for key in ("role", "binding", "epoch")):
                raise ValueError()
            if (
                not raw.endswith(b"\n")
                or type(row.get("format")) is not int
                or row["format"] != 1
                or type(row.get("row")) is not int
                or row["row"] != n
                or not valid_time(row.get("utc"))
            ):
                raise ValueError()
            if n == 0:
                if not _text(row.get("environment")) or not (
                    row.get("archive_sha256") == "none" or _digest(row.get("archive_sha256"))
                ):
                    raise ValueError()
                if "lane" in row and not (
                    isinstance(row["lane"], str) and LANE_ID.fullmatch(row["lane"])
                ):
                    raise ValueError()
                if lane is not None and row.get("lane") != lane:
                    raise ValueError()
                r.info.update(
                    environment=row["environment"],
                    lane=row.get("lane"),
                    archive_sha256=row["archive_sha256"],
                )
            else:
                if not all(
                    isinstance(row.get(k), str) and len(row[k].encode("utf-8")) < 8192
                    for k in ("question_id", "question", "answer", "scope")
                ):
                    raise ValueError()
                if row["scope"] == "booking":
                    _check_booking(row)
                    r.info["bookings"][n] = row
                r.info["rows"][n] = row["utc"]
                r.info["scopes"][n] = row["scope"]
                r.info["questions"][n] = row["question"]
        except (ValueError, TypeError, UnicodeError, OverflowError):
            r.errors.append(f"line {n + 1}: invalid input")
        r.info["head_hash"] = sha256_hex(raw)
    return r


def verify_decisions(path, lane=None):
    try:
        return verify_decisions_bytes(read_bytes(path), lane=lane)
    except (OSError, ValueError):
        return Report(errors=["invalid input"])


def decisions_context(path, lane=None):
    # an empty path must stay empty: Path("") would become '.', which exists.
    if not os.path.lexists(os.path.expanduser(str(path))):  # noqa: PTH111
        return {}, {}  # no record yet: any cited decision row then fails to resolve
    report = verify_decisions(path, lane=lane)
    if not report.ok:
        raise ValueError("invalid decisions")
    return report.info["rows"], report.info["bindings"]


def seal_names_with_digest(seal, digest: str) -> list[str]:
    """The file names in ``seal`` whose SHA256SUMS line carries ``digest`` (`<digest>  <name>`)."""
    lines = read_bytes(Path(seal) / "SHA256SUMS").decode("utf-8").split("\n")
    return [
        name for text in lines if text for found, name in [text.split("  ", 1)] if found == digest
    ]


def check_explain(row, open_before, journal_bytes, decisions_path, seals_root):
    """Every condition an `explain` line is appended under; ``(report, seal_path)`` or ValueError.

    ``open_before`` is true when a `before` is still open at the line's position in the journal,
    and ``journal_bytes`` are the journal lines before that line. Read-only: the append check and
    the reviewer's rebuild both run it.
    """
    if open_before:
        raise ValueError()
    d = verify_decisions(decisions_path)
    n = row["decision_row"]
    book = d.info["bookings"].get(n) if d.ok else None
    if book is None or "expected_events" not in book or d.info["rows"][n] >= book["starts_utc"]:
        raise ValueError()
    for raw in journal_bytes.splitlines():
        prior = json.loads(raw)
        if (
            prior.get("kind") == "before"
            and prior.get("window") == book["window"]
            and prior["utc"] <= d.info["rows"][n]
        ):
            raise ValueError()
    seal = safe_path(seals_root) / "session-reports" / row["report_seal"]
    if seal.parent.name != "session-reports" or not seal.is_dir() or seal.is_symlink():
        raise ValueError()
    if not verify_seal(seal).ok:
        raise ValueError()
    named = seal_names_with_digest(seal, row["report_sha256"])
    if len(named) != 1:
        raise ValueError()
    body = read_bytes(seal / named[0])
    report = load_json_line(body)
    created = load_json_line(read_bytes(seal / "SEAL.json")).get("created_utc")
    if (
        sha256_hex(body) != row["report_sha256"]
        or created <= report["window"]["end"]
        or report["booking_row"] != n
        or report["counts"]["unmatched"]
        or report["counts"]["void"]
        or sorted(set(row["event_ids"]))
        != sorted(x["event_id"] for x in report["events"] if x["status"] == "matched")
        or len(set(row["event_ids"])) != len(row["event_ids"])
    ):
        raise ValueError()
    return report, seal


def verify_seal(directory, live=None) -> Report:
    """Check a sealed folder: modes, checksums, `SEAL.json` and, with `live`, the subject's head.
    Its `info` carries `unscanned: True` for a seal written without the redaction scan."""
    r = Report()
    try:
        root = safe_path(directory)
        if not root.is_dir():
            raise ValueError()
        files = {}

        def fail(error):
            raise error

        for parent, dirs, names in os.walk(root, followlinks=False, onerror=fail):
            if not dirs and not names:
                raise ValueError()
            if Path(parent).stat().st_mode & 0o777 != 0o500:
                r.warnings.append("unexpected directory mode")
            for name in dirs + names:
                p = Path(parent) / name
                st = p.lstat()
                if stat.S_ISDIR(st.st_mode):
                    continue
                if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                    raise ValueError()
                if st.st_mode & 0o777 != 0o400:
                    r.warnings.append("unexpected file mode")
                files[p.relative_to(root).as_posix()] = p
        sums = read_bytes(files["SHA256SUMS"])
        r.info["seal_sha256"] = sha256_hex(sums)
        expected = {}
        for line in sums.decode("utf-8").split("\n"):
            if not line:
                continue
            m = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
            if not m:
                raise ValueError()
            digest, name = m.groups()
            if (
                name in expected
                or name == "SHA256SUMS"
                or Path(name).is_absolute()
                or ".." in Path(name).parts
            ):
                raise ValueError()
            safe_path(root / name, root)
            expected[name] = digest
        if set(expected) != set(files) - {"SHA256SUMS"}:
            raise ValueError()
        contents = {name: read_bytes(files[name]) for name in expected}
        if any(sha256_hex(contents[n]) != digest for n, digest in expected.items()):
            raise ValueError()
        meta = load_json_line(contents["SEAL.json"])
        if "unscanned" in meta:
            if meta["unscanned"] is not True:
                raise ValueError()
            r.info["unscanned"] = True
            r.warnings.append("seal was written without the redaction scan")
        for key in ("capture_plan_sha256", "expectations_sha256"):
            if key in meta:
                if not _digest(meta[key]):
                    raise ValueError()
                r.info[key] = meta[key]
        if "kept_session_prefix" in meta or "profile_sha256" in meta:
            # Names under this prefix were kept, as the profile with this digest allowed.
            check_keep_prefix(meta.get("kept_session_prefix"))
            if meta.get("kept_session_prefix") is None or not _digest(meta.get("profile_sha256")):
                raise ValueError()
            r.info["kept_session_prefix"] = meta["kept_session_prefix"]
            r.info["profile_sha256"] = meta["profile_sha256"]
        if (
            type(meta.get("format")) is not int
            or meta["format"] != 1
            or not valid_time(meta.get("created_utc"))
            or type(meta.get("files")) is not int
            or meta["files"] != len(files) - 2
        ):
            raise ValueError()
        subject = meta.get("subject")
        r.info["subject"] = subject
        if (
            type(meta.get("subject_bytes")) is not int
            or meta["subject_bytes"] < 0
            or not _digest(meta.get("subject_sha256"))
            or not _digest(meta.get("subject_head_sha256"))
        ):
            raise ValueError()
        if subject is not None:
            if not isinstance(subject, str) or subject not in contents or subject == "SEAL.json":
                raise ValueError()
            sealed = contents[subject]
            if (
                not sealed
                or not sealed.endswith(b"\n")
                or len(sealed) != meta["subject_bytes"]
                or sha256_hex(sealed) != meta["subject_sha256"]
                or sha256_hex(_lines(sealed)[-1]) != meta["subject_head_sha256"]
            ):
                raise ValueError()
            first = load_json_line(_lines(sealed)[0])
            if "row" in first and (
                len(_lines(sealed)) < 2 or not verify_decisions_bytes(sealed).ok
            ):
                raise ValueError()
            if live is not None and (
                meta["subject_bytes"] > len(live) or live[: meta["subject_bytes"]] != sealed
            ):
                raise ValueError()
        elif live is not None:
            raise ValueError()
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, RecursionError):
        r.errors.append("invalid seal")
    return r


IAM_USER_ARN = re.compile(r"arn:[^:]*:iam::[0-9]*:user/")
# Every IAM action that creates a user, or creates or widens a user's credentials or permissions.
IAM_USER_VERBS = (
    "CreateUser",
    "CreateAccessKey",
    "CreateLoginProfile",
    "UpdateLoginProfile",
    "CreateServiceSpecificCredential",
    "ResetServiceSpecificCredential",
    "UploadSSHPublicKey",
    "UploadSigningCertificate",
    "AttachUserPolicy",
    "PutUserPolicy",
    "AddUserToGroup",
    "UpdateAccessKey",
    "AttachGroupPolicy",
    "PutGroupPolicy",
    "PutUserPermissionsBoundary",
    "DeleteUserPermissionsBoundary",
    "CreateVirtualMFADevice",
    "EnableMFADevice",
    "CreateGroup",
    "UpdateSSHPublicKey",
    "UpdateSigningCertificate",
    "UpdateServiceSpecificCredential",
)
# Verb names other services also use: in action text they count only with an `iam` word or when
# they are the whole action.
IAM_AMBIGUOUS_VERBS = ("CreateUser", "CreateGroup")


def _kebab(text):
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "-", text).lower()
    return re.sub(r"[_:]+", "-", text)


_IAM_USER_VERB_RES = [
    (
        v in IAM_AMBIGUOUS_VERBS,
        re.compile(
            r"(?<![a-z0-9])"
            + re.escape(_kebab(v)).replace("\\-", "[- ]")
            + r"(?![a-z0-9])(?!-[a-z0-9])"
        ),
    )
    for v in IAM_USER_VERBS
]


def iam_user_action(text):
    """True when an action string names one of IAM_USER_VERBS (any case style); `create-user-pool`
    and the like do not match."""
    k = _kebab(text)
    iam = re.search(r"(?<![a-z0-9])iam(?![a-z0-9])", k) is not None
    return any(
        (iam or rx.fullmatch(k.strip())) and rx.search(k) if ambiguous else rx.search(k)
        for ambiguous, rx in _IAM_USER_VERB_RES
    )


REQUIRED = [
    "environment",
    "provider",
    "region",
    "credential_ref",
    "expected_identity",
    "cap",
    "currency",
    "cap_window",
    "journal_path",
    "decisions_path",
    "seals_dir",
    "evidence_dir",
    "observer_identity",
    "never_touch",
]


def parse_profile(path):
    def read(p):
        values = {}
        for line in read_bytes(p).decode("utf-8").split("\n"):
            m = re.fullmatch(r"\s*- ([a-z_]+):\s*(.*?)\s*", line)
            if m:
                key, value = m.groups()
                if key in (
                    "never_touch",
                    "deadline",
                    "redact_value",
                    "lane",
                    "keep_session_prefix",
                    "withhold_field",
                ):
                    values.setdefault(key, []).append(value)
                else:
                    values[key] = value
        return values

    p = safe_path(path)
    values = read(p)
    values.pop("redact_value", None)
    # The kept session prefix relaxes redaction, so it comes from one valid tracked line only.
    kept = values.pop("keep_session_prefix", [])
    values["keep_session_prefix"] = (
        kept[0] if len(kept) == 1 and KEEP_PREFIX.fullmatch(kept[0]) else None
    )
    # Withholding only narrows what a capture keeps, so it comes from tracked lines alone.
    values["withhold"], values["withhold_errors"] = _withhold_settings(
        values.pop("withhold_field", [])
    )
    for key in ("never_touch", "deadline", "redact_value"):
        values.setdefault(key, [])
    lanes, lane_bad = {}, False
    for entry in values.pop("lane", []):
        lane_id, sep, ceiling = (x.strip() for x in entry.partition("|"))
        try:
            ceiling = float(ceiling)
        except ValueError:
            ceiling = None
        if not (
            sep
            and LANE_ID.fullmatch(lane_id)
            and lane_id not in lanes
            and _money(ceiling)
            and ceiling > 0
        ):
            lane_bad = True
        else:
            lanes[lane_id] = ceiling
    # One lane id plus '-' must not start another id, or the Name prefix cannot tell them apart.
    if any(b.startswith(a + "-") for a in lanes for b in lanes):
        lane_bad = True
    values["lanes"] = lanes
    own_lane = None
    if values.get("local_profile") not in (None, "", "<local>"):
        local = Path(values["local_profile"]).expanduser()
        if not local.is_absolute():
            local = p.parent / local
        local = safe_path(local, Path.home())
        if not local.exists():
            values["local_profile_missing"] = True
        elif not local.is_file():
            raise ValueError("invalid input")
        else:
            ignored = []
            local_values = read(local)
            own = local_values.pop("lane", [])
            if len(own) == 1:
                own_lane = own[0]
            elif own:
                lane_bad = True
            if not _text(local_values.get("environment")) or local_values[
                "environment"
            ] != values.get("environment"):
                values["local_profile_mismatch"] = True
                local_values = {}
                own_lane = None
            for key, value in local_values.items():
                if key in ("keep_session_prefix", "withhold_field"):
                    ignored.append(key)
                elif key in ("never_touch", "deadline"):
                    values[key] = list(
                        dict.fromkeys([x for x in values[key] + value if x != "<local>"])
                    )
                elif key == "redact_value" or values.get(key) == "<local>":
                    values[key] = value
                elif key == "cap":
                    try:
                        a, b = float(values[key]), float(value)
                        if _money(a) and _money(b) and b <= a:
                            values[key] = value
                        else:
                            ignored.append(key)
                    except (ValueError, KeyError):
                        ignored.append(key)
                else:
                    ignored.append(key)
            values["ignored_local_keys"] = ignored
    if lanes and own_lane in lanes:
        # A lane profile may leave these paths unset or `<local>`: they default to one private
        # folder per environment and lane.
        folder = default_lane_dir(values.get("environment"), own_lane)
        if folder is not None:
            values["default_folder"] = str(folder)
            for key, name in DEFAULT_LANE_FILES:
                if values.get(key) in (None, "", "<local>"):
                    values[key] = str(folder / name)
    for key in ("journal_path", "decisions_path", "seals_dir", "evidence_dir"):
        if key in values:
            # The profile value stays a str; Path("") would become '.'.
            values[key] = os.path.expanduser(values[key])  # noqa: PTH111
    missing = [k for k in REQUIRED if not values.get(k) or values[k] == "<local>"]
    values["lane"] = own_lane
    ceiling = None
    if lanes or lane_bad:
        # Lane mode: the session's lane (from the local profile) must be one the tracked profile
        # defines.
        if lane_bad or own_lane not in lanes:
            missing.append("lane")
        else:
            ceiling = lanes[own_lane]
        try:
            budget = float(values.get("budget", ""))
        except ValueError:
            budget = None
        if values.get("budget") is not None and not (
            _money(budget)
            and values.get("budget_period") == "month"
            and sum(lanes.values()) <= budget
        ):
            missing.append("budget")
        if values.get("isolation", "convention") not in ("convention", "abac"):
            missing.append("isolation")
        elif values.get("isolation") is None:
            values["isolation"] = "convention"
    if own_lane is not None and not lanes:
        missing.append("lane")
    if not any(x and x != "<local>" for x in values["never_touch"]):
        missing.append("never_touch")
    try:
        cap = float(values.get("cap", ""))
        if not _money(cap):
            raise ValueError()
        if ceiling is not None and cap > ceiling:
            raise ValueError()  # a local cap may lower the lane ceiling, never raise it
        values["cap"] = cap
    except (ValueError, TypeError, OverflowError):
        if ceiling is not None and values.get("cap") in (None, "", "<local>"):
            values["cap"] = ceiling
            missing = [m for m in missing if m != "cap"]
        else:
            missing.append("cap")
    if values.get("cap_window") not in ("all-time", "booking") or (
        values.get("lanes") and values.get("cap_window") != "booking"
    ):
        missing.append("cap_window")
    if kept and values["keep_session_prefix"] is None:
        missing.append("keep_session_prefix")
    values["missing_required"] = list(dict.fromkeys(missing))
    return values


WITHHELD_MARKER = "<withheld>"
# One item of a withhold path: a key (no whitespace, control character, '.', '[', ']' or '>'),
# then any number of '[]' list steps. Only a part's first item may be '[]' steps alone.
_WITHHOLD_ITEM = re.compile(r"([^\x00-\x20\x7f.\[\]>]*)((?:\[\])*)")


def withhold_path_steps(path: str) -> list:
    """Split a withhold path into steps: a key, "[]" for each list item, ">" for a string hop.

    Raises ValueError for a path outside the grammar.
    """
    steps: list = []
    for number, part in enumerate(path.split(">")):
        if number:
            steps.append(">")
        for index, item in enumerate(part.split(".")):
            match = _WITHHOLD_ITEM.fullmatch(item)
            if not match or not item or (not match.group(1) and index):
                raise ValueError("invalid input")
            if match.group(1):
                steps.append(match.group(1))
            steps.extend(["[]"] * (len(match.group(2)) // 2))
    return steps


# Tag fields: AWS returns each either as a tag list or as a tag map, and a map under a `[]` step
# cannot be told from one item. A path may not follow the field with `[]`; ending at the field
# withholds a map whole.
TAG_FIELDS = frozenset({"Tags", "TagSet", "TagList", "tags"})


def _withhold_settings(lines: list) -> tuple:
    """Read `<service> <verb> <path>` lines into ({read: sorted paths}, [error text])."""
    import aws_adapter  # the allow-list lives there, and it imports this module

    settings: dict = {}
    errors: list = []
    steps: dict = {}
    for line in lines:
        parts = line.split(None, 2)
        if len(parts) != 3:
            errors.append("withhold_field " + line + ": expected <service> <verb> <path>")
            continue
        read = parts[0] + " " + parts[1]
        if (parts[0], parts[1]) not in aws_adapter.ALLOW:
            errors.append("withhold_field " + line + ": the read is not one a capture may call")
            continue
        try:
            path_steps = withhold_path_steps(parts[2])
        except ValueError:
            errors.append("withhold_field " + line + ": the path is outside the path grammar")
            continue
        if any(
            step in TAG_FIELDS and path_steps[i + 1 : i + 2] == ["[]"]
            for i, step in enumerate(path_steps)
        ):
            errors.append("withhold_field " + line + ": a tag field cannot be followed by []")
            continue
        steps[read, parts[2]] = path_steps
        settings.setdefault(read, set()).add(parts[2])
    for line in lines:
        parts = line.split(None, 2)
        if len(parts) == 3 and (parts[0] + " " + parts[1], parts[2]) in steps:
            # `[]` is left out of the comparison: it walks a single object too, so `A[].B` and
            # `A.B` can name one member.
            mine = [s for s in steps[parts[0] + " " + parts[1], parts[2]] if s != "[]"]
            if any(
                path != parts[2]
                and (other[: len(mine)] == mine or mine[: len(other)] == other)
                for (read, path), other in (
                    (key, [s for s in value if s != "[]"]) for key, value in steps.items()
                )
                if read == parts[0] + " " + parts[1]
            ):
                errors.append("withhold_field " + line + ": the path overlaps another path")
    return {read: sorted(paths) for read, paths in settings.items()}, list(dict.fromkeys(errors))


class UnwithholdableOutput(ValueError):
    """A read's output cannot be walked along a withheld path for certain."""


def _unique_keys(pairs: list) -> dict:
    """Build an object, refusing a repeated key: a parser that keeps the last one would hide the
    first value from a walk that reports nothing to withhold."""
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("invalid input")
        result[key] = value
    return result


def _json_value(text: str):
    """(True, value) when `text` is one JSON value, else (False, None).

    No NaN or Infinity, and no object with a repeated key, at any depth.
    """

    def refuse(_constant):
        raise ValueError("invalid input")

    try:
        return True, json.loads(text, parse_constant=refuse, object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError):
        return False, None


json_value = _json_value  # public name for callers outside this module


def _is_tag_list(value) -> bool:
    return isinstance(value, list) and all(
        isinstance(x, dict) and isinstance(x.get("Key"), str) and isinstance(x.get("Value"), str)
        for x in value
    )


def _hide(value) -> tuple:
    """Withhold the value at a path's end: tag values only for a tag list, else the whole value."""
    if _is_tag_list(value):
        return [dict(x, Value=WITHHELD_MARKER) for x in value], len(value)
    return WITHHELD_MARKER, 1


def _confirm(value) -> tuple:
    """Check that the value at a path's end is already withheld; (value, count) like `_hide`.

    The end holds the marker, a tag list whose every `Value` is the marker, or null (handled by
    the caller). Anything else raises UnwithholdableOutput.
    """
    if isinstance(value, str) and value == WITHHELD_MARKER:
        return value, 1
    if _is_tag_list(value) and all(x["Value"] == WITHHELD_MARKER for x in value):
        return value, len(value)
    raise UnwithholdableOutput("a withheld path holds something other than the marker")


def _walk(value, steps: list, leaf=_hide) -> tuple:
    """(new value, count) after `leaf` is applied at the end of `steps`; None is left alone and
    counts 0."""
    if value is None:
        return value, 0
    if not steps:
        return leaf(value)
    head, rest = steps[0], steps[1:]
    if head == "[]":
        if isinstance(value, dict):
            # AWS lets a policy's `Statement` be one object; it is walked as a one-item list and
            # stays an object. An object holding the key below its top level is refused, since
            # it is then a map of items. A map of scalars cannot be told from one item: it counts
            # 0 and is written as it is (see `formats.md` § `Withheld fields`).
            # A flat object whose key holds a scalar is refused too: a map such as
            # {"Value": ..., "owner": ...} would otherwise lose one value and seal the rest. The
            # recheck exempts a key that already holds the marker, which the capture put there.
            key = rest[0] if rest else None
            flat = (
                key in value
                and not isinstance(value[key], (dict, list))
                and not (leaf is _confirm and value[key] == WITHHELD_MARKER)
                and not any(isinstance(v, (dict, list)) for v in value.values())
            )
            if key is None or key in ("[]", ">") or flat or _holds_key(list(value.values()), key):
                raise UnwithholdableOutput("a list step met an object it cannot walk for certain")
            return _walk(value, rest, leaf)
        if not isinstance(value, list):
            raise UnwithholdableOutput("a list step met a value that is not a list or an object")
        walked = [_walk(x, rest, leaf) for x in value]
        return [x[0] for x in walked], sum(x[1] for x in walked)
    if head == ">":
        if not isinstance(value, str):
            raise UnwithholdableOutput("a string hop met a value that is not a string")
        parsed, document = _json_value(value)
        quoted = False
        if not parsed:
            parsed, document = _json_value(unquote(value))
            quoted = True
        if not parsed:
            raise UnwithholdableOutput("a string hop met a string that is not JSON")
        walked, count = _walk(document, rest, leaf)
        if not count:
            return value, 0
        text = json.dumps(walked, ensure_ascii=False, separators=(",", ":"))
        if not quoted:
            return text, count
        encoded = quote(text, safe=_raw_punctuation(value))
        # A later path and the verifier must read the rewritten string the way this walk read
        # the original: only after unquoting, and back to the same document. Keeping punctuation
        # raw can break that when the original mixed raw and encoded forms of one character.
        reread = _json_value(unquote(encoded))
        if _json_value(encoded)[0] or not reread[0] or reread[1] != walked:
            raise UnwithholdableOutput("a rewritten encoded string would not read back the same")
        return encoded, count
    if not isinstance(value, dict):
        raise UnwithholdableOutput("a key step met a value that is not an object")
    if leaf is _confirm and any(k != head and k.casefold() == head.casefold() for k in value):
        # a key that differs from the path's only in letter case is a value the path would miss,
        # and capture would not have withheld it
        raise UnwithholdableOutput("an object holds a key that differs only in letter case")
    if head not in value:
        return value, 0
    walked, count = _walk(value[head], rest, leaf)
    return {**value, head: walked} if count else value, count


def _holds_key(value, key: str) -> bool:
    """True when `key` names a member of an object anywhere inside `value`."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            if key in item:
                return True
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return False


def _raw_punctuation(encoded: str) -> str:
    """The ASCII punctuation a percent-encoded string carries unencoded.

    Re-encoding keeps those characters raw, so the rewritten string keeps the original's
    shape and every rule that redacts the original still matches its unwithheld parts."""
    return "".join(
        sorted({c for c in encoded if c.isascii() and c.isprintable() and not c.isalnum()} - {"%"})
    )


def withhold_output(text: str, paths: list) -> tuple:
    """Replace the values at `paths` in one read's stdout with a fixed marker, in memory.

    Returns (text, withheld): `withheld` lists {path, count} once per path, sorted by path, where
    count is the number of values replaced. Text no path matched comes back as it was; any other
    is re-emitted as indented JSON. Empty text is allowed and matches nothing. Raises
    UnwithholdableOutput when the text is not one JSON value or a path cannot be followed, and
    ValueError for a path outside the grammar. Its messages never hold part of the text.
    """
    ordered = sorted(set(paths))
    steps = {path: withhold_path_steps(path) for path in ordered}
    if text == "":
        return text, [{"path": path, "count": 0} for path in ordered]
    parsed, document = _json_value(text)
    if not parsed:
        raise UnwithholdableOutput("output is not one JSON value")
    withheld = []
    try:
        for path in ordered:
            document, count = _walk(document, steps[path])
            withheld.append({"path": path, "count": count})
        if not any(x["count"] for x in withheld):
            return text, withheld
        result = json.dumps(document, indent=4, ensure_ascii=False)
    except RecursionError:
        raise UnwithholdableOutput("output is nested too deeply") from None
    return result + ("\n" if text.endswith("\n") else ""), withheld


def withheld_counts(text: str, paths: list) -> list:
    """Check that one read's written stdout is withheld at `paths`; return {path, count} per path.

    Every value at a path's end must be the marker, null, or a tag list of markers, and `count`
    is the number of markers found there. Empty text counts 0 everywhere. Raises
    UnwithholdableOutput when the text is not one JSON value, a path cannot be followed, or a
    path's end holds anything else. Its messages never hold part of the text.
    """
    ordered = sorted(set(paths))
    steps = {path: withhold_path_steps(path) for path in ordered}
    if text == "":
        return [{"path": path, "count": 0} for path in ordered]
    parsed, document = _json_value(text)
    if not parsed:
        raise UnwithholdableOutput("output is not one JSON value")
    try:
        return [
            {"path": path, "count": _walk(document, steps[path], _confirm)[1]} for path in ordered
        ]
    except RecursionError:
        raise UnwithholdableOutput("output is nested too deeply") from None


KEEP_PREFIX = re.compile(r"[a-z][a-z0-9]{1,15}-")
# Session-name keys of NAME_FIELD and NAME_PAIR, with separators removed and lower-cased.
SESSION_KEYS = ("rolesessionname", "sessionname")


def check_keep_prefix(value):
    """Return a valid kept session prefix or None; raise ValueError for anything else."""
    if value is None:
        return None
    if not isinstance(value, str) or not KEEP_PREFIX.fullmatch(value):
        raise ValueError("invalid input")
    return value


def prefix_and_digest(profile_path):
    """(kept prefix, profile SHA-256) for a seal, or (None, None) when no prefix is kept."""
    keep = kept_prefix(profile_path)
    if keep is None:
        return None, None
    return keep, sha256_hex(read_bytes(safe_path(profile_path)))


def kept_prefix(profile_path):
    """The kept session prefix from a profile, or None.

    Raises ValueError when the profile's `keep_session_prefix` is invalid; other missing keys
    do not matter to the tools that only redact or scan.
    """
    if profile_path is None:
        return None
    values = parse_profile(profile_path)
    if "keep_session_prefix" in values["missing_required"]:
        raise ValueError("invalid input")
    return values["keep_session_prefix"]


def load_listed_values(path):
    result = []
    try:
        for line in read_bytes(path).decode("utf-8").split("\n"):
            value = line.strip()
            if value and not value.startswith("#"):
                result.append(str(ipaddress.ip_address(value)))
        return result
    except (ValueError, UnicodeError):
        raise ValueError("invalid input") from None


EMAIL = re.compile(
    r"[A-Za-z0-9.!#$%&\x27*+/=?^_\x60{|}~-]{1,64}@(?:[A-Za-z0-9-]{1,63}\.){1,8}[A-Za-z]{2,24}"
)
KEY = re.compile(r"(?:AKIA|ASIA)[A-Z0-9]{16}")
PRINCIPAL = re.compile(r"(?:AROA|AIDA|AIPA|ANPA)[A-Z0-9]{17}")
# A DynamoDB typed attribute wraps a value as `{"S": "<value>"}`; the credential rules take the
# value inside it the same way as a bare one, at any indent a JSON encoder writes (newlines
# included). Each whitespace run sits between fixed characters, so it is read once.
TYPED_STRING = r'(?:\{\s*(?:["\x27]\s*)?S\s*(?:["\x27]\s*)?:\s*["\x27]?)?'
SECRET = re.compile(
    r'(?:SecretAccessKey|aws_secret_access_key|secret_access_key)["\x27\s]{0,16}[:=]'
    r'["\x27\s]{0,16}' + TYPED_STRING + r"([A-Za-z0-9+/=%]{8,})",
    re.I,
)
TOKEN = re.compile(
    r'(?:X-Amz-Security-Token["\x27\s]{0,16}[:=]["\x27 \t]{0,16}|(?:session_?token|'
    r'security_?token)["\x27\s]{0,16}[:=]["\x27 \t]{0,16})'
    + TYPED_STRING
    + r"([A-Za-z0-9+/=%\s\\]{100,})|"
    r"(IQoJ[A-Za-z0-9+/=%]{100,})",
    re.I,
)
SHORT_TOKEN = re.compile(
    r'(?:X-Amz-Security-Token|session_?token|security_?token)["\x27\s]{0,16}[:=]["\x27 \t]{0,16}'
    + TYPED_STRING
    + r"([A-Za-z0-9+/=%]{16,})",
    re.I,
)
# A private-key header takes its whole block. With no END line within 16 KiB, everything to the end
# of the text goes: key material must never survive behind a removed header. The unbounded branch
# also consumes any further headers, so a hostile response with repeated headers costs one pass.
PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----(?:[\s\S]{0,16384}?-----END "
    r"[A-Z0-9 ]{0,40}PRIVATE KEY(?: BLOCK)?-----|[\s\S]*)"
)
# Person and session names. The group is the name; already redacted text stays.
# A `,` is a name character except before `arn:`: in a comma-joined ARN list (an SSM StringList)
# each ARN then matches on its own instead of the first name swallowing the next `arn`.
_NAME_CHAR = r"(?:[A-Za-z0-9+=.@_-]|,(?!arn:))"
SESSION_ARN = re.compile(
    r'arn:aws[a-z-]{0,12}:sts::[0-9]{12}:assumed-role/[^/\s"\x27\\]{1,128}/'
    r"(" + _NAME_CHAR + r"{1,256})"
)
USER_ARN = re.compile(
    r"arn:aws[a-z-]{0,12}:(?:iam|sts)::[0-9]{12}:(?:user|federated-user)/(?:"
    + _NAME_CHAR
    + r"{1,128}/){0,8}("
    + _NAME_CHAR
    + r"{1,128})(?!"
    + _NAME_CHAR
    + r"|/)"
)
# The same two ARN forms percent-encoded, as in a URL-encoded IAM policy document. A name
# character may be encoded, and `/` may be encoded or not; neither form of `/` is a name character,
# so each segment ends at one place.
# An escape is part of a name when it decodes to a name character (a letter, a digit or one of
# `+=,.@_-`), and an encoded `,` before an encoded `arn:` ends it as the plain form does; any
# other escape, such as an encoded quote, ends the ARN.
_ENC_PART = (
    r"(?:[A-Za-z0-9._-]|%2C(?!arn%3A)"
    r"|%(?:2B|3D|40|2E|5F|2D|3[0-9]|4[1-9A-F]|5[0-9A]|6[1-9A-F]|7[0-9A]))"
)
_ENC_SLASH = r"(?:%2F|/)"
ENC_SESSION_ARN = re.compile(
    r"arn%3Aaws[a-z-]{0,12}%3Asts%3A%3A[0-9]{12}%3Aassumed-role"
    + _ENC_SLASH
    + _ENC_PART
    + r"{1,128}"
    + _ENC_SLASH
    + "("
    + _ENC_PART
    + r"{1,256})",
    re.I,
)
ENC_USER_ARN = re.compile(
    r"arn%3Aaws[a-z-]{0,12}%3A(?:iam|sts)%3A%3A[0-9]{12}%3A(?:user|federated-user)"
    + _ENC_SLASH
    + "(?:"
    + _ENC_PART
    + r"{1,128}"
    + _ENC_SLASH
    + "){0,8}("
    + _ENC_PART
    + r"{1,128})(?!"
    + _ENC_PART
    + r"|/|%2F)",
    re.I,
)
PRINCIPAL_TEXT = re.compile(r"(?:AROA|AIDA|AIPA|ANPA)[A-Z0-9]{17}:([A-Za-z0-9+=,.@_-]{1,256})")
NAME_FIELD = re.compile(
    r'"(user_?name|role_?session_?name|session_?name|display_?name|subject|'
    r'subject_?from_?web_?identity_?token)"\s*:\s*"([^"\\]{1,256})"',
    re.I,
)
# The IAM user or role session that last changed an SSM parameter. An ARN value is left to the ARN
# rules, which keep the account and role; a plain value is a user name.
LAST_MODIFIED_USER = re.compile(r'"last_?modified_?user"\s*:\s*"([^":/\\]{1,256})"', re.I)
# A `principalId` or a `get-caller-identity` `UserId` is `<role ID or account>:<name>`.
PRINCIPAL_FIELD = re.compile(
    r'"(?:principalId|UserId)"\s*:\s*"[^"\\]{0,256}:([^":\\]{1,256})"', re.I
)
# A CloudTrail resource that names a person: an IAM user, a federated user, or a role session
# (`AWS::STS::AssumedRole`, whose name is the session name), in either key order.
USER_RESOURCE = re.compile(
    r'"ResourceType"\s*:\s*"AWS::(?P<type1>IAM::User|STS::FederatedUser|STS::AssumedRole)'
    r'"\s*,\s*"ResourceName"\s*:\s*"(?P<name1>[^"\\]{1,256})"'
    r'|"ResourceName"\s*:\s*"(?P<name2>[^"\\]{1,256})"\s*,\s*"ResourceType"\s*:\s*"AWS::'
    r'(?P<type2>IAM::User|STS::FederatedUser|STS::AssumedRole)"',
    re.I,
)
# A Session Manager session ID is `<sign-in name>-<17 to 64 letters or digits>`. An EC2 `i-` ID
# has the same shape, so only labelled places count: a `sessionId` value or `SessionId:`,
# `SessionId=`, `| SessionId |` or `--session-id` text label, the path after `data-channel/`, a
# session ARN, and the `ResourceName` of an `AWS::SSM::Session` resource.
# The group is the prefix; the suffix (17 to 64 letters or digits) is the match key and stays.
# `%` covers a name percent-encoded in a URL (`alice%40example.com`).
SESSION_PREFIX = r"([A-Za-z0-9+=,.@_%-]{1,256})-[A-Za-z0-9]{17,64}"
# A `sessionId` value of any suffix length is redacted too, so a real shape that differs from the
# assumed one still hides the name.
SESSION_ID_FIELD = re.compile(
    r'"sessionId"\s*:\s*"([A-Za-z0-9+=,.@_-]{1,256})-[A-Za-z0-9]{1,64}"', re.I
)
SESSION_ID_TEXT = re.compile(
    r"(?<![A-Za-z0-9])-{0,2}session[_-]?id[\"']?(?:\s*[:=|]\s*|\s+)[\"']?"
    + SESSION_PREFIX
    + r"(?![A-Za-z0-9])",
    re.I,
)
# A `data-channel/` path labels a session ID inside a URL (a bare `wss://` link) or inside any
# `streamUrl` value, whatever its shape; the bare words `data-channel/` in free text do not.
# Matching starts at the segment, and `_in_url` and `_in_stream_url` look back a bounded distance,
# so each input character is read a bounded number of times.
SESSION_STREAM = re.compile(r"data-channel/" + SESSION_PREFIX + r"(?![A-Za-z0-9])", re.I)
URL_STOPS = " \t\r\n\"'<>"


def _in_url(text: str, at: int) -> bool:
    """True when the text just before `at` is part of a URL: a `://` with no space, quote or
    angle bracket between it and `at`, within 2048 characters."""
    start = max(0, at - 2048)
    stop = max(text.rfind(c, start, at) for c in URL_STOPS)
    return text.find("://", max(start, stop + 1), at) != -1


# At most this many characters may sit between a `streamUrl` key and `data-channel/`.
STREAM_URL_REACH = 2048
WHITESPACE = " \t\r\n"


def _in_stream_url(text: str, at: int) -> bool:
    """True when `at` lies in a `streamUrl` value: walking back from `at`, the token holding it is
    preceded by an optional opening quote, whitespace, a `:` (JSON or YAML) or a `|` (a CLI
    key/value table row), whitespace, an optional closing quote and a key that is exactly
    `streamUrl` in any letter case, with at most STREAM_URL_REACH characters between the key and
    `at`."""
    floor = max(0, at - STREAM_URL_REACH - 1)  # the key's last character may sit here
    stop = max(text.rfind(c, floor, at) for c in URL_STOPS)
    if stop < 0:
        return False
    k = stop
    if text[k] in "\"'":
        k -= 1
    while k >= floor and text[k] in WHITESPACE:
        k -= 1
    if k < floor or text[k] not in ":|":
        return False
    k -= 1
    while k >= floor and text[k] in WHITESPACE:
        k -= 1
    if k >= floor and text[k] in "\"'":
        k -= 1
    if k < max(floor, 8) or text[k - 8 : k + 1].lower() != "streamurl":
        return False
    return k == 8 or not (text[k - 9].isalnum() or text[k - 9] in "_-")


SESSION_RESOURCE = re.compile(
    r'"ResourceType"\s*:\s*"AWS::SSM::Session"\s*,\s*"ResourceName"\s*:\s*"'
    + SESSION_PREFIX
    + r'"|"ResourceName"\s*:\s*"'
    + SESSION_PREFIX
    + r'"\s*,\s*"ResourceType"\s*:\s*"AWS::SSM::Session"',
    re.I,
)
SESSION_ID_ARN = re.compile(
    r"arn:aws[a-z-]{0,12}:ssm:[a-z0-9-]{1,32}:[0-9]{12}:session/"
    + SESSION_PREFIX
    + r"(?![A-Za-z0-9])"
)
NAME_PAIR = re.compile(
    r'\b(role_?session_?name|session_?name|user_?name)\s*=\s*([^\s&;,"\x27]{1,256})', re.I
)
# IPv4 starts are found with a lookahead so matches may overlap (`10.8.8.8.8` holds `8.8.8.8`)
# and a digit glued on the left is covered by the next start.
IPV4_START = re.compile(r"(?=((?:[0-9]{1,3}\.){3}[0-9]{1,3}))")
IPV6 = re.compile(r"[0-9A-Fa-f:.]+")
# Where an IPv6 value that can be public begins: a 2000::/3 group, a zero group (the embedded IPv4
# forms), `::`, or the NAT64 prefix `64:ff9b:` (with up to two zeros in front of the `64`).
IPV6_START = re.compile(r"(?i)(?=([23][0-9a-f]{3}:|0{1,4}:|::|0{0,2}64:ff9b:))")
ANY_START = re.compile(r"(?=[0-9A-Fa-f:])")
DOTTED = re.compile(r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}")
DNS = re.compile(r"ec2-([0-9]{1,3})-([0-9]{1,3})-([0-9]{1,3})-([0-9]{1,3})\.[A-Za-z0-9.-]{1,253}")


def _normalise(text):
    if "\\" not in text:
        return text, None
    chars, positions = [], []
    i = 0
    # start of a run of lone backslashes (an outer level of escaping) not yet attached to a
    # character
    skipped = None

    def put(char, start, end):
        nonlocal skipped
        chars.append(char)
        positions.append((
            start if skipped is None else skipped,
            end,
        ))  # a replacement takes the escapes in front of it too
        skipped = None

    while i < len(text):
        if text[i : i + 2] == "\\u" and re.fullmatch("[0-9a-fA-F]{4}", text[i + 2 : i + 6]):
            put(chr(int(text[i + 2 : i + 6], 16)), i, i + 6)
            i += 6
        elif text[i] == "\\" and text[i + 1 : i + 2] in ("n", "t", "r", "b", "f"):
            # A JSON whitespace escape stands for a whitespace character, so it bounds the next
            # token.
            put({"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f"}[text[i + 1]], i, i + 2)
            i += 2
        elif text[i] == "\\":
            skipped = i if skipped is None else skipped
            i += 1
        else:
            put(text[i], i, i + 1)
            i += 1
    return "".join(chars), positions


def _issuer_role(norm, m, value):
    """A `userName` inside a `sessionIssuer` object is the issuer's role name, which the record
    keeps."""
    window = norm[max(0, m.start() - 600) : m.start()]
    at = window.rfind("sessionIssuer")
    return (
        at != -1
        and re.search(r":role/(?:[A-Za-z0-9+=,.@_-]+/)*" + re.escape(value) + '"', window[at:])
        is not None
    )


def _kept_session(pattern, m, g, keep_prefix, mapping, text):
    """True when a matched name is a session name the tracked profile keeps.

    Only session-name positions qualify, and the whole name must be the prefix plus letters,
    digits and hyphens (never a backslash). In the normalised pass the raw text under the name
    must equal it too, so an escaped name is redacted.
    """
    value = m[g]
    if keep_prefix is None or not re.fullmatch(
        re.escape(keep_prefix) + r"[A-Za-z0-9-]{1,47}", value
    ):
        return False
    if pattern in (NAME_FIELD, NAME_PAIR):
        if m[1].lower().replace("_", "") not in SESSION_KEYS:
            return False
    elif pattern is PRINCIPAL_FIELD:
        # `AROA...:name` is a role session; `account:name` is a federated user and is not kept.
        # A later redaction pass sees the role principal already replaced.
        role_principal = (
            r'"(?:principalId|UserId)"\s*:\s*"(?:AROA[A-Z0-9]{17}|<redacted-principal>):'
        )
        if not re.match(role_principal, m[0], re.I):
            return False
    elif pattern is PRINCIPAL_TEXT:
        if not m[0].startswith("AROA"):  # only a role principal carries a session name
            return False
    elif pattern is USER_RESOURCE:
        resource_type = m["type1"] or m["type2"]
        if resource_type.lower() != "sts::assumedrole":  # only a role session names a session
            return False
    elif pattern not in (SESSION_ARN, ENC_SESSION_ARN):
        return False
    if mapping is not None:
        a, b = m.span(g)
        if text[mapping[a][0] : mapping[b - 1][1]] != value:
            return False
    return True


_V4_EXTRA = frozenset(ipaddress.IPv4Address(x) for x in ("192.0.0.9", "192.0.0.10"))
# Every prefix whose low 32 bits are an IPv4 address: NAT64 (two prefixes) and IPv4-translated.
_V4_IN_LOW_BITS = tuple(
    ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "::ffff:0:0:0/96")
)
_NOT_PUBLIC6 = tuple(
    ipaddress.ip_network(n) for n in ("2001::/23", "2001:db8::/32", "2002::/16", "3fff::/20")
)
_KEPT6 = tuple(
    ipaddress.ip_network(n)
    for n in (
        "2001:1::1/128",
        "2001:1::2/128",
        "2001:3::/32",
        "2001:4:112::/48",
        "2001:20::/28",
        "2001:30::/28",
    )
)
_GLOBAL_UNICAST6 = ipaddress.ip_network("2000::/3")
_HEX = frozenset("0123456789abcdefABCDEF")
# The longest textual IPv6 address: eight groups of four digits and seven colons is 39 characters,
# and an IPv4-mapped tail `0000:0000:0000:0000:0000:ffff:255.255.255.255` is 45.
MAX_IPV6_TEXT = 45


def _public4(address: ipaddress.IPv4Address) -> bool:
    """Whether an IPv4 address is public: global, plus two addresses whose status changed within
    the 3.11 patch releases."""
    return address.is_global or address in _V4_EXTRA


def _public6(address: ipaddress.IPv6Address) -> bool:
    """Whether an IPv6 address is public: it carries a public IPv4 address, or it is in 2000::/3
    outside the blocks the IANA keeps non-global. Never relies on ``is_global`` for IPv6."""
    number = int(address)
    inside = [address.ipv4_mapped, address.sixtofour, *(address.teredo or ())]
    if any(address in net for net in _V4_IN_LOW_BITS) or ((number >> 32) == 0 and number > 1):
        inside.append(ipaddress.IPv4Address(number & 0xFFFFFFFF))
    if any(x is not None and _public4(x) for x in inside):
        return True
    if address not in _GLOBAL_UNICAST6:
        return False
    return any(address in n for n in _KEPT6) or not any(address in n for n in _NOT_PUBLIC6)


def _ipv6_ends(run: str, start: int) -> list[int]:
    """Ends of syntactically complete IPv6 candidates beginning at ``start`` in a hex, colon and
    dot run, at most ``MAX_IPV6_TEXT`` characters long: each group end, the one-to-four-digit cuts
    of a group glued to more hex, and a dotted IPv4 tail with each last-octet length. At most 15
    ends."""
    out: list[int] = []
    i, groups, double, n = start, 0, False, len(run)
    if run.startswith("::", i):
        double = True
        i += 2
        out.append(i)
    while i < n and groups < 8:
        j = i
        while j < n and j - i < 4 and run[j] in _HEX:
            j += 1
        if j == i:
            break
        dotted = DOTTED.match(run, i)
        if dotted and (groups <= 6 if double else groups == 6):
            head = i + dotted[0].rfind(".") + 1  # where the last octet begins
            out.extend(head + k for k in (1, 2, 3) if head + k <= dotted.end())
        glued = j < n and run[j] in _HEX
        if double or groups + 1 == 8:
            out.extend(range(i + 1, j + 1) if glued else (j,))
        groups += 1
        i = j
        if glued:
            break
        if run.startswith("::", i):
            if double:
                break
            double = True
            i += 2
            out.append(i)
        elif i + 1 < n and run[i] == ":" and run[i + 1] in _HEX:
            i += 1
        else:
            break
    return [end for end in out if end - start <= MAX_IPV6_TEXT]


def _matches(text, listed, _raw=False, keep_prefix=None):
    keep_prefix = check_keep_prefix(keep_prefix)
    if len(text) > 64 * (1 << 20) or len(text.encode("utf-8")) > 64 * (1 << 20):
        raise ValueError("invalid input")
    try:
        addresses = {ipaddress.ip_address(x) for x in listed}
    except ValueError:
        raise ValueError("invalid input") from None
    norm, mapping = (text, None) if _raw else _normalise(text)
    hits = _matches(text, listed, True, keep_prefix) if mapping is not None else []

    def add(a, b, kind, replacement):
        if (
            _raw
            and 0 < a < len(text)
            and text[a - 1] == "\\"
            and (text[a] in "ntrbf" or re.fullmatch("u[0-9a-fA-F]{4}", text[a : a + 5]))
        ):
            # the raw pass would glue a JSON whitespace escape letter onto the match; the
            # normalised pass reads it properly
            return
        if a < b:
            hits.append((
                mapping[a][0] if mapping is not None else a,
                mapping[b - 1][1] if mapping is not None else b,
                kind,
                replacement,
            ))

    for pattern, kind, replacement in (
        (EMAIL, "email", "email"),
        (KEY, "aws-key-id", "key-id"),
        (PRINCIPAL, "principal-id", "principal"),
        (SECRET, "secret-key", "secret"),
        (TOKEN, "security-token", "token"),
        (SHORT_TOKEN, "security-token", "token"),
        (PRIVATE_KEY, "private-key", "private-key"),
    ):
        if pattern == EMAIL and "@" not in norm:
            continue
        for m in pattern.finditer(norm):
            group = m.lastindex if pattern in (SECRET, TOKEN, SHORT_TOKEN) else 0
            if pattern == TOKEN and len(re.sub(r"[\s\\]", "", m[group])) < 100:
                continue
            add(*m.span(group), kind, replacement)
    for pattern, kind, group in (
        (SESSION_ARN, "session-name", 1),
        (USER_ARN, "user-name", 1),
        (ENC_SESSION_ARN, "session-name", 1),
        (ENC_USER_ARN, "user-name", 1),
        (LAST_MODIFIED_USER, "user-name", 1),
        (PRINCIPAL_TEXT, "session-name", 1),
        (NAME_FIELD, "user-name", 2),
        (NAME_PAIR, "user-name", 2),
        (PRINCIPAL_FIELD, "user-name", 1),
        (USER_RESOURCE, "user-name", 0),
        (SESSION_ID_FIELD, "session-id", 1),
        (SESSION_STREAM, "session-id", 1),
        (SESSION_ID_ARN, "session-id", 1),
        (SESSION_ID_TEXT, "session-id", 1),
        (SESSION_RESOURCE, "session-id", 0),  # the name is in either of two groups
    ):
        for m in pattern.finditer(norm):
            if pattern is USER_RESOURCE:
                g = "name1" if m["name1"] is not None else "name2"
            else:
                g = group or m.lastindex  # SESSION_RESOURCE: the name is in either of two groups
            value = m[g]
            if (
                value.startswith("<redacted-")
                or (
                    pattern is NAME_FIELD
                    and m[1].lower().replace("_", "") == "username"
                    and _issuer_role(norm, m, value)
                )
                or _kept_session(pattern, m, g, keep_prefix, mapping, text)
                or (
                    pattern is SESSION_STREAM
                    and not _in_url(norm, m.start())
                    and not _in_stream_url(norm, m.start())
                )
            ):
                continue
            add(*m.span(g), kind, "name")

    def classify(value):
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            return None
        if address in addresses:
            return "listed-ip"
        if address.version == 6:
            return "public-ipv6" if _public6(address) else None
        return "public-ip" if _public4(address) else None

    for m in IPV4_START.finditer(norm):
        value = m[1]
        # a glued digit can sit past the last octet's third digit: try one or two fewer. A leading
        # zero is read as decimal, so each candidate drops its octets' leading zeros.
        last = len(value) - value.rfind(".") - 1
        for k in range(min(last, 3)):
            length = len(value) - k
            candidate = ".".join(str(int(octet)) for octet in value[:length].split("."))
            kind = classify(candidate)
            if kind:
                add(m.start(), m.start() + length, kind, "ip")
                break
    # a listed IPv6 address may be written in any form, so every position can start it
    ipv6_start = ANY_START if any(x.version == 6 for x in addresses) else IPV6_START
    for m in IPV6.finditer(norm):
        run = m[0]
        if run.count(":") < 2:
            continue
        for start in ipv6_start.finditer(run):
            at = start.start()
            for end in sorted(set(_ipv6_ends(run, at)), reverse=True):
                kind = classify(run[at:end])
                if kind:
                    add(m.start() + at, m.start() + end, kind, "ip")
                    break
    # One sort of the hits so far, then one bisect per occurrence: a listed address inside an
    # earlier hit needs no hit of its own.
    spans = sorted((h[0], h[1]) for h in hits)
    span_starts = [a for a, _ in spans]
    furthest: list[int] = []  # furthest[i]: the largest end among the first i + 1 spans
    for _, b in spans:
        furthest.append(max(b, furthest[-1]) if furthest else b)
    for address in addresses:
        needle = str(address)
        at = norm.find(needle)
        while at != -1:
            end = at + len(needle)
            raw_start = mapping[at][0] if mapping else at
            raw_end = mapping[end - 1][1] if mapping else end
            before = bisect_right(span_starts, raw_start)
            if not (before and furthest[before - 1] >= raw_end):
                add(at, end, "listed-ip", "ip")
            at = norm.find(needle, end)
    for m in DNS.finditer(norm):
        try:
            if ipaddress.ip_address(".".join(m.groups())).is_global:
                add(*m.span(), "ec2-dns", "host")
        except ValueError:
            pass
    return hits


def scan_text(text, listed=(), keep_prefix=None):
    hits = _matches(text, listed, keep_prefix=keep_prefix)
    # Count newlines once rather than once per finding.
    starts = sorted({a for a, _, _, _ in hits})
    lines, pos, line = {}, 0, 1
    for start in starts:
        line += text.count("\n", pos, start)
        lines[start] = line
        pos = start
    return sorted({(lines[a], kind) for a, _, kind, _ in hits})


def redact_text(text, listed=(), keep_prefix=None):
    keep_prefix = check_keep_prefix(keep_prefix)
    count = 0
    for _ in range(3):
        hits = sorted(_matches(text, listed, keep_prefix=keep_prefix), key=lambda h: (h[0], -h[1]))
        if not hits:
            return text, count
        parts, end = [], 0
        for a, b, _, replacement in hits:
            if a < end:
                # an overlapping match widens the redaction already made, so no part of either
                # match survives behind it (an email ending inside a longer ARN name)
                end = max(end, b)
                continue
            parts.extend((text[end:a], "<redacted-" + replacement + ">"))
            end = b
            count += 1
        parts.append(text[end:])
        text = "".join(parts)
    if scan_text(text, listed, keep_prefix):
        raise ValueError("invalid input")
    return text, count


_JSON_ESCAPE = re.compile(
    r"\\u(d[89ab][0-9a-f]{2})\\u(d[c-f][0-9a-f]{2})|\\u([0-9a-f]{4})", re.IGNORECASE
)
ADDRESS_KINDS = ("public-ip", "public-ipv6", "ec2-dns")


def _json_unescape(text: str) -> str:
    """Replace each JSON `\\uXXXX` escape; a surrogate pair becomes one character and a lone
    surrogate stays as written."""

    def one(m):
        if m.group(1):
            high, low = int(m.group(1), 16), int(m.group(2), 16)
            return chr(0x10000 + ((high - 0xD800) << 10) + (low - 0xDC00))
        code = int(m.group(3), 16)
        return m.group(0) if 0xD800 <= code <= 0xDFFF else chr(code)

    return _JSON_ESCAPE.sub(one, text)


# A numeric reference (with or without the `;`) or a named one that ends in `;`. `html.unescape`
# alone also decodes legacy names with no `;` (`&copy`, `&region`), which would read `a&region=x`
# as encoded text.
_HTML_REFERENCE = re.compile(
    r"&(?:#[0-9]+;?|#[xX][0-9a-fA-F]+;?|[A-Za-z][A-Za-z0-9]*;|(?:amp|AMP)(?=#))"
)


def _html_unescape(text: str) -> str:
    """Decode numeric HTML character references, with or without `;`, and named ones ending in `;`.

    A legacy named reference without `;` (`&copy`, `&region`) is left as text, so ordinary query
    strings are not read as still encoded; `&amp` or `&AMP` right before `#` is decoded, so a
    second HTML layer written that way (`&amp#56;`) is still seen.
    """
    return _HTML_REFERENCE.sub(lambda m: unescape(m.group(0)), text)


DECODING_STEPS = (
    ("json-escape", _json_unescape),
    ("html", _html_unescape),
    ("percent", unquote),
)


def decoded_address_hits(text: str) -> list:
    """(line, step, kind) for each public address that appears only after decoding.

    Each line is decoded through JSON `\\u` escapes, HTML character references, then percent
    encoding; a step's result is scanned only when it differs from the step before, and only the
    address kinds count. A line that one more pass of all three decoders would still change yields
    (line, "still-encoded", None). The text and the decoded results are never part of a hit.
    """
    hits = set()
    for number, line in enumerate(text.split("\n"), 1):
        current = line
        for step, decode in DECODING_STEPS:
            decoded = decode(current)
            if decoded != current:
                hits.update(
                    (number, step, kind) for _, kind in scan_text(decoded) if kind in ADDRESS_KINDS
                )
            current = decoded
        again = current
        for _, decode in DECODING_STEPS:
            again = decode(again)
        if again != current:
            hits.add((number, "still-encoded", None))
    return sorted(hits, key=lambda h: (h[0], h[1], h[2] or ""))


def shown_file(name: object) -> str:
    """A file name as a message may show it: `<digits>.json`, `chain.jsonl` or `plan.json`."""
    ok = isinstance(name, str) and (
        re.fullmatch(r"[0-9]+\.json", name) or name in ("chain.jsonl", "plan.json")
    )
    return name if ok else "<file>"


def shown_read(service: object, verb: object) -> str:
    """A read as a message may show it, or a fixed placeholder when either part is not a name."""
    ok = all(isinstance(x, str) and re.fullmatch(r"[a-z0-9-]{2,40}", x) for x in (service, verb))
    return service + " " + verb if ok else "<read>"
