"""Per-read field withholding in `capture.py run`, the chain, and `capture_verify.py --profile`."""

import contextlib
import functools
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import test_capture
from test_capture import c, v
from test_capture_hardening import KEYID, MIXED, distinct, leak_runs, leaks_in_run_folder

e = c.e
MARKER = "<withheld>"
READ = "ec2 describe-instances"
DESC = "Reservations[].Instances[].Description"
TAGS = "Reservations[].Instances[].Tags"
SECRET_A = distinct(MIXED, 30, 21)
SECRET_B = distinct(MIXED, 30, 22)


def instances(*descriptions, tags=None):
    """A describe-instances body: one instance per description, each with the same tag list."""
    return {
        "Reservations": [
            {
                "Instances": [
                    {"InstanceId": "i-" + str(n), "Description": d, "Tags": tags or []}
                    for n, d in enumerate(descriptions)
                ]
            }
        ]
    }


def body(doc) -> bytes:
    return (json.dumps(doc, indent=4) + "\n").encode()


class Fixture(unittest.TestCase):
    """The capture fixture as a helper, not a base class: a base would rerun its tests here."""

    def setUp(self):
        self.fx = test_capture.CaptureTests("test_policy")
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.root
        self.count = 0
        self.plan_path = None

    def profile(self, withhold):
        return dict(self.fx.profile, withhold=withhold)

    def executor(self, stdout, code=0, stderr=b""):
        """Answer each read with `stdout`, or with each of a list of outputs in turn."""
        queue = list(stdout) if isinstance(stdout, list) else None

        def run(argv, env, timeout):
            if "get-caller-identity" in argv:
                return self.fx.executor(argv, env, timeout)
            self.fx.calls.append((argv, env, timeout))
            return code, queue.pop(0) if queue is not None else stdout, stderr, False

        return run

    def reads(self):
        """The describe-instances calls the executor saw."""
        return [a for a, _, _ in self.fx.calls if "describe-instances" in a]

    def freeze(self):
        """Freeze the current plan to a fresh file, so one test can run several captures."""
        self.count += 1
        source = self.root / ("source" + str(self.count) + ".json")
        source.write_text(json.dumps(self.fx.plan))
        out = self.root / ("frozen" + str(self.count) + ".json")
        self.assertTrue(c.plan_freeze(source, out).ok)
        return out

    def go(self, stdout, paths=(DESC,), code=0, steps=None, profile=None):
        """Capture with `paths` of describe-instances withheld; return (plan, run, result)."""
        if steps is not None:
            self.fx.plan["steps"] = steps
        plan = self.freeze()
        run = self.root / ("run" + str(self.count))
        profile = profile or self.profile({READ: list(paths)})
        result = c.run_capture(plan, profile, run, self.executor(stdout, code))
        self.plan_path = plan
        return plan, run, result

    def rows(self, run):
        return [json.loads(x) for x in (run / "chain.jsonl").read_text().splitlines()]


def out_of(run: Path, row) -> Path:
    return run / "out" / row["stdout_file"]


