"""Session accounting: booking expected_events, session-ID redaction, the ledger, the matcher and
the explain line. Synthetic only."""

from __future__ import annotations

import copy
import importlib.util
import json
import multiprocessing
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

SCRIPTS = (
    Path(__file__).resolve().parents[3] / ".apm" / "skills" / "shared-environment" / "scripts"
)
SKILL = SCRIPTS.parent
SCRIPT_FILES = {p.stem: p for p in SCRIPTS.glob("*.py")}


def module(name):
    """Load one skill script under a name unique to this suite."""
    spec = importlib.util.spec_from_file_location(
        "shared_environment_accounting_" + name, SCRIPT_FILES[name]
    )
    result = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = result
    spec.loader.exec_module(result)
    return result


e = module("envlib")
cap = module("capture")
log = module("session_log")
sm = module("session_match")
ea = module("envappend")
inv = module("inventory")
ew = module("envwrite")
INSTANCE, OTHER = "i-0123456789abcdef0", "i-0fedcba9876543210"
RAW, SUFFIX = "alice-0123456789abcdefg", "0123456789abcdefg"
RAW2, SUFFIX2 = "bob-abcdefghij0123456", "abcdefghij0123456"
SUFFIX26 = "k9kx335f4pz8k3qcfilvso2gsq"  # the live shape: 26 lowercase letters or digits
RAW26 = "alice-" + SUFFIX26
WIN = ("2000-01-02T00:00:00Z", "2000-01-02T06:00:00Z")
QUESTION = "Book " + INSTANCE + " and run-role; expect DescribeInstances; void DeleteBucket?"
EXPECTED = {
    "resources": [INSTANCE, "run-role"],
    "expected": ["DescribeInstances"],
    "voids": ["DeleteBucket"],
    "session_kinds": ["user"],
}


def booking(**change):
    row = {
        "format": 1,
        "row": 1,
        "utc": "2000-01-01T00:00:00Z",
        "question_id": "Q",
        "question": QUESTION,
        "answer": "yes",
        "scope": "booking",
        "window": "w",
        "currency": "USD",
        "cap": 1,
        "starts_utc": WIN[0],
        "ends_utc": WIN[1],
        "estimate": 1,
        "estimate_items": [{"item": "vm", "qty": 1, "hours": 1, "unit_price": 1, "subtotal": 1}],
        "unpriced": [],
        "price_source": "repo-table",
        "price_as_of": "2000-01-01T00:00:00Z",
        "cap_below_estimate": False,
        "expected_events": copy.deepcopy(EXPECTED),
    }
    row.update(change)
    return row


def decisions_bytes(*rows):
    header = {
        "format": 1,
        "row": 0,
        "environment": "synthetic",
        "archive_sha256": "none",
        "utc": "2000-01-01T00:00:00Z",
    }
    return b"".join(e.canonical(r) + b"\n" for r in (header, *rows))


