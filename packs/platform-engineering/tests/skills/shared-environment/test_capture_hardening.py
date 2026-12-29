"""Capture hardening on synthetic data: in-memory redaction, name redaction, scan gaps, step rules, untested controls."""

import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_capture import SCRIPTS, CaptureTests, aws, c, v

e = c.e
UPPER, MIXED = "GHJKMNPQRSTVWXYZ", "GHJKMNPQRSTVWXYZghjkmnpqrstvwxyz"


def distinct(alphabet: str, n: int, seed: int, extra: str = "", every: int = 3) -> str:
    """Fixed synthetic text with no hex letter, so a 4-character run cannot match a hash or a time.

    Every `every`-th character cycles through `extra` in order, and the value must hold each of
    those symbols; the rest are consonants drawn from `alphabet`.
    """
    rng = random.Random(seed)
    text = "".join(
        extra[i // every % len(extra)]
        if extra and i % every == every - 1
        else rng.choice(alphabet)
        for i in range(n)
    )
    assert set(extra) <= set(text), (extra, n, every)  # too short to hold every symbol fails here
    return text


KEYID = "ASIA" + distinct(UPPER, 16, 1, "234567", every=2)
TOKEN = "IQoJ" + distinct(MIXED, 120, 2, "/+=0123456789")
# free text, past any plausible length cap: only the IQoJ rule takes it
BARE_TOKEN = "IQoJ" + distinct(MIXED, 2000, 7, "/+=0123456789")
ACCESS = "AKIA" + distinct(UPPER, 16, 3, "234567", every=2)
SECRET = distinct(MIXED, 40, 4, "/+0123456789")  # 40 characters, the length of a real secret key
# The email's local part opens with 5 letters, then holds each separator real addresses use
# (. _ + -) between 6-character pieces, and every digit, so a rule that drops any of them leaves 4
# or more characters behind. The domain is three 8-character pieces holding every digit: the first
# two joined by '-' into one label, then a second label.
_LOCAL = [
    distinct(MIXED, 6, seed, digits, every=2)
    for seed, digits in ((5, "012"), (8, "34"), (11, "56"), (12, "78"), (13, "9"))
]
_DOMAIN = [
    distinct(MIXED, 8, seed, digits, every=2)
    for seed, digits in ((6, "0123"), (9, "4567"), (10, "89"))
]
EMAIL = (
    distinct(MIXED, 5, 14)
    + ".".join(_LOCAL[:2])
    + "_"
    + _LOCAL[2]
    + "+"
    + _LOCAL[3]
    + "-"
    + _LOCAL[4]
    + "@"
    + _DOMAIN[0]
    + "-"
    + _DOMAIN[1]
    + "."
    + _DOMAIN[2]
    + ".test"
)
# A leak of LEAK or more characters of a value's identifying part fails the run-folder check (a
# fixed ASIA, AKIA or IQoJ prefix and the email's '.test' ending are not counted; its '@' is).
# Redaction leaves none today, and 3 would risk chance matches.
LEAK = 4
# Glued link-local text. An earlier detector flagged a substring of it (e80::1...) as public and
# needed more redaction passes than redact_text allows, so the run stopped; the detector now reads a
# value as public only under its rule, so this text is not flagged and passes through untouched.
LINK_LOCAL = "fe80::1" * 4


def leak_runs(*parts: str) -> set:
    """Every LEAK-character run of each part."""
    return {part[i : i + LEAK] for part in parts for i in range(len(part) - LEAK + 1)}


def leaks_in_run_folder(run: Path, runs: set) -> dict:
    """The runs found in each file of the run folder, the chain included; empty when clean."""
    found = {}
    for path in run.rglob("*"):
        if path.is_file():
            data = path.read_text()
            hits = sorted(x for x in runs if x in data)
            if hits:
                found[str(path)] = hits
    return found


def cloudtrail_body() -> bytes:
    event = json.dumps({
        "userIdentity": {"type": "AssumedRole", "accessKeyId": KEYID, "sessionToken": TOKEN},
        # one rule each
        "requestParameters": {"description": "contact " + EMAIL, "note": "pasted " + BARE_TOKEN},
    })
    return json.dumps({
        "Events": [
            {
                "CloudTrailEvent": event,
                "Resources": [{"ResourceType": "AWS::IAM::AccessKey", "ResourceName": ACCESS}],
                "SecretAccessKey": SECRET,
            }
        ]
    }).encode()


class InMemoryRedactionTests(CaptureTests):
    def body_executor(self, body, stderr=b""):
        def run(argv, env, timeout):
            if "get-caller-identity" in argv:
                return self.executor(argv, env, timeout)
            self.calls.append((argv, env, timeout))
            return 0, body, stderr, False

        return run

    def written(self, run: Path) -> str:
        return "".join(p.read_text() for p in (run / "out").iterdir())

    def test_credentials_never_reach_the_run_folder_and_the_seal_needs_no_waiver(self):
        _, run, result = self.run_one(self.body_executor(cloudtrail_body()))
        self.assertTrue(result.ok, result.errors)
        text = self.written(run)
        self.assertIn("<redacted-", text)
        # Every file in the run folder, the chain included, for every LEAK-character run of each
        # value's identifying part (after a fixed ASIA, AKIA or IQoJ prefix; the email whole, '@'
        # included, without '.test'), so a shortened, capped or partly kept redaction fails too.
        parts = (KEYID[4:], TOKEN[4:], BARE_TOKEN[4:], ACCESS[4:], SECRET, EMAIL[: -len(".test")])
        self.assertEqual(leaks_in_run_folder(run, leak_runs(*parts)), {})
        rows = [json.loads(x) for x in (run / "chain.jsonl").read_text().splitlines()]
        call = next(x for x in rows if x["kind"] == "call")
        self.assertGreaterEqual(call["redactions"], 3)
        self.assertTrue(v.verify_capture(run, None).ok)
        sealed = c.seal_capture(run, self.root / "seal")  # no allow_unscanned: the output is clean
        self.assertTrue(sealed.ok, sealed.errors)

    def test_unredactable_output_is_refused_and_stops_the_run(self):
        self.plan["steps"] = [self.step, dict(self.step, label="second")]
        with patch.object(c.e, "redact_text", side_effect=ValueError("invalid input")):
            _, run, result = self.run_one(self.body_executor(cloudtrail_body()))
        self.assertFalse(result.ok)
        rows = [json.loads(x) for x in (run / "chain.jsonl").read_text().splitlines()]
        self.assertEqual(
            [x["reason"] for x in rows if x["kind"] == "refused"], ["unredactable-output"]
        )
        self.assertFalse([x for x in rows if x["kind"] == "call"])  # no second call after the stop
        self.assertEqual(list((run / "out").iterdir()), [])
        self.assertEqual(rows[-1]["status"], "invalid")
        self.assertEqual(sum(1 for argv, _, _ in self.calls if "describe-instances" in argv), 1)

    def test_output_the_real_redaction_cannot_clear_is_refused_and_stops_the_run(self):
        # the unpatched redact_text exhausts its three passes: its hit finder keeps reporting a hit
        def always_a_hit(text, listed, _raw=False, keep_prefix=None):
            return [(0, 1, "public-ip", "ip")]

        self.plan["steps"] = [self.step, dict(self.step, label="second")]
        with patch.object(c.e, "_matches", always_a_hit):
            _, run, result = self.run_one(self.body_executor(cloudtrail_body()))
        self.assertFalse(result.ok)
        rows = [json.loads(x) for x in (run / "chain.jsonl").read_text().splitlines()]
        self.assertEqual(
            [x["reason"] for x in rows if x["kind"] == "refused"], ["unredactable-output"]
        )
        self.assertFalse([x for x in rows if x["kind"] == "call"])  # no second call after the stop
        self.assertEqual(list((run / "out").iterdir()), [])
        self.assertEqual(rows[-1]["status"], "invalid")
        self.assertEqual(sum(1 for argv, _, _ in self.calls if "describe-instances" in argv), 1)

    def test_glued_link_local_text_is_not_flagged_and_does_not_stop_the_run(self):
        self.assertEqual(e.redact_text(LINK_LOCAL), (LINK_LOCAL, 0))
        self.plan["steps"] = [self.step, dict(self.step, label="second")]
        body = json.dumps({
            "Events": [{"CloudTrailEvent": json.dumps({"sourceIPAddress": LINK_LOCAL})}]
        }).encode()
        _, run, result = self.run_one(self.body_executor(body))
        self.assertTrue(result.ok, result.errors)
        rows = [json.loads(x) for x in (run / "chain.jsonl").read_text().splitlines()]
        self.assertFalse([x for x in rows if x["kind"] == "refused"])

    def test_the_verifier_reads_a_stopped_run_as_invalid_and_rejects_a_relabelled_one(self):
        with patch.object(c.e, "redact_text", side_effect=ValueError("invalid input")):
            _, run, _ = self.run_one(self.body_executor(cloudtrail_body()))
        checked = v.verify_capture(run, None)
        self.assertTrue(checked.ok, checked.errors)
        self.assertEqual(checked.info["end"]["status"], "invalid")
        # the same chain with its end row relabelled valid fails
        chain = run / "chain.jsonl"
        lines = chain.read_text().splitlines()
        end = json.loads(lines[-1])
        end["status"] = "valid"
        Path(run).chmod(0o700)
        Path(chain).chmod(0o600)
        chain.write_text(
            "\n".join(lines[:-1] + [json.dumps(end, sort_keys=True, separators=(",", ":"))]) + "\n"
        )
        self.assertFalse(v.verify_capture(run, None).ok)

    def test_the_run_folder_is_private_and_every_allowed_verb_reads(self):
        _, run, _ = self.run_one()
        self.assertEqual(run.stat().st_mode & 0o777, 0o700)
        self.assertEqual((run / "out").stat().st_mode & 0o777, 0o700)
        for service, verb in aws.ALLOW:
            self.assertIn(
                verb.split("-")[0], ("describe", "list", "get", "head", "lookup"), (service, verb)
            )
        for flag in ("--cli-input-json", "--cli-input-yaml", "--no-sign-request"):
            self.assertEqual(aws.check_step(dict(self.step, args=[flag]))[1], "global-option")

    def test_a_response_with_a_key_header_is_withheld_not_cut(self):
        body = (
            '{"a":"-----BEGIN ' + 'PRIVATE KEY-----","Reservations":[{"InstanceId":"i-1"}]}'
        ).encode()
        _, run, result = self.run_one(self.body_executor(body))
        self.assertFalse(result.ok)
        self.assertEqual(list((run / "out").iterdir()), [])
        self.assertIn("unredactable-output", (run / "chain.jsonl").read_text())

    def test_non_utf8_output_is_withheld(self):
        _, run, result = self.run_one(self.body_executor(b"\xff\xfe" + KEYID.encode()))
        self.assertFalse(result.ok)
        self.assertEqual(list((run / "out").iterdir()), [])
        self.assertIn("unredactable-output", (run / "chain.jsonl").read_text())

    def test_stderr_bytes_never_reach_the_run_folder(self):
        marker = b"STDERR-MARKER-" + KEYID.encode()
        _, run, result = self.run_one(self.body_executor(b'{"Reservations":[]}', stderr=marker))
        self.assertTrue(result.ok)
        for path in run.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"STDERR-MARKER", path.read_bytes(), path)
                self.assertNotIn(KEYID.encode(), path.read_bytes(), path)

    def test_seal_refuses_dirty_output_without_the_waiver(self):
        with patch.object(
            c.e, "redact_text", side_effect=lambda text, listed=(), keep_prefix=None: (text, 0)
        ):
            _, run, result = self.run_one(self.body_executor(cloudtrail_body()))
        self.assertTrue(result.ok)
        self.assertFalse(c.seal_capture(run, self.root / "seal-a").ok)
        self.assertTrue(c.seal_capture(run, self.root / "seal-b", allow_unscanned=True).ok)

    def test_a_chain_without_its_final_newline_is_refused(self):
        _, run, _ = self.run_one()
        chain = run / "chain.jsonl"
        data = chain.read_bytes()
        Path(run).chmod(0o700)
        Path(chain).chmod(0o600)
        chain.write_bytes(data.rstrip(b"\n"))
        self.assertFalse(v.verify_capture(run, None).ok)
        chain.write_bytes(data)
        self.assertTrue(v.verify_capture(run, None).ok)


