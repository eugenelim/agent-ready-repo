"""Seal-time re-check: `capture.seal_capture` refuses a run whose stored text still holds a withheld
value, whose chain records a read a capture never makes, or whose text decodes to a public address.

Values are made up, or a well-known public service address (8.8.8.8, 2001:4860:4860::8888).
"""

import contextlib
import io
import json
import sys
from unittest.mock import patch

import test_capture
from test_capture import c, rewrite_chain, v
from test_capture_hardening import MIXED, distinct
from test_capture_withholding import DESC, READ, TAGS, Fixture, body, instances

e = c.e
MARKER = "<withheld>"
SECRET = distinct(MIXED, 30, 31)
PUBLIC_V6 = "2001:4860:4860::8888"


def raw_body(description, extra="") -> bytes:
    """One instance, written by hand so that escapes and repeated keys stay as written."""
    inner = '"InstanceId":"i-1","Tags":[],"Description":' + description + extra
    return ('{"Reservations":[{"Instances":[{' + inner + "}]}]}\n").encode()


class Base(Fixture):
    """Runs a capture, rewrites its folder the way a faulty runner could, and seals it."""

    def capture(self, stdout, paths=(DESC,), profile=None, steps=None):
        _, run, result = self.go(stdout, paths=paths, profile=profile, steps=steps)
        self.assertTrue(result.ok, result.errors)
        return run

    def plain(self, stdout, steps=None):
        """A run that withholds nothing (the fixture's own profile)."""
        return self.capture(stdout, profile=dict(self.fx.profile), steps=steps)

    def seal(self, run, allow=False, profile="default", paths=(DESC,)):
        self.dest = self.root / ("seal" + str(len(list(self.root.iterdir()))))
        if profile == "default":
            profile = self.sealing_profile(paths)
        return c.seal_capture(run, self.dest, allow, profile)

    def refused(self, result, *values):
        """A refusal that names no captured value and leaves no seal folder (AC6)."""
        self.assertFalse(result.ok)
        self.assertTrue(result.errors)
        text = json.dumps(result.to_json()) + json.dumps(result.errors)
        for value in values:
            self.assertNotIn(value, text)
            for start in range(len(value) - 11):
                self.assertNotIn(value[start : start + 12], text)
        self.assertFalse(self.dest.exists())
        return result.errors

    def calls(self, run):
        return [x for x in self.rows(run) if x["kind"] == "call"]

    def rewrite_output(self, run, index, change):
        """Replace call `index`'s stored output with change(old bytes); the row's digest follows."""
        name = self.calls(run)[index]["stdout_file"]
        rewrite_chain(run, outputs={name: change((run / "out" / name).read_bytes())})


