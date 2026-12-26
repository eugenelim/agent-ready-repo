"""Review at scale: several events files or sealed captures in one sweep, the captures' window
coverage, and a linear type-span overlap test. Synthetic only."""

from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import io
import json
import random
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = (
    Path(__file__).resolve().parents[3] / ".apm" / "skills" / "shared-environment" / "scripts"
)
SCRIPT_FILES = {p.stem: p for p in SCRIPTS.glob("*.py")}


def module(name):
    """Load one skill script under a name unique to this suite."""
    spec = importlib.util.spec_from_file_location(
        "shared_environment_review_scale_" + name, SCRIPT_FILES[name]
    )
    result = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = result
    spec.loader.exec_module(result)
    return result


e = module("envlib")
ue = module("unexplained_events")
cap = module("capture")
sm = module("session_match")
WIN = ("2000-01-02T00:00:00Z", "2000-01-02T06:00:00Z")
THIRDS = (
    ("2000-01-02T00:00:00Z", "2000-01-02T01:59:59Z"),
    ("2000-01-02T02:00:00Z", "2000-01-02T03:59:59Z"),
    ("2000-01-02T04:00:00Z", "2000-01-02T06:00:00Z"),
)


def old_overlap(spans, start, end):
    """The linear-scan overlap test the bisect version replaced, kept as an oracle."""
    return any(a < end and start < b for a, b in spans)


class EventsFilesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.journal = self.root / "journal"
        self.journal.write_bytes(b"")
        self.count = 0

    def events_file(self, rows, raw=None):
        self.count += 1
        path = self.root / ("events" + str(self.count))
        path.write_text(raw if raw is not None else json.dumps(rows), encoding="utf-8")
        return str(path)

    def run_main(self, paths, *extra, journal_rows=()):
        """Run main() in-process with the journal check stubbed; return (code, stdout)."""
        self.journal.write_bytes(b"".join(json.dumps(r).encode() + b"\n" for r in journal_rows))
        argv = ["unexplained_events", "--journal", str(self.journal), *extra]
        for path in paths:
            argv += ["--events", path]
        ok = types.SimpleNamespace(ok=True)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(sys, "argv", argv))
            stack.enter_context(mock.patch.object(ue.e, "verify_journal", return_value=ok))
            stack.enter_context(mock.patch.object(ue.e, "verify_journal_bytes", return_value=ok))
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            try:
                code = ue.main()
            except SystemExit as stop:
                code = stop.code
        self.stderr = err.getvalue()
        return code, out.getvalue()

    @staticmethod
    def row(identity, name="CreateThing", **more):
        return {"eventID": identity, "eventName": name, **more}

    def test_several_files_match_one_file(self):
        steps = [
            [self.row("a"), self.row("b", "GetThing")],
            [self.row("c", "GetSecretValue")],
            {"Records": [self.row("d")]},
        ]
        merged = [*steps[0], *steps[1], *steps[2]["Records"]]
        several = self.run_main([self.events_file(s) for s in steps])
        single = self.run_main([self.events_file(merged)])
        self.assertEqual(several, single)
        self.assertEqual(several[0], 1)
        ids = [f["event_id"] for f in json.loads(several[1])["info"]["findings"]]
        self.assertEqual(ids, ["a", "c", "d"])
        reordered = self.run_main([self.events_file(s) for s in reversed(steps)])
        self.assertEqual(
            [f["event_id"] for f in json.loads(reordered[1])["info"]["findings"]],
            ["d", "c", "a"],
        )

    def test_equal_repeats_collapse_for_findings_explain_and_observers(self):
        write = self.row("w")
        read = self.row("r", "GetSecretValue")
        observed = self.row(
            "o",
            "GetThing",
            userIdentity={"arn": "arn:aws:sts::111111111111:assumed-role/obs/s"},
        )
        files = [[write, read, observed], [observed, read, write]]
        for extra, journal_rows in (
            ((), ()),
            (("--observer-tag", "obs"), ()),
            ((), [{"kind": "explain", "event_ids": ["r"]}]),
        ):
            with self.subTest(extra=extra, journal=bool(journal_rows)):
                twice = self.run_main(
                    [self.events_file(f) for f in files], *extra, journal_rows=journal_rows
                )
                once = self.run_main(
                    [self.events_file(files[0])], *extra, journal_rows=journal_rows
                )
                self.assertEqual(twice, once)
        report = json.loads(
            self.run_main([self.events_file(files[0])], "--observer-tag", "obs")[1]
        )
        self.assertEqual(report["info"]["observer_events"], 1)
        explained = json.loads(
            self.run_main(
                [self.events_file(f) for f in files],
                journal_rows=[{"kind": "explain", "event_ids": ["r"]}],
            )[1]
        )
        self.assertEqual([f["event_id"] for f in explained["info"]["explain_only"]], ["r"])

    def test_repeat_id_spellings_collapse(self):
        inner = json.dumps({"eventID": "z", "eventName": "CreateThing"})
        lookup = {"EventId": "z", "EventName": "CreateThing", "CloudTrailEvent": inner}
        for first, second in (
            (lookup, lookup),
            (
                {"eventID": "z", "eventName": "CreateThing"},
                {"eventID": "z", "eventName": "CreateThing"},
            ),
        ):
            code, out = self.run_main([self.events_file([first]), self.events_file([second])])
            self.assertEqual(code, 1)
            self.assertEqual(len(json.loads(out)["info"]["findings"]), 1)
        # an inner-only ID collides with a top-level one
        bare = {"eventName": "CreateThing", "CloudTrailEvent": inner}
        code, out = self.run_main([
            self.events_file([bare]),
            self.events_file([{"eventID": "z", "eventName": "Other"}]),
        ])
        self.assertEqual((code, json.loads(out)["errors"]), (1, ["invalid input"]))

    def test_a_repeat_with_its_keys_in_another_order_collapses(self):
        first = self.events_file(None, raw='[{"eventID":"k","eventName":"CreateThing","n":1}]')
        second = self.events_file(None, raw='[{"n":1,"eventName":"CreateThing","eventID":"k"}]')
        code, out = self.run_main([first, second])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["info"]["findings"], [
            {"event_id": "k", "event_name": "CreateThing"}
        ])

    def test_conflicting_repeat_is_invalid_input(self):
        first = self.events_file([self.row("a")])
        second = self.events_file([self.row("a", "DeleteThing")])
        code, out = self.run_main([first, second])
        self.assertEqual((code, json.loads(out)["errors"]), (1, ["invalid input"]))
        code, out = self.run_main([self.events_file([self.row("a", n=1), self.row("a", n=True)])])
        self.assertEqual((code, json.loads(out)["errors"]), (1, ["invalid input"]))

    def test_oversized_file_refuses_whole_call(self):
        limit = e.MAX_LINE - len(b'{"data":') - 1  # the largest file load_json_line accepts
        good = self.events_file([self.row("a")])
        edge = self.events_file(None, raw="[]" + " " * (limit - 2))
        over = self.events_file(None, raw="[]" + " " * (limit - 1))
        self.assertEqual(self.run_main([good, edge])[0], 1)  # a finding, not a refusal
        self.assertEqual(
            json.loads(self.run_main([good, edge])[1])["errors"], ["unexplained events"]
        )
        for order in ([good, over], [over, good], [good, over, good]):
            code, out = self.run_main(order)
            self.assertEqual((code, json.loads(out)["errors"]), (1, ["invalid input"]))

    def test_argument_cap(self):
        path = self.events_file([self.row("a", "GetThing")])
        code, out = self.run_main([path] * 64)
        self.assertEqual((code, json.loads(out)["ok"]), (0, True))
        code, out = self.run_main([path] * 65)
        self.assertEqual((code, out, json.loads(self.stderr)), (2, "", "invalid usage"))

    def test_single_file_output_is_unchanged(self):
        rows = [self.row("a"), self.row("b", "GetThing"), self.row("c", "GetSecretValue")]
        code, out = self.run_main([self.events_file(rows)])
        self.assertEqual(code, 1)
        self.assertEqual(
            out,
            '{"errors":["unexplained events"],"info":{"explain_only":[],"findings":'
            '[{"event_id":"a","event_name":"CreateThing"},'
            '{"event_id":"c","event_name":"GetSecretValue"}],"observer_events":0},'
            '"ok":false,"warnings":[]}\n',
        )