class StepRuleTests(unittest.TestCase):
    step = {"label": "x", "service": "ec2", "verb": "describe-instances", "args": []}

    def check(self, **kw):
        return aws.check_step(dict(self.step, **kw))

    def test_repeated_flags_skeleton_and_placeholders(self):
        self.assertEqual(
            self.check(args=["--max-items", "1", "--max-items", "2"])[1], "repeated-flag"
        )
        self.assertEqual(
            self.check(args=["--max-items=1", "--max-items", "2"])[1], "repeated-flag"
        )
        self.assertEqual(self.check(args=["--max-items", "1", "--page-size", "2"])[1], "ok")
        for flag in (
            "--generate-cli-skeleton",
            "--generate-cli-skeleton=input",
            "--generate",
            "--gen",
        ):
            self.assertEqual(self.check(args=[flag])[1], "global-option", flag)
        self.assertEqual(self.check(args=["--instance-ids", "{INSTANCE_ID}"])[1], "placeholder")
        self.assertEqual(self.check(args=["--filters", "Name=x,Values={ID}"])[1], "placeholder")
        self.assertEqual(
            self.check(args=["--query", "a[{x}]"])[1], "ok"
        )  # only an upper-case token is a placeholder

    def test_missing_args_and_logs_and_lake_queries_are_refused(self):
        missing = dict(self.step)
        del missing["args"]
        self.assertEqual(aws.check_step(missing), (False, "bad-step"))
        self.assertEqual(aws.check_step(dict(self.step, args=None))[1], "bad-step")
        for service, verb in (
            ("cloudtrail", "start-query"),
            ("logs", "start-query"),
            ("logs", "filter-log-events"),
        ):
            self.assertNotEqual(
                aws.check_step(dict(self.step, service=service, verb=verb, args=[]))[0], True
            )
        self.assertEqual(
            aws.check_step(dict(self.step, service="logs", verb="start-query"))[1], "not-allowed"
        )
        lake = ["--query-statement", "SELECT 1 WHERE eventTime > 1"]
        for verb in ("start-query", "get-query-results", "describe-query", "cancel-query"):
            self.assertEqual(
                aws.check_step(dict(self.step, service="cloudtrail", verb=verb, args=lake))[1],
                "not-allowed",
                verb,
            )


class NameRedactionTests(unittest.TestCase):
    def clean(self, text, kept=(), gone=()):
        out, count = e.redact_text(text)
        self.assertEqual(e.scan_text(out), [], out)
        self.assertTrue(e.scan_text(text), "the raw input must be flagged: " + text)
        for word in gone:
            self.assertNotIn(word, out)
        for word in kept:
            self.assertIn(word, out)
        self.assertGreater(count, 0)
        return out

    def test_session_and_user_names(self):
        self.clean(
            "arn:aws:sts::111111111111:assumed-role/lab-role/jane.doe", ["lab-role"], ["jane"]
        )
        self.clean(
            "arn:aws:sts::111111111111:assumed-role/lab-role/jane.doe@example.org", [], ["jane"]
        )  # the email pattern takes it whole
        self.clean(
            "arn:aws:sts::111111111111:assumed-role/AWSReservedSSO_Admin_0123/jane.doe",
            ["AWSReservedSSO_Admin_0123"],
            ["jane"],
        )
        self.clean("arn:aws:iam::111111111111:user/division/team/alice", ["division"], ["alice"])
        self.clean("arn:aws:sts::111111111111:federated-user/bob", [], ["bob"])
        self.clean("AROA" + "A" * 17 + ":carol", [], ["carol"])
        self.clean('{"userName": "dave", "other": 1}', [], ["dave"])
        for key in ("Username", "UserName", "roleSessionName", "sessionName"):
            self.clean(f'{{"{key}": "erin"}}', [], ["erin"])
        self.clean("rolesessionname=frank&x=1", ["&x=1"], ["frank"])

    def test_issuer_role_and_role_arns_are_kept(self):
        for text in ("arn:aws:iam::111111111111:role/lab-role", '{"sourceIdentity": "build-bot"}'):
            out, _ = e.redact_text(text)
            self.assertIn("lab-role" if "role/" in text else "build-bot", out)
        # a session name is a person or session label: it is redacted whatever its prefix
        out, count = e.redact_text("arn:aws:sts::123456789012:assumed-role/lab-role/nf-window-1")
        self.assertGreater(count, 0)
        self.assertNotIn("nf-window-1", out)
        self.assertIn("lab-role", out)
        out, _ = e.redact_text("AROA" + "A" * 17 + ":nf-window-1")
        self.assertNotIn("nf-window-1", out)
        event = (
            '{"userIdentity":{"type":"AssumedRole","sessionContext":{"sessionIssuer":{"type":"Role",'
            '"arn":"arn:aws:iam::111111111111:role/lab-role","userName":"lab-role"}}}}'
        )
        self.assertNotIn("user-name", [k for _, k in e.scan_text(event)])
        self.assertIn('"userName":"lab-role"', e.redact_text(event)[0])
        # an IAM user's own userName outside a sessionIssuer object is still redacted
        out = self.clean('{"userIdentity":{"type":"IAMUser","userName":"gina"}}', [], ["gina"])
        self.assertNotIn("gina", out)
        # an issuer name that does not match the issuer role ARN is not kept
        self.clean(
            '{"sessionIssuer":{"arn":"arn:aws:iam::111111111111:role/lab-role","userName":"hank"}}',
            ["lab-role"],
            ["hank"],
        )


