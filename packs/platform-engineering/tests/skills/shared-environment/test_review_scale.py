"""Review at scale: several events files in one sweep, and a linear type-span overlap test.
Synthetic only."""

from __future__ import annotations

import contextlib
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


if __name__ == "__main__":
    unittest.main()


class ReviewStepTextTests(unittest.TestCase):
    def test_the_review_step_passes_each_step_file_with_its_own_events(self) -> None:
        """The reviewer is told to pass each step's events file separately."""
        text = (
            Path(__file__).resolve().parents[4]
            / "platform-engineering/.apm/skills/shared-environment/references/review.md"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "each `lookup-events` step's file from the capture's `out/` folder passed as its own "
            "`--events`",
            text,
        )