def event(
    ident, name, when, *, resources=(), session=None, request=None, issuer=None, response=None
):
    inner = {
        "eventName": name,
        "requestParameters": dict(request or {}),
        "responseElements": response,
        "resources": [{"ARN": r} for r in resources],
        "userIdentity": {
            "sessionContext": {
                "sessionIssuer": {
                    "type": "Role",
                    "arn": "arn:aws:iam::111111111111:role/" + issuer,
                    "userName": issuer,
                }
            }
        }
        if issuer
        else {},
    }
    if session:
        inner["requestParameters"]["sessionId"] = session
    return {
        "EventId": ident,
        "EventName": name,
        "EventTime": when,
        "Resources": [
            {"ResourceType": "AWS::EC2::Instance", "ResourceName": r} for r in resources
        ],
        "CloudTrailEvent": json.dumps(inner),
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.addCleanup(self.cleanup)
        self.env = self.root / "env"
        self.env.mkdir()
        self.decisions = self.env / "decisions"
        self.decisions.write_bytes(decisions_bytes(booking()))
        self.profile = self.root / "profile.md"
        self.profile.write_text(
            "".join(
                "- {}: {}\n".format(*kv)
                for kv in {
                    "environment": "synthetic",
                    "provider": "aws",
                    "region": "test-region",
                    "credential_ref": "fake",
                    "expected_identity": "synthetic-account",
                    "cap": 10,
                    "currency": "USD",
                    "cap_window": "booking",
                    "journal_path": self.env / "journal",
                    "decisions_path": self.decisions,
                    "seals_dir": self.env / "seals",
                    "evidence_dir": self.env / "evidence",
                    "observer_identity": "111111111111/observer-role",
                    "never_touch": "i-protected",
                }.items()
            )
        )
        self.ledger = self.root / "ledger"

    def cleanup(self):
        for path in sorted(self.root.rglob("*"), key=lambda p: len(p.parts)):
            if not path.is_symlink():
                path.chmod(0o700 if path.is_dir() else 0o600)
        self.tmp.cleanup()

    def run_tool(self, name, *args, stdin="", code=0):
        r = subprocess.run(
            [sys.executable, "-I", "-B", str(SCRIPT_FILES[name]), *map(str, args)],
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=self.root,
        )
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout, r.stderr

    def capture(self, name, steps, events):
        """A sealed observer capture: one lookup-events step per (start, end), each returning the
        events inside that interval."""
        plan = self.root / (name + "-plan.json")
        plan.write_text(
            json.dumps({
                "format": 1,
                "environment": "synthetic",
                "steps": [
                    {
                        "label": f"lookup-{i}",
                        "service": "cloudtrail",
                        "verb": "lookup-events",
                        "args": ["--start-time", a, "--end-time", b],
                    }
                    for i, (a, b) in enumerate(steps)
                ],
            })
        )
        frozen = self.root / (name + "-frozen.json")
        self.assertTrue(cap.plan_freeze(plan, frozen).ok)

        def executor(argv, env, timeout):
            if "get-caller-identity" in argv:
                return (
                    0,
                    json.dumps({
                        "Arn": "arn:aws:sts::111111111111:assumed-role/observer-role/session"
                    }).encode(),
                    b"",
                    False,
                )
            a, b = argv[argv.index("--start-time") + 1], argv[argv.index("--end-time") + 1]
            keep = [x for x in events if a <= x["EventTime"].replace("+00:00", "Z") <= b]
            return 0, json.dumps({"Events": keep}).encode(), b"", False

        run = self.root / (name + "-run")
        result = cap.run_capture(
            frozen,
            e.parse_profile(self.profile) | {"observer_credential_ref": "observer"},
            run,
            executor,
        )
        self.assertTrue(result.ok, result.errors)
        seal = self.root / (name + "-seal")
        self.assertTrue(cap.seal_capture(run, seal).ok)
        return seal

    def log_session(self, raw=RAW, kind="user", start="2000-01-02T01:00:00Z", end=None):
        args = [
            "--ledger",
            self.ledger,
            "--kind",
            kind,
            "--purpose",
            "debugging",
            "--start",
            start,
        ]
        self.run_tool("session_log", *args, *(["--end", end] if end else []), stdin=raw + "\n")

    def match(self, seals, *extra, code=0, start=WIN[0], end=WIN[1]):
        args = [x for s in seals for x in ("--capture", s)]
        return self.run_tool(
            "session_match",
            *args,
            "--profile",
            self.profile,
            "--ledger",
            self.ledger,
            "--decisions",
            self.decisions,
            "--booking-row",
            1,
            "--start",
            start,
            "--end",
            end,
            *extra,
            code=code,
        )


class BookingTests(Base):
    def verify(self, row):
        return e.verify_decisions_bytes(decisions_bytes(row))

    def test_expected_events_rules(self):
        self.assertTrue(self.verify(booking()).ok)
        self.assertTrue(
            self.verify({k: v for k, v in booking().items() if k != "expected_events"}).ok
        )
        change = lambda **kw: booking(expected_events=dict(EXPECTED, **kw))  # noqa: E731
        for bad in (
            change(extra=["x"]),
            change(resources=[]),
            change(expected=[]),
            change(voids=["DescribeInstances"]),
            change(session_kinds=[]),
            change(session_kinds=["root"]),
            change(resources=[INSTANCE, "absent-role"]),
            change(expected=["Describe"]),  # a part of a word in the question is not a whole token
            change(voids="DeleteBucket"),
            change(resources=[INSTANCE, 5]),
        ):
            self.assertFalse(self.verify(bad).ok, bad)
        no_void = booking(expected_events=dict(EXPECTED, voids=[]))
        self.assertTrue(self.verify(no_void).ok)
        missing = booking(expected_events={k: v for k, v in EXPECTED.items() if k != "voids"})
        self.assertFalse(self.verify(missing).ok)

    def test_decisions_append_warns_for_a_booking_row_written_too_late(self):
        journal = self.env / "journal"
        self.run_tool("journal_start", "--journal", journal, "--environment", "synthetic")
        for starts, warned in (("2000-01-02T00:00:00Z", True), ("2999-01-01T00:00:00Z", False)):
            row = booking(starts_utc=starts, ends_utc="2999-06-01T00:00:00Z", cap=10)
            for key in ("format", "row", "utc", "question_id", "question", "answer", "scope"):
                row.pop(key)
            row.pop("cap_below_estimate")
            path = self.root / "booking.json"
            path.write_text(json.dumps(row))
            self.decisions.write_bytes(decisions_bytes())
            out, _ = self.run_tool(
                "decisions_append",
                "--record",
                self.decisions,
                "--journal",
                journal,
                "--profile",
                self.profile,
                "--question-id",
                "Q",
                "--question",
                QUESTION,
                "--answer",
                "yes",
                "--scope",
                "booking",
                "--booking-file",
                path,
            )
            self.assertEqual(
                "expected_events row recorded at or after starts_utc" in out, warned, out
            )


class RedactionTests(Base):
    def test_three_places_are_redacted_and_ec2_ids_are_not(self):
        text = json.dumps({
            "a": {"sessionId": RAW},
            "streamUrl": "wss://host/v1/data-channel/" + RAW + "?role=publish_subscribe",
            "arn": "arn:aws:ssm:test-region:111111111111:session/" + RAW,
            "resource": {
                "ResourceType": "AWS::SSM::Session",
                "ResourceName": "arn:aws:ssm:test-region:111111111111:session/" + RAW,
            },
        })
        text = text.replace('"a": {"sessionId"', '"a": {"sessionId"')
        clean, count = e.redact_text(text)
        self.assertEqual(count, 4)
        self.assertNotIn("alice", clean)
        self.assertEqual(clean.count("<redacted-name>-" + SUFFIX), 4)
        self.assertEqual(e.scan_text(clean), [])
        self.assertTrue(e.scan_text(text))
        escaped = json.dumps({
            "CloudTrailEvent": json.dumps({"requestParameters": {"sessionId": RAW}})
        })
        self.assertNotIn("alice", e.redact_text(escaped)[0])
        self.assertTrue(e.scan_text(escaped))

    def test_a_session_id_value_of_another_shape_is_still_redacted(self):
        for text in (
            '{"sessionId": "alice-0123456789"}',
            '{"SessionId": "alice-0123456789abcdefghij"}',
        ):
            clean, count = e.redact_text(text)
            self.assertEqual(count, 1)
            self.assertNotIn("alice", clean)
            self.assertTrue(e.scan_text(text))

    def test_ec2_style_ids_pass_through_unchanged(self):
        ids = [
            "i-0123456789abcdef0",
            "vol-0123456789abcdef0",
            "snap-0123456789abcdef0",
            "sg-0123456789abcdef0",
        ]
        text = json.dumps({
            "ids": ids,
            "Resources": [{"ResourceType": "AWS::EC2::Instance", "ResourceName": x} for x in ids],
            "note": "data-channel/" + INSTANCE,
            "other": "session/" + INSTANCE,
        })
        self.assertEqual(e.scan_text(text), [])
        self.assertEqual(e.redact_text(text), (text, 0))
        line = e.canonical({"kind": "before", "ids": ids}).decode()
        self.assertEqual(e.redact_text(line), (line, 0))

    def test_a_non_session_shape_is_left_alone(self):
        for value in ("alice0123456789abcdefg", "nodash"):
            text = json.dumps({"sessionId": value})
            self.assertEqual(e.scan_text(text), [], value)

    def test_redaction_scan_cli_reports_a_raw_id(self):
        path = self.root / "raw.json"
        path.write_text(json.dumps({"sessionId": RAW}))
        out, _ = self.run_tool("redaction_scan", "--in", path, code=1)
        self.assertNotIn("alice", out)
        path.write_text(json.dumps({"sessionId": "<redacted-name>-" + SUFFIX}))
        self.run_tool("redaction_scan", "--in", path)


class LedgerTests(Base):
    def test_append_and_close(self):
        self.log_session()
        out, err = self.run_tool(
            "session_log",
            "--ledger",
            self.ledger,
            "--kind",
            "owner",
            "--purpose",
            "copy",
            "--start",
            "2000-01-02T02:00:00Z",
            stdin=RAW2 + "\n",
        )
        self.assertNotIn("bob", out + err)
        data = self.ledger.read_bytes()
        self.assertNotIn(b"alice", data)
        self.assertNotIn(b"bob", data)
        rows = [json.loads(x) for x in data.splitlines()]
        self.assertEqual(
            rows[0],
            {
                "kind": "user",
                "start_utc": "2000-01-02T01:00:00Z",
                "purpose": "debugging",
                "id_suffix": SUFFIX,
            },
        )
        self.run_tool(
            "session_log",
            "--ledger",
            self.ledger,
            "--close",
            "--end",
            "2000-01-02T01:30:00Z",
            stdin=RAW + "\n",
        )
        rows = [json.loads(x) for x in self.ledger.read_bytes().splitlines()]
        self.assertEqual(rows[0]["end_utc"], "2000-01-02T01:30:00Z")
        self.assertEqual(len(rows), 2)
        self.run_tool(
            "session_log",
            "--ledger",
            self.ledger,
            "--close",
            "--end",
            "2000-01-02T01:40:00Z",
            stdin=RAW + "\n",
            code=1,
        )  # already closed
        self.run_tool(
            "session_log",
            "--ledger",
            self.ledger,
            "--close",
            "--end",
            "1999-01-01T00:00:00Z",
            stdin=RAW2 + "\n",
            code=1,
        )  # before start

    def test_refusals_and_no_leak(self):
        base = [
            "--ledger",
            self.ledger,
            "--kind",
            "user",
            "--purpose",
            "debugging",
            "--start",
            "2000-01-02T01:00:00Z",
        ]
        out, err = self.run_tool("session_log", *base, "--id", RAW, code=2)  # an ID as an argument
        self.assertNotIn("alice", out + err)
        out, err = self.run_tool("session_log", *base, RAW, code=2)
        self.assertNotIn("alice", out + err)
        self.run_tool(
            "session_log",
            "--ledger",
            self.ledger,
            "--kind",
            "user",
            "--purpose",
            "x",
            code=2,
            stdin=RAW,
        )  # no --start
        for bad in (
            "alice-0123456789abcdef",
            "alice-" + "a" * 65,
            "alice0123456789abcdefg",
            "-0123456789abcdefg",
            "",
        ):
            out, err = self.run_tool("session_log", *base, stdin=bad + "\n", code=1)
            self.assertNotIn("alice", out + err)
        for purpose in (
            "mail pat@example.com",
            "uses " + RAW,
            "as alice- again",
            "for alice today",
            "for ALICE today",
        ):
            out, err = self.run_tool(
                "session_log",
                "--ledger",
                self.ledger,
                "--kind",
                "user",
                "--purpose",
                purpose,
                "--start",
                "2000-01-02T01:00:00Z",
                stdin=RAW + "\n",
                code=1,
            )
            self.assertNotIn("alice", out + err)
        self.run_tool(
            "session_log",
            "--ledger",
            self.ledger,
            "--kind",
            "root",
            "--purpose",
            "x",
            "--start",
            "2000-01-02T01:00:00Z",
            stdin=RAW + "\n",
            code=1,
        )
        self.assertFalse(self.ledger.exists() and self.ledger.read_bytes())
        self.log_session()
        self.run_tool("session_log", *base, stdin=RAW + "\n", code=1)  # one line per suffix

    def test_close_refuses_when_the_ledger_changed_after_it_was_read(self):
        self.log_session()
        before = self.ledger.read_bytes()
        original = log.read_ledger

        def read_then_change(data):
            rows = original(data)
            with Path(self.ledger).open(
                "ab"
            ) as stream:  # a write outside the lock, after the read
                stream.write(
                    e.canonical({
                        "kind": "user",
                        "start_utc": "2000-01-02T02:00:00Z",
                        "purpose": "p",
                        "id_suffix": SUFFIX2,
                    })
                    + b"\n"
                )
            return rows

        log.read_ledger = read_then_change
        try:
            with self.assertRaises(ValueError):
                log.record(self.ledger, RAW, close=True, end="2000-01-02T01:30:00Z")
        finally:
            log.read_ledger = original
        self.assertTrue(self.ledger.read_bytes().startswith(before))
        self.assertNotIn(b"end_utc", self.ledger.read_bytes())
        self.assertIn(SUFFIX2.encode(), self.ledger.read_bytes())

    def test_a_concurrent_close_and_appends_lose_nothing(self):
        self.log_session()
        raws = [f"u{i:02d}-{i:017d}" for i in range(12)]
        jobs = [(str(self.ledger), r) for r in raws]
        with multiprocessing.get_context("fork").Pool(6) as pool:
            closing = pool.apply_async(_close, (str(self.ledger), RAW))
            pool.map(_append, jobs)
            closing.get()
        rows = [json.loads(x) for x in self.ledger.read_bytes().splitlines()]
        self.assertEqual(
            {r["id_suffix"] for r in rows}, {SUFFIX} | {f"{i:017d}" for i in range(12)}
        )
        self.assertEqual(
            [r.get("end_utc") for r in rows if r["id_suffix"] == SUFFIX], ["2000-01-02T02:00:00Z"]
        )


def _append(job):
    log.record(job[0], job[1], kind="user", purpose="p", start="2000-01-02T01:00:00Z")


def _close(path, raw):
    log.record(path, raw, end="2000-01-02T02:00:00Z", close=True)


class MatchTests(Base):
    def events(self, **extra):
        rows = [
            event("E1", "DescribeInstances", "2000-01-02T01:00:00+00:00", resources=[INSTANCE]),
            event(
                "E2",
                "StartSession",
                "2000-01-02T01:05:00+00:00",
                request={"target": INSTANCE},
                response={
                    "sessionId": RAW,
                    "streamUrl": "wss://h/v1/data-channel/" + RAW + "?r=1",
                },
            ),
            event("E3", "TerminateSession", "2000-01-02T01:20:00+00:00", session=RAW),
            event("E4", "DescribeInstances", "2000-01-02T02:00:00+00:00", resources=[OTHER]),
        ]
        return rows + list(extra.values())

    def sealed(self, events=None, early=True, name="cap"):
        """Two passes: one inside the window's time (unsettled when the window is the future) and
        the full one."""
        return self.capture(name, [WIN], self.events() if events is None else events)

    def test_valid_example_counts_and_deterministic_report(self):
        self.log_session(end="2000-01-02T01:30:00Z")
        seal = self.sealed()
        out1, err1 = self.match([seal])
        out2, _ = self.match([seal])
        self.assertEqual(out1, out2)
        report = json.loads(out1)
        self.assertEqual(
            report["counts"], {"matched": 3, "unmatched": 0, "void": 0, "out_of_scope": 1}
        )
        self.assertEqual([x["status"] for x in report["events"]], ["matched"] * 3)
        self.assertEqual(report["booking_row"], 1)
        self.assertEqual(
            report["booking_row_sha256"], e.sha256_hex(e._lines(self.decisions.read_bytes())[1])
        )
        self.assertNotIn("alice", out1 + err1 + json.dumps(os.listdir(self.root)))  # noqa: PTH208
        self.assertNotIn("<redacted", out1)
        self.assertEqual(report["ledger_sha256"], e.sha256_hex(self.ledger.read_bytes()))
        self.assertEqual(
            {x["file"].split("/")[1] for x in report["files"]},
            {"chain.jsonl", "plan.json", "3.json", "SEAL.json"}
            | {x["file"].split("/")[1] for x in report["files"]},
        )
        # the strict example of the spec: only a ledgered user session in scope, one unrelated
        # event out of scope
        seal2 = self.sealed([x for x in self.events() if x["EventId"] != "E1"], name="cap2")
        self.assertEqual(
            json.loads(self.match([seal2])[0])["counts"],
            {"matched": 2, "unmatched": 0, "void": 0, "out_of_scope": 1},
        )

    def test_a_withheld_field_scope_rests_on_refuses_the_report(self):
        """A write on the booked instance whose request names it only as the marker must not count
        as out of scope."""
        self.log_session(end="2000-01-02T01:30:00Z")
        hidden = event(
            "E9", "StopInstances", "2000-01-02T01:10:00+00:00", request={"instanceId": "<withheld>"}
        )
        when = "2000-01-02T01:10:00+00:00"
        cases = (
            (hidden, "request"),
            (event("E9", "StopInstances", when, issuer="<withheld>"), "issuer"),
            (event("E9", "StopInstances", when, response={"x": "<withheld>"}), "response"),
            (event("<withheld>", "StopInstances", when), "id"),
            (event("E9", "<withheld>", when), "name"),
            (event("E9", "StopInstances", when, request={"k": "%3Cwithheld%3E"}), "encoded"),
            (event("E9", "StopInstances", when, request={"k": "%253Cwithheld%253E"}), "twice"),
            (event("E9", "StopInstances", when, request={"k": "%25253Cwithheld%25253E"}), "thrice"),
            (event("E9", "StopInstances", when, request={"k": "%" + "25" * 20 + "3C"}), "too-deep"),
        )
        for extra, label in cases:
            with self.subTest(field=label):
                seal = self.sealed(self.events(x=extra), name="cap-" + label)
                out, _ = self.match([seal], code=1)
                self.assertEqual(json.loads(out), {"ok": False, "errors": ["invalid input"]})

    def test_a_deeply_encoded_value_without_the_marker_is_read(self):
        """Decoding runs until the text stops changing, so a value encoded several times over
        without the marker is judged, not refused."""
        self.log_session(end="2000-01-02T01:30:00Z")
        extra = event(
            "E9", "StopInstances", "2000-01-02T01:10:00+00:00", request={"k": "%" + "25" * 5 + "41"}
        )
        out, _ = self.match([self.sealed(self.events(x=extra), name="cap-deep")])
        self.assertIn("counts", json.loads(out))

    def test_stdout_mode_writes_no_file_and_report_flag_matches_it(self):
        self.log_session(end="2000-01-02T01:30:00Z")
        seal = self.sealed()
        before = set(os.listdir(self.root))  # noqa: PTH208
        out, _ = self.match([seal])
        self.assertEqual(set(os.listdir(self.root)), before)  # noqa: PTH208
        report = self.root / "report.json"
        summary, _ = self.match([seal], "--report", report)
        self.assertEqual(report.read_bytes(), out.encode())
        self.assertEqual(json.loads(summary)["report_sha256"], e.sha256_hex(out.encode()))
        self.match([seal], "--report", report, code=1)  # never overwrites

    def test_status_rules(self):
        seal = self.sealed()
        report = json.loads(
            self.match([seal], code=1)[0]
        )  # no ledger line: the session events are unmatched
        self.assertEqual(
            report["counts"], {"matched": 1, "unmatched": 2, "void": 0, "out_of_scope": 1}
        )
        self.log_session()  # open line (no end_utc) never matches
        self.assertEqual(json.loads(self.match([seal], code=1)[0])["counts"]["unmatched"], 2)
        self.ledger.unlink()
        self.log_session(end="2000-01-02T01:10:00Z")  # Terminate falls outside the closed interval
        report = json.loads(self.match([seal], code=1)[0])
        self.assertEqual(
            [x["status"] for x in report["events"] if x["name"] == "TerminateSession"],
            ["unmatched"],
        )
        self.ledger.unlink()
        self.log_session(
            kind="owner", end="2000-01-02T01:30:00Z"
        )  # a kind the booking does not declare
        self.assertEqual(json.loads(self.match([seal], code=1)[0])["counts"]["unmatched"], 2)
        self.ledger.unlink()
        self.log_session(end="2000-01-02T01:30:00Z")
        extra = event("E5", "DeleteBucket", "2000-01-02T03:00:00+00:00", resources=[INSTANCE])
        report = json.loads(
            self.match([self.sealed(self.events(x=extra), name="cap3")], code=1)[0]
        )
        self.assertEqual(
            [x["status"] for x in report["events"] if x["name"] == "DeleteBucket"], ["void"]
        )
        extra = event("E6", "StopInstances", "2000-01-02T03:00:00+00:00", resources=[INSTANCE])
        report = json.loads(
            self.match([self.sealed(self.events(x=extra), name="cap4")], code=1)[0]
        )
        self.assertEqual(
            [x["status"] for x in report["events"] if x["name"] == "StopInstances"], ["unmatched"]
        )

    def test_scope_by_issuer_role_and_by_session_suffix(self):
        self.log_session(end="2000-01-02T01:30:00Z")
        role = event(
            "E7", "GetParameter", "2000-01-02T03:00:00+00:00", issuer="run-role"
        )  # an undeclared call by the run role
        report = json.loads(self.match([self.sealed(self.events(x=role), name="cap5")], code=1)[0])
        self.assertEqual(
            [x["status"] for x in report["events"] if x["name"] == "GetParameter"], ["unmatched"]
        )
        third = event(
            "E8",
            "TerminateSession",
            "2000-01-02T04:00:00+00:00",
            session="carol-zzzzzzzzzzzzzzzzz",
        )  # another session: out of scope
        report = json.loads(self.match([self.sealed(self.events(x=third), name="cap6")])[0])
        self.assertEqual(report["counts"]["out_of_scope"], 2)

    def test_coverage_and_trust_refusals(self):
        self.log_session(end="2000-01-02T01:30:00Z")
        ok = self.sealed()
        self.match([ok])
        half = ("2000-01-02T03:00:00Z", WIN[1])
        gap = self.capture(
            "gap",
            [(WIN[0], "2000-01-02T01:00:00Z"), ("2000-01-02T05:00:00Z", WIN[1])],
            self.events(),
        )
        self.match([gap], code=1)  # a mid-window gap
        self.match(
            [self.capture("partial", [half], self.events())], code=1
        )  # does not cover the start
        joined = self.capture(
            "joined",
            [(WIN[0], "2000-01-02T03:00:00Z"), ("2000-01-02T03:00:00Z", WIN[1])],
            self.events(),
        )
        self.match([joined])  # touching intervals join
        # a settled pass that covers only part of the window: add an unsettled full pass in a
        # window ending in the future
        late = ("2999-01-02T00:00:00Z", "2999-01-02T06:00:00Z")
        self.decisions.write_bytes(decisions_bytes(booking(starts_utc=late[0], ends_utc=late[1])))
        future = self.capture("future", [late], [])
        self.match(
            [future], start=late[0], end=late[1], code=1
        )  # no step started 15 minutes after the window end
        self.decisions.write_bytes(decisions_bytes(booking()))
        self.match([ok], start="2000-01-02T00:00:01Z", code=1)  # window does not cover the booking
        self.match([ok], end="2000-01-02T05:00:00Z", code=1)
        self.match([ok], "--report", self.root / "r.json", start=WIN[1], end=WIN[0], code=1)
        self.assertFalse((self.root / "r.json").exists())

    def test_steps_one_second_apart_join_and_two_seconds_do_not(self):
        import time

        self.log_session(end="2000-01-02T01:30:00Z")
        mid, next1, next2 = "2000-01-02T03:00:00Z", "2000-01-02T03:00:01Z", "2000-01-02T03:00:02Z"
        self.match([self.capture("s59", [(WIN[0], mid), (next1, WIN[1])], self.events())])
        self.match([self.capture("s2", [(WIN[0], mid), (next2, WIN[1])], self.events())], code=1)
        late = "2000-01-02T00:00:01Z"  # the first step opens one second after the window start
        self.match([self.capture("s3", [(late, WIN[1])], self.events())], code=1)
        before = ("2000-01-01T23:00:00Z", "2000-01-01T23:30:00Z")  # ends before the window
        self.match([self.capture("s4", [before, (late, WIN[1])], self.events())], code=1)
        # the settled pass alone must join the same way
        full = self.capture("f1", [WIN], self.events())
        time.sleep(2)
        gappy = self.capture("f2", [(WIN[0], mid), (next2, WIN[1])], self.events())
        joined = self.capture("f3", [(WIN[0], mid), (next1, WIN[1])], self.events())
        later = e.read_bytes(gappy / "chain.jsonl").decode().splitlines()
        started = sm._time(json.loads(later[1])["utc"][:19] + "Z")
        profile = e.parse_profile(self.profile)
        run = lambda seals: sm.match(  # noqa: E731
            [str(x) for x in seals], profile, self.ledger.read_bytes(), self.decisions, 1, *WIN
        )
        old = sm.SETTLING_SECONDS
        try:
            sm.SETTLING_SECONDS = (started - sm._time(WIN[1])).total_seconds()
            with self.assertRaises(ValueError):
                run([full, gappy])  # the settled pass has a two-second gap
            run([full, joined])  # the settled pass joins across one second
        finally:
            sm.SETTLING_SECONDS = old

    def test_settled_pass_must_cover_the_window_alone(self):
        import time

        self.log_session(end="2000-01-02T01:30:00Z")
        full = self.capture("s1", [WIN], self.events())
        time.sleep(2)
        part = self.capture("s2", [("2000-01-02T03:00:00Z", WIN[1])], self.events())
        later = e.read_bytes(part / "chain.jsonl").decode().splitlines()
        started = sm._time(
            json.loads(later[1])["utc"][:19] + "Z"
        )  # the identity row before the step: its start bound
        profile = e.parse_profile(self.profile)
        run = lambda seals: sm.match(  # noqa: E731
            [str(x) for x in seals], profile, self.ledger.read_bytes(), self.decisions, 1, *WIN
        )
        old = sm.SETTLING_SECONDS
        try:
            sm.SETTLING_SECONDS = (
                started - sm._time(WIN[1])
            ).total_seconds()  # only the later capture is settled
            with self.assertRaises(ValueError):
                run([full, part])  # the settled pass covers 03:00..06:00 only
            run([
                full,
                self.capture("s3", [WIN], self.events()),
            ])  # a settled pass that covers the window alone
        finally:
            sm.SETTLING_SECONDS = old

    def test_option_and_identity_refusals(self):
        self.log_session(end="2000-01-02T01:30:00Z")
        for extra in (
            ["--lookup-attributes", "AttributeKey=EventName,AttributeValue=StartSession"],
            ["--max-items", "10"],
            ["--query", "Events[0]"],
            ["--starting-token", "x"],
        ):
            plan = self.root / "p.json"
            steps = [
                {
                    "label": "l",
                    "service": "cloudtrail",
                    "verb": "lookup-events",
                    "args": ["--start-time", WIN[0], "--end-time", WIN[1], *extra],
                }
            ]
            plan.write_text(json.dumps({"format": 1, "environment": "synthetic", "steps": steps}))
            frozen = self.root / "fz.json"
            frozen.unlink(missing_ok=True) if frozen.exists() else None
            if frozen.exists():
                frozen.chmod(0o600)
                frozen.unlink()
            self.assertTrue(cap.plan_freeze(plan, frozen).ok)
            run = self.root / ("run-" + extra[0].strip("-"))
            executor = lambda argv, env, timeout: (  # noqa: E731
                0,
                json.dumps(
                    {"Arn": "arn:aws:sts::111111111111:assumed-role/observer-role/s"}
                    if "get-caller-identity" in argv
                    else {"Events": []}
                ).encode(),
                b"",
                False,
            )
            self.assertTrue(
                cap.run_capture(
                    frozen,
                    e.parse_profile(self.profile) | {"observer_credential_ref": "observer"},
                    run,
                    executor,
                ).ok
            )
            seal = self.root / ("seal-" + extra[0].strip("-"))
            self.assertTrue(cap.seal_capture(run, seal).ok)
            self.match([seal], code=1)
        # a paging marker, and two differing copies of one event ID
        paged = self.capture("paged", [WIN], [])
        other = self.root / "other-profile.md"
        other.write_text(
            self.profile.read_text().replace(
                "111111111111/observer-role", "111111111111/someone-else"
            )
        )
        out, _ = self.run_tool(
            "session_match",
            "--capture",
            self.sealed(name="trust"),
            "--profile",
            other,
            "--ledger",
            self.ledger,
            "--decisions",
            self.decisions,
            "--booking-row",
            1,
            "--start",
            WIN[0],
            "--end",
            WIN[1],
            code=1,
        )
        self.assertNotIn("Events", out)
        del paged
        dup = dict(self.events()[0], EventName="DescribeVolumes")
        first, second = (
            self.capture("d1", [WIN], self.events()),
            self.capture("d2", [WIN], [dup] + self.events()[1:]),
        )
        self.match([first, second], code=1)

    def test_a_paging_marker_refuses(self):
        self.log_session(end="2000-01-02T01:30:00Z")
        plan = self.root / "pp.json"
        plan.write_text(
            json.dumps({
                "format": 1,
                "environment": "synthetic",
                "steps": [
                    {
                        "label": "l",
                        "service": "cloudtrail",
                        "verb": "lookup-events",
                        "args": ["--start-time", WIN[0], "--end-time", WIN[1]],
                    }
                ],
            })
        )
        frozen = self.root / "ppf.json"
        self.assertTrue(cap.plan_freeze(plan, frozen).ok)

        def executor(argv, env, timeout):
            body = (
                {"Arn": "arn:aws:sts::111111111111:assumed-role/observer-role/s"}
                if "get-caller-identity" in argv
                else {"Events": [], "NextToken": "abc"}
            )
            return 0, json.dumps(body).encode(), b"", False

        self.assertTrue(
            cap.run_capture(
                frozen,
                e.parse_profile(self.profile) | {"observer_credential_ref": "observer"},
                self.root / "pprun",
                executor,
            ).ok
        )
        self.assertTrue(cap.seal_capture(self.root / "pprun", self.root / "ppseal").ok)
        self.match([self.root / "ppseal"], code=1)

    def test_unsealed_or_altered_captures_refuse(self):
        self.log_session(end="2000-01-02T01:30:00Z")
        seal = self.sealed()
        (seal / "chain.jsonl").chmod(0o600)
        (seal / "chain.jsonl").write_bytes((seal / "chain.jsonl").read_bytes() + b" ")
        self.match([seal], code=1)

    def test_a_capture_whose_chain_verifies_but_whose_seal_does_not_refuses(self):
        self.log_session(end="2000-01-02T01:30:00Z")
        seal = self.sealed()
        self.match([seal])
        seal.chmod(0o700)
        (seal / "extra.txt").write_text(
            "x"
        )  # chain files are untouched; the seal no longer lists the folder
        seal.chmod(0o500)
        self.assertTrue(sm.capture_verify.verify_capture(seal, sealing=True).ok)
        self.assertFalse(sm.e.verify_seal(seal).ok)
        self.match([seal], code=1)

    def test_no_network_module_and_read_only_directory(self):
        self.log_session(end="2000-01-02T01:30:00Z")
        seal = self.sealed()
        probe = (
            "import sys, runpy; sys.argv = sys.argv[1:]\n"
            'try:\n    runpy.run_path(sys.argv[0], run_name="__main__")\nexcept SystemExit:\n    pass\n'
            'print(sorted(m for m in ("socket", "ssl", "http.client", "urllib.request") if m in sys.modules))\n'
        )
        readonly = self.root / "ro"
        readonly.mkdir()
        readonly.chmod(0o500)
        for tool, args in (
            (
                "session_match",
                [
                    "--capture",
                    seal,
                    "--profile",
                    self.profile,
                    "--ledger",
                    self.ledger,
                    "--decisions",
                    self.decisions,
                    "--booking-row",
                    1,
                    "--start",
                    WIN[0],
                    "--end",
                    WIN[1],
                    "--report",
                    self.root / "ro-report.json",
                ],
            ),
            (
                "session_log",
                [
                    "--ledger",
                    self.root / "ledger2",
                    "--kind",
                    "user",
                    "--purpose",
                    "p",
                    "--start",
                    WIN[0],
                ],
            ),
        ):
            r = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-c",
                    probe,
                    str(SCRIPT_FILES[tool]),
                    *map(str, args),
                ],
                input=RAW2 + "\n",
                capture_output=True,
                text=True,
                cwd=readonly,
            )
            self.assertEqual(r.stdout.strip().splitlines()[-1], "[]", (tool, r.stdout, r.stderr))
        self.assertTrue((self.root / "ro-report.json").exists())