class MoreShapesTests(unittest.TestCase):
    def test_other_principal_ids_and_iam_user_resources(self):
        for ident in (
            '{"principalId":"111111111111:ivan"}',
            '{"principalId":"saml-provider:judy@corp"}',
            '{"ResourceType":"AWS::IAM::User","ResourceName":"karl"}',
            '{"ResourceName":"liam","ResourceType":"AWS::IAM::User"}',
        ):
            out, count = e.redact_text(ident)
            self.assertGreater(count, 0, ident)
            self.assertEqual(e.scan_text(out), [])
            self.assertTrue(e.scan_text(ident), ident)
            for word in ("ivan", "judy", "karl", "liam"):
                self.assertNotIn(word, out)
            json.loads(out)
        out, count = e.redact_text('{"principalId":"123456789012:nf-window-1"}')
        self.assertGreater(count, 0)
        self.assertNotIn("nf-window-1", out)
        keep = '{"Resources":[{"ResourceType":"AWS::EC2::Instance","ResourceName":"i-0abc"}]}'
        self.assertEqual(e.redact_text(keep), (keep, 0))
        escaped = json.dumps({"CloudTrailEvent": '{"principalId":"111111111111:mona"}'})
        self.assertNotIn("mona", e.redact_text(escaped)[0])

    def test_comma_names_escapes_sso_issuers_and_display_names(self):
        for text, name in (
            ("arn:aws:sts::111111111111:assumed-role/lab-role/first,second", "second"),
            ("AROA" + "A" * 17 + ":first,second", "second"),
            ("arn:aws-cn:sts::111111111111:assumed-role/lab-role/nora", "nora"),
            ("arn:aws-us-gov:iam::111111111111:user/olga", "olga"),
            ('{"Owner":{"DisplayName":"pete"}}', "pete"),
            (json.dumps("line\nrolesessionname=quinn&x"), "quinn"),
            (json.dumps("line\tuser_name=rita"), "rita"),
        ):
            out, count = e.redact_text(text)
            self.assertGreater(count, 0, text)
            self.assertNotIn(name, out)
            self.assertEqual(e.scan_text(out), [])
        for text in ("first,second",):
            self.assertNotIn(
                "second",
                e.redact_text("arn:aws:sts::111111111111:assumed-role/lab-role/" + text)[0],
            )
        # a redaction never splits a JSON escape: the output still parses
        escaped = json.dumps({"a": "x\nuser@example.org\ty", "b": "p\nrolesessionname=sam"})
        out = e.redact_text(escaped)[0]
        self.assertEqual(sorted(json.loads(out)), ["a", "b"])
        self.assertIn("\\n<redacted-email>", out)
        # an SSO issuer (the role ARN has a path) keeps its role name; an unrelated name beyond the 600-character window does not
        sso = (
            '{"sessionIssuer":{"arn":"arn:aws:iam::111111111111:role/aws-reserved/sso.amazonaws.com/AWSReservedSSO_X_1",'
            '"userName":"AWSReservedSSO_X_1"}}'
        )
        self.assertEqual(e.redact_text(sso), (sso, 0))
        far = (
            '{"sessionIssuer":{"arn":"arn:aws:iam::111111111111:role/AWSX"}'
            + " " * 700
            + '"userName":"AWSX"}'
        )
        self.assertNotIn('"userName":"AWSX"', e.redact_text(far)[0])
        # the issuer rule applies to userName only: a session name equal to the role name is still redacted
        self.assertNotIn(
            "lab-role",
            e.redact_text(
                '{"sessionIssuer":{"arn":"arn:aws:iam::111111111111:role/lab-role"},"roleSessionName":"lab-role"}'
            )[0].split('"roleSessionName"')[1],
        )

    def test_resource_type_names_are_not_taken_for_ipv6(self):
        text = '{"ResourceType":"AWS::EC2::Instance","x":"AWS::IAM::Role"}'
        self.assertEqual(e.redact_text(text), (text, 0))
        for text in (
            "peer::2600:1f18:abcd::1",
            "id=x::2600:1f18::1",
            "net 2600:1f18::Zone",
            "g::2600:1f18:abcd::1",
        ):  # still addresses
            self.assertIn("public-ipv6", [k for _, k in e.scan_text(text)], text)
            self.assertNotIn("2600", e.redact_text(text)[0])
        self.assertIn("public-ipv6", [k for _, k in e.scan_text("addr 2600:1f18:abcd::1 here")])
        self.assertIn("public-ipv6", [k for _, k in e.scan_text('{"ip":"2600:1f18:abcd::1"}')])

    def test_aws_type_names_stay_whole_and_escapes_stay_valid(self):
        for kind in (
            "AWS::IAM::AccessKey",
            "AWS::STS::AssumedRole",
            "AWS::S3::Bucket",
            "AWS::DynamoDB::Table",
            "AWS::EC2::Instance",
        ):
            text = json.dumps({"ResourceType": kind})
            self.assertEqual(e.redact_text(text), (text, 0), kind)
            self.assertEqual(e.scan_text(text), [])
        for arn in (
            "arn:aws:iam::aws:policy/ReadOnlyAccess",
            "arn:aws:s3:::my-bucket",
            "arn:aws:s3:::cdk-hnb659fds-assets-1/*",
            "arn:aws:s3:::data-lake",
            "arn:aws:sns:us-east-1::topic",
            "arn:aws-cn:iam::aws:policy/x",
        ):
            text = json.dumps({"PolicyArn": arn})
            self.assertEqual(e.redact_text(text), (text, 0), arn)
            self.assertEqual(e.scan_text(text), [], arn)
        self.assertEqual(
            e.scan_text("Foo::EC2::Xyz"), []
        )  # an identifier glued by `::` on both sides
        self.assertIn(
            "public-ipv6", [k for _, k in e.scan_text("arn:aws:s3:::bucket/2600:1f18:abcd::1")]
        )  # the resource part is not exempt
        # an address next to a type name is still flagged
        self.assertIn(
            "public-ipv6", [k for _, k in e.scan_text("AWS::IAM::Role 2600:1f18:abcd::1")]
        )
        # a name or email that starts on a \u-escaped character, nested one and two levels deep, leaves parseable JSON
        for inner in (
            json.dumps({"userName": "\u00c9lodie"}),
            json.dumps({"note": "\u00c9mail@example.org"}),
            json.dumps({"userName": "x\ny"}),
        ):
            for depth in (1, 2, 3):
                text = inner
                for _ in range(depth):
                    text = json.dumps({"CloudTrailEvent": text})
                out, count = e.redact_text(text)
                self.assertGreater(count, 0, text)
                value = json.loads(out)
                for _ in range(depth):
                    value = json.loads(value["CloudTrailEvent"])
                self.assertEqual(e.scan_text(out), [])

    def test_a_private_key_never_survives_behind_a_removed_header(self):
        body = "KEYBODYLINE" * 10
        for text in (
            "-----BEGIN "
            + "PGP PRIVATE KEY BLOCK-----\n"
            + body
            + "\n-----END "
            + "PGP PRIVATE KEY BLOCK-----\ntail",
            "x -----BEGIN " + "RSA PRIVATE KEY-----\n" + body,  # no END line at all
            "x -----BEGIN "
            + "PRIVATE KEY-----\n"
            + "A" * 20000
            + "\n-----END "
            + "PRIVATE KEY-----",
        ):  # END too far
            out, _ = e.redact_text(text)
            self.assertNotIn("KEYBODY", out)
            self.assertNotIn("AAAAAAAAAA", out)
            self.assertEqual(e.scan_text(out), [])
        self.assertIn(
            "tail",
            e.redact_text(
                "-----BEGIN "
                + "PGP PRIVATE KEY BLOCK-----\nb\n-----END "
                + "PGP PRIVATE KEY BLOCK-----\ntail"
            )[0],
        )

    def test_saml_subject_federated_user_resource_and_a_key_in_a_response(self):
        for text, name in (
            ('{"responseElements":{"subject":"sasha","subjectType":"persistent"}}', "sasha"),
            ('{"ResourceType":"AWS::STS::FederatedUser","ResourceName":"tess"}', "tess"),
            ('{"subjectFromWebIdentityToken":"uma"}', "uma"),
        ):
            out, count = e.redact_text(text)
            self.assertGreater(count, 0, text)
            self.assertNotIn(name, out)
            json.loads(out)

    def test_repeated_key_headers_cost_one_pass(self):
        import time

        hostile = ("-----BEGIN " + "PRIVATE KEY-----\n") * 40000
        start = time.monotonic()
        out, _ = e.redact_text(hostile)
        self.assertLess(time.monotonic() - start, 5)
        self.assertEqual(e.scan_text(out), [])