class StepRefusalTests(Fixture):
    def two_steps(self, args):
        first = dict(self.fx.step, args=args)
        return [first, dict(self.fx.step, label="second")]

    def test_a_query_or_any_prefix_of_it_is_refused_before_any_call_and_stops_the_run(self):
        for args in (
            ["--query", "Reservations"],
            ["--query=Reservations"],
            ["--q", "x"],
            ["--q=x"],
            ["--qu", "x"],
            ["--quer=x"],
        ):
            self.fx.calls.clear()
            _, run, result = self.go(
                body(instances("x")), steps=self.two_steps(args), profile=None
            )
            rows = self.rows(run)
            self.assertFalse(result.ok, args)
            self.assertEqual(
                [x["reason"] for x in rows if x["kind"] == "refused"],
                ["query-with-withholding"],
                args,
            )
            # no call for the refused step and none after it
            self.assertEqual(self.reads(), [], args)
            self.assertFalse([x for x in rows if x["kind"] == "call"], args)
            self.assertEqual(list((run / "out").iterdir()), [], args)
            self.assertEqual(rows[-1]["status"], "invalid", args)

    def test_a_flag_that_is_not_a_prefix_of_query_runs(self):
        for args in (["--page-size", "5"], ["--qx", "1"], ["--max-items=5"]):
            self.fx.calls.clear()
            _, run, result = self.go(body(instances("x")), steps=self.two_steps(args))
            self.assertTrue(result.ok, (args, result.errors))
            self.assertEqual(len(self.reads()), 2, args)

    def test_a_query_runs_for_a_read_with_no_withheld_paths_and_its_output_may_be_text(self):
        # the paths belong to another read; this one is captured as in 1.3.x
        self.fx.plan["steps"] = [dict(self.fx.step, args=["--query", "Reservations[].Name"])]
        profile = self.profile({"iam get-role": ["Role.Description"]})
        _, run, result = self.go(b"plain text, not JSON\n", steps=None, profile=profile)
        self.assertTrue(result.ok, result.errors)
        call = next(x for x in self.rows(run) if x["kind"] == "call")
        self.assertNotIn("withheld", call)
        self.assertEqual(out_of(run, call).read_bytes(), b"plain text, not JSON\n")

    def test_the_check_applies_only_to_the_read_that_has_paths(self):
        steps = [
            dict(self.fx.step, label="other", verb="describe-vpcs", args=["--query", "Vpcs"]),
            dict(self.fx.step, label="mine"),
        ]
        _, run, result = self.go(body(instances("x")), steps=steps)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(len([x for x in self.rows(run) if x["kind"] == "call"]), 2)


class UnwithholdableTests(Fixture):
    def second(self):
        return [self.fx.step, dict(self.fx.step, label="second")]

    def test_output_that_is_not_json_is_refused_leaves_no_file_and_stops_the_run(self):
        for code in (0, 255):
            self.fx.calls.clear()
            _, run, result = self.go(
                b"Error: " + SECRET_A.encode(), code=code, steps=self.second()
            )
            rows = self.rows(run)
            self.assertFalse(result.ok, code)
            self.assertEqual(
                [x["reason"] for x in rows if x["kind"] == "refused"],
                ["unwithholdable-output"],
                code,
            )
            self.assertEqual(list((run / "out").iterdir()), [], code)  # no file at all
            self.assertFalse([x for x in rows if x["kind"] == "call"], code)
            self.assertEqual(len(self.reads()), 1, code)  # the second step never ran
            self.assertEqual(rows[-1]["status"], "invalid", code)

    def test_a_path_that_cannot_be_followed_is_refused(self):
        _, run, result = self.go(body({"Reservations": "x"}))
        self.assertFalse(result.ok)
        self.assertIn("unwithholdable-output", (run / "chain.jsonl").read_text())

    def test_a_duplicate_key_in_the_output_is_refused(self):
        _, run, result = self.go(
            b'{"Reservations":[],"Reservations":[{"Instances":[{"Description":"x"}]}]}'
        )
        self.assertFalse(result.ok)
        self.assertIn("unwithholdable-output", (run / "chain.jsonl").read_text())

    def test_non_utf8_output_keeps_its_own_reason(self):
        _, run, result = self.go(b"\xff\xfe" + KEYID.encode())
        self.assertFalse(result.ok)
        reasons = [x["reason"] for x in self.rows(run) if x["kind"] == "refused"]
        self.assertEqual(reasons, ["unredactable-output"])
        self.assertEqual(list((run / "out").iterdir()), [])

    def test_empty_output_is_written_as_it_was_with_every_path_at_zero(self):
        for code in (0, 1):
            _, run, result = self.go(b"", paths=(DESC, TAGS), code=code)
            calls = [x for x in self.rows(run) if x["kind"] == "call"]
            self.assertEqual(len(calls), 1, code)
            self.assertEqual(out_of(run, calls[0]).read_bytes(), b"", code)
            self.assertEqual(
                calls[0]["withheld"],
                [{"path": DESC, "count": 0}, {"path": TAGS, "count": 0}],
                code,
            )
            self.assertEqual(result.ok, code == 0)

    def test_a_failed_call_with_json_output_is_withheld_like_a_successful_one(self):
        _, run, result = self.go(body(instances(SECRET_A)), code=254)
        self.assertFalse(result.ok)  # the exit code still invalidates the run
        call = next(x for x in self.rows(run) if x["kind"] == "call")
        text = out_of(run, call).read_text()
        self.assertNotIn(SECRET_A, text)
        self.assertEqual(
            json.loads(text)["Reservations"][0]["Instances"][0]["Description"], MARKER
        )
        self.assertEqual(call["withheld"], [{"path": DESC, "count": 1}])