class TypeSpanOverlapTests(unittest.TestCase):
    def test_matches_linear_scan_oracle(self):
        rng = random.Random(20260101)
        for _ in range(1000):
            spans = []
            for _ in range(rng.randint(1, 8)):
                a = rng.randint(0, 31)
                spans.append((a, rng.randint(a + 1, 32)))
            overlaps = e.span_overlap_test(spans)
            for s in range(32):
                for end in range(s + 1, 33):
                    self.assertEqual(overlaps(s, end), old_overlap(spans, s, end), (spans, s, end))

    def test_empty_and_touching_spans(self):
        self.assertFalse(e.span_overlap_test([])(0, 5))
        overlaps = e.span_overlap_test([(5, 10)])
        self.assertFalse(overlaps(0, 5))  # half-open: touching is not overlapping
        self.assertFalse(overlaps(10, 12))
        self.assertTrue(overlaps(0, 6))
        self.assertTrue(overlaps(9, 12))

    def test_type_and_arn_text_matches_the_baseline_output(self):
        text = (
            "AWS::EC2::Instance arn:aws:iam::111111111111:role/r label::2600:1f18::1 "
            "2600:1f18::Zone fe80::1 arn:aws:sts::111111111111:assumed-role/r/n1,arn:aws:s3:::b "
            "2001:db8::1"
        )
        # Recorded from the linear-scan implementation this one replaced.
        self.assertEqual(
            e.redact_text(text),
            (
                "AWS::EC2::Instance arn:aws:iam::111111111111:role/r label::<redacted-ip> "
                "<redacted-ip>Zone f<redacted-ip> "
                "arn:aws:sts::111111111111:assumed-role/r/<redacted-name>,arn:aws:s3:::b "
                "2<redacted-ip>",
                5,
            ),
        )
        self.assertEqual(e.scan_text(text), [(1, "public-ipv6"), (1, "session-name")])


def best_of_five(call, text):
    best = float("inf")
    for _ in range(5):
        start = time.perf_counter()
        call(text)
        best = min(best, time.perf_counter() - start)
    return best


def session_arns(count):
    return ",".join("arn:aws:sts::111111111111:assumed-role/r/n" + str(i) for i in range(count))


class ScaleTests(unittest.TestCase):
    def ratio(self, call):
        small, large = session_arns(20_000), session_arns(40_000)
        return best_of_five(call, large) / best_of_five(call, small)

    def test_scan_text_is_linear(self):
        self.assertLess(self.ratio(e.scan_text), 3)

    def test_redact_text_is_linear(self):
        self.assertLess(self.ratio(e.redact_text), 3)


