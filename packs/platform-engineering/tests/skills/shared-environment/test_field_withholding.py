"""Per-read field withholding: the profile key and its error report, and the pure walker."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote, unquote

import test_capture
from test_capture import c, load, v

e = c.e
preflight = load("preflight")
tag_coverage = load("tag_coverage")
MARKER = "<withheld>"
READ = "ec2 describe-instances"


def write_profile(root: Path, *lines: str, local=None, name="profile") -> Path:
    """A tracked profile holding `lines`; `local` is the body of a matching local profile."""
    body = "- environment: test\n" + "".join(x + "\n" for x in lines)
    if local is not None:
        (root / (name + "-local")).write_text("- environment: test\n" + local)
        body += "- local_profile: " + str(root / (name + "-local")) + "\n"
    path = root / name
    path.write_text(body)
    return path


class ProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def parse(self, *lines, local=None):
        path = write_profile(self.root, *lines, local=local)
        with patch.object(Path, "home", return_value=self.root):
            return e.parse_profile(path)

    def test_lines_become_a_sorted_deduplicated_mapping_per_read(self):
        values = self.parse(
            "- withhold_field: ec2 describe-instances Reservations[].Instances[].Description",
            "- withhold_field: ec2 describe-instances Reservations[].Groups",
            "- withhold_field: ec2 describe-instances Reservations[].Groups",
            "- withhold_field: iam get-role Role.Description",
        )
        self.assertEqual(
            values["withhold"],
            {
                "ec2 describe-instances": [
                    "Reservations[].Groups",
                    "Reservations[].Instances[].Description",
                ],
                "iam get-role": ["Role.Description"],
            },
        )
        self.assertEqual(values["withhold_errors"], [])
        self.assertNotIn("withhold_field", values)

    def test_a_profile_with_no_line_has_an_empty_mapping_and_no_errors(self):
        values = self.parse()
        self.assertEqual((values["withhold"], values["withhold_errors"]), ({}, []))

    def test_the_grammar_accepts_hops_leading_brackets_and_nested_lists(self):
        for path in (
            "Events[].CloudTrailEvent>requestParameters.description",
            "Events[].CloudTrailEvent>[].a",
            "[].Name",
            "A[][].B",
            "A>b>c",
            "Reservations[].Instances[].Tags",
        ):
            values = self.parse("- withhold_field: ec2 describe-instances " + path)
            self.assertEqual(values["withhold_errors"], [], path)
            self.assertEqual(values["withhold"], {READ: [path]})

    def test_a_local_profile_cannot_set_or_change_the_setting(self):
        values = self.parse(
            "- withhold_field: ec2 describe-instances A.B",
            local=(
                "- withhold_field: ec2 describe-instances C.D\n"
                "- withhold_field: iam get-role Role.X\n"
            ),
        )
        self.assertEqual(values["withhold"], {READ: ["A.B"]})
        self.assertIn("withhold_field", values["ignored_local_keys"])
        self.assertEqual(values["withhold_errors"], [])
        bare = self.parse("- region: x", local="- withhold_field: ec2 describe-instances C\n")
        self.assertEqual((bare["withhold"], bare["withhold_errors"]), ({}, []))
        self.assertIn("withhold_field", bare["ignored_local_keys"])

    def test_a_bad_local_line_adds_no_error(self):
        values = self.parse(
            "- withhold_field: ec2 describe-instances A",
            local="- withhold_field: nope nope A..B\n",
        )
        self.assertEqual(values["withhold_errors"], [])

    def test_every_bad_line_is_listed_once_with_its_text(self):
        bad = [
            "ec2 describe-nothing Reservations",  # a read outside the allow-list
            "ec2 describe-instances",  # no path
            "ec2",  # no verb
            "ec2 describe-instances a..b",
            "ec2 describe-instances .a",
            "ec2 describe-instances a.",
            "ec2 describe-instances a>",
            "ec2 describe-instances >a",
            "ec2 describe-instances a[0]",
            "ec2 describe-instances a[]b",
            "ec2 describe-instances a[",
            "ec2 describe-instances a]",
            "ec2 describe-instances a.[].b",
            "ec2 describe-instances Re servations",
            "ec2 DescribeInstances Reservations",
            "EC2 describe-instances Reservations",
        ]
        values = self.parse(
            "- withhold_field: ec2 describe-instances Good",
            *("- withhold_field: " + x for x in bad),
        )
        self.assertEqual(values["withhold"].get(READ), ["Good"])
        self.assertEqual(len(values["withhold_errors"]), len(bad))
        for index, line in enumerate(bad):
            self.assertIn(line, values["withhold_errors"][index])
        again = self.parse(*("- withhold_field: " + x for x in bad + bad))
        self.assertEqual(again["withhold_errors"], values["withhold_errors"])

    def test_a_proper_segment_prefix_flags_both_lines(self):
        for short, long in (
            ("A", "A.B"),
            ("A", "A[]"),
            ("A[]", "A[].B"),
            ("A.B", "A.B>x"),
            ("A.B>x", "A.B>x.y"),
        ):
            values = self.parse(
                "- withhold_field: ec2 describe-instances " + long,
                "- withhold_field: ec2 describe-instances " + short,
            )
            self.assertEqual(len(values["withhold_errors"]), 2, (short, long))
        near = self.parse(
            "- withhold_field: ec2 describe-instances A",
            "- withhold_field: ec2 describe-instances AB",
            "- withhold_field: ec2 describe-instances A.B",
        )
        self.assertEqual(len(near["withhold_errors"]), 2)  # A and A.B; AB is not under A
        self.assertTrue(all("AB" not in x for x in near["withhold_errors"]))

    def test_a_list_step_does_not_hide_an_overlap(self):
        """`A[].B` walks a single object too, so it names the same member as `A.B`."""
        for first, second in (("A.B.C", "A[].B"), ("A[].B", "A.B"), ("A[].B[].C", "A.B")):
            values = self.parse(
                "- withhold_field: ec2 describe-instances " + first,
                "- withhold_field: ec2 describe-instances " + second,
            )
            self.assertEqual(len(values["withhold_errors"]), 2, (first, second))

    def test_a_tag_field_must_end_the_path(self):
        for path in (
            "Reservations[].Instances[].Tags[].Value",
            "Buckets[].TagSet[].Value",
            "Roles[].TagList[]",
            "functions[].tags[].Value",
        ):
            values = self.parse("- withhold_field: ec2 describe-instances " + path)
            self.assertEqual(len(values["withhold_errors"]), 1, path)
            self.assertIn("a tag field cannot be followed by []", values["withhold_errors"][0])
            self.assertEqual(values["withhold"], {})
        ok = self.parse("- withhold_field: ec2 describe-instances Reservations[].Instances[].Tags")
        self.assertEqual(ok["withhold_errors"], [])

    def test_overlap_is_only_within_one_read(self):
        values = self.parse(
            "- withhold_field: ec2 describe-instances A",
            "- withhold_field: ec2 describe-volumes A.B",
        )
        self.assertEqual(values["withhold_errors"], [])

    def test_bad_lines_never_change_missing_required(self):
        clean = self.parse("- region: x")
        dirty = self.parse("- region: x", "- withhold_field: nope nope a..b")
        self.assertEqual(clean["missing_required"], dirty["missing_required"])
        self.assertTrue(dirty["withhold_errors"])

    def test_a_bad_line_does_not_stop_other_tools_from_parsing_the_profile(self):
        path = write_profile(self.root, "- withhold_field: nope nope a..b", "- region: x")
        self.assertEqual(e.parse_profile(path)["region"], "x")
        self.assertEqual(e.kept_prefix(path), None)


class RunRefusalTests(unittest.TestCase):
    def setUp(self):
        # The capture fixture as a helper, not a base class: a base would rerun its tests here.
        self.fx = test_capture.CaptureTests("test_policy")
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.root = self.fx.root

    def profile_file(self, *lines, name="profile"):
        return write_profile(
            self.root,
            "- region: us-east-1",
            "- observer_identity: 111111111111/observer-role",
            "- observer_credential_ref: observer",
            "- expected_identity: 111111111111/owner-role",
            *lines,
            name=name,
        )

    def bad_lines(self):
        return (
            "- withhold_field: ec2 describe-instances a..b",
            "- withhold_field: nope nope Reservations",
        )

    def test_every_plan_is_refused_before_any_call_with_every_entry_listed(self):
        profile = self.profile_file(*self.bad_lines())
        entries = e.parse_profile(profile)["withhold_errors"]
        self.assertEqual(len(entries), 2)
        # the plan's only read differs from every bad line's read
        self.fx.step.update(service="ec2", verb="describe-vpcs")
        plan = self.fx.frozen()
        result = c.run_capture(plan, profile, self.root / "run", self.fx.executor)
        self.assertFalse(result.ok)
        self.assertEqual(result.errors, entries)
        self.assertEqual(self.fx.calls, [])
        self.assertFalse((self.root / "run").exists())

    def test_the_refusal_also_holds_for_a_profile_given_as_a_mapping(self):
        profile = dict(self.fx.profile, withhold_errors=["withhold_field x: bad"])
        result = c.run_capture(self.fx.frozen(), profile, self.root / "run", self.fx.executor)
        self.assertEqual(result.errors, ["withhold_field x: bad"])
        self.assertEqual(self.fx.calls, [])

    def test_a_valid_setting_does_not_refuse_a_run(self):
        profile = self.profile_file("- withhold_field: ec2 describe-instances Reservations[].X")
        result = c.run_capture(self.fx.frozen(), profile, self.root / "run", self.fx.executor)
        self.assertTrue(result.ok, result.errors)

    def test_the_verifier_refuses_with_a_profile_that_has_errors_and_not_without_one(self):
        plan, run, result = self.fx.run_one()
        self.assertTrue(result.ok)
        bad = self.profile_file(*self.bad_lines())
        entries = e.parse_profile(bad)["withhold_errors"]
        refused = v.verify_capture(run, plan, profile=bad)
        self.assertFalse(refused.ok)
        self.assertEqual(refused.errors, entries)
        self.assertTrue(v.verify_capture(run, plan).ok)  # no profile, as in 1.3.x
        # a profile with no setting matches a run made with none; one that sets a field does not
        # (the chain holds no digest of it)
        self.assertTrue(v.verify_capture(run, plan, profile=self.profile_file(name="good")).ok)
        sets = self.profile_file(
            "- withhold_field: ec2 describe-instances Reservations[].X", name="sets"
        )
        self.assertFalse(v.verify_capture(run, plan, profile=sets).ok)
        out = io.StringIO()
        argv = ["x", "--run-dir", str(run), "--profile", str(bad)]
        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
            self.assertEqual(v.main(), 1)
        self.assertIn(entries[0], json.loads(out.getvalue())["errors"])

    def test_seal_refuses_a_profile_with_bad_lines_and_lists_each_entry(self):
        _, run, _ = self.fx.run_one()
        bad = self.profile_file(*self.bad_lines())
        sealed = c.seal_capture(run, self.root / "seal", True, profile=bad)
        self.assertEqual(sealed.errors, e.parse_profile(bad)["withhold_errors"])
        self.assertFalse((self.root / "seal").exists())


class PreflightTests(unittest.TestCase):
    def test_preflight_lists_every_entry_and_keeps_missing_required_apart(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = write_profile(
                root,
                "- withhold_field: ec2 describe-instances a..b",
                "- withhold_field: nope nope Reservations",
            )
            entries = e.parse_profile(path)["withhold_errors"]
            out = io.StringIO()
            argv = ["x", "--profile", str(path)]
            with patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
                self.assertEqual(preflight.main(), 1)
            report = json.loads(out.getvalue())
            self.assertEqual(len(entries), 2)
            for entry in entries:
                self.assertIn(entry, report["errors"])
            self.assertFalse([x for x in report["errors"] if "withhold" in x and "missing" in x])

    def test_a_clean_setting_adds_nothing_to_the_report(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            plain = write_profile(root, name="plain")
            marked = write_profile(
                root, "- withhold_field: ec2 describe-instances Reservations[].X", name="marked"
            )
            reports = []
            for path in (plain, marked):
                out = io.StringIO()
                argv = ["x", "--profile", str(path)]
                with patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
                    preflight.main()
                reports.append(json.loads(out.getvalue())["errors"])
            self.assertEqual(reports[0], reports[1])


def text_of(doc, tail="\n"):
    """What the CLI prints: indented JSON."""
    return json.dumps(doc, indent=4) + tail


def walk(doc, *paths):
    """Withhold `paths` from `doc` (a value or raw text); return (parsed output, withheld)."""
    text = doc if isinstance(doc, str) else text_of(doc)
    out, withheld = e.withhold_output(text, list(paths))
    return json.loads(out) if out else out, withheld


def counts(withheld):
    return {x["path"]: x["count"] for x in withheld}


class WalkerTests(unittest.TestCase):
    def test_a_list_path_replaces_the_value_in_every_item_and_keeps_the_key(self):
        doc = {
            "Reservations": [
                {"Instances": [{"Id": "i-1", "Description": "alpha"}, {"Description": "beta"}]},
                {"Instances": [{"Description": "gamma", "Id": "i-3"}]},
                {"Instances": []},
            ]
        }
        path = "Reservations[].Instances[].Description"
        out, withheld = walk(doc, path)
        want = json.loads(json.dumps(doc))
        for r in want["Reservations"]:
            for i in r["Instances"]:
                i["Description"] = MARKER
        self.assertEqual(out, want)
        self.assertEqual(withheld, [{"path": path, "count": 3}])
        text = e.withhold_output(text_of(doc), [path])[0]
        self.assertEqual(
            text, text_of(want)
        )  # the top level is re-emitted indented, with the CLI's newline
        self.assertTrue(text.endswith("}\n"))
        self.assertEqual(e.withhold_output(text_of(doc, ""), [path])[0], text_of(want, ""))

    def test_a_nested_list_of_lists_and_a_root_list(self):
        out, w = walk({"A": [[{"B": "x"}], [{"B": "y"}, {"C": 1}]]}, "A[][].B")
        self.assertEqual(out, {"A": [[{"B": MARKER}], [{"B": MARKER}, {"C": 1}]]})
        self.assertEqual(counts(w), {"A[][].B": 2})
        out, w = walk([{"Name": "x"}, {"Name": "y"}], "[].Name")
        self.assertEqual(out, [{"Name": MARKER}, {"Name": MARKER}])
        self.assertEqual(counts(w), {"[].Name": 2})

    def test_a_scalar_of_any_kind_at_the_end_is_replaced(self):
        doc = {"A": "s", "B": 12, "C": True, "D": 1.5}
        out, w = walk(doc, "A", "B", "C", "D")
        self.assertEqual(out, dict.fromkeys("ABCD", MARKER))
        self.assertEqual(counts(w), dict.fromkeys("ABCD", 1))

    def test_a_json_string_hop_withholds_the_value_inside_it(self):
        inner = {"requestParameters": {"description": "secret words", "keep": "visible"}}
        doc = {
            "Events": [
                {"EventId": "1", "CloudTrailEvent": json.dumps(inner)},
                {"EventId": "2", "CloudTrailEvent": json.dumps({"requestParameters": {}})},
            ]
        }
        path = "Events[].CloudTrailEvent>requestParameters.description"
        text, w = e.withhold_output(text_of(doc), [path])
        self.assertNotIn("secret words", text)
        out = json.loads(text)
        first = out["Events"][0]["CloudTrailEvent"]
        self.assertEqual(
            json.loads(first),
            {"requestParameters": {"description": MARKER, "keep": "visible"}},
        )
        self.assertEqual(first, json.dumps(json.loads(first), separators=(",", ":")))  # compact
        self.assertEqual(out["Events"][1], doc["Events"][1])  # no match: the string is untouched
        self.assertEqual(w, [{"path": path, "count": 1}])

    def test_a_partly_encoded_hop_keeps_its_unwithheld_parts_redactable(self):
        """Re-encoding keeps raw punctuation raw, so redaction still finds a sibling secret, an
        email and a name it found before withholding."""
        secret = "wJalrXUtnFEMIK7MDENGbPxRfiCYEXAMPLEKEY"
        inner = (
            f'"Secret": "hidden-qzvk", "Note": "aws_secret_access_key={secret} mia@qzvkpost.test '
            f'UserName=noel.qzvk", "SecretAccessKey": "{secret}"'
        )
        doc = json.dumps({"Doc": "%7B" + inner + "%7D"})
        before = e.redact_text(doc)[0]
        out, withheld = e.withhold_output(doc, ["Doc>Secret"])
        self.assertEqual(withheld, [{"path": "Doc>Secret", "count": 1}])
        self.assertNotIn("hidden-qzvk", out)
        after = e.redact_text(out)[0]
        for raw in (secret, "mia@qzvkpost.test", "noel.qzvk", "qzvkpost", "noel"):
            self.assertNotIn(raw, before, raw)
            self.assertNotIn(raw, after, raw)
            self.assertNotIn(quote(raw, safe=""), after, raw)
        self.assertEqual(after.count("<redacted-"), before.count("<redacted-"))

    def test_a_hop_mixing_raw_and_encoded_forms_is_refused_rather_than_misread(self):
        """When keeping punctuation raw would let the rewritten string parse as plain JSON, a
        later path or the verifier would read another document, so the call is refused."""
        cases = (
            (
                '{"Secret":"s3cr3t"%2C"p%C3%A4sswort":"TOPSECRET-qzvk","x":"y,z<>"}',
                ["Doc>Secret", "Doc>p\u00e4sswort"],
            ),
            ('{"Secret":"s3cr3t"%2C"a%25b":"TOPSECRET-qzvk","x":"y,z"}', ["Doc>Secret", "Doc>a%b"]),
            ('{"Secret":"s3cr3t"%2C"a":"b,c"}', ["Doc>Secret"]),
        )
        for hop, paths in cases:
            doc = json.dumps({"Doc": hop})
            with self.assertRaises(e.UnwithholdableOutput, msg=hop):
                e.withhold_output(doc, paths)

    def test_an_encode_uri_style_hop_is_rewritten_and_verifies(self):
        """A hop encoded with `:` and `,` left raw, as encodeURI-style encoders write it, takes
        the encoded branch, is rewritten, and reads back the same for the verifier."""
        document = {"Secret": "s3cr3t", "a": "b,c", "k\u00e4y": "v", "n": {"Other": "keep-qzvk"}}
        hop = quote(json.dumps(document), safe=":,")
        self.assertTrue(hop.startswith("%7B"))
        self.assertFalse(e._json_value(hop)[0])  # only readable after unquoting
        doc = json.dumps({"Doc": hop})
        out, withheld = e.withhold_output(doc, ["Doc>Secret"])
        self.assertEqual(withheld, [{"path": "Doc>Secret", "count": 1}])
        self.assertNotIn("s3cr3t", out)
        self.assertEqual(e.withheld_counts(out, ["Doc>Secret"]), withheld)
        rewritten = json.loads(unquote(json.loads(out)["Doc"]))
        self.assertEqual(rewritten, {**document, "Secret": e.WITHHELD_MARKER})

    def test_a_percent_encoded_hop_withholds_the_value_and_stays_encoded(self):
        inner = {"Statement": [{"Sid": "words and more", "Effect": "Allow"}]}
        encoded = quote(json.dumps(inner), safe="")
        self.assertNotEqual(encoded, json.dumps(inner))
        doc = {"Policy": encoded, "Other": encoded}
        path = "Policy>Statement[].Sid"
        text, w = e.withhold_output(text_of(doc), [path])
        out = json.loads(text)
        self.assertNotIn("words", out["Policy"])
        self.assertRegex(out["Policy"], r"^%7B[A-Za-z0-9%._~-]*$")  # fully encoded, safe=""
        self.assertEqual(
            json.loads(unquote(out["Policy"])),
            {"Statement": [{"Sid": MARKER, "Effect": "Allow"}]},
        )
        self.assertEqual(out["Other"], encoded)
        self.assertEqual(w, [{"path": path, "count": 1}])

    def test_chained_hops_and_two_paths_into_one_string(self):
        deep = json.dumps({"inner": json.dumps({"x": "one", "y": "two"})})
        out, w = walk({"S": deep}, "S>inner>x", "S>inner>y")
        inner = json.loads(json.loads(out["S"])["inner"])
        self.assertEqual(inner, {"x": MARKER, "y": MARKER})
        self.assertEqual(counts(w), {"S>inner>x": 1, "S>inner>y": 1})

    def test_a_hop_over_each_list_item_leaves_a_string_it_did_not_match_as_it_was(self):
        miss = '{"b":  1}'
        doc = {"L": ['{"a": "x"}', miss, quote(miss, safe=""), None]}
        out, w = walk(doc, "L[]>a")
        self.assertEqual(json.loads(out["L"][0]), {"a": MARKER})
        self.assertEqual(out["L"][1:], doc["L"][1:])
        self.assertEqual(counts(w), {"L[]>a": 1})

    def test_a_hop_string_that_is_a_json_scalar_cannot_be_walked_further(self):
        self.assertRaises(e.UnwithholdableOutput, e.withhold_output, text_of({"S": "12"}), ["S>a"])
        text, w = e.withhold_output(text_of({"S": "null"}), ["S>a"])
        self.assertEqual((text, counts(w)), (text_of({"S": "null"}), {"S>a": 0}))

    def test_a_hop_on_the_json_form_wins_over_the_encoded_form(self):
        literal = json.dumps({"a": "%7Bx%7D", "b": "w"})
        out, _ = walk({"S": literal}, "S>b")
        self.assertEqual(json.loads(out["S"]), {"a": "%7Bx%7D", "b": MARKER})

    def test_an_object_a_tag_map_or_a_non_tag_list_is_replaced_whole(self):
        doc = {
            "Obj": {"k": "v"},
            "TagMap": {"env": "prod"},
            "Strs": ["a", "b"],
            "NoValue": [{"Key": "a"}],
            "NumVal": [{"Key": "a", "Value": 1}],
            "Mixed": [{"Key": "a", "Value": "b"}, "x"],
            "Nested": [[{"Key": "a", "Value": "b"}]],
        }
        paths = sorted(doc)
        out, w = walk(doc, *paths)
        self.assertEqual(out, dict.fromkeys(paths, MARKER))
        self.assertEqual(counts(w), dict.fromkeys(paths, 1))

    def test_a_tag_list_keeps_each_key_and_loses_every_value(self):
        doc = {
            "Tags": [{"Key": "env", "Value": "prod"}, {"Value": "x", "Key": "team"}],
            "Other": [{"Key": "env", "Value": "prod"}],
            "Wide": [{"Key": "k", "Value": "v", "ResourceId": "r-1"}],
        }
        out, w = walk(doc, "Tags", "Wide")
        self.assertEqual(
            out["Tags"], [{"Key": "env", "Value": MARKER}, {"Key": "team", "Value": MARKER}]
        )
        self.assertEqual(out["Wide"], [{"Key": "k", "Value": MARKER, "ResourceId": "r-1"}])
        self.assertEqual(out["Other"], doc["Other"])
        self.assertEqual(counts(w), {"Tags": 2, "Wide": 1})

    def test_tag_lists_below_a_list_path(self):
        doc = {"R": [{"Tags": [{"Key": "a", "Value": "1"}]}, {"Tags": [], "N": None}, {}]}
        out, w = walk(doc, "R[].Tags")
        self.assertEqual(out["R"][0]["Tags"], [{"Key": "a", "Value": MARKER}])
        self.assertEqual(out["R"][1], {"Tags": [], "N": None})
        self.assertEqual(counts(w), {"R[].Tags": 1})

    def test_an_empty_tag_list_is_kept_and_counts_zero(self):
        text = text_of({"Tags": []})
        self.assertEqual(e.withhold_output(text, ["Tags"]), (text, [{"path": "Tags", "count": 0}]))

    def test_absent_null_and_ending_at_null_count_zero_and_leave_the_text_alone(self):
        doc = {"A": None, "B": {"C": None}, "L": [None, {"D": None}], "S": None}
        text = json.dumps(
            doc, separators=(",", ":")
        )  # not the CLI's layout, so identity is visible
        paths = ["A", "A.x", "A[]", "A>x", "B.C", "B.C.d", "B.Z.d", "L[].D", "Q.R", "S>a"]
        got, w = e.withhold_output(text, paths)
        self.assertEqual(got, text)
        self.assertEqual(counts(w), dict.fromkeys(paths, 0))

    def test_a_document_with_no_match_is_returned_byte_for_byte(self):
        text = '{"Reservations":[ ],"Z" :  1 , "u": "\\u00e9"}\n\n'
        self.assertEqual(e.withhold_output(text, ["Reservations[].X"])[0], text)
        self.assertEqual(e.withhold_output(text, [])[0], text)

    def test_every_other_value_is_json_equal_after_a_match(self):
        doc = {
            "A": {"x": [1, 2.5, None, True, "s"], "é": "ü"},
            "Hop": json.dumps({"keep": [1, 2]}),
            "Enc": quote(json.dumps({"keep": 1}), safe=""),
            "Target": {"deep": ["x"]},
            "Esc": 'quote " and \\ and \n',
        }
        out, w = walk(doc, "Target")
        want = dict(doc, Target=MARKER)
        self.assertEqual(out, want)
        self.assertEqual(out["Hop"], doc["Hop"])
        self.assertEqual(counts(w), {"Target": 1})
        # non-ASCII stays as typed, not as \u escapes
        self.assertIn("é", e.withhold_output(text_of(dict(doc), ""), ["Target"])[0])

    def test_the_result_lists_each_path_once_sorted(self):
        doc = {"b": "x", "a": "y"}
        _, w = walk(doc, "b", "a", "a", "zz")
        self.assertEqual(
            w,
            [
                {"path": "a", "count": 1},
                {"path": "b", "count": 1},
                {"path": "zz", "count": 0},
            ],
        )

    def test_empty_output_is_not_refused_and_lists_every_path_at_zero(self):
        self.assertEqual(
            e.withhold_output("", ["B", "A"]),
            ("", [{"path": "A", "count": 0}, {"path": "B", "count": 0}]),
        )

    def test_output_that_is_not_one_json_value_is_refused(self):
        for text in (
            "not json",
            "{",
            "{} {}",
            '{"a":1}\n{"a":2}',
            '{"a":NaN}',
            '{"a":Infinity}',
            "   ",
            "\n",
            '{"a":1,}',
            "{'a':1}",
            "[1,2",
            "nul",
        ):
            with self.assertRaises(e.UnwithholdableOutput, msg=repr(text)):
                e.withhold_output(text, ["a"])

    def test_a_duplicate_object_key_is_refused_wherever_it_sits(self):
        # json.loads keeps the last key, so a first value could survive a zero-count walk
        inner = '{"d":"secret","d":null}'
        for text, path in (
            ('{"Description":"secret","Description":null}', "Description"),
            ('{"Description":"secret","Description":null}', "Other"),
            ('{"A":[{"x":1,"x":2}],"B":"s"}', "B"),
            ('{"A":{"d":1,"d":1}}', "A.d"),
            (json.dumps({"S": inner}), "S>d"),
            (json.dumps({"S": quote(inner, safe="")}), "S>d"),
            (json.dumps({"S": json.dumps({"T": inner})}), "S>T>d"),
        ):
            with self.assertRaises(e.UnwithholdableOutput, msg=text):
                e.withhold_output(text, [path])

    def test_a_deeply_nested_document_is_refused_not_crashed(self):
        text = "[" * 5000 + "]" * 5000
        with self.assertRaises(e.UnwithholdableOutput):
            e.withhold_output(text, ["a"])

    def test_a_hop_over_a_string_that_is_not_json_in_either_form_is_refused(self):
        for value in ("plain words", "", "{bad", "%7Bbad", "{'a': 1}", "%7B%22a%22%3A"):
            with self.assertRaises(e.UnwithholdableOutput, msg=repr(value)):
                e.withhold_output(text_of({"S": value}), ["S>a"])

    def test_a_hop_over_a_value_that_is_neither_a_string_nor_null_is_refused(self):
        for value in (12, 1.5, True, False, [], ["x"], {}, {"a": "b"}):
            with self.assertRaises(e.UnwithholdableOutput, msg=repr(value)):
                e.withhold_output(text_of({"S": value}), ["S>a"])
        text = text_of({"S": None})
        self.assertEqual(counts(e.withhold_output(text, ["S>a"])[1]), {"S>a": 0})

    def test_a_key_over_a_list_or_a_non_null_scalar_is_refused_at_any_position(self):
        for doc, path in (
            ({"A": [1]}, "A.B"),
            ({"A": [{"B": 1}]}, "A.B"),
            ({"A": "s"}, "A.B"),
            ({"A": 3}, "A.B"),
            ({"A": True}, "A.B"),
            ({"A": {"B": [1]}}, "A.B.C"),
            ({"A": [{"B": "s"}]}, "A[].B.C"),
            ({"A": [{"B": 1}, {"B": {"C": 1}}]}, "A[].B.C"),
            ({"S": json.dumps({"a": [1]})}, "S>a.b"),
            ([1], "x"),
            ("s", "x"),
            (5, "x"),
        ):
            with self.assertRaises(e.UnwithholdableOutput, msg=path):
                e.withhold_output(text_of(doc), [path])

    def test_a_list_segment_over_an_object_walks_it_as_one_item(self):
        statement = {"Effect": "Allow", "Condition": {"StringEquals": {"k": "v"}}}
        doc = {"Policy": {"Statement": statement}}
        text, withheld = e.withhold_output(text_of(doc), ["Policy.Statement[].Condition"])
        self.assertEqual(
            json.loads(text),
            {"Policy": {"Statement": {"Effect": "Allow", "Condition": "<withheld>"}}},
        )
        self.assertEqual(withheld, [{"path": "Policy.Statement[].Condition", "count": 1}])
        self.assertEqual(
            e.withheld_counts(text, ["Policy.Statement[].Condition"]),
            [{"path": "Policy.Statement[].Condition", "count": 1}],
        )
        # A list of statements is walked item by item as before.
        listed = {"Policy": {"Statement": [statement, statement]}}
        _, withheld = e.withhold_output(text_of(listed), ["Policy.Statement[].Condition"])
        self.assertEqual(withheld, [{"path": "Policy.Statement[].Condition", "count": 2}])
        # A statement without the key counts 0, as a list item without it does.
        _, withheld = e.withhold_output(text_of({"A": {"x": 1}}), ["A[].B"])
        self.assertEqual(withheld, [{"path": "A[].B", "count": 0}])

    def test_a_map_of_scalars_under_a_list_style_path_counts_zero(self):
        """The documented limit: one object cannot be told from a map of scalars."""
        doc = {"Tags": {"owner": "someone", "env": "prod"}}
        text, withheld = e.withhold_output(text_of(doc), ["Tags[].Value"])
        self.assertEqual((json.loads(text), withheld), (doc, [{"path": "Tags[].Value", "count": 0}]))

    def test_a_list_segment_refuses_an_object_it_cannot_walk_for_certain(self):
        for doc, path in (
            ({"A": {"B": 1}}, "A[]"),  # the path ends at the list step
            ({"A": {"B": 1}}, "A[][]"),
            ({"A": {"B": "{}"}}, "A[]>B"),
            # a map of items: the key is absent at this level but present deeper
            ({"A": [{"B": [{"C": "s1"}]}, {"B": {"x": {"C": "SECRET"}}}]}, "A[].B[].C"),
            ({"A": {"x": [{"B": "SECRET"}]}}, "A[].B"),
            # the key is present at the top level and again below it
            ({"X": {"Value": "a", "k2": {"Value": "SECRET"}}}, "X[].Value"),
            # the key two levels down
            ({"A": {"x": {"y": {"B": "SECRET"}}}}, "A[].B"),
            # a flat object holding the key: a map that would lose one value and keep the rest
            ({"X": {"Value": "v", "owner": "SECRET"}}, "X[].Value"),
            # the marker as a tagger's own value does not exempt the map at capture
            ({"X": {"Value": "<withheld>", "owner": "SECRET"}}, "X[].Value"),
        ):
            with self.subTest(path=path, doc=doc), self.assertRaises(e.UnwithholdableOutput):
                e.withhold_output(text_of(doc), [path])

    def test_a_list_segment_over_a_scalar_is_refused(self):
        for doc, path in (
            ({"A": "s"}, "A[]"),
            ({"A": 1}, "A[].B"),
            ({"A": False}, "A[]"),
            ({"A": [{"B": 2}]}, "A[].B[]"),
            ({"S": json.dumps({"a": 1})}, "S>a[]"),
            ({"S": json.dumps("t")}, "S>[]"),
            ("s", "[].a"),
        ):
            with self.assertRaises(e.UnwithholdableOutput, msg=path):
                e.withhold_output(text_of(doc), [path])

    def test_a_refusal_in_one_path_refuses_the_call_whatever_the_others_match(self):
        with self.assertRaises(e.UnwithholdableOutput):
            e.withhold_output(text_of({"A": "x", "B": 1}), ["A", "B.C"])

    def test_the_refusal_is_a_value_error_and_holds_no_part_of_the_output(self):
        self.assertTrue(issubclass(e.UnwithholdableOutput, ValueError))
        secret = "zqxjvkwpmr"
        for text, path in (
            ("{" + secret, "A"),
            (text_of({"S": secret}), "S>a"),
            (text_of({"S": secret}), "S.a"),
            (text_of({"S": secret}), "S[]"),
            (text_of({"S": 5, secret: secret}), "S>a"),
        ):
            with self.assertRaises(e.UnwithholdableOutput) as caught:
                e.withhold_output(text, [path])
            self.assertNotIn(secret, str(caught.exception))
            self.assertNotIn(secret, repr(caught.exception.args))
            self.assertIsNone(caught.exception.__context__)

    def test_a_malformed_path_is_a_plain_value_error(self):
        with self.assertRaises(ValueError) as caught:
            e.withhold_output("{}", ["a..b"])
        self.assertNotIsInstance(caught.exception, e.UnwithholdableOutput)

    def test_a_withheld_credential_becomes_the_marker_alone(self):
        key = "AKIA" + "ZQXJVKWPMRTNHGBS"  # split so secret scanners skip the fixture
        text, w = e.withhold_output(text_of({"A": {"k": key}}), ["A"])
        self.assertNotIn(key[4:], text)
        self.assertEqual(json.loads(text), {"A": MARKER})
        self.assertEqual(e.redact_text(text)[1], 0)


class StepsTests(unittest.TestCase):
    def test_steps_name_keys_list_hops_and_string_hops_in_order(self):
        self.assertEqual(
            e.withhold_path_steps("Events[].CloudTrailEvent>requestParameters.description"),
            ["Events", "[]", "CloudTrailEvent", ">", "requestParameters", "description"],
        )
        self.assertEqual(e.withhold_path_steps("[][].a"), ["[]", "[]", "a"])

    def test_a_path_outside_the_grammar_is_refused(self):
        bad = ("", ".", "a..b", "a.", ".a", ">", "a>", ">a", "a[", "a]", "a[0]", "a b")
        bad += ("a.[]", "a[]b", "a>>b", "a\x00", "a\n")
        for path in bad:
            with self.assertRaises(ValueError, msg=repr(path)):
                e.withhold_path_steps(path)


class TagCoverageMarkerTests(unittest.TestCase):
    """`tag_coverage.py` reports withheld tags apart from missing ones."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def run_tool(self, rows, *args):
        path = self.root / "resources.json"
        path.write_text(json.dumps(rows))
        out, err = io.StringIO(), io.StringIO()
        argv = ["tag_coverage", "--resources", str(path), *args]
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(sys, "argv", argv))
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            try:
                code = tag_coverage.main()
            except SystemExit as stop:
                code = stop.code
        return code, (json.loads(out.getvalue()) if out.getvalue() else err.getvalue())

    @staticmethod
    def row(ident, tags):
        return {"id": ident, "type": "instance", "tags": tags}

    def test_a_withheld_id_or_type_is_invalid_input(self):
        for row in (
            {"id": MARKER, "type": "instance", "tags": {}},
            {"id": "i-1", "type": MARKER, "tags": {}},
        ):
            with self.subTest(row=row):
                code, report = self.run_tool([row], "--tag", "track=run-1")
                self.assertEqual((code, report["errors"]), (1, ["invalid input"]))

    def test_the_marker_is_refused_as_a_required_value(self):
        rows = [self.row("i-1", {"track": MARKER})]
        for args in (
            ("--tag", "track=" + MARKER),
            ("--tag", "track=run-1", "--environment", MARKER, "--lane", "lane-a"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.run_tool(rows, *args), (2, '"invalid usage"\n'))

    def test_withheld_values_are_reported_as_withheld(self):
        lane = ("--environment", "lab", "--lane", "lane-a")
        cases = (
            ([self.row("i-1", {"track": MARKER})], ("--tag", "track=run-1")),
            ([self.row("i-1", [{"Key": "track", "Value": MARKER}])], ("--tag", "track=run-1")),
            ([self.row("i-1", MARKER)], ("--tag", "track=run-1")),
            (
                [self.row("i-1", {"environment": "lab", "lane": "lane-a", "Name": MARKER})],
                lane,
            ),
        )
        for rows, args in cases:
            with self.subTest(rows=rows):
                code, report = self.run_tool(rows, *args)
                self.assertEqual(code, 1)
                self.assertEqual(report["errors"], ["withheld tags"])
                self.assertEqual(report["info"]["withheld"], [{"id": "i-1", "type": "instance"}])
                self.assertEqual(report["info"]["missing"], [])

    def test_a_wrong_or_absent_value_is_missing_even_beside_a_withheld_one(self):
        rows = [
            self.row("i-1", {"track": MARKER, "owner": "other"}),
            self.row("i-2", {"owner": "me"}),
            self.row("i-3", {"track": "run-1", "owner": "me"}),
        ]
        code, report = self.run_tool(rows, "--tag", "track=run-1", "--tag", "owner=me")
        self.assertEqual(code, 1)
        self.assertEqual(report["errors"], ["missing tags"])
        self.assertEqual(
            [r["id"] for r in report["info"]["missing"]], ["i-1", "i-2"]
        )
        self.assertEqual(report["info"]["withheld"], [])
        both = [self.row("i-1", {"track": "x"}), self.row("i-2", {"track": MARKER})]
        code, report = self.run_tool(both, "--tag", "track=run-1")
        self.assertEqual(report["errors"], ["missing tags", "withheld tags"])
        self.assertEqual(self.run_tool([rows[2]], "--tag", "track=run-1")[0], 0)