class WrittenOutputTests(Fixture):
    def test_the_marker_replaces_the_value_and_the_digest_and_size_are_of_what_was_written(self):
        _, run, result = self.go(body(instances(SECRET_A, SECRET_B)))
        self.assertTrue(result.ok, result.errors)
        call = next(x for x in self.rows(run) if x["kind"] == "call")
        raw = out_of(run, call).read_bytes()
        self.assertEqual(call["stdout_sha256"], e.sha256_hex(raw))
        self.assertEqual(call["bytes"], len(raw))
        doc = json.loads(raw)
        self.assertEqual(
            [i["Description"] for i in doc["Reservations"][0]["Instances"]], [MARKER, MARKER]
        )
        self.assertEqual(call["withheld"], [{"path": DESC, "count": 2}])

    def test_a_call_with_every_path_at_zero_is_written_as_in_the_unwithheld_run(self):
        stdout = body(instances(None, None))
        _, run, _ = self.go(stdout)
        plain = self.go(stdout, profile=dict(self.fx.profile))[1]
        a = next(x for x in self.rows(run) if x["kind"] == "call")
        b = next(x for x in self.rows(plain) if x["kind"] == "call")
        self.assertEqual(out_of(run, a).read_bytes(), out_of(plain, b).read_bytes())
        self.assertEqual(a["withheld"], [{"path": DESC, "count": 0}])

    def test_a_withheld_credential_is_the_marker_alone_and_is_not_counted_as_redacted(self):
        stdout = body(instances(KEYID, tags=[{"Key": "k", "Value": "v"}]))
        _, run, result = self.go(stdout)
        self.assertTrue(result.ok, result.errors)
        call = next(x for x in self.rows(run) if x["kind"] == "call")
        text = out_of(run, call).read_text()
        self.assertNotIn("<redacted", text)
        self.assertNotIn(KEYID[4:], text)
        self.assertEqual(call["redactions"], 0)

    def test_values_outside_the_paths_are_still_redacted(self):
        stdout = body(instances(SECRET_A, tags=[{"Key": "k", "Value": KEYID}]))
        _, run, _ = self.go(stdout)
        call = next(x for x in self.rows(run) if x["kind"] == "call")
        self.assertGreaterEqual(call["redactions"], 1)
        self.assertNotIn(KEYID[4:], out_of(run, call).read_text())

    def test_a_private_key_inside_a_withheld_value_does_not_stop_the_run(self):
        stdout = body(instances("-----BEGIN " + "PRIVATE KEY-----"))
        _, run, result = self.go(stdout)
        self.assertTrue(result.ok, result.errors)
        # outside a withheld path it still refuses
        _, run2, result2 = self.go(stdout, paths=("Reservations[].Nothing",))
        self.assertFalse(result2.ok)
        self.assertIn("unredactable-output", (run2 / "chain.jsonl").read_text())