class SuffixLengthTests(Base):
    """A session-ID suffix is 17 to 64 letters or digits (a live capture shows 26)."""

    def test_redaction_places_accept_a_26_character_suffix(self):
        text = json.dumps({
            "a": {"sessionId": RAW26},
            "streamUrl": "wss://host/v1/data-channel/" + RAW26 + "?role=publish_subscribe",
            "arn": "arn:aws:ssm:test-region:111111111111:session/" + RAW26,
        })
        clean, count = e.redact_text(text)
        self.assertEqual(count, 3)
        self.assertNotIn("alice", clean)
        self.assertEqual(clean.count("<redacted-name>-" + SUFFIX26), 3)
        self.assertEqual(e.scan_text(clean), [])
        self.assertTrue(e.scan_text(text))

    def test_stream_and_arn_bounds_are_17_to_64(self):
        for length, redacted in ((16, False), (17, True), (64, True), (65, False)):
            ident = "alice-" + "a" * length
            for text in (
                json.dumps({"streamUrl": "wss://host/v1/data-channel/" + ident}),
                json.dumps({"arn": "arn:aws:ssm:test-region:111111111111:session/" + ident}),
            ):
                self.assertEqual(e.redact_text(text)[1], 1 if redacted else 0, (length, text[:30]))
                self.assertEqual(bool(e.scan_text(text)), redacted, (length, text[:30]))

    def test_ledger_takes_a_26_character_suffix_and_refuses_16_and_65(self):
        self.log_session(raw=RAW26, end="2000-01-02T01:30:00Z")
        rows = log.read_ledger(self.ledger.read_bytes())
        self.assertEqual([r["id_suffix"] for r in rows], [SUFFIX26])
        self.assertNotIn("alice", self.ledger.read_text())
        self.run_tool(
            "session_log",
            "--ledger",
            self.ledger,
            "--close",
            "--end",
            "2000-01-02T01:40:00Z",
            stdin=RAW26 + "\n",
            code=1,
        )  # already closed
        base = [
            "--ledger",
            self.ledger,
            "--kind",
            "user",
            "--purpose",
            "debugging",
            "--start",
            "2000-01-02T03:00:00Z",
        ]
        for bad in ("alice-" + "b" * 16, "alice-" + "b" * 65):
            out, err = self.run_tool("session_log", *base, stdin=bad + "\n", code=1)
            self.assertNotIn("alice", out + err)
        self.run_tool("session_log", *base, stdin="alice-" + "b" * 64 + "\n")
        self.assertEqual(len(log.read_ledger(self.ledger.read_bytes())), 2)
        for suffix in ("c" * 65, "c" * 16):
            row = {
                "kind": "user",
                "start_utc": "2000-01-02T03:00:00Z",
                "purpose": "p",
                "id_suffix": suffix,
            }
            with self.assertRaises(ValueError):
                log.read_ledger(e.canonical(row) + b"\n")

    def test_a_prefix_with_hyphens_and_digits_splits_at_the_last_hyphen(self):
        ident = "al-1-" + SUFFIX26
        self.log_session(raw=ident, end="2000-01-02T01:30:00Z")
        rows = log.read_ledger(self.ledger.read_bytes())
        self.assertEqual([r["id_suffix"] for r in rows], [SUFFIX26])
        self.assertNotIn("al-1", self.ledger.read_text())
        self.run_tool(
            "session_log",
            "--ledger",
            self.ledger,
            "--kind",
            "user",
            "--purpose",
            "for al-1 today",
            "--start",
            "2000-01-02T03:00:00Z",
            stdin="al-1-" + "d" * 26 + "\n",
            code=1,
        )  # the prefix in the purpose
        clean, count = e.redact_text(json.dumps({"a": {"sessionId": ident}}))
        self.assertEqual(count, 1)
        self.assertNotIn("al-1", clean)
        self.assertIn(SUFFIX26, clean)
        self.assertEqual(sm.SUFFIX.fullmatch(ident)[1], SUFFIX26)

    def test_match_joins_agent_events_to_a_26_character_session(self):
        self.log_session(raw=RAW26, end="2000-01-02T01:30:00Z")
        rows = [
            event(
                "E2",
                "StartSession",
                "2000-01-02T01:05:00+00:00",
                request={"target": INSTANCE},
                response={
                    "sessionId": RAW26,
                    "streamUrl": "wss://h/v1/data-channel/" + RAW26 + "?r=1",
                },
            ),
            event("E5", "CreateDataChannel", "2000-01-02T01:05:01+00:00", session=RAW26),
            event("E6", "OpenDataChannel", "2000-01-02T01:05:02+00:00", session=RAW26),
            event(
                "E7", "OpenDataChannel", "2000-01-02T01:06:00+00:00", session="carol-" + "z" * 26
            ),
        ]
        report = json.loads(self.match([self.capture("cap26", [WIN], rows)], code=1)[0])
        status = {x["event_id"]: (x["status"], x.get("id_suffix")) for x in report["events"]}
        self.assertEqual(status["E2"], ("matched", SUFFIX26))
        # in scope by suffix; CreateDataChannel is not in expected
        self.assertEqual(status["E5"], ("unmatched", SUFFIX26))
        self.assertEqual(status["E6"], ("unmatched", SUFFIX26))
        self.assertNotIn("E7", status)  # another session's suffix: out of scope
        self.assertEqual(report["counts"]["out_of_scope"], 1)
        self.assertNotIn("alice", json.dumps(report))