FAKE_AUTH = (
    "AWS4-HMAC-SHA256 Credential=FAKEKEY/20260101/us-east-1/ec2/aws4_request, Signature="
    + "f" * 64
)
FAKE_SESSION = "FwoGZXIvYXdzE" + "z" * 60
RID1, RID2 = "11111111-2222-3333-4444-555555555555", "ABCDEF0123456789"
PLANT = "2026-01-01 12:00:00,123 - MainThread - botocore.parsers - DEBUG - Response headers: {'x-amzn-RequestId': '99999999-8888-7777-6666-555555555555'}"


LOG = "2026-01-01 12:00:00,123 - MainThread - botocore.%s - DEBUG - "


def debug_stderr(planted: str = "") -> bytes:
    return (
        LOG % "endpoint"
        + f"Request headers: {{'Authorization': '{FAKE_AUTH}', 'X-Amz-Security-Token': '{FAKE_SESSION}'}}\n"
        + LOG % "parsers"
        + f"Response headers: {{'x-amzn-RequestId': '{RID1}', 'Date': 'x'}}\n"
        + LOG % "parsers"
        + f'Response body:\nb\'{{"Tags": "{planted}"}}\'\n'
        + LOG % "parsers"
        + f"Response headers: {{'x-amz-request-id': '{RID2}'}}\n"
    ).encode()


class RequestIdTests(CaptureTests):
    def debug_executor(self, argv, env, timeout):
        if "get-caller-identity" in argv:
            return self.executor(argv, env, timeout)
        self.calls.append((argv, env, timeout))
        return 0, b'{"Reservations":[]}', debug_stderr() if "--debug" in argv else b"", False

    def call_row(self, run):
        return next(
            json.loads(x)
            for x in (run / "chain.jsonl").read_text().splitlines()
            if '"kind":"call"' in x
        )

    def test_request_ids_are_recorded_and_the_debug_stream_never_reaches_disk(self):
        _, run, result = self.run_one(self.debug_executor)
        self.assertTrue(result.ok, result.errors)
        row = self.call_row(run)
        self.assertEqual(row["request_ids"], [RID1, RID2])
        self.assertNotIn("stderr_sha256", row)  # nothing derived from the stream, not even a hash
        self.assertEqual(
            [a[-1] for a, _, _ in self.calls if "describe-instances" in a], ["--debug"]
        )
        self.assertFalse(
            any("--debug" in a for a, _, _ in self.calls if "get-caller-identity" in a)
        )
        for path in run.rglob("*"):
            if path.is_file():
                data = path.read_bytes()
                for secret in (FAKE_AUTH, FAKE_SESSION, "FAKEKEY", "f" * 64, "Signature"):
                    self.assertNotIn(secret.encode(), data, path)
        self.assertTrue(v.verify_capture(run, None).ok)

    def test_request_id_pattern_takes_only_the_id_headers(self):
        self.assertEqual(c.request_ids(debug_stderr()), [RID1, RID2])
        self.assertEqual(
            c.request_ids(
                b"X-Amz-Security-Token: " + FAKE_SESSION.encode() + b" x-amz-id-2: abcdefghijkl"
            ),
            [],
        )
        self.assertEqual(
            c.request_ids(
                (LOG % "parsers" + "Response headers: {'x-amzn-RequestId': 'short'}").encode()
            ),
            [],
        )
        self.assertEqual(
            c.request_ids(
                (
                    LOG % "parsers"
                    + "Response headers: {'x-amzn-RequestId': 'not an id at all!!'}"
                ).encode()
            ),
            [],
        )
        self.assertEqual(
            c.request_ids(
                b"Response headers: {'x-amzn-RequestId': '11111111-2222-3333-4444-555555555555'}"
            ),
            [],
        )  # no log prefix
        good = (LOG % "parsers") + f"Response headers: {{'x-amzn-RequestId': '{RID1}'}}"
        self.assertEqual(
            c.request_ids(("mid-line text " + good).encode()), []
        )  # the record must start its line
        self.assertEqual(
            c.request_ids((good + " trailing text").encode()), []
        )  # and end with the header dict
        self.assertEqual(c.request_ids(good.encode()), [RID1])
        for bad in (
            "abcdefghijklmnopqr",
            "ABCDEFGH",
            "A" * 25,
            "ABCDEF0123456789".lower(),
        ):  # lower case, too short or too long
            self.assertEqual(
                c.request_ids(
                    (
                        (LOG % "parsers") + f"Response headers: {{'x-amzn-RequestId': '{bad}'}}"
                    ).encode()
                ),
                [],
                bad,
            )
        self.assertEqual(
            c.request_ids(
                (
                    (LOG % "parsers") + f"Response headers: {{'X-Amzn-Requestid': '{RID1}'}}"
                ).encode()
            ),
            [RID1],
        )

    def test_text_in_a_response_body_cannot_plant_or_crowd_out_request_ids(self):
        # a tag value that holds a log-looking line, once in the body and many times to crowd the cap
        planted_body = (LOG % "parsers") + "Response body:\nb'" + PLANT + "'\n"
        self.assertEqual(
            c.request_ids((planted_body + debug_stderr(PLANT).decode()).encode()), [RID1, RID2]
        )
        crowd = ("Response body:\nb'" + (PLANT + "\\n") * 300 + "'\n").encode() + debug_stderr()
        self.assertEqual(c.request_ids(crowd), [RID1, RID2])
        many = b"".join(
            (LOG % "parsers").encode()
            + b"Response headers: {'x-amzn-RequestId': '%s'}\n" % RID1.encode()
            for _ in range(300)
        )
        self.assertEqual(len(c.request_ids(many)), 200)

    def test_every_exit_of_the_executor_ends_the_child(self):
        import selectors

        procs = []
        real = subprocess.Popen

        def spy(*a, **kw):
            procs.append(real(*a, **kw))
            return procs[-1]

        sleeper = [sys.executable, "-I", "-c", "import time; time.sleep(60)"]
        with (
            patch.object(c.subprocess, "Popen", side_effect=spy),
            patch.object(selectors.DefaultSelector, "select", side_effect=RuntimeError("boom")),
            self.assertRaises(RuntimeError),  # an exception inside the read loop
        ):
            c.default_executor(sleeper, dict(os.environ), 20)
        self.assertIsNotNone(procs[-1].poll())
        self.assertTrue(procs[-1].stdout.closed and procs[-1].stderr.closed)  # no fd is left open
        with patch.object(c.subprocess, "Popen", side_effect=spy):  # the timeout
            self.assertEqual(c.default_executor(sleeper, dict(os.environ), 0.5)[3], True)
        self.assertIsNotNone(procs[-1].poll())
        noisy = [
            sys.executable,
            "-I",
            "-c",
            'import sys, time; sys.stderr.write("xx"); sys.stderr.flush(); time.sleep(60)',
        ]
        with (
            patch.object(c.subprocess, "Popen", side_effect=spy),
            patch.object(c, "STDERR_LIMIT", 1),
            self.assertRaises(c.OutputLimit),
        ):
            c.default_executor(noisy, dict(os.environ), 20)  # the byte limit
        self.assertIsNotNone(procs[-1].poll())

    def test_a_helper_process_the_cli_started_dies_with_it(self):
        import tempfile
        import time

        with tempfile.TemporaryDirectory() as tmp:
            pidfile = Path(tmp) / "pid"
            script = (
                "import subprocess, sys, time\n"
                'p = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(60)"])\n'
                'open(sys.argv[1], "w").write(str(p.pid))\n'
                'sys.stderr.write("xx"); sys.stderr.flush(); time.sleep(60)\n'
            )
            with patch.object(c, "STDERR_LIMIT", 1), self.assertRaises(c.OutputLimit):
                c.default_executor(
                    [sys.executable, "-I", "-c", script, str(pidfile)], dict(os.environ), 20
                )
            pid = int(pidfile.read_text())
            for _ in range(50):
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.1)
            else:
                os.kill(pid, 9)
                self.fail("the helper process survived the executor")

    def test_a_helper_left_by_a_cli_that_exited_first_is_killed_and_the_call_still_returns(self):
        import tempfile
        import time

        with tempfile.TemporaryDirectory() as tmp:
            pidfile = Path(tmp) / "pid"
            script = (
                "import subprocess, sys\n"
                'p = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(60)"])\n'  # inherits both pipes
                'open(sys.argv[1], "w").write(str(p.pid))\n'
                'sys.stdout.write("done"); sys.stdout.flush()\n'
            )
            started = time.monotonic()
            code, out, _, timed = c.default_executor(
                [sys.executable, "-I", "-c", script, str(pidfile)], dict(os.environ), 30
            )
            self.assertEqual((code, out, timed), (0, b"done", False))
            self.assertLess(time.monotonic() - started, 10)
            pid = int(pidfile.read_text())
            for _ in range(50):
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.1)
            else:
                os.kill(pid, 9)
                self.fail("the helper survived")

    def test_output_over_the_limit_is_refused_and_stops_the_run(self):
        self.plan["steps"] = [self.step, dict(self.step, label="second")]

        def run(argv, env, timeout):
            if "get-caller-identity" in argv:
                return self.executor(argv, env, timeout)
            raise c.OutputLimit()

        _, rundir, result = self.run_one(run)
        self.assertFalse(result.ok)
        rows = [json.loads(x) for x in (rundir / "chain.jsonl").read_text().splitlines()]
        self.assertEqual([x["reason"] for x in rows if x["kind"] == "refused"], ["output-limit"])
        self.assertEqual(rows[-1]["status"], "invalid")
        self.assertTrue(v.verify_capture(rundir, None).ok)

    def test_default_executor_bounds_both_pipes_and_the_clock(self):
        script = 'import sys; sys.stdout.write("o" * 10); sys.stderr.write("e" * 10)'
        self.assertEqual(
            c.default_executor([sys.executable, "-I", "-c", script], dict(os.environ), 20),
            (0, b"o" * 10, b"e" * 10, False),
        )
        with patch.object(c, "STDERR_LIMIT", 5), self.assertRaises(c.OutputLimit):
            c.default_executor([sys.executable, "-I", "-c", script], dict(os.environ), 20)
        with patch.object(c, "STDOUT_LIMIT", 5), self.assertRaises(c.OutputLimit):
            c.default_executor([sys.executable, "-I", "-c", script], dict(os.environ), 20)
        self.assertEqual(
            c.default_executor(
                [sys.executable, "-I", "-c", "import time; time.sleep(30)"], dict(os.environ), 0.5
            )[3],
            True,
        )