class ChainFieldTests(Fixture):
    def test_call_rows_carry_withheld_sorted_by_path_and_only_for_a_read_with_paths(self):
        steps = [self.fx.step, dict(self.fx.step, label="vpcs", verb="describe-vpcs")]
        tags = [{"Key": "k", "Value": "v"}]
        _, run, _ = self.go(body(instances("x", tags=tags)), paths=(TAGS, DESC), steps=steps)
        calls = [x for x in self.rows(run) if x["kind"] == "call"]
        self.assertEqual(
            calls[0]["withheld"], [{"path": DESC, "count": 1}, {"path": TAGS, "count": 1}]
        )
        self.assertNotIn("withheld", calls[1])

    def test_begin_carries_the_digest_of_the_setting_only_when_one_is_set(self):
        profile = self.profile({READ: [DESC], "iam get-role": ["Role.X"]})
        _, run, _ = self.go(body(instances("x")), profile=profile)
        begin = self.rows(run)[0]
        self.assertEqual(begin["withhold_sha256"], e.sha256_hex(e.canonical(profile["withhold"])))
        _, plain, _ = self.go(body(instances("x")), profile=dict(self.fx.profile))
        self.assertNotIn("withhold_sha256", self.rows(plain)[0])
        _, empty, _ = self.go(body(instances("x")), profile=self.profile({}))
        self.assertNotIn("withhold_sha256", self.rows(empty)[0])
        for rows in (self.rows(plain), self.rows(empty)):
            self.assertFalse(any("withheld" in x for x in rows))


class LeakTests(Fixture):
    """No 4-character run of a withheld value reaches any file, message or stream."""

    def runs(self):
        runs = leak_runs(SECRET_A, SECRET_B)
        # the fixture must be sound: a run that the same capture writes without the values is no
        # proof of withholding
        _, control, _ = self.go(body(instances(MARKER, MARKER)))
        self.assertEqual(leaks_in_run_folder(control, runs), {})
        return runs

    def test_no_run_of_a_withheld_value_reaches_the_run_folder_the_seal_or_the_result(self):
        runs = self.runs()
        _, run, result = self.go(body(instances(SECRET_A, SECRET_B)))
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(leaks_in_run_folder(run, runs), {})
        sealed = c.seal_capture(run, self.root / "seal")
        self.assertTrue(sealed.ok, sealed.errors)
        self.assertEqual(leaks_in_run_folder(self.root / "seal", runs), {})
        self.assertTrue((self.root / "seal" / "SEAL.json").is_file())
        for report in (result, sealed):
            text = report.to_json()
            self.assertFalse([x for x in runs if x in text])

    def test_a_refused_call_leaks_no_run_either(self):
        runs = self.runs()
        for stdout in (
            SECRET_A.encode() + b" " + SECRET_B.encode(),
            b'{"Reservations":"' + SECRET_A.encode() + b'"}',
        ):
            _, run, result = self.go(stdout)
            self.assertFalse(result.ok)
            self.assertEqual(leaks_in_run_folder(run, runs), {})
            text = result.to_json()
            self.assertFalse([x for x in runs if x in text])

    def test_the_command_line_tools_print_no_run_of_a_withheld_value(self):
        runs = self.runs()
        profile = self.root / "profile"
        profile.write_text(
            "- environment: test\n- region: us-east-1\n"
            "- observer_identity: 111111111111/observer-role\n"
            "- observer_credential_ref: observer\n- expected_identity: 111111111111/owner-role\n"
            "- withhold_field: " + READ + " " + DESC + "\n"
        )
        plan = self.freeze()
        run = self.root / "cli-run"
        fake = functools.partial(
            c.run_capture, executor=self.executor(body(instances(SECRET_A, SECRET_B)))
        )

        def call(main, *argv):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.ExitStack() as stack:
                stack.enter_context(patch.object(sys, "argv", ["x", *argv]))
                stack.enter_context(patch.object(c.shutil, "which", return_value="/usr/bin/aws"))
                stack.enter_context(patch.object(c, "run_capture", fake))
                stack.enter_context(contextlib.redirect_stdout(out))
                stack.enter_context(contextlib.redirect_stderr(err))
                code = main()
            return code, out.getvalue() + err.getvalue()

        streams = []
        code, text = call(
            c.main, "run", "--plan", str(plan), "--profile", str(profile), "--run-dir", str(run)
        )
        self.assertEqual(code, 0, text)
        streams.append(text)
        code, text = call(c.main, "seal", "--run-dir", str(run), "--dest", str(self.root / "s"))
        self.assertEqual(code, 0, text)
        streams.append(text)
        code, text = call(
            v.main, "--run-dir", str(run), "--plan", str(plan), "--profile", str(profile)
        )
        self.assertEqual(code, 0, text)
        streams.append(text)
        self.assertEqual(leaks_in_run_folder(run, runs), {})
        self.assertEqual(leaks_in_run_folder(self.root / "s", runs), {})
        for text in streams:
            self.assertFalse([x for x in runs if x in text])