class ExplainTests(Base):
    def setUp(self):
        super().setUp()
        self.journal = self.env / "journal"
        self.token = self.root / "token"
        self.run_tool("journal_start", "--journal", self.journal, "--environment", "synthetic")
        rows = [
            booking(),
            {
                "format": 1,
                "row": 2,
                "utc": "2000-01-01T00:00:00Z",
                "question_id": "B",
                "question": "Bind?",
                "answer": "yes",
                "scope": "role-binding",
                "role": "owner",
                "binding": "synthetic session",
                "epoch": 1,
            },
        ]
        rows[0]["row"] = 1
        rows[1]["row"] = 2
        self.decisions.write_bytes(decisions_bytes(*rows))
        self.run_tool(
            "takeover",
            "claim",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--token-out",
            self.token,
            "--decision-row",
            2,
            "--actor",
            "owner",
        )
        self.log_session(end="2000-01-02T01:30:00Z")
        self.seal = self.env / "seals" / "session-reports" / "r1"
        self.report = self.root / "report.json"

    def make_report(self, events=None):
        capture_seal = self.capture(
            "cap", [WIN], MatchTests.events(self) if events is None else events
        )
        out, _ = self.match(
            [capture_seal], "--report", self.report, code=0 if events is None else 1
        )
        return json.loads(out)["report_sha256"]

    def seal_report(self, name="r1"):
        dest = self.env / "seals" / "session-reports" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.run_tool("seal_write", "--dest", dest, self.report)
        return name

    def explain(self, sha, seal, ids, code=0, row=1):
        return self.run_tool(
            "journal_append",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--token-file",
            self.token,
            "--kind",
            "explain",
            "--action",
            "explain",
            "--actor",
            "owner",
            "--decision-row",
            row,
            "--spend",
            0,
            "--report-sha256",
            sha,
            "--report-seal",
            seal,
            "--event-ids",
            ids,
            code=code,
        )

    def test_explain_accepted_and_refused(self):
        sha = self.make_report()
        name = self.seal_report()
        self.explain(sha, name, "E1,E2,E3,E9", code=1)  # ids differ from the report's matched set
        self.explain(sha, name, "E1,E2", code=1)
        self.explain("0" * 64, name, "E1,E2,E3", code=1)  # digest not in the seal
        self.explain(sha, "nope", "E1,E2,E3", code=1)
        self.explain(
            sha, name, "E1,E2,E3", code=1, row=2
        )  # not a booking row with expected_events
        self.explain(sha, "../r1", "E1,E2,E3", code=1)
        out, _ = self.explain(sha, name, "E1,E2,E3")
        self.assertTrue(json.loads(out)["ok"])

    def test_explain_needs_a_matching_report_window_and_row(self):
        self.make_report()
        base = json.loads(self.report.read_text())
        for index, change in enumerate((
            {"window": dict(base["window"], end="2999-01-02T06:00:00Z")},
            {"booking_row": 2},
        )):
            other = self.root / f"variant{index}.json"
            other.write_bytes(e.canonical(dict(base, **change)) + b"\n")
            dest = self.env / "seals" / "session-reports" / f"v{index}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            self.run_tool("seal_write", "--dest", dest, other)
            self.explain(e.sha256_hex(other.read_bytes()), f"v{index}", "E1,E2,E3", code=1)

    def test_explain_refused_while_a_before_is_open(self):
        sha = self.make_report()
        name = self.seal_report()
        self.profile.write_text(self.profile.read_text().replace("- cap: 10", "- cap: 0"))
        self.run_tool(
            "decisions_append",
            "--record",
            self.decisions,
            "--journal",
            self.journal,
            "--token-file",
            self.token,
            "--profile",
            self.profile,
            "--question-id",
            "D3",
            "--question",
            "Change " + INSTANCE + " at no cost?",
            "--answer",
            "yes",
            "--scope",
            "iam",
        )
        self.run_tool(
            "journal_append",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--token-file",
            self.token,
            "--kind",
            "adopt",
            "--action",
            "a",
            "--actor",
            "owner",
            "--ids",
            INSTANCE,
            "--decision-row",
            1,
            "--note",
            "existing",
        )
        opened = json.loads(
            self.run_tool(
                "journal_append",
                "--journal",
                self.journal,
                "--profile",
                self.profile,
                "--token-file",
                self.token,
                "--kind",
                "before",
                "--action",
                "m",
                "--actor",
                "owner",
                "--op",
                "modify",
                "--ids",
                INSTANCE,
                "--spend",
                0,
                "--decision-row",
                3,
            )[0]
        )
        self.explain(sha, name, "E1,E2,E3", code=1)
        self.run_tool(
            "journal_append",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--token-file",
            self.token,
            "--kind",
            "after",
            "--action",
            "m",
            "--actor",
            "owner",
            "--ref",
            opened["info"]["seq"],
            "--result",
            "error",
        )
        self.explain(sha, name, "E1,E2,E3")

    def test_explain_is_accepted_under_a_hold_and_changes_no_total(self):
        sha = self.make_report()
        name = self.seal_report()
        self.run_tool(
            "hold_append",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--scope",
            "x",
            "--actor",
            "reviewer",
        )
        before = e.verify_journal(self.journal)
        self.assertEqual(before.info["holds"], ["x"])
        self.explain(sha, name, "E1,E2,E3")
        after = e.verify_journal(self.journal)
        self.assertTrue(after.ok, after.errors)
        for key in ("spend_total", "spend_by_window", "in_doubt", "holds", "adopted_or_created"):
            self.assertEqual(before.info[key], after.info[key], key)

    def test_explain_refused_when_the_report_has_unmatched_events(self):
        extra = event("E6", "StopInstances", "2000-01-02T03:00:00+00:00", resources=[INSTANCE])
        sha = self.make_report(MatchTests.events(self, x=extra))
        name = self.seal_report()
        self.explain(sha, name, "E1,E2,E3", code=1)

    def test_explain_refused_when_booked_late_or_a_before_is_open_or_seal_is_early(self):
        sha = self.make_report()
        name = self.seal_report()
        late = booking(row=1, utc="2000-01-02T00:30:00Z")  # recorded after the window opened
        rows = [late, e.load_json_line(e._lines(self.decisions.read_bytes())[2])]
        self.decisions.write_bytes(decisions_bytes(*rows))
        self.explain(sha, name, "E1,E2,E3", code=1)
        self.decisions.write_bytes(decisions_bytes(booking(), rows[1]))
        self.explain(sha, name, "E1,E2,E3")

    def checked_row(self, sha, name):
        return {
            "decision_row": 1,
            "report_sha256": sha,
            "report_seal": name,
            "event_ids": ["E1", "E2", "E3"],
        }

    def check_direct(self, row, data=b""):
        profile = e.parse_profile(self.profile)
        ea._check_explain(row, types.SimpleNamespace(info={"in_doubt": False}), profile, data)

    def test_explain_refused_for_a_booking_row_without_expected_events(self):
        sha = self.make_report()
        name = self.seal_report()
        plain = booking()
        del plain["expected_events"]
        rows = e._lines(self.decisions.read_bytes())
        self.decisions.write_bytes(decisions_bytes(plain, e.load_json_line(rows[2])))
        self.explain(sha, name, "E1,E2,E3", code=1)
        self.decisions.write_bytes(decisions_bytes(booking(), e.load_json_line(rows[2])))
        self.explain(sha, name, "E1,E2,E3")

    def test_explain_refused_when_a_before_of_the_window_is_not_later_than_the_booking_row(self):
        sha = self.make_report()
        name = self.seal_report()
        row = self.checked_row(sha, name)
        old = b'{"kind": "before", "window": "w", "utc": "1999-12-31T00:00:00Z"}\n'  # written before the booking row
        new = b'{"kind": "before", "window": "w", "utc": "2000-01-03T00:00:00Z"}\n'
        other = b'{"kind": "before", "window": "other", "utc": "1999-12-31T00:00:00Z"}\n'
        with self.assertRaises(ValueError):
            self.check_direct(row, old)
        self.check_direct(row, new)
        self.check_direct(row, other)

    def test_explain_refused_when_the_report_seal_does_not_verify(self):
        sha = self.make_report()
        name = self.seal_report()
        folder = self.env / "seals" / "session-reports" / name
        self.explain(sha, name, "E1,E2,E3", code=0)  # control: the sealed report is accepted
        folder.chmod(0o700)
        (folder / "extra.txt").write_text("x")  # the report and its digest are untouched
        folder.chmod(0o500)
        self.assertFalse(e.verify_seal(folder).ok)
        with self.assertRaises(ValueError):
            self.check_direct(self.checked_row(sha, name))

    def test_explain_refused_when_the_report_has_a_void_event(self):
        extra = event("E5", "DeleteBucket", "2000-01-02T03:00:00+00:00", resources=[INSTANCE])
        sha = self.make_report(MatchTests.events(self, x=extra))
        report = json.loads(self.report.read_text())
        self.assertEqual((report["counts"]["unmatched"], report["counts"]["void"]), (0, 1))
        name = self.seal_report()
        self.explain(sha, name, "E1,E2,E3", code=1)

    def test_the_verifier_checks_explain_fields(self):
        sha = self.make_report()
        name = self.seal_report()
        self.explain(sha, name, "E1,E2,E3")
        data = self.journal.read_bytes()
        lines = e._lines(data)
        row = e.load_json_line(lines[-1])
        for change in (
            {"spend": 1},
            {"window": "w"},
            {"event_ids": []},
            {"report_sha256": "x"},
            {"report_seal": "a/b"},
        ):
            bad = dict(row, **change)
            bad_data = b"".join(lines[:-1]) + e.canonical(bad) + b"\n"
            self.assertFalse(e.verify_journal_bytes(bad_data).ok, change)

    def test_unexplained_events_counts_explained_ids_only(self):
        """An explain line lists the reads it covers apart and never clears a write."""
        sha = self.make_report()
        name = self.seal_report()
        self.explain(sha, name, "E1,E2,E3")
        events = self.root / "events.json"

        def sweep(ident, event_name, read_only, code):
            events.write_text(
                json.dumps({
                    "Events": [
                        {
                            "EventId": ident,
                            "EventName": event_name,
                            "CloudTrailEvent": json.dumps({"readOnly": read_only}),
                        }
                    ]
                })
            )
            out, _ = self.run_tool(
                "unexplained_events",
                "--events",
                events,
                "--journal",
                self.journal,
                "--profile",
                self.profile,
                code=code,
            )
            return json.loads(out)["info"]

        read = {"event_id": "E2", "event_name": "GetParameter"}
        info = sweep("E2", "GetParameter", True, 0)
        self.assertEqual((info["findings"], info["explain_only"]), ([], [read]))
        info = sweep("E99", "GetParameter", True, 1)  # not on the explain line
        self.assertEqual(info["explain_only"], [])
        write = {"event_id": "E2", "event_name": "RunInstances"}
        info = sweep("E2", "RunInstances", False, 1)  # a write needs its own after or resolve
        self.assertEqual((info["findings"], info["explain_only"]), ([write], []))

    def test_an_explain_line_leaves_the_other_journal_tools_alone(self):
        sha = self.make_report()
        name = self.seal_report()
        before = e.verify_journal(self.journal)
        self.explain(sha, name, "E1,E2,E3")
        after = e.verify_journal(self.journal)
        self.assertEqual(before.info["adopted_or_created"], after.info["adopted_or_created"])
        self.assertEqual(before.info["token_sha256"], after.info["token_sha256"])
        self.assertEqual(before.info["epoch"], after.info["epoch"])

    def test_the_other_journal_tools_give_the_same_result_with_an_explain_line(self):
        sha = self.make_report()
        name = self.seal_report()
        plain = self.root / "journal-plain"
        plain.write_bytes(self.journal.read_bytes())
        self.explain(sha, name, "E1,E2,E3")
        with_explain = self.journal.read_bytes()
        without = plain.read_bytes()
        self.assertGreater(len(with_explain), len(without))
        self.assertEqual(inv.replay(with_explain), inv.replay(without))
        report_with, report_without = (
            json.loads(ew.takeover_report(str(x)).to_json()) for x in (self.journal, plain)
        )
        self.assertNotEqual(
            report_with["info"].pop("head"), report_without["info"].pop("head")
        )  # the chain head moves with the new line
        self.assertEqual(report_with, report_without)
        bookings = e.verify_decisions(self.decisions).info["bookings"].values()
        self.assertEqual(
            ew._uncovered_spend(with_explain, list(bookings)),
            ew._uncovered_spend(without, list(bookings)),
        )
        self.assertEqual(
            ew._rotation_blocked(with_explain, str(self.decisions), "synthetic"),
            ew._rotation_blocked(without, str(self.decisions), "synthetic"),
        )
        built = [inv.build([], x, "synthetic", None) for x in (with_explain, without)]
        for doc in built:
            for key in [k for k in doc if "256" in k]:
                doc.pop(key)  # the journal digest moves with the new line
        self.assertEqual(*built)