class HeadAndFieldTests(RequestIdTests):
    def test_the_head_is_reported_pinned_in_the_seal_and_fields_are_recorded(self):
        self.step["purpose"] = "list the instances"
        heads = []
        plan = self.frozen()
        run = self.root / "run"
        result = c.run_capture(
            plan,
            self.profile,
            run,
            self.debug_executor,
            on_head=lambda seq, head: heads.append((seq, head)),
        )
        self.assertTrue(result.ok, result.errors)
        last = (run / "chain.jsonl").read_bytes().split(b"\n")[-2] + b"\n"
        self.assertEqual(result.info["head"], e.sha256_hex(last))
        self.assertEqual([s for s, _ in heads], list(range(1, len(heads) + 1)))
        self.assertEqual(heads[-1][1], result.info["head"])
        checked = v.verify_capture(run, plan)
        self.assertEqual(checked.info["head"], result.info["head"])
        row = self.call_row(run)
        self.assertEqual(
            (row["step"], row["purpose"], row["redactions"]), (0, "list the instances", 0)
        )
        self.assertIsInstance(row["elapsed_ms"], int)
        sealed = c.seal_capture(run, self.root / "seal")
        self.assertTrue(sealed.ok, sealed.errors)
        meta = json.loads((self.root / "seal" / "SEAL.json").read_bytes())
        self.assertEqual(
            (meta["subject"], meta["subject_head_sha256"]), ("chain.jsonl", result.info["head"])
        )
        self.assertEqual(meta["subject_sha256"], e.sha256_hex((run / "chain.jsonl").read_bytes()))

    def test_a_call_that_exits_zero_with_no_request_ids_is_marked_and_counted(self):
        def plain(argv, env, timeout):
            return self.executor(argv, env, timeout)  # no debug stream at all

        _, run, _ = self.run_one(plain)
        row = self.call_row(run)
        self.assertEqual((row["request_ids"], row["request_ids_missing"]), ([], True))
        self.assertEqual(v.verify_capture(run, None).info["request_ids_missing"], 1)
        # a call that carries IDs is not marked, and a failed call is not marked either
        self.root = Path(tempfile.mkdtemp(dir=self.root))
        _, run2, _ = self.run_one(self.debug_executor)
        self.assertNotIn("request_ids_missing", self.call_row(run2))
        self.assertEqual(v.verify_capture(run2, None).info["request_ids_missing"], 0)

        def failing(argv, env, timeout):
            return (
                (1, b"{}", b"", False)
                if "describe-instances" in argv
                else self.executor(argv, env, timeout)
            )

        self.root = Path(tempfile.mkdtemp(dir=self.root))
        _, run3, _ = self.run_one(failing)
        self.assertNotIn("request_ids_missing", self.call_row(run3))

    def test_elapsed_ms_is_measured(self):
        import time

        def slow(argv, env, timeout):
            if "get-caller-identity" not in argv:
                time.sleep(0.3)
            return self.debug_executor(argv, env, timeout)

        _, run, _ = self.run_one(slow)
        self.assertTrue(250 <= self.call_row(run)["elapsed_ms"] < 5000)

    def test_limits_and_step_indexes(self):
        self.assertEqual((c.STDOUT_LIMIT, c.STDERR_LIMIT), (64 << 20, 16 << 20))
        self.plan["steps"] = [self.step, dict(self.step, label="second")]
        _, run, _ = self.run_one(self.debug_executor)
        rows = [json.loads(x) for x in (run / "chain.jsonl").read_text().splitlines()]
        self.assertEqual([x["step"] for x in rows if x["kind"] == "call"], [0, 1])

    def test_the_head_is_printed_by_the_cli_run(self):
        import contextlib
        import io

        err = io.StringIO()
        plan = self.frozen()
        with (
            contextlib.redirect_stderr(err),
            patch.object(c.shutil, "which", return_value="aws"),
            patch.object(c, "run_capture", wraps=c.run_capture) as spy,
        ):
            callback = None

            def fake(*a, **kw):
                nonlocal callback
                callback = kw["on_head"]
                callback(1, "h" * 64)
                return c.Report()

            spy.side_effect = fake
            with patch.object(
                sys,
                "argv",
                [
                    "capture",
                    "run",
                    "--plan",
                    str(plan),
                    "--profile",
                    "x",
                    "--run-dir",
                    str(self.root / "r"),
                ],
            ):
                c.main()
        self.assertEqual(json.loads(err.getvalue().splitlines()[0]), {"seq": 1, "head": "h" * 64})

    def test_a_chain_line_that_is_not_canonical_json_is_refused(self):
        _, run, _ = self.run_one()
        chain = run / "chain.jsonl"
        Path(run).chmod(0o700)
        Path(chain).chmod(0o600)
        prev, out = "0" * 64, []
        for line in chain.read_text().splitlines():
            row = json.loads(line)
            row["prev"] = prev
            raw = (
                json.dumps(row, sort_keys=True) + "\n"
            ).encode()  # spaces after separators: valid JSON, not canonical
            prev = e.sha256_hex(raw)
            out.append(raw)
        chain.write_bytes(b"".join(out))
        self.assertFalse(v.verify_capture(run, None).ok)

    def rechain(self, run, mutate):
        chain = run / "chain.jsonl"
        Path(run).chmod(0o700)
        Path(chain).chmod(0o600)
        prev, out = "0" * 64, []
        for line in chain.read_text().splitlines():
            row = json.loads(line)
            if row["kind"] == "call":
                mutate(row)
            row["prev"] = prev
            raw = (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()
            prev = e.sha256_hex(raw)
            out.append(raw)
        chain.write_bytes(b"".join(out))

    def test_the_verifier_derives_request_ids_missing_instead_of_trusting_it(self):
        for label, mutate in (
            ("hidden", lambda r: r.pop("request_ids_missing", None)),
            ("invented", lambda r: r.update(request_ids_missing=True)),
            ("wrong type", lambda r: r.update(request_ids_missing=1)),
        ):
            self.root = Path(tempfile.mkdtemp(dir=self.root))
            _, run, _ = self.run_one(
                self.debug_executor
                if label != "hidden"
                else (lambda a, e_, t: self.executor(a, e_, t))
            )
            self.rechain(run, mutate)
            self.assertFalse(v.verify_capture(run, None).ok, label)

    def test_purpose_is_scanned_and_field_types_are_checked(self):
        for purpose in ("mail jane@example.org", "x" * 201, 5):
            self.assertEqual(
                aws.check_step(dict(self.step, purpose=purpose))[1], "bad-purpose", purpose
            )
        self.assertEqual(
            aws.check_step(dict(self.step, purpose="list the instances")), (True, "ok")
        )
        _, run, _ = self.run_one(self.debug_executor)
        chain = run / "chain.jsonl"
        Path(run).chmod(0o700)
        Path(chain).chmod(0o600)
        for key, bad in (
            ("request_ids", "x"),
            ("request_ids", [1]),
            ("step", "a"),
            ("elapsed_ms", 1.5),
            ("purpose", 3),
        ):
            prev, out = "0" * 64, []
            for line in chain.read_text().splitlines():
                row = json.loads(line)
                if row["kind"] == "call":
                    row[key] = bad
                row["prev"] = prev
                raw = e.canonical(row) + b"\n"
                prev = e.sha256_hex(raw)
                out.append(raw)
            tampered = run.parent / (
                "t-" + key + str(bad).replace(".", "_").replace("[", "").replace("]", "")
            )
            __import__("shutil").copytree(run, tampered)
            (tampered / "chain.jsonl").chmod(0o600)
            (tampered / "chain.jsonl").write_bytes(b"".join(out))
            self.assertFalse(v.verify_capture(tampered, None).ok, (key, bad))


ACCOUNT = "111111111111"
ROLE_ARN = f"arn:aws:iam::{ACCOUNT}:role/example-role"
ROLE_ID = "AROA" + distinct(UPPER, 17, 21, "234567", every=2)  # a role ID: AROA and 17 more


def session_arn(name: str) -> str:
    return f"arn:aws:sts::{ACCOUNT}:assumed-role/example-role/{name}"


def user_arn(name: str) -> str:
    return f"arn:aws:iam::{ACCOUNT}:user/{name}"


def url_encoded(document: dict, slash: str) -> str:
    """A policy document percent-encoded as IAM returns it, with `/` encoded or not."""
    from urllib.parse import quote

    return quote(json.dumps(document), safe=slash)


def dynamodb_item(secret: str, token: str) -> str:
    return json.dumps({
        "Item": {
            "pk": {"S": "item-1"},
            "secret_access_key": {"S": secret},
            "aws_session_token": {"S": token},
            "note": {"S": "plain text"},
        }
    })


# Person names holding every IAM name character (`. _ + = , @ -`), so a name rule that
# stops early at one of them leaves a 4-character run behind.
ALICE = "alice.smith@qzvkpost.test"  # an email-shaped session name
BOB = "bobby_jones+qzwx"
CAROL = "carol=lee,q+zw-ops@qzvkpost.test"
DAVE = "dave.o-neil_qzvy+zw"
ERIN = "erin.mc+qa=x,y_z@qzvkpost.test"
FRAN = "fran.k+qa=x,y_z-qzwx"  # every name character but `@`, so the session ARN keeps its role
GINA = "gina.r+qb=w,v_u-qzxy"  # every name character but `@`, so no email rule hides a gap


def name_runs(names: list) -> set:
    """The leak runs of the names, less `test` and `,arn`: the reserved `.test` domain's label and
    the joint of a comma-joined ARN list are text the run folder holds anyway."""
    return leak_runs(*names) - {"test", ",arn"}


def comma_lists() -> dict:
    """Comma-joined ARN lists, as an SSM StringList holds them, plain and URL-encoded: the first
    name, plain or email-shaped, must not swallow the next ARN's `arn` and leave its name."""
    from urllib.parse import quote

    plain = "jules.k_qzrt"
    email = "kira@qzvkpost.test"
    comma = "smith,arnold.qz"  # a name holding `,arn` that is not an ARN's start
    shapes = {}
    for first_label, first in (("plain", plain), ("email", email), ("comma", comma)):
        # the email rule takes the role of an email-shaped session too, so name none we keep
        role = "qz-role" if first == email else "example-role"
        for kind, make in (
            ("session", lambda n, r=role: f"arn:aws:sts::{ACCOUNT}:assumed-role/{r}/{n}"),
            ("user", user_arn),
        ):
            value = ",".join((make(first), make(GINA)))
            for form, text in (("", value), ("-encoded", quote(value, safe=""))):
                shapes[f"comma-list-{kind}-{first_label}-first{form}"] = (
                    {"Parameter": {"Name": "/x", "Type": "StringList", "Value": text}},
                    [first, GINA],
                )
    return shapes


def person_shapes() -> dict:
    """Real output shapes that name a person, each with the names it must lose."""
    event = json.dumps({
        "userIdentity": {
            "type": "AssumedRole",
            "arn": session_arn(ALICE),
            "principalId": f"{ROLE_ID}:{ALICE}",
            "sessionContext": {
                "sessionIssuer": {"type": "Role", "arn": ROLE_ARN, "userName": "example-role"},
                "sourceIdentity": "example-source",
            },
        },
        "requestParameters": {"roleSessionName": ALICE},
    })
    trust = {
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"AWS": [user_arn(CAROL), session_arn(CAROL)]},
                "Action": "sts:AssumeRole",
            }
        ]
    }
    inline = {
        "Statement": [
            {
                "Effect": "Allow",
                "Action": "s3:GetObject",
                "Resource": user_arn(DAVE),
                "Condition": {"StringEquals": {"aws:PrincipalArn": user_arn(DAVE)}},
            }
        ]
    }
    resource = {"ResourceType": "AWS::STS::AssumedRole", "ResourceName": ALICE}
    reversed_resource = {"ResourceName": ALICE, "ResourceType": "AWS::STS::AssumedRole"}
    return {
        "cloudtrail": (
            {"Events": [{"Username": ALICE, "Resources": [resource], "CloudTrailEvent": event}]},
            [ALICE],
        ),
        "cloudtrail-reversed": (
            {
                "Events": [
                    {
                        "Username": ALICE,
                        "Resources": [reversed_resource],
                        "CloudTrailEvent": event,
                    }
                ]
            },
            [ALICE],
        ),
        "caller-identity": (
            {"UserId": f"{ROLE_ID}:{BOB}", "Account": ACCOUNT, "Arn": session_arn(BOB)},
            [BOB],
        ),
        "trust-policy": (
            {"Role": {"Arn": ROLE_ARN, "AssumeRolePolicyDocument": trust}},
            [CAROL],
        ),
        "trust-policy-encoded": (
            {"Role": {"Arn": ROLE_ARN, "AssumeRolePolicyDocument": url_encoded(trust, "")}},
            [CAROL],
        ),
        "trust-policy-encoded-slash": (
            {"Role": {"Arn": ROLE_ARN, "AssumeRolePolicyDocument": url_encoded(trust, "/")}},
            [CAROL],
        ),
        "endpoint-policy": (
            {"VpcEndpoints": [{"VpcEndpointId": "vpce-1", "PolicyDocument": json.dumps(trust)}]},
            [CAROL],
        ),
        "inline-policy": (
            {"RoleName": "example-role", "PolicyName": "p", "PolicyDocument": inline},
            [DAVE],
        ),
        "inline-policy-encoded": (
            {
                "RoleName": "example-role",
                "PolicyName": "p",
                "PolicyDocument": url_encoded(inline, ""),
            },
            [DAVE],
        ),
        "parameter-user-arn": (
            {"Parameter": {"Name": "/x", "LastModifiedUser": user_arn(ERIN)}},
            [ERIN],
        ),
        "parameter-session-arn": (
            {"Parameter": {"Name": "/x", "LastModifiedUser": session_arn(ERIN)}},
            [ERIN],
        ),
        "parameter-plain": (
            {"Parameters": [{"Name": "/x", "LastModifiedUser": ERIN}]},
            [ERIN],
        ),
        "plain-name-resources": (
            {
                "Events": [
                    {
                        "Username": GINA,
                        "Resources": [
                            {"ResourceType": "AWS::IAM::User", "ResourceName": GINA},
                            {"ResourceName": GINA, "ResourceType": "AWS::STS::FederatedUser"},
                        ],
                    }
                ]
            },
            [GINA],
        ),
        "federated-caller": (
            {"UserId": f"{ACCOUNT}:{GINA}", "Account": ACCOUNT},
            [GINA],
        ),
        "email-then-name-tail": (
            {
                "Principal": {
                    "AWS": [
                        # the email rule takes the role too, so this ARN names none we keep
                        f"arn:aws:sts::{ACCOUNT}:assumed-role/qz-role/hana@qzvkpost.test-qzopsteam",
                        user_arn("ivan@qzvkpost.test-qzopsteam"),
                    ]
                }
            },
            ["hana@qzvkpost.test-qzopsteam", "ivan@qzvkpost.test-qzopsteam"],
        ),
        **comma_lists(),
        "event-selector": (
            {
                "AdvancedEventSelectors": [
                    {
                        "FieldSelectors": [
                            {"Field": "userIdentity.arn", "Equals": [session_arn(FRAN)]}
                        ]
                    }
                ]
            },
            [FRAN],
        ),
    }