class VerifierBase(Fixture):
    """A real withheld run, rechained after each tamper so only the rule under test fails."""

    TAG_LIST = [{"Key": "a", "Value": "one"}, {"Key": "b", "Value": "two"}]

    def make(self, doc=None, paths=(DESC, TAGS), stdout=None):
        doc = doc or instances(SECRET_A, SECRET_B, tags=self.TAG_LIST)
        _, run, result = self.go(stdout if stdout is not None else body(doc), paths=paths)
        self.assertTrue(result.ok, result.errors)
        self.paths = list(paths)
        self.run = run
        return run

    def profile_file(self, *paths, name="profile", read=READ):
        lines = "".join("- withhold_field: " + read + " " + p + "\n" for p in paths)
        path = self.root / name
        path.write_text("- environment: test\n" + lines)
        return path

    def check(self, *paths, run=None, profile=None):
        profile = profile or self.profile_file(*(paths or self.paths))
        return v.verify_capture(run or self.run, self.plan_path, profile=profile)

    def tamper(self, rows_edit=None, outputs=None, run=None):
        run = run or self.run
        chain = run / "chain.jsonl"
        rows = [json.loads(x) for x in chain.read_text().splitlines()]
        for name, data in (outputs or {}).items():
            (run / "out" / name).chmod(0o600)
            (run / "out" / name).write_bytes(data)
            for row in rows:
                if row.get("stdout_file") == name:
                    row["stdout_sha256"], row["bytes"] = e.sha256_hex(data), len(data)
        if rows_edit:
            rows_edit(rows)
        prev, lines = "0" * 64, []
        for seq, row in enumerate(rows, 1):
            row["seq"], row["prev"] = seq, prev
            line = e.canonical(row) + b"\n"
            prev = e.sha256_hex(line)
            lines.append(line)
        chain.chmod(0o600)
        chain.write_bytes(b"".join(lines))

    def call_row(self, rows):
        return next(x for x in rows if x["kind"] == "call")

    def output(self):
        return json.loads(out_of(self.run, self.call_row(self.rows(self.run))).read_text())


class SingleObjectListTests(VerifierBase):
    def test_a_single_object_at_a_list_step_is_withheld_and_verifies(self):
        instance = {"InstanceId": "i-0", "State": {"Name": "running"}, "Description": SECRET_A}
        doc = {"Reservations": [{"Instances": instance}]}
        run = self.make(doc=doc, paths=(DESC,))
        row = self.call_row(self.rows(run))
        self.assertEqual(row["withheld"], [{"path": DESC, "count": 1}])
        self.assertEqual(self.output()["Reservations"][0]["Instances"]["Description"], MARKER)
        checked = self.check()
        self.assertTrue(checked.ok, checked.errors)
        self.assertEqual(checked.warnings, [])

    def test_a_flat_object_holding_the_key_refuses_the_run(self):
        doc = {"Reservations": [{"Instances": {"InstanceId": "i-0", "Description": SECRET_A}}]}
        _, run, result = self.go(body(doc), paths=(DESC,))
        self.assertFalse(result.ok)
        self.assertIn("unwithholdable-output", [r.get("reason") for r in self.rows(run)])
        self.assertNotIn(SECRET_A, "".join(p.read_text() for p in run.rglob("*") if p.is_file()))