class WidenedRedactionTests(unittest.TestCase):
    """Labelled session-ID shapes beyond the source's three hide the sign-in name."""

    NAME = "alice.doe-" + SUFFIX

    def test_labelled_shapes_hide_the_name_and_keep_the_suffix(self):
        for text in (
            '"StreamUrl":"wss://host/data-channel/' + self.NAME + '?role=publish"',
            "Starting session with SessionId: " + self.NAME + ".",
            "SessionId=" + self.NAME,
            "aws ssm terminate-session --session-id " + self.NAME,
            "StreamUrl: wss://host/v1/data-channel/" + self.NAME + "?role=publish",
            "wss://host/v1/data-channel/" + self.NAME,
            "wss://host/v1/data-channel/alice%40example.com-" + SUFFIX,
            "|  SessionId |  " + self.NAME + "  |",
            '{"ResourceType":"AWS::SSM::Session","ResourceName":"' + self.NAME + '"}',
            '{"ResourceName":"' + self.NAME + '","ResourceType":"AWS::SSM::Session"}',
        ):
            out, count = e.redact_text(text)
            self.assertEqual(count, 1, text)
            self.assertNotIn("alice", out)
            self.assertIn(SUFFIX, out)
            self.assertTrue(e.scan_text(text), text)

    def test_ec2_ids_beside_the_labels_are_left_alone(self):
        for text in (
            '{"ResourceType":"AWS::EC2::Instance","ResourceName":"' + INSTANCE + '"}',
            "instance " + INSTANCE + " has no session",
        ):
            self.assertEqual(e.redact_text(text), (text, 0))

    def test_the_wider_shapes_take_a_26_character_suffix(self):
        name = "alice.doe-" + SUFFIX26
        for text in (
            '"StreamUrl":"wss://host/data-channel/' + name + '?role=publish"',
            "StreamUrl: wss://host/v1/data-channel/alice%40example.com-" + SUFFIX26,
            "Starting session with SessionId: " + name + ".",
            "|  SessionId |  " + name + "  |",
            "aws ssm terminate-session --session-id " + name,
            '{"ResourceType":"AWS::SSM::Session","ResourceName":"' + name + '"}',
        ):
            out, count = e.redact_text(text)
            self.assertEqual(count, 1, text)
            self.assertNotIn("alice", out)
            self.assertIn(SUFFIX26, out)

    def test_a_kept_prefix_never_keeps_a_session_id(self):
        raw = "ci-window-" + SUFFIX
        for text in (
            '{"sessionId": "' + raw + '"}',
            '"streamUrl":"wss://host/data-channel/' + raw + '?role=publish"',
            "arn:aws:ssm:test-region:111111111111:session/" + raw,
            "SessionId: " + raw,
        ):
            out, count = e.redact_text(text, keep_prefix="ci-")
            self.assertEqual(count, 1, text)
            self.assertNotIn("ci-window", out)