def cli_typed_outputs(secret: str, token: str) -> dict:
    """Typed secrets as the AWS CLI prints them (indent 4): a `get-item` with the secret nested in
    a map attribute, and a `query` whose `Items` list holds it at a deeper indent."""
    creds = {"M": {"SecretAccessKey": {"S": secret}, "SessionToken": {"S": token}}}
    item = {"pk": {"S": "item-1"}, "creds": creds, "note": {"S": "plain text"}}
    return {
        "get-item": json.dumps({"Item": item}, indent=4),
        "query": json.dumps({"Items": [item, {"pk": {"S": "item-2"}}], "Count": 2}, indent=4),
        "batch-get-item": json.dumps({"Responses": {"t": [{"x": {"L": [item]}}]}}, indent=4),
    }


KEPT = ("example-role", "example-source", ROLE_ARN)


class TypedSecretTests(unittest.TestCase):
    def test_a_typed_attribute_secret_is_flagged_and_redacted_at_the_flat_lengths(self):
        token = "IQoJ" + distinct(MIXED, 120, 22, "/+=0123456789")
        item = dynamodb_item(SECRET, token)
        kinds = [k for _, k in e.scan_text(item)]
        self.assertIn("secret-key", kinds)
        self.assertIn("security-token", kinds)
        out, count = e.redact_text(item)
        self.assertGreaterEqual(count, 2)
        self.assertEqual(e.scan_text(out), [])
        for value in (SECRET, token[4:]):
            self.assertFalse(leak_runs(value) & leak_runs(out), value)
        typed = json.loads(out)["Item"]
        self.assertEqual(typed["pk"], {"S": "item-1"})
        self.assertEqual(typed["note"], {"S": "plain text"})
        for shape in (
            '"secret_access_key": {"S": "%s"}',
            '"secret_access_key" : { "S" : "%s" }',
            json.dumps({"Body": '{"secret_access_key":{"S":"%s"}}'}),  # escaped in a JSON string
        ):
            self.assertIn("secret-key", [k for _, k in e.scan_text(shape % SECRET[:8])], shape)
            self.assertNotIn("secret-key", [k for _, k in e.scan_text(shape % SECRET[:7])], shape)
            self.assertNotIn(SECRET[:8], e.redact_text(shape % SECRET[:8])[0], shape)
        for label, text in cli_typed_outputs(SECRET, token).items():
            kinds = [k for _, k in e.scan_text(text)]
            self.assertIn("secret-key", kinds, label)
            self.assertIn("security-token", kinds, label)
            out, _ = e.redact_text(text)
            self.assertEqual(e.scan_text(out), [], label)
            self.assertFalse(leak_runs(SECRET, token[4:]) & leak_runs(out), label)
            self.assertIn("plain text", out, label)
        deep = '"SecretAccessKey": {\n' + " " * 4096 + '"S"' + " " * 300 + ': "%s"}'
        self.assertIn("secret-key", [k for _, k in e.scan_text(deep % SECRET[:8])])
        self.assertNotIn("secret-key", [k for _, k in e.scan_text(deep % SECRET[:7])])
        short = "Q" + distinct(MIXED, 15, 23)
        for value, flagged in ((short, True), (short[:15], False)):
            shape = f'"aws_session_token": {{"S": "{value}"}}'
            self.assertEqual(
                "security-token" in [k for _, k in e.scan_text(shape)], flagged, value
            )