class VerifierTests(VerifierBase):
    def test_an_untouched_run_verifies_with_and_without_the_profile(self):
        self.make()
        checked = self.check()
        self.assertTrue(checked.ok, checked.errors)
        self.assertEqual(checked.warnings, [])
        self.assertTrue(v.verify_capture(self.run, self.plan_path).ok)

    def test_a_digest_that_differs_from_the_profiles_setting_is_refused(self):
        self.make()
        self.tamper(lambda rows: rows[0].update(withhold_sha256="0" * 64))
        self.assertFalse(self.check().ok)

    def test_a_digest_absent_while_the_profile_sets_a_field_is_refused(self):
        self.make()
        self.tamper(lambda rows: rows[0].pop("withhold_sha256"))
        self.assertFalse(self.check().ok)

    def test_a_digest_present_while_the_profile_sets_none_is_refused(self):
        self.make()
        # the rows no longer carry withheld, so only the digest is left to refuse
        self.tamper(lambda rows: self.call_row(rows).pop("withheld"))
        none = self.profile_file(name="none")
        self.assertFalse(v.verify_capture(self.run, self.plan_path, profile=none).ok)

    def test_a_run_and_a_profile_that_both_set_nothing_agree(self):
        _, run, _ = self.go(body(instances("x")), profile=dict(self.fx.profile))
        none = self.profile_file(name="none")
        checked = v.verify_capture(run, self.plan_path, profile=none)
        self.assertTrue(checked.ok, checked.errors)

    def test_a_row_whose_paths_differ_from_the_profile_is_refused(self):
        self.make()
        self.tamper(lambda rows: self.call_row(rows).update(withheld=[{"path": DESC, "count": 2}]))
        self.assertFalse(self.check().ok)

    def test_a_row_naming_another_path_is_refused(self):
        self.make()

        def rename(rows):
            self.call_row(rows)["withheld"][0]["path"] = "Reservations[].Other"

        self.tamper(rename)
        self.assertFalse(self.check().ok)

    def test_a_row_without_withheld_for_a_read_with_paths_is_refused(self):
        self.make()
        self.tamper(lambda rows: self.call_row(rows).pop("withheld"))
        self.assertFalse(self.check().ok)

    def test_a_row_carrying_withheld_for_a_read_with_no_paths_is_refused(self):
        steps = [self.fx.step, dict(self.fx.step, label="vpcs", verb="describe-vpcs")]
        self.go(body(instances("x")), steps=steps)
        self.run = self.root / ("run" + str(self.count))
        self.paths = [DESC]
        self.assertTrue(self.check().ok)
        extra = [{"path": "Vpcs[].Description", "count": 0}]
        self.tamper(
            lambda rows: [x for x in rows if x["kind"] == "call"][1].update(withheld=extra)
        )
        self.assertFalse(self.check().ok)
        # an empty list is still a `withheld` field the read should not carry
        self.tamper(lambda rows: [x for x in rows if x["kind"] == "call"][1].update(withheld=[]))
        self.assertFalse(self.check().ok)

    def test_a_raw_tag_value_is_refused_where_the_row_counts_zero(self):
        self.make(instances(None, tags=[]), paths=(DESC, TAGS))
        doc = self.output()
        doc["Reservations"][0]["Instances"][0]["Tags"] = [{"Key": "a", "Value": "raw"}]
        self.tamper(outputs={self.call_row(self.rows(self.run))["stdout_file"]: body(doc)})
        self.assertFalse(self.check().ok)

    def test_a_scalar_that_is_not_the_marker_is_refused_where_the_row_counts_zero(self):
        self.make(instances(None), paths=(DESC,))
        doc = self.output()
        doc["Reservations"][0]["Instances"][0]["Description"] = "raw"
        self.tamper(outputs={self.call_row(self.rows(self.run))["stdout_file"]: body(doc)})
        self.assertFalse(self.check().ok)

    def test_a_tag_list_with_one_raw_value_among_markers_is_refused(self):
        self.make(instances(None, tags=self.TAG_LIST), paths=(TAGS,))
        doc = self.output()
        doc["Reservations"][0]["Instances"][0]["Tags"][1]["Value"] = "raw"
        self.tamper(outputs={self.call_row(self.rows(self.run))["stdout_file"]: body(doc)})
        self.assertFalse(self.check().ok)

    def test_null_a_marker_a_tag_list_of_markers_and_an_empty_list_are_accepted(self):
        self.make(instances(None, SECRET_A, tags=self.TAG_LIST))
        checked = self.check()
        self.assertTrue(checked.ok, checked.errors)
        self.make(instances(None, tags=[]))
        self.assertTrue(self.check().ok)
        self.make({"Reservations": [{"Instances": [{"Description": None}]}]})
        self.assertTrue(self.check().ok)

    def test_a_count_that_differs_from_the_markers_found_is_refused(self):
        for delta in (1, -1):
            self.make()

            def change(rows, delta=delta):
                self.call_row(rows)["withheld"][0]["count"] += delta

            self.tamper(change)
            self.assertFalse(self.check().ok, delta)

    def test_a_marker_the_row_does_not_count_is_refused(self):
        self.make(instances(SECRET_A), paths=(DESC,))
        self.tamper(lambda rows: self.call_row(rows)["withheld"][0].update(count=0))
        self.assertFalse(self.check().ok)

    def test_a_path_that_matched_nothing_in_a_called_read_is_a_warning(self):
        self.make(instances(SECRET_A), paths=(DESC, TAGS))
        checked = self.check()
        self.assertTrue(checked.ok, checked.errors)
        self.assertEqual(len(checked.warnings), 1)
        self.assertIn(TAGS, checked.warnings[0])
        self.assertNotIn(DESC, checked.warnings[0])

    def test_a_path_matched_in_any_call_of_the_run_is_no_warning(self):
        steps = [self.fx.step, dict(self.fx.step, label="again")]
        outputs = [body(instances(SECRET_A)), body(instances(None))]  # counts 1, then 0
        self.go(outputs, steps=steps)
        self.run, self.paths = self.root / ("run" + str(self.count)), [DESC]
        checked = self.check()
        self.assertTrue(checked.ok, checked.errors)
        self.assertEqual(checked.warnings, [])

    def test_a_listed_read_the_run_never_called_gives_no_warning(self):
        both = {READ: [DESC], "iam get-role": ["Role.Description"]}
        _, run, _ = self.go(body(instances(SECRET_A)), profile=self.profile(both))
        profile = self.root / "both"
        profile.write_text(
            "- environment: test\n- withhold_field: iam get-role Role.Description\n"
            "- withhold_field: " + READ + " " + DESC + "\n"
        )
        checked = v.verify_capture(run, self.plan_path, profile=profile)
        self.assertTrue(checked.ok, checked.errors)
        self.assertEqual(checked.warnings, [])

    def test_an_empty_output_with_every_path_at_zero_is_accepted(self):
        self.make(stdout=b"", paths=(DESC, TAGS))
        checked = self.check()
        self.assertTrue(checked.ok, checked.errors)

    def test_an_empty_output_whose_row_counts_a_marker_is_refused(self):
        self.make(stdout=b"", paths=(DESC,))
        self.tamper(lambda rows: self.call_row(rows)["withheld"][0].update(count=1))
        self.assertFalse(self.check().ok)

    def test_a_non_empty_output_that_is_not_one_json_value_is_refused(self):
        # every row counts 0, so a count mismatch cannot be what refuses it
        self.make(instances(None, tags=[]))
        name = self.call_row(self.rows(self.run))["stdout_file"]
        for data in (b"not json", b"{}\n{}", b"\xff\xfe", b"  \n"):
            self.tamper(outputs={name: data})
            self.assertFalse(self.check().ok, data)

    def test_an_output_that_cannot_be_walked_along_a_path_is_refused(self):
        self.make(instances(None, tags=[]))
        name = self.call_row(self.rows(self.run))["stdout_file"]
        self.tamper(outputs={name: body({"Reservations": "x"})})
        self.assertFalse(self.check().ok)

    def test_a_hop_into_text_that_is_not_json_is_refused(self):
        path = "Events[].CloudTrailEvent>requestParameters.description"
        event = json.dumps({"requestParameters": {"other": SECRET_A}})
        self.make({"Events": [{"CloudTrailEvent": event}]}, paths=(path,))  # count 0
        name = self.call_row(self.rows(self.run))["stdout_file"]
        self.tamper(outputs={name: body({"Events": [{"CloudTrailEvent": "plain"}]})})
        self.assertFalse(self.check().ok)

    def test_a_marker_inside_a_hop_is_counted_and_a_raw_value_there_is_refused(self):
        path = "Events[].CloudTrailEvent>requestParameters.description"
        event = json.dumps({"requestParameters": {"description": SECRET_A}})
        self.make({"Events": [{"CloudTrailEvent": event}]}, paths=(path,))
        self.assertTrue(self.check().ok)
        name = self.call_row(self.rows(self.run))["stdout_file"]
        raw = json.dumps({"requestParameters": {"description": "raw"}})
        self.tamper(outputs={name: body({"Events": [{"CloudTrailEvent": raw}]})})
        self.assertFalse(self.check().ok)

    def test_a_withheld_field_of_the_wrong_shape_is_refused_even_without_a_profile(self):
        self.make()
        for bad in (
            "x",
            [{"path": DESC}],
            [{"path": DESC, "count": "1"}],
            [{"path": 1, "count": 1}],
        ):
            self.make()
            self.tamper(lambda rows, bad=bad: self.call_row(rows).update(withheld=bad))
            self.assertFalse(v.verify_capture(self.run, self.plan_path).ok, bad)

    def test_the_verifier_names_no_withheld_value_in_a_refusal(self):
        self.make()
        name = self.call_row(self.rows(self.run))["stdout_file"]
        self.tamper(outputs={name: b"Error: " + SECRET_A.encode()})
        checked = self.check()
        self.assertFalse(checked.ok)
        self.assertFalse([x for x in leak_runs(SECRET_A) if x in checked.to_json()])