class StreamUrlValueTests(unittest.TestCase):
    """A session ID after `data-channel/` in a `streamUrl` value is redacted whatever the URL
    shape (#1827)."""

    VALUES = (
        "wss://ssmmessages.test-region.amazonaws.com/v1/data-channel/" + RAW + "?role=p",
        "ssmmessages.test-region.amazonaws.com/v1/data-channel/" + RAW,
        "data-channel/" + RAW,
    )

    def test_every_value_shape_is_redacted_and_reported(self):
        for value in self.VALUES:
            for text in (
                json.dumps({"streamUrl": value}),
                json.dumps({"StreamUrl": value}),
                "streamUrl: " + value,
                "StreamUrl: '" + value + "'",
                json.dumps({"CloudTrailEvent": json.dumps({"responseElements": {"streamUrl": value}})}),
                "||  StreamUrl  |  " + value + "  ||",
                "streamUrl:\n" + " " * 70 + value,
                "streamUrl:\n" + " " * 70 + '"' + value + '"',
                "||  StreamUrl" + " " * 70 + "|  " + value + "  ||",
                '"streamUrl" : "' + value + '"',
            ):
                with self.subTest(text=text[:60]):
                    out, count = e.redact_text(text)
                    self.assertEqual(count, 1)
                    self.assertNotIn("alice", out)
                    self.assertIn(SUFFIX, out)
                    self.assertTrue(e.scan_text(text))

    def test_the_reach_from_the_key_is_exact(self):
        """At most STREAM_URL_REACH characters may sit between the key and `data-channel/`."""
        reach = e.STREAM_URL_REACH
        for gap, redacted in ((reach, True), (reach + 1, False)):
            text = "streamUrl:" + " " * (gap - 1) + "data-channel/" + RAW
            with self.subTest(gap=gap):
                self.assertEqual(e.redact_text(text)[1], 1 if redacted else 0)

    def test_another_key_or_free_text_is_left_alone(self):
        for text in (
            json.dumps({"note": "data-channel/" + RAW}),
            "the data-channel/" + RAW + " words",
            "the streamUrl data-channel/" + RAW + " words",
            "the streamUrl; data-channel/" + RAW + " words",
            json.dumps({"streamUrlNote": "data-channel/" + RAW}),
            json.dumps({"upstreamUrl": "data-channel/" + RAW}),
            "myStreamUrl: data-channel/" + RAW,
        ):
            with self.subTest(text=text):
                self.assertEqual(e.redact_text(text), (text, 0))


class DocsTests(unittest.TestCase):
    def test_skill_names_the_tools_and_the_explain_check(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("`session_log`", skill)
        self.assertIn("`session_match`", skill)
        review = (SKILL / "references" / "review.md").read_text(encoding="utf-8")
        self.assertIn("### Explain lines", review)
        self.assertIn("session_match.py", review)
        self.assertIn("data events", review)
        aws = (SKILL / "references" / "aws.md").read_text(encoding="utf-8")
        self.assertIn("15 minutes", aws)
        self.assertEqual(
            sm.SETTLING_SECONDS, 15 * 60
        )  # aws.md names this number; they move together
        formats = (SKILL / "references" / "formats.md").read_text(encoding="utf-8")
        self.assertIn("explain", formats)