class PersonShapeTests(unittest.TestCase):
    def test_real_shapes_lose_every_name_and_keep_roles_and_source_identity(self):
        for label, (document, names) in person_shapes().items():
            text = json.dumps(document)
            out, count = e.redact_text(text, keep_prefix="keep-")
            self.assertGreater(count, 0, label)
            self.assertTrue(
                e.scan_text(text, keep_prefix="keep-"), label
            )  # the raw input is flagged
            self.assertEqual(e.scan_text(out, keep_prefix="keep-"), [], label)
            for name in names:
                self.assertNotIn(name, out, label)
            self.assertFalse(name_runs(names) & leak_runs(out), label)
            for kept in KEPT:
                if kept in text:
                    self.assertIn(kept, out, (label, kept))
            json.loads(out)

    def test_a_session_resource_keeps_a_prefixed_session_and_redacts_a_user_resource(self):
        for first, second in (("ResourceType", "ResourceName"), ("ResourceName", "ResourceType")):
            values = {"ResourceType": "AWS::STS::AssumedRole", "ResourceName": "keep-window-1"}
            text = json.dumps({first: values[first], second: values[second]})
            self.assertEqual(e.redact_text(text, keep_prefix="keep-"), (text, 0))
            self.assertNotIn("keep-window-1", e.redact_text(text)[0])  # no prefix kept
            for other in ("AWS::IAM::User", "AWS::STS::FederatedUser"):
                user = text.replace("AWS::STS::AssumedRole", other)
                self.assertNotIn("keep-window-1", e.redact_text(user, keep_prefix="keep-")[0])
                # the type decides, never a name that spells it
                named = user.replace("keep-window-1", "keep-assumedrole-alice")
                out = e.redact_text(named, keep_prefix="keep-")[0]
                self.assertNotIn("alice", out, named)
                self.assertTrue(e.scan_text(named, keep_prefix="keep-"), named)
        kept = json.dumps({
            "UserId": f"{ROLE_ID}:keep-window-1",
            "Arn": session_arn("keep-window-1"),
            "AssumeRolePolicyDocument": url_encoded(
                {"Principal": {"AWS": session_arn("keep-window-1")}}, ""
            ),
        })
        out, _ = e.redact_text(kept, keep_prefix="keep-")
        self.assertEqual(out.count("keep-window-1"), 3, out)
        # a federated user's `account:name` UserId is never a kept session
        federated = json.dumps({"UserId": f"{ACCOUNT}:keep-window-1"})
        self.assertNotIn("keep-window-1", e.redact_text(federated, keep_prefix="keep-")[0])
        # a plain LastModifiedUser is a user name, never a kept session
        plain = json.dumps({"LastModifiedUser": "keep-window-1"})
        self.assertNotIn("keep-window-1", e.redact_text(plain, keep_prefix="keep-")[0])

    def test_one_session_value_goes_in_all_three_places_of_one_event(self):
        document, _ = person_shapes()["cloudtrail"]
        out = e.redact_text(json.dumps(document))[0]
        self.assertNotIn("alice", out)
        event = json.loads(json.loads(out)["Events"][0]["CloudTrailEvent"])
        self.assertTrue(event["requestParameters"]["roleSessionName"].startswith("<redacted-"))
        # an email-shaped session name takes the email rule, which redacts the ARN's tail
        self.assertIn("<redacted-", event["userIdentity"]["arn"])
        resource = json.loads(out)["Events"][0]["Resources"][0]
        self.assertTrue(resource["ResourceName"].startswith("<redacted-"))

    def test_the_typed_wrapper_costs_linear_time_on_long_whitespace(self):
        import time

        for hostile in (
            ('"SecretAccessKey": {' + " " * 2000 + '"S"' + " " * 2000) * 250,
            '"SecretAccessKey": {' + " \n" * 1_000_000,
            ('"session_token":{' + "\n" * 50 + "'") * 30_000,
        ):
            start = time.monotonic()
            e.scan_text(hostile)
            self.assertLess(time.monotonic() - start, 10)

    def test_encoded_arn_rules_stop_at_the_name_and_cost_linear_time(self):
        import time

        encoded = url_encoded({"Principal": {"AWS": user_arn("team/dave")}}, "")
        self.assertIn("team", e.redact_text(encoded)[0])
        self.assertNotIn("dave", e.redact_text(encoded)[0])
        # an escape of any name character stays inside the name, and the ARN ends at the quote
        for name in ("a%2Ealice", "a%5Falice", "a%2Dalice", "a%41lice", "a%2ealice"):
            for arn in (
                f"arn%3Aaws%3Aiam%3A%3A{ACCOUNT}%3Auser%2Fteam%2F{name}",
                f"arn%3Aaws%3Asts%3A%3A{ACCOUNT}%3Aassumed-role%2Fexample-role%2F{name}",
            ):
                text = "%7B%22AWS%22%3A%22" + arn + "%22%7D"
                out, _ = e.redact_text(text)
                self.assertNotIn("lice", out, text)
                self.assertTrue(out.endswith("%22%7D"), out)
                self.assertTrue(e.scan_text(text), text)
                # a kept prefix never keeps a name that holds an escape
                kept = text.replace(name, "keep-" + name)
                out, _ = e.redact_text(kept, keep_prefix="keep-")
                self.assertNotIn("lice", out, kept)
                self.assertTrue(e.scan_text(kept, keep_prefix="keep-"), kept)
        start = time.monotonic()
        hostile = "arn%3Aaws%3Aiam%3A%3A" + ACCOUNT + "%3Auser%2F" + "a%2F" * 400_000
        e.scan_text(hostile)
        self.assertLess(time.monotonic() - start, 10)