class RefusalChainTests(Fixture):
    def refused_run(self, reason):
        if reason == "query-with-withholding":
            return self.go(body(instances("x")), steps=[dict(self.fx.step, args=["--query", "x"])])
        return self.go(b"Error: nothing", steps=[self.fx.step])

    def test_both_refusals_verify_as_well_formed_invalid_chains_and_a_relabel_is_refused(self):
        for reason in ("query-with-withholding", "unwithholdable-output"):
            plan, run, result = self.refused_run(reason)
            self.assertFalse(result.ok, reason)
            self.assertIn(reason, (run / "chain.jsonl").read_text())
            checked = v.verify_capture(run, plan)
            self.assertTrue(checked.ok, (reason, checked.errors))
            self.assertEqual(checked.info["end"]["status"], "invalid", reason)
            profile = self.root / ("p" + reason)
            profile.write_text(
                "- environment: test\n- withhold_field: " + READ + " " + DESC + "\n"
            )
            self.assertTrue(v.verify_capture(run, plan, profile=profile).ok, reason)
            # the same chain relabelled valid is refused
            lines = (run / "chain.jsonl").read_text().splitlines()
            end = json.loads(lines[-1])
            end["status"] = "valid"
            (run / "chain.jsonl").chmod(0o600)
            (run / "chain.jsonl").write_text(
                "\n".join(lines[:-1] + [json.dumps(end, sort_keys=True, separators=(",", ":"))])
                + "\n"
            )
            self.assertFalse(v.verify_capture(run, plan).ok, reason)