class WithheldCheckTests(Base):
    def test_a_clean_run_seals_and_verifies_with_its_profile(self):
        run = self.capture(body(instances(SECRET, "x")))
        self.assertTrue(v.verify_capture(run, profile=self.sealing_profile()).ok)
        sealed = self.seal(run)
        self.assertTrue(sealed.ok, sealed.errors)
        self.assertTrue(e.verify_seal(self.dest).ok)

    def test_a_value_at_a_listed_path_that_is_not_the_marker_is_refused(self):
        run = self.capture(body(instances(SECRET)))
        self.rewrite_output(run, 0, lambda old: old.replace(MARKER.encode(), SECRET.encode()))
        errors = self.refused(self.seal(run), SECRET, MARKER + SECRET)
        self.assertEqual(len(errors), 1)
        row = self.calls(run)[0]
        self.assertEqual(
            errors[0],
            "chain.jsonl line {} ({}, ec2 describe-instances): withheld path {} not withheld".format(
                row["seq"], row["stdout_file"], DESC
            ),
        )

    def test_a_repeated_key_or_nan_in_the_stored_output_is_refused(self):
        for label, text in (
            ("repeated", raw_body('"' + MARKER + '"', ',"Description":"' + SECRET + '"')),
            ("nan", raw_body('"' + MARKER + '"', ',"Count":NaN')),
        ):
            with self.subTest(label):
                run = self.capture(body(instances(SECRET)))
                self.rewrite_output(run, 0, lambda _old, text=text: text)
                errors = self.refused(self.seal(run), SECRET)
                self.assertIn("withheld fields not withheld", errors[0])

    def test_a_string_hop_that_is_not_json_is_refused(self):
        path = DESC + ">a"
        run = self.capture(body(instances('{"a":"' + SECRET + '"}')), paths=(path,))
        self.assertTrue(self.seal(run, paths=(path,)).ok)
        run = self.capture(body(instances('{"a":"' + SECRET + '"}')), paths=(path,))

        def damage(old):
            doc = json.loads(old)
            doc["Reservations"][0]["Instances"][0]["Description"] = "not json " + SECRET
            return json.dumps(doc).encode()

        self.rewrite_output(run, 0, damage)
        errors = self.refused(self.seal(run, paths=(path,)), SECRET)
        self.assertIn("not withheld", errors[0])

    def test_a_count_or_path_list_that_differs_from_the_output_is_refused(self):
        def count(rows):
            [x for x in rows if x["kind"] == "call"][0]["withheld"][0]["count"] += 1

        def paths(rows):
            [x for x in rows if x["kind"] == "call"][0]["withheld"] = [{"path": TAGS, "count": 1}]

        for label, change in (("count", count), ("paths", paths)):
            with self.subTest(label):
                run = self.capture(body(instances(SECRET)))
                rewrite_chain(run, change)
                errors = self.refused(self.seal(run), SECRET)
                self.assertIn("not withheld", errors[0])

    def test_every_failing_row_is_reported(self):
        steps = [dict(self.fx.step, label="a"), dict(self.fx.step, label="b")]
        run = self.capture([body(instances(SECRET)), body(instances(SECRET))], steps=steps)
        for index in (0, 1):
            self.rewrite_output(
                run, index, lambda old: old.replace(MARKER.encode(), SECRET.encode())
            )
        errors = self.refused(self.seal(run), SECRET)
        self.assertEqual(
            errors,
            [
                "chain.jsonl line {} ({}, ec2 describe-instances): withheld path {} not withheld".format(
                    x["seq"], x["stdout_file"], DESC
                )
                for x in self.calls(run)
            ],
        )


class LetterCaseTests(Base):
    def instance(self, key):
        doc = instances("x")
        doc["Reservations"][0]["Instances"][0][key] = SECRET
        return body(doc)

    def test_a_key_that_differs_only_in_letter_case_is_refused_by_the_seal_and_the_verifier(self):
        for key in ("description", "DESCRIPTION"):
            with self.subTest(key):
                run = self.capture(self.instance(key))
                errors = self.refused(self.seal(run), SECRET)
                self.assertIn("withheld path " + DESC + " not withheld", errors[0])
                checked = v.verify_capture(run, profile=self.sealing_profile())
                self.assertFalse(checked.ok)
                self.assertIn("withheld path " + DESC + " not withheld", checked.errors[0])
                self.assertNotIn(SECRET, json.dumps(checked.errors))

    def test_a_differently_named_key_and_the_exact_key_seal(self):
        run = self.capture(self.instance("DescriptionText"))
        self.assertTrue(self.seal(run).ok)
        run = self.capture(body(instances(SECRET)))  # the exact key, withheld by the runner
        sealed = self.seal(run)
        self.assertTrue(sealed.ok, sealed.errors)
        self.assertNotIn(SECRET, (self.dest / self.calls(run)[0]["stdout_file"]).read_text())