class CaptureShapeTests(unittest.TestCase):
    """Every shape through the capture run, with the run-folder check. It borrows the capture
    fixture's helpers rather than inheriting, so the fixture's own tests do not run again."""

    setUp = CaptureTests.setUp
    executor = CaptureTests.executor
    frozen = CaptureTests.frozen
    run_one = CaptureTests.run_one
    body_executor = InMemoryRedactionTests.body_executor
    written = InMemoryRedactionTests.written

    def capture(self, body: bytes, prefix=None):
        if prefix is not None:
            self.profile["keep_session_prefix"] = prefix
        _, run, result = self.run_one(self.body_executor(body))
        self.assertTrue(result.ok, result.errors)
        return run

    def test_a_typed_secret_never_reaches_the_run_folder(self):
        token = "IQoJ" + distinct(MIXED, 120, 22, "/+=0123456789")
        run = self.capture(dynamodb_item(SECRET, token).encode())
        self.assertEqual(leaks_in_run_folder(run, leak_runs(SECRET, token[4:])), {})

    def test_a_cli_printed_typed_secret_never_reaches_the_run_folder(self):
        token = "IQoJ" + distinct(MIXED, 120, 22, "/+=0123456789")
        for label, text in cli_typed_outputs(SECRET, token).items():
            with self.subTest(label):
                self.setUp()
                run = self.capture(text.encode())
                runs = leak_runs(SECRET, token[4:])
                self.assertEqual(leaks_in_run_folder(run, runs), {}, label)

    def test_no_name_of_a_real_shape_reaches_the_run_folder(self):
        for label, (document, names) in person_shapes().items():
            with self.subTest(label):
                self.setUp()
                run = self.capture(json.dumps(document).encode(), prefix="keep-")
                self.assertEqual(leaks_in_run_folder(run, name_runs(names)), {}, label)
                text = self.written(run)
                for kept in KEPT:
                    if kept in json.dumps(document):
                        self.assertIn(kept, text, (label, kept))


class ScanGapTests(unittest.TestCase):
    def test_private_key_header_and_short_secrets(self):
        header = "-----BEGIN " + "RSA PRIVATE KEY-----"
        self.assertIn("private-key", [k for _, k in e.scan_text(header + "\nabc\n")])
        self.assertIn(
            "private-key", [k for _, k in e.scan_text("-----BEGIN " + "PRIVATE KEY-----")]
        )
        self.assertEqual(
            e.scan_text("-----BEGIN PUBLIC KEY-----\nabc\n-----END PUBLIC KEY-----"), []
        )
        body = header + "\nMIIBOgIBAAJBAK\n-----END " + "RSA PRIVATE KEY-----"
        self.assertNotIn("MIIBOg", e.redact_text("x\n" + body + "\ny")[0])
        flagged = [k for _, k in e.scan_text(f'"SecretAccessKey": "{SECRET[:8]}"')]
        self.assertIn("secret-key", flagged)  # the shortest secret taken
        short = [k for _, k in e.scan_text(f'"SecretAccessKey": "{SECRET[:7]}"')]
        self.assertNotIn("secret-key", short)
        self.assertIn(
            "security-token", [k for _, k in e.scan_text("session_token=%s" % ("Q" * 20))]
        )
        self.assertEqual(e.scan_text("session_token=short"), [])
        self.assertIn("security-token", [k for _, k in e.scan_text("session_token=" + "Q" * 16)])
        self.assertEqual(e.scan_text("session_token=" + "Q" * 15), [])
        self.assertEqual(e.scan_text("secret_access_key: <redacted-secret>"), [])

    def test_cli_scans_a_folder_and_names_the_file(self):
        import tempfile

        script = SCRIPTS / "redaction_scan.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            (root / "out").mkdir(parents=True)
            (root / "a.txt").write_text("fine\n")
            (root / "out" / "b.txt").write_text("fine\n-----BEGIN " + "EC PRIVATE KEY-----\n")
            bad = subprocess.run(
                [sys.executable, "-I", "-B", str(script), "--in", str(root)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(bad.returncode, 1, bad.stdout + bad.stderr)
            self.assertIn("out/b.txt", bad.stdout)
            self.assertIn(":2:private-key", bad.stdout)
            (root / "out" / "b.txt").write_text("fine\n")
            ok = subprocess.run(
                [sys.executable, "-I", "-B", str(script), "--in", str(root), "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(ok.returncode, 0, ok.stdout)
            (root / "link").symlink_to(root / "a.txt")
            refused = subprocess.run(
                [sys.executable, "-I", "-B", str(script), "--in", str(root), "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(refused.returncode, 1)
            self.assertIn("invalid input", refused.stdout)
            (root / "link").unlink()
            (root / "dirlink").symlink_to(
                root / "out"
            )  # a link to a folder is refused, not skipped
            self.assertEqual(
                subprocess.run(
                    [sys.executable, "-I", "-B", str(script), "--in", str(root), "--json"],
                    capture_output=True,
                    text=True,
                ).returncode,
                1,
            )
            (root / "dirlink").unlink()
            top = Path(tmp) / "toplink"
            top.symlink_to(root)  # the root itself may not be a link
            self.assertEqual(
                subprocess.run(
                    [sys.executable, "-I", "-B", str(script), "--in", str(top), "--json"],
                    capture_output=True,
                    text=True,
                ).returncode,
                1,
            )
            locked = root / "locked"
            locked.mkdir()
            (locked / "k.txt").write_text("-----BEGIN " + "EC PRIVATE KEY-----\n")
            Path(locked).chmod(0)
            try:
                if os.access(locked, os.R_OK):  # running as root cannot test this
                    return
                unreadable = subprocess.run(
                    [sys.executable, "-I", "-B", str(script), "--in", str(root), "--json"],
                    capture_output=True,
                    text=True,
                )
            finally:
                Path(locked).chmod(0o700)
            self.assertEqual(unreadable.returncode, 1, unreadable.stdout)
            self.assertIn("invalid input", unreadable.stdout)


del CaptureTests  # imported only as a base class; do not run its tests twice