def resource_pairs(size):
    """Repeated `ResourceName` / `AWS::` type pairs, about `size` bytes."""
    pair = '{"ResourceType":"AWS::EC2::Instance","ResourceName":"i-0123456789abcdef0"},'
    return "[" + pair * (size // len(pair)) + "]"


class PairsScaleTests(unittest.TestCase):
    def ratio(self, call):
        return best_of_five(call, resource_pairs(2_000_000)) / best_of_five(
            call, resource_pairs(1_000_000)
        )

    def test_scan_text_is_linear_on_pairs(self):
        self.assertLess(self.ratio(e.scan_text), 3)

    def test_redact_text_is_linear_on_pairs(self):
        self.assertLess(self.ratio(e.redact_text), 3)


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


class CaptureCoverageTests(EventsFilesTests):
    """`--capture` with `--start` and `--end`: sealed captures whose steps must cover the window."""

    OBSERVER = "111111111111/observer-role"

    def setUp(self):
        super().setUp()
        self.profile = self.root / "profile.md"
        self.write_profile(self.OBSERVER)
        self.events = [
            self.row("a", "CreateThing", EventTime="2000-01-02T00:30:00Z"),
            self.row("b", "GetThing", EventTime="2000-01-02T02:30:00Z"),
            self.row("c", "GetSecretValue", EventTime="2000-01-02T05:30:00Z"),
        ]
        self.made = 0

    def write_profile(self, observer, environment="synthetic", region="test-region"):
        fields = {
            "environment": environment,
            "provider": "aws",
            "region": region,
            "credential_ref": "fake",
            "expected_identity": "synthetic-account",
            "cap": 10,
            "currency": "USD",
            "cap_window": "booking",
            "seals_dir": self.root / "seals",
            "evidence_dir": self.root / "evidence",
            "observer_identity": observer,
        }
        self.profile.write_text("".join("- {}: {}\n".format(*kv) for kv in fields.items()))

    def capture(self, steps, *, page=False, pad=0, args=None):
        """A sealed observer capture with one lookup-events step per (start, end)."""
        self.made += 1
        name = "c" + str(self.made)
        plan = self.root / (name + "-plan.json")
        plan.write_text(
            json.dumps({
                "format": 1,
                "environment": "synthetic",
                "steps": [
                    {
                        "label": "lookup-" + str(i),
                        "service": "cloudtrail",
                        "verb": "lookup-events",
                        "args": args or ["--start-time", a, "--end-time", b],
                    }
                    for i, (a, b) in enumerate(steps)
                ],
            })
        )
        frozen = self.root / (name + "-frozen.json")
        self.assertTrue(cap.plan_freeze(plan, frozen).ok)

        def executor(argv, env, timeout):
            if "get-caller-identity" in argv:
                arn = "arn:aws:sts::111111111111:assumed-role/observer-role/session"
                return 0, json.dumps({"Arn": arn}).encode(), b"", False
            a, b = argv[argv.index("--start-time") + 1], argv[argv.index("--end-time") + 1]
            body = {"Events": [x for x in self.events if a <= x["EventTime"] <= b]}
            if page:
                body["NextToken"] = "next"
            if pad:
                body["Events"].append(self.row("p", "GetThing", Pad="x" * pad))
            return 0, json.dumps(body).encode(), b"", False

        run = self.root / (name + "-run")
        profile = e.parse_profile(self.profile) | {"observer_credential_ref": "observer"}
        result = cap.run_capture(frozen, profile, run, executor)
        self.assertTrue(result.ok, result.errors)
        seal = self.root / (name + "-seal")
        self.assertTrue(cap.seal_capture(run, seal).ok)
        return str(seal)

    def sweep(self, seals, start=WIN[0], end=WIN[1], *extra, **kw):
        argv = [x for s in seals for x in ("--capture", s)] + ["--profile", str(self.profile)]
        if start is not None:
            argv += ["--start", start]
        if end is not None:
            argv += ["--end", end]
        return self.run_main([], *argv, *extra, **kw)

    def found(self, result):
        """A report, not a refusal: the fixture events give two findings."""
        code, out = result
        self.assertEqual((code, json.loads(out)["errors"]), (1, ["unexplained events"]))

    def refused(self, result):
        code, out = result
        self.assertEqual((code, json.loads(out)["errors"]), (1, ["invalid input"]))

    @staticmethod
    def step_files(seal):
        rows = [json.loads(x) for x in (Path(seal) / "chain.jsonl").read_text().splitlines()]
        return [str(Path(seal) / r["stdout_file"]) for r in rows if r["kind"] == "call"]

    def test_captures_report_as_events_files_over_the_same_steps(self):
        seals = [self.capture(THIRDS[:2]), self.capture(THIRDS[2:])]
        code, out = self.sweep(seals)
        report = json.loads(out)
        digests = report["info"].pop("capture_seals")
        self.assertEqual(
            digests, [e.verify_seal(s).info["seal_sha256"] for s in seals]
        )
        files = self.run_main([f for s in seals for f in self.step_files(s)])
        self.assertEqual((code, report), (files[0], json.loads(files[1])))
        ids = [f["event_id"] for f in report["info"]["findings"]]
        self.assertEqual((code, ids), (1, ["a", "c"]))

    def test_capture_output_with_an_explain_line_and_no_rebuild_is_unchanged(self):
        seals = [self.capture(THIRDS[:2]), self.capture(THIRDS[2:])]
        explain = {"kind": "explain", "event_ids": ["a", "c"], "request_ids": []}
        code, out = self.sweep(seals, journal_rows=[explain])
        report = json.loads(out)
        self.assertEqual(len(report["info"].pop("capture_seals")), 2)  # clock-dependent digests
        self.assertEqual(code, 1)
        self.assertEqual(
            report,
            {
                "errors": ["unexplained events"],
                "info": {
                    "explain_only": [{"event_id": "c", "event_name": "GetSecretValue"}],
                    "findings": [{"event_id": "a", "event_name": "CreateThing"}],
                    "observer_events": 0,
                },
                "ok": False,
                "warnings": [],
            },
        )

    def test_each_missing_step_of_three_is_refused(self):
        seals = [self.capture([third]) for third in THIRDS]
        self.assertEqual(self.sweep(seals)[0], 1)
        for i in range(3):
            with self.subTest(dropped=i):
                self.refused(self.sweep(seals[:i] + seals[i + 1 :]))

    def test_steps_join_one_second_apart_and_not_two(self):
        joined = self.capture([
            ("2000-01-02T00:00:00Z", "2000-01-02T02:59:59Z"),
            ("2000-01-02T03:00:00Z", "2000-01-02T06:00:00Z"),
        ])
        self.found(self.sweep([joined]))
        gap = self.capture([
            ("2000-01-02T00:00:00Z", "2000-01-02T02:59:59Z"),
            ("2000-01-02T03:00:01Z", "2000-01-02T06:00:00Z"),
        ])
        self.refused(self.sweep([gap]))
        late_start = self.capture([("2000-01-02T00:00:01Z", "2000-01-02T06:00:00Z")])
        self.refused(self.sweep([late_start]))

    def test_steps_not_repeated_after_the_settling_delay_are_refused(self):
        now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)  # noqa: UP017
        start, end = stamp(now - dt.timedelta(hours=1)), stamp(now - dt.timedelta(minutes=5))
        early = self.capture([(start, end)])
        self.refused(self.sweep([early], start, end))
        settled_end = stamp(now - dt.timedelta(minutes=16))
        settled = self.capture([(start, settled_end)])
        self.assertEqual(self.sweep([settled], start, settled_end)[0], 0)

    def test_a_step_outside_the_window_is_refused(self):
        outside = self.capture([("2000-01-01T00:00:00Z", "2000-01-01T23:59:59Z")])
        self.refused(self.sweep([self.capture([WIN]), outside]))
        touching = self.capture([("2000-01-01T00:00:00Z", "2000-01-02T00:00:00Z")])
        self.found(self.sweep([self.capture([WIN]), touching]))

    def test_paged_or_filtered_steps_are_refused(self):
        self.refused(self.sweep([self.capture([WIN], page=True)]))
        filtered = [
            "--start-time", WIN[0], "--end-time", WIN[1],
            "--lookup-attributes", "AttributeKey=ReadOnly,AttributeValue=false",
        ]  # fmt: skip
        self.refused(self.sweep([self.capture([WIN], args=filtered)]))

    def test_a_tampered_seal_is_refused(self):
        seal = Path(self.capture([WIN]))
        target = Path(self.step_files(str(seal))[0])
        target.chmod(0o600)
        target.write_text(json.dumps({"Events": []}), encoding="utf-8")
        self.refused(self.sweep([str(seal)]))

    def test_a_capture_must_match_the_profiles_observer_environment_and_region(self):
        seal = self.capture([WIN])
        self.assertEqual(self.sweep([seal])[0], 1)
        for change in (
            {"observer": "111111111111/other-role"},
            {"observer": self.OBSERVER, "environment": "other"},
            {"observer": self.OBSERVER, "region": "other-region"},
        ):
            with self.subTest(change=change):
                self.write_profile(**change)
                self.refused(self.sweep([seal]))

    def test_a_profile_without_an_observer_is_refused(self):
        seal = self.capture([WIN])
        self.profile.write_text("- environment: synthetic\n- region: test-region\n")
        self.refused(self.sweep([seal]))

    def test_a_mismatched_local_profile_is_refused(self):
        seal = self.capture([WIN])
        local = self.root / "local.md"
        local.write_text("- environment: other\n", encoding="utf-8")
        with self.profile.open("a", encoding="utf-8") as stream:
            stream.write("- local_profile: " + str(local) + "\n")
        with mock.patch("pathlib.Path.home", return_value=self.root):
            self.assertTrue(e.parse_profile(self.profile)["local_profile_mismatch"])
            self.refused(self.sweep([seal]))

    def test_a_chain_that_does_not_end_valid_is_refused(self):
        seal = self.capture([WIN])
        verify = sys.modules["session_match"].capture_verify.verify_capture

        def ended_invalid(*args, **kwargs):
            checked = verify(*args, **kwargs)
            checked.info["end"] = dict(checked.info["end"], status="invalid")
            return checked

        with mock.patch.object(
            sys.modules["session_match"].capture_verify, "verify_capture", ended_invalid
        ):
            self.refused(self.sweep([seal]))
        self.assertEqual(self.sweep([seal])[0], 1)

    def test_a_withheld_field_the_sweep_classifies_on_is_refused(self):
        for field in ("eventName", "eventSource", "eventID"):
            with self.subTest(field=field):
                self.events = [self.row("a", "GetThing", EventTime="2000-01-02T00:30:00Z")]
                self.events[0][field] = "<withheld>"
                self.refused(self.sweep([self.capture([WIN])]))
        # lookup-events carries the request ID inside CloudTrailEvent
        inner = json.dumps({"eventID": "a", "requestID": "<withheld>"})
        self.events = [
            self.row("a", "GetThing", EventTime="2000-01-02T00:30:00Z", CloudTrailEvent=inner)
        ]
        self.refused(self.sweep([self.capture([WIN])]))

    def test_a_step_output_over_one_mebibyte_is_read_by_both_tools(self):
        seal = self.capture([WIN], pad=e.MAX_LINE)
        self.assertGreater(Path(self.step_files(seal)[0]).stat().st_size, e.MAX_LINE)
        self.assertEqual(self.sweep([seal])[0], 1)
        steps = sm.lookup_steps(seal, e.parse_profile(self.profile))[2]
        self.assertEqual(len(steps[0][3]), 4)

    def test_a_stored_output_is_read_up_to_twice_the_capture_limit(self):
        """Withholding markers can make a stored output longer than the stdout it replaced."""
        self.assertEqual(e.CAPTURE_FILE_LIMIT, 2 * e.CAPTURE_STDOUT_LIMIT)
        seal = self.capture([WIN], pad=1000)
        size = Path(self.step_files(seal)[0]).stat().st_size
        live = sm.e
        with mock.patch.object(live, "CAPTURE_STDOUT_LIMIT", size - 1), mock.patch.object(
            live, "CAPTURE_FILE_LIMIT", size
        ):
            steps = sm.lookup_steps(seal, e.parse_profile(self.profile))[2]
            self.assertEqual(len(steps[0][3]), 4)
        with mock.patch.object(live, "CAPTURE_FILE_LIMIT", size - 1), self.assertRaises(
            ValueError
        ):
            sm.lookup_steps(seal, e.parse_profile(self.profile))

    def test_usage(self):
        seal = self.capture([WIN])
        events = self.events_file([self.row("a")])
        profile = ["--profile", str(self.profile)]
        window = ["--start", WIN[0], "--end", WIN[1]]
        for argv in (
            ["--capture", seal, *profile],
            ["--capture", seal, *profile, "--start", WIN[0]],
            ["--capture", seal, *profile, "--end", WIN[1]],
            ["--capture", seal, *window],
            ["--events", events, *window],
            ["--events", events, "--start", WIN[0]],
            ["--capture", seal, "--events", events, *profile, *window],
            [x for _ in range(65) for x in ("--capture", seal)] + profile + window,
            [],
        ):
            with self.subTest(argv=argv[:6]):
                code, out = self.run_main([], *argv)
                self.assertEqual((code, out, json.loads(self.stderr)), (2, "", "invalid usage"))
        code, _ = self.run_main([], *[x for _ in range(64) for x in ("--capture", seal)], *profile, *window)
        self.assertEqual(code, 1)


