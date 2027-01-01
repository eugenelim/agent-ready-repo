"""Read-only verification of capture evidence (no provider calls)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import envlib as e


def binding_in_force(journal_data, lane, at_utc, row_utc, environment=None):
    """A binding row is in force at `at_utc` only if it was written in the epoch then current: at
    or after that epoch's line.

    The journal must be this lane's (and environment's) and must already have started by `at_utc`,
    so the caller has to pass the journal that covers that time, not a later one."""
    journal = e.verify_journal_bytes(journal_data, lane=lane, environment=environment)
    if not journal.ok or e.load_json_line(journal_data.split(b"\n", 1)[0] + b"\n")["utc"] > at_utc:
        raise ValueError()
    starts = [
        x["utc"]
        for x in (e.load_json_line(line + b"\n") for line in journal_data.split(b"\n")[:-1])
        if x.get("kind") == "epoch" and x["utc"] <= at_utc
    ]
    return not starts or row_utc >= starts[-1]


def check_lane_binding(begin, lane, decisions, journal):
    """A lane capture must name an observer binding row that exists in the lane's record and was in
    force when it began."""
    row = begin.get("binding_row")
    checked = e.verify_decisions(decisions, lane=lane)
    if (
        not checked.ok
        or type(row) is not int
        or begin.get("lane") != lane
        or begin.get("environment") != checked.info["environment"]
        or (checked.info["bindings"].get(row) or {}).get("role") != "observer"
        or checked.info["rows"][row] > begin["utc"]
    ):
        raise ValueError()
    if not binding_in_force(
        e.read_bytes(e.safe_path(journal)),
        lane,
        begin["utc"],
        checked.info["rows"][row],
        begin["environment"],
    ):
        raise ValueError()


def _valid_withheld(value):
    """`withheld` is a list of {path, count} with a text path and a non-negative integer count."""
    return isinstance(value, list) and all(
        isinstance(x, dict)
        and set(x) == {"path", "count"}
        and isinstance(x["path"], str)
        and type(x["count"]) is int
        and x["count"] >= 0
        for x in value
    )


def check_withheld_row(row: dict, data: bytes, withhold: dict) -> str | None:
    """Recheck one call row against the profile's `withhold` mapping.

    Returns None on a pass, else a message naming the failing path when one is known and never
    any part of the output. The row must list exactly the profile's paths for its read, and its
    output must hold the marker (or null, or a tag list of markers) at each, counted as the row
    says.
    """
    paths = withhold.get(row["service"] + " " + row["verb"], [])
    if "withheld" not in row:
        return None if not paths else "withheld fields not withheld"
    if not paths:
        return "withheld fields not withheld"
    try:
        text = data.decode("utf-8")
        if text != "" and not e.json_value(text)[0]:
            return "withheld fields not withheld"
        found = []
        for path in sorted(set(paths)):
            try:
                found.extend(e.withheld_counts(text, [path]))
            except e.UnwithholdableOutput:
                return "withheld path " + path + " not withheld"
    except UnicodeDecodeError:
        return "withheld fields not withheld"
    # the counted list names each of the profile's paths once, sorted, so equality checks the
    # row's paths as well as its counts
    if found != row["withheld"]:
        listed = {x["path"]: x["count"] for x in row["withheld"]}
        for item in found:
            if listed.get(item["path"]) != item["count"]:
                return "withheld path " + item["path"] + " not withheld"
        return "withheld fields not withheld"
    return None


def verify_capture(
    run_dir, plan=None, lane=None, decisions=None, journal=None, sealing=False, profile=None
):
    """Verify a capture chain.

    A `profile` (a path or a parsed mapping) with a bad `withhold_field` line refuses the check
    and lists each entry. Otherwise the run is rechecked against the profile's `withhold_field`
    setting: the chain's digest of it, each call's listed paths, and the marker and count at each
    path in the output. A path that matched nothing in a read the run called is a warning.

    `sealing` (the observer sealing its own run) checks the chain only: a lane capture's binding
    is the reviewer's check.
    """
    r = e.Report()
    withhold = None
    try:
        if profile is not None:
            settings = profile if isinstance(profile, dict) else e.parse_profile(profile)
            if settings.get("withhold_errors"):
                r.errors.extend(settings["withhold_errors"])
                return r
            withhold = settings.get("withhold") or {}
        root = e.safe_path(run_dir)
        data = e.read_bytes(root / "chain.jsonl")
        if not data.endswith(b"\n"):
            raise ValueError()
        raw_lines = [line + b"\n" for line in data.split(b"\n")[:-1]]
        rows, prev, files, calls = [], "0" * 64, set(), []
        for seq, raw in enumerate(raw_lines, 1):
            row = e.load_json_line(raw)
            if raw != e.canonical(row) + b"\n":
                # a chain line is sorted-key, compact JSON, so the head is a fixed function of
                # the rows
                raise ValueError()
            if (
                not raw.endswith(b"\n")
                or row.get("format") != 1
                or type(row.get("seq")) is not int
                or row["seq"] != seq
                or row.get("prev") != prev
                or not e.valid_time(row.get("utc"))
            ):
                raise ValueError()
            prev = e.sha256_hex(raw)
            rows.append(row)
            if row.get("kind") not in ("begin", "identity", "refused", "call", "timeout", "end"):
                raise ValueError()
            if row["kind"] == "call":
                if (
                    (
                        "request_ids" in row
                        and (
                            not isinstance(row["request_ids"], list)
                            or any(not isinstance(x, str) for x in row["request_ids"])
                        )
                    )
                    or any(
                        k in row and type(row[k]) is not int
                        for k in ("step", "elapsed_ms", "redactions")
                    )
                    or row.get("request_ids_missing", True) is not True
                    or (
                        "request_ids" in row
                        and (row.get("request_ids_missing") is True)
                        != (row.get("exit_code") == 0 and not row["request_ids"])
                    )
                    or ("purpose" in row and not isinstance(row["purpose"], str))
                    or ("withheld" in row and not _valid_withheld(row["withheld"]))
                ):
                    raise ValueError()
                name = row["stdout_file"]
                if not isinstance(name, str) or Path(name).name != name or name in files:
                    raise ValueError()
                files.add(name)
                output = root / "out" / name if (root / "out").exists() else root / name
                data = e.read_bytes(e.safe_path(output, root))
                if e.sha256_hex(data) != row["stdout_sha256"] or len(data) != row["bytes"]:
                    raise ValueError()
                calls.append((row["service"], row["verb"]))
                if withhold is not None:
                    problem = check_withheld_row(row, data, withhold)
                    if problem:
                        r.errors.append(
                            "chain.jsonl line "
                            + str(seq)
                            + " ("
                            + e.shown_file(name)
                            + ", "
                            + e.shown_read(row["service"], row["verb"])
                            + "): "
                            + problem
                        )
        if (
            len(rows) < 4
            or rows[0]["kind"] != "begin"
            or rows[-1]["kind"] != "end"
            or sum(x["kind"] == "begin" for x in rows) != 1
            or sum(x["kind"] == "end" for x in rows) != 1
        ):
            raise ValueError()
        identities = [x for x in rows if x["kind"] == "identity"]
        if rows[1]["kind"] != "identity" or rows[1].get("phase") != "start":
            raise ValueError()
        valid = (
            len(identities) == 2
            and identities[-1].get("phase") == "end"
            and rows[-2] is identities[-1]
            and all(
                x.get("match") is True and x.get("identity") == rows[0]["observer_identity"]
                for x in identities
            )
            and not any(
                x["kind"] == "timeout"
                or x["kind"] == "call"
                and x.get("exit_code") != 0
                or x["kind"] == "refused"
                and x.get("reason")
                in (
                    "identity-mismatch",
                    "execution-error",
                    "unredactable-output",
                    "output-limit",
                    "query-with-withholding",
                    "unwithholdable-output",
                )
                for x in rows
            )
        )
        end = rows[-1]
        if (
            end.get("status") not in ("valid", "invalid")
            or (end["status"] == "valid") != valid
            or end.get("calls") != len(calls)
            or end.get("refused") != sum(x["kind"] == "refused" for x in rows)
        ):
            raise ValueError()
        if (root / "out").exists() and (
            (root / "out").is_symlink() or {x.name for x in (root / "out").iterdir()} != files
        ):
            raise ValueError()
        if not e._digest(rows[0].get("plan_sha256")):
            raise ValueError()
        if "withhold_sha256" in rows[0] and not e._digest(rows[0]["withhold_sha256"]):
            raise ValueError()
        if withhold is not None:
            expected = e.sha256_hex(e.canonical(withhold)) if withhold else None
            if rows[0].get("withhold_sha256") != expected:
                r.errors.append(
                    "chain.jsonl line 1: withhold_field setting differs from the run's"
                )
            sums = {}
            for x in rows:
                if x["kind"] == "call":
                    for item in x.get("withheld", ()):
                        key = (x["service"] + " " + x["verb"], item["path"])
                        sums[key] = sums.get(key, 0) + item["count"]
            r.warnings.extend(
                "withhold_field " + read + " " + path + ": matched nothing in this run"
                for read in sorted({
                    x["service"] + " " + x["verb"] for x in rows if x["kind"] == "call"
                })
                for path in withhold.get(read, [])
                if not sums.get((read, path))
            )
        if (
            plan is not None
            and e.sha256_hex(e.read_bytes(e.safe_path(plan))) != rows[0]["plan_sha256"]
        ):
            raise ValueError()
        if lane is None and rows[0].get("lane") is not None and not sealing:
            # A lane capture is verified with its lane, record and journal, never without.
            raise ValueError()
        if lane is not None:
            if decisions is None or journal is None:
                raise ValueError()
            check_lane_binding(rows[0], lane, e.safe_path(decisions), journal)
        r.info["request_ids_missing"] = sum(
            1 for x in rows if x["kind"] == "call" and x.get("request_ids_missing") is True
        )
        r.info.update(
            begin=rows[0],
            end=end,
            calls=calls,
            counts={"calls": len(calls), "refused": end["refused"]},
            rows=rows,
            head=prev,
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        r.errors.append("invalid input")
    return r


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.error = lambda message: p.exit(2, json.dumps("invalid usage") + "\n")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--plan")
    p.add_argument("--lane")
    p.add_argument("--decisions")
    p.add_argument("--journal")
    p.add_argument("--profile")
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    r = verify_capture(
        args.run_dir, args.plan, args.lane, args.decisions, args.journal, profile=args.profile
    )
    print(r.to_json())
    return int(not r.ok)


if __name__ == "__main__":
    raise SystemExit(main())