class ProfileTests(Base):
    def test_no_profile_is_refused(self):
        run = self.capture(body(instances("x")))
        self.assertEqual(
            self.refused(self.seal(run, profile=None)), ["chain.jsonl line 1: profile required"]
        )

    def test_the_command_line_requires_a_profile(self):
        run = self.capture(body(instances("x")))
        argv = ["x", "seal", "--run-dir", str(run), "--dest", str(self.root / "s")]
        err = io.StringIO()
        with (
            patch.object(sys, "argv", argv),
            contextlib.redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            c.main()
        self.assertEqual(raised.exception.code, 2)
        self.assertFalse((self.root / "s").exists())

    def test_a_profile_for_another_environment_is_refused(self):
        run = self.capture(body(instances("x")))
        other = test_capture.seal_profile(
            self.root, "- withhold_field: " + READ + " " + DESC, environment="other"
        )
        errors = self.refused(self.seal(run, profile=other))
        self.assertEqual(errors, ["chain.jsonl line 1: environment differs from the profile's"])

    def test_a_profile_whose_withhold_digest_differs_is_refused(self):
        run = self.capture(body(instances("x")))
        errors = self.refused(self.seal(run, paths=(TAGS,)))
        self.assertIn("chain.jsonl line 1: withhold_field setting differs from the run's", errors)

    def test_a_profile_that_sets_withhold_field_for_a_run_that_has_none_is_refused(self):
        run = self.plain(body(instances("x")))
        errors = self.refused(self.seal(run))
        self.assertIn("chain.jsonl line 1: withhold_field setting differs from the run's", errors)

    def test_a_profile_with_none_for_a_run_that_withheld_is_refused(self):
        run = self.capture(body(instances("x")))
        errors = self.refused(self.seal(run, paths=()))
        self.assertIn("chain.jsonl line 1: withhold_field setting differs from the run's", errors)

    def test_a_matching_profile_seals(self):
        self.assertTrue(self.seal(self.plain(body(instances("x"))), paths=()).ok)


class AllowListTests(Base):
    def change_read(self, run, **fields):
        def rows(all_rows):
            [x for x in all_rows if x["kind"] == "call"][0].update(fields)

        rewrite_chain(run, rows)

    def refused_after(self, run, **fields):
        """Change the call row, check the chain still verifies, then seal it."""
        self.change_read(run, **fields)
        self.assertTrue(v.verify_capture(run, profile=self.sealing_profile(())).ok)
        return self.refused(self.seal(run, paths=()))

    def line(self, run, text):
        return ["chain.jsonl line {}: {}".format(self.calls(run)[0]["seq"], text)]

    def test_a_call_row_for_a_read_off_the_allow_list_is_refused_with_its_line(self):
        for service, verb in (
            ("secretsmanager", "get-secret-value"),
            ("s3api", "get-object"),
            ("ec2", "describe-unknown"),
        ):
            with self.subTest(read=service + " " + verb):
                run = self.plain(body(instances("x")))
                errors = self.refused_after(run, service=service, verb=verb)
                self.assertEqual(
                    errors,
                    self.line(run, f"call to a read a capture never makes ({service} {verb})"),
                )

    def test_a_withheld_read_planned_with_query_is_refused(self):
        # a faulty runner that let --query through: the reshaped output hides the value from the
        # withheld path, which then counts 0
        for flag in ("--query", "--que"):
            with self.subTest(flag=flag):
                run = self.capture(body(instances(SECRET, "x")))
                name = self.calls(run)[0]["stdout_file"]
                query = [flag, "Reservations[].Instances[].Description"]

                def plan(p, query=query):
                    p["steps"][0]["args"] = p["steps"][0]["args"] + query

                def rows(all_rows, query=query):
                    call = [x for x in all_rows if x["kind"] == "call"][0]
                    call["argv"] = call["argv"][:-2] + query + call["argv"][-2:]
                    call["withheld"] = [{"path": DESC, "count": 0}]

                rewrite_chain(
                    run,
                    rows,
                    outputs={name: json.dumps({"d": [SECRET]}).encode()},
                    plan_edit=plan,
                )
                self.assertTrue(v.verify_capture(run, profile=self.sealing_profile()).ok)
                errors = self.refused(self.seal(run), SECRET)
                self.assertEqual(
                    errors, self.line(run, "a read with withheld fields is planned with --query")
                )

    def test_a_recorded_command_that_differs_from_its_plan_step_is_refused(self):
        def swap(argv):
            return argv[:5] + ["secretsmanager", "get-secret-value"] + argv[7:]

        for label, change in (
            ("another read", swap),
            ("extra arg", lambda argv: argv[:-2] + ["--max-items", "1"] + argv[-2:]),
            ("no output option", lambda argv: argv[:-2]),
            ("not a list", lambda argv: " ".join(argv)),
        ):
            with self.subTest(label):
                run = self.plain(body(instances("x")))
                argv = self.calls(run)[0]["argv"]
                errors = self.refused_after(run, argv=change(argv))
                self.assertEqual(
                    errors, self.line(run, "recorded command differs from its plan step")
                )
        run = self.plain(body(instances("x")))
        rewrite_chain(run, lambda rows: [x for x in rows if x["kind"] == "call"][0].pop("argv"))
        errors = self.refused(self.seal(run, paths=()))
        self.assertEqual(errors, self.line(run, "recorded command differs from its plan step"))

    def test_a_recorded_credential_or_region_other_than_the_profiles_is_refused(self):
        for label, index, value in (
            ("credential", 2, "another-named-profile"),
            ("region", 4, "ap-southeast-9"),
        ):
            with self.subTest(label):
                run = self.plain(body(instances("x")))
                argv = list(self.calls(run)[0]["argv"])
                argv[index] = value
                errors = self.refused_after(run, argv=argv)
                self.assertEqual(
                    errors,
                    self.line(run, "recorded credential or region differs from the profile's"),
                )

    def test_an_unfilled_local_credential_is_refused_even_when_the_row_records_it(self):
        # the runner never records `<local>`; a row that does, sealed with a profile still holding
        # `<local>`, matches on value and is refused by the `<local>` rule alone
        run = self.plain(body(instances("x")))
        argv = list(self.calls(run)[0]["argv"])
        argv[2] = "<local>"
        self.change_read(run, argv=argv)
        profile = test_capture.seal_profile(self.root, credential="<local>", name="local-profile")
        errors = self.refused(self.seal(run, profile=profile, paths=()))
        self.assertEqual(
            errors, self.line(run, "recorded credential or region differs from the profile's")
        )

    def test_a_read_that_is_not_a_name_is_shown_as_a_placeholder(self):
        run = self.plain(body(instances("x")))
        errors = self.refused_after(run, service="Bad_Read", verb="x" * 41)
        self.assertEqual(errors, self.line(run, "call to a read a capture never makes"))

    def test_a_missing_or_unusable_step_is_refused(self):
        for label, fields in (
            ("range", {"step": 5}),
            ("negative", {"step": -1}),
        ):
            with self.subTest(label):
                run = self.plain(body(instances("x")))
                errors = self.refused_after(run, **fields)
                self.assertEqual(errors, self.line(run, "call has no valid plan step"))
        run = self.plain(body(instances("x")))
        rewrite_chain(run, lambda rows: [x for x in rows if x["kind"] == "call"][0].pop("step"))
        self.assertTrue(v.verify_capture(run, profile=self.sealing_profile(())).ok)
        errors = self.refused(self.seal(run, paths=()))
        self.assertEqual(errors, self.line(run, "call has no valid plan step"))

    def test_a_step_that_names_another_read_is_refused(self):
        steps = [
            dict(self.fx.step, label="a"),
            dict(self.fx.step, label="b", verb="describe-vpcs"),
        ]
        run = self.plain([body(instances("x")), body({"Vpcs": []})], steps=steps)
        errors = self.refused_after(run, step=1)
        self.assertEqual(errors, self.line(run, "plan step names another read"))

    def test_a_plan_step_that_fails_the_plan_check_is_refused(self):
        run = self.plain(body(instances("x")))
        rewrite_chain(run, plan_edit=lambda plan: plan["steps"][0].update(args=["--profile", "x"]))
        self.assertTrue(v.verify_capture(run, profile=self.sealing_profile(())).ok)
        errors = self.refused(self.seal(run, paths=()))
        self.assertEqual(errors, self.line(run, "plan step fails the plan check"))

    def test_an_off_list_read_is_refused_with_and_without_allow_unscanned(self):
        for allow in (False, True):
            with self.subTest(allow_unscanned=allow):
                run = self.plain(body(instances("x")))
                self.change_read(run, service="secretsmanager", verb="get-secret-value")
                errors = self.refused(self.seal(run, allow, paths=()))
                self.assertEqual(
                    errors,
                    self.line(
                        run,
                        "call to a read a capture never makes (secretsmanager get-secret-value)",
                    ),
                )

    def test_a_clean_run_of_allowed_reads_seals(self):
        self.assertTrue(self.seal(self.plain(body(instances("x"))), paths=()).ok)


class EncodingTests(Base):
    def test_a_file_that_is_not_utf_8_is_refused_even_with_the_waiver(self):
        for allow in (False, True):
            with self.subTest(allow=allow):
                run = self.plain(body(instances("x")))
                target = run / "plan.json"
                target.chmod(0o600)
                target.write_bytes(b"\xff\xfe")
                self.assertEqual(
                    self.refused(self.seal(run, allow, paths=())), ["plan.json: not UTF-8"]
                )
        run = self.plain(body(instances("x")))
        name = self.calls(run)[0]["stdout_file"]
        self.rewrite_output(run, 0, lambda old: b"\xff")
        for allow in (False, True):
            self.assertEqual(self.refused(self.seal(run, allow, paths=())), [name + ": not UTF-8"])
        (run / "chain.jsonl").write_bytes(b"\xff\n")
        self.assertEqual(self.refused(self.seal(run, True, paths=())), ["chain.jsonl: not UTF-8"])


class DecodingTests(Base):
    def sealed(self, description, allow=False):
        # written into the folder directly: the runner's own redaction would catch some of these
        run = self.plain(body(instances("x")))
        self.rewrite_output(run, 0, lambda old: raw_body(description))
        return run, self.seal(run, allow, paths=())

    def line_of(self, run, needle):
        name = self.calls(run)[0]["stdout_file"]
        text = (run / "out" / name).read_text()
        return name, 1 + text[: text.index(needle)].count("\n")

    def test_an_encoded_public_address_is_refused_at_its_decoding_step(self):
        cases = (
            ('"%38.%38.%38.%38"', "%38.%38", "percent", "public-ip", "8.8.8.8"),
            ('"&#56;.8.8.8"', "&#56;", "html", "public-ip", "8.8.8.8"),
            ('"&#x38;&#x2e;8.8.8"', "&#x38;", "html", "public-ip", "8.8.8.8"),
            ('"&#56.8.8.8"', "&#56", "html", "public-ip", "8.8.8.8"),
            ('"\\u0038.8.8.8"', "\\u0038", "json-escape", "public-ip", "8.8.8.8"),
            (
                '"\\ud83d\\ude00 %38.8.8.8"',
                "%38",
                ("json-escape", "percent"),
                "public-ip",
                "8.8.8.8",
            ),
            (
                '"' + PUBLIC_V6.replace(":", "%3A") + '"',
                "%3A",
                "percent",
                "public-ipv6",
                PUBLIC_V6,
            ),
            (
                '"ec2-8-8-8-8%2Ecompute-1%2Eamazonaws%2Ecom"',
                "ec2-8",
                "percent",
                "ec2-dns",
                "ec2-8-8-8-8.compute-1.amazonaws.com",
            ),
        )
        for description, needle, step, kind, decoded in cases:
            with self.subTest(description):
                run, result = self.sealed(description)
                name, line = self.line_of(run, needle)
                errors = self.refused(result, description.strip('"'), decoded)
                steps = (step,) if isinstance(step, str) else step
                self.assertEqual(errors, [f"{name} line {line} ({x}): {kind}" for x in steps])

    def test_a_line_that_one_more_pass_would_still_change_is_refused_as_still_encoded(self):
        run, result = self.sealed('"8%252E8%252E8%252E8"')
        name, line = self.line_of(run, "8%25")
        errors = self.refused(result, "8%252E8%252E8%252E8", "8.8.8.8")
        self.assertEqual(
            errors,
            [
                name
                + f" line {line} (still-encoded): text is still encoded after three decoding steps"
            ],
        )

    def test_a_second_html_layer_written_with_amp_before_a_hash_is_still_encoded(self):
        for amp in ("&amp", "&AMP"):
            with self.subTest(amp=amp):
                run, result = self.sealed('"' + amp + '#56;.8.8.8"')
                name, line = self.line_of(run, amp + "#56")
                errors = self.refused(result, amp + "#56;.8.8.8", "8.8.8.8")
                self.assertEqual(
                    errors,
                    [
                        name
                        + f" line {line} (still-encoded): text is still encoded after three"
                        " decoding steps"
                    ],
                )

    def test_text_that_decodes_to_no_public_address_seals(self):
        for description in (
            '"100%"',
            '"a=1&b=2"',
            '"a=1&copy=2"',
            '"a%3D1%26region%3Dus-east-1"',
            '"\\ud83d\\ude00"',
            '"plain text"',
            '"a%20b &amp; c"',
            '"v%31%2E2%2E3"',
        ):
            with self.subTest(description):
                run, result = self.sealed(description)
                self.assertTrue(result.ok, (description, result.errors))

    def test_allow_unscanned_skips_the_decoded_scan_and_the_scan_finds_it_without(self):
        for allow in (True, False):
            with self.subTest(allow_unscanned=allow):
                run, result = self.sealed('"%38.%38.%38.%38"', allow=allow)
                self.assertEqual(result.ok, allow, result.errors)

    def test_the_helper_joins_surrogate_pairs_and_leaves_a_lone_surrogate(self):
        self.assertEqual(e._json_unescape("\\ud83d\\ude00"), "\U0001f600")
        self.assertEqual(e._json_unescape("\\ud83d x"), "\\ud83d x")
        self.assertEqual(e._json_unescape("\\u0041"), "A")
        self.assertEqual(
            e.decoded_address_hits("ok\n%38.%38.%38.%38"), [(2, "percent", "public-ip")]
        )

    def test_names_in_messages_are_fixed_shapes(self):
        self.assertEqual(e.shown_file("12.json"), "12.json")
        self.assertEqual(e.shown_file("chain.jsonl"), "chain.jsonl")
        self.assertEqual(e.shown_file(SECRET + ".json"), "<file>")
        self.assertEqual(e.shown_read("ec2", "describe-vpcs"), "ec2 describe-vpcs")
        self.assertEqual(e.shown_read("EC2", "describe-vpcs"), "<read>")
        self.assertEqual(e.shown_read("a", "describe-vpcs"), "<read>")


class RegressionTests(Base):
    def test_a_run_with_withheld_fields_allowed_reads_and_harmless_encoding_seals_and_verifies(
        self,
    ):
        doc = instances("%41 &amp; 100%", tags=[{"Key": "k", "Value": "v"}])
        run = self.capture(body(doc), paths=(DESC, TAGS))
        self.assertTrue(v.verify_capture(run, profile=self.sealing_profile((DESC, TAGS))).ok)
        sealed = self.seal(run, paths=(DESC, TAGS))
        self.assertTrue(sealed.ok, sealed.errors)
        self.assertTrue(e.verify_seal(self.dest).ok)