class WindowBoundaryTests(unittest.TestCase):
    """`capture_events` at the exact edges of AC17–AC19, with the capture reader stubbed."""

    START, END = "2000-01-02T00:00:00Z", "2000-01-02T06:00:00Z"

    def events(self, *steps):
        """Run `capture_events` over steps of (start, end, began-offset-seconds-after-end)."""
        sm_live = sys.modules["session_match"]
        end = sm_live._time(self.END)
        made = [
            (
                sm_live._time(a),
                sm_live._time(b),
                end + dt.timedelta(seconds=late),
                [{"eventID": "x"}],
            )
            for a, b, late in steps
        ]
        sealed = types.SimpleNamespace(info={"seal_sha256": "0" * 64})
        with mock.patch.object(sm_live, "lookup_steps", return_value=(sealed, None, made)):
            return ue.capture_events(["c"], self.START, self.END, {})

    def test_a_repeat_begun_exactly_at_the_settling_delay_counts(self):
        settle = 15 * 60
        self.assertEqual(len(self.events((self.START, self.END, settle))[0]), 1)
        with self.assertRaises(ValueError):
            self.events((self.START, self.END, settle - 1))

    def test_a_step_touching_either_edge_is_inside_and_one_beyond_is_outside(self):
        whole = (self.START, self.END, 3600)
        for edge in (
            ("2000-01-01T00:00:00Z", self.START, 3600),
            (self.END, "2000-01-03T00:00:00Z", 3600),
        ):
            self.assertEqual(len(self.events(whole, edge)[0]), 2)
        for beyond in (
            ("2000-01-01T00:00:00Z", "2000-01-01T23:59:59Z", 3600),
            ("2000-01-02T06:00:01Z", "2000-01-03T00:00:00Z", 3600),
        ):
            with self.assertRaises(ValueError):
                self.events(whole, beyond)


class ReviewStepTextTests(unittest.TestCase):
    def test_the_review_step_passes_the_captures_and_the_window(self) -> None:
        """The reviewer is told to pass the sealed captures and the window."""
        text = " ".join(
            (
                Path(__file__).resolve().parents[3]
                / ".apm/skills/shared-environment/references/review.md"
            )
            .read_text(encoding="utf-8")
            .split()
        )
        self.assertIn(
            "with each sealed capture of the run's `lookup-events` steps passed as its own "
            "`--capture` and the run's window as `--start` and `--end`",
            text,
        )
