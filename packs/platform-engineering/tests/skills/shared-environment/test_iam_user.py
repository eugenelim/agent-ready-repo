"""A lane creates no IAM user: journal refusal, CloudTrail flag, policy template."""

import importlib
import json
import re
import sys
import unittest
from pathlib import Path

import test_capture as tc
import test_lanes as tl

e = tc.c.e
sys.path.insert(0, str(tc.SCRIPTS))


def module(name):
    return importlib.import_module(name)


def chain(rows, lane="alpha") -> bytes:
    start = {
        "kind": "note",
        "action": "start",
        "actor": "owner",
        "environment": "synthetic",
        "archive_sha256": "none",
    }
    if lane:
        start["lane"] = lane
    out, prev = [], "0" * 64
    for number, row in enumerate([start] + rows, 1):
        row = dict(
            row, format=1, seq=number, utc=f"2026-01-01T00:00:{number:02d}Z", epoch=0, prev=prev
        )
        raw = e.canonical(row) + b"\n"
        prev = e.sha256_hex(raw)
        out.append(raw)
    return b"".join(out)


def before(ids, action="x", op="create"):
    return {
        "kind": "before",
        "action": action,
        "actor": "owner",
        "op": op,
        "ids": ids,
        "spend": 0,
        "decision_row": 1,
    }


class JournalRefusalTests(unittest.TestCase):
    def verdict(self, row, lane="alpha"):
        return e.verify_journal_bytes(chain([row], lane=lane), environment="synthetic", lane=lane)

    def test_a_lane_before_that_creates_an_iam_user_is_refused(self) -> None:
        for row in (
            before(["arn:aws:iam::111111111111:user/e-l-bob"]),
            before(["bob-user"], action="create-user"),
            before(["bob-user"], action="iam:CreateUser"),
            before(["bob-user"], action="aws iam create user --user-name bob"),
            before(["arn:aws-us-gov:iam::111111111111:user/path/bob"]),
        ):
            self.assertIn(
                "line 2: a lane touches no IAM user: use a role", self.verdict(row).errors, row
            )

    def test_every_user_credential_and_permission_verb_is_refused_for_create_and_modify(
        self,
    ) -> None:
        cli_name = {
            v: "upload-ssh-public-key"
            if v == "UploadSSHPublicKey"
            else "create-virtual-mfa-device"
            if "MFA" in v and v.startswith("Create")
            else "enable-mfa-device"
            if "MFA" in v
            else "update-ssh-public-key"
            if "SSH" in v
            else re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", v).lower()
            for v in e.IAM_USER_VERBS
        }
        self.assertEqual(cli_name["UploadSSHPublicKey"], "upload-ssh-public-key")
        for verb in e.IAM_USER_VERBS:
            for op in ("create", "modify"):
                for action in (
                    "iam:" + verb,
                    verb,
                    "aws iam " + cli_name[verb] + " --user-name x",
                ):
                    self.assertIn(
                        "line 2: a lane touches no IAM user: use a role",
                        self.verdict(before(["bob-user"], action=action, op=op)).errors,
                        (verb, op, action),
                    )
        self.assertIn(
            "line 2: a lane touches no IAM user: use a role",
            self.verdict(before(["arn:aws:iam::111111111111:user/bob"], op="modify")).errors,
        )

    def test_non_iam_names_that_resemble_a_verb_are_not_refused(self) -> None:
        for action in (
            "create-user-pool",
            "cognito-idp create-user-pool",
            "user-data",
            "create-user-profile-x",
            "CreateUserPool",
            "create user data bucket",
            "sagemaker create user profile",
            "elasticache create-user",
            "mq create-group",
        ):
            self.assertNotIn(
                "line 2: a lane touches no IAM user: use a role",
                self.verdict(before(["bob-user"], action=action)).errors,
                action,
            )

    def test_roles_other_ops_and_non_lane_journals_are_not_refused(self) -> None:
        for row, lane in (
            (before(["arn:aws:iam::111111111111:role/e-l-r"]), "alpha"),
            (before(["bob"], action="create-role"), "alpha"),
            (
                before(["arn:aws:iam::111111111111:user/bob"], op="delete"),
                "alpha",
            ),  # refused elsewhere (not this lane's), not by this rule
            (before(["arn:aws:iam::111111111111:user/bob"]), None),
        ):
            errors = self.verdict(row, lane).errors
            self.assertNotIn("line 2: a lane touches no IAM user: use a role", errors, row)


class CloudTrailFlagTests(unittest.TestCase):
    """The lane fixtures, borrowed without re-running the lane tests."""

    setUp, start, book, booking, write_profile, set_local, run_tool, parsed = (
        tl.LaneTests.setUp,
        tl.LaneTests.start,
        tl.LaneTests.book,
        tl.LaneTests.booking,
        tl.LaneTests.write_profile,
        tl.LaneTests.set_local,
        tl.LaneTests.run_tool,
        tl.LaneTests.parsed,
    )

    def events(self, *names) -> Path:
        path = self.root / "events.json"
        path.write_text(
            json.dumps({
                "Events": [
                    {
                        "EventId": f"ev-{n}",
                        "EventName": name,
                        "ReadOnly": "true" if name.startswith("Describe") else "false",
                    }
                    for n, name in enumerate(names)
                ]
            })
        )
        return path

    def test_createuser_in_a_lane_is_always_a_finding(self) -> None:
        self.start()
        self.book("w1", 1, init=True)
        out = self.run_tool(
            "unexplained_events",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--events",
            self.events("CreateUser"),
            code=1,
        )
        self.assertEqual(
            out["info"]["findings"],
            [
                {
                    "event_id": "ev-0",
                    "event_name": "CreateUser",
                    "reason": "lane-forbidden",
                    "event_source": None,
                }
            ],
        )
        plain = self.run_tool(
            "unexplained_events",
            "--journal",
            self.journal,
            "--events",
            self.events("CreateUser"),
            code=1,
        )
        self.assertEqual(
            plain["info"]["findings"], [{"event_id": "ev-0", "event_name": "CreateUser"}]
        )  # no profile, no lane rule
        quiet = self.run_tool(
            "unexplained_events",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--events",
            self.events("DescribeInstances"),
        )
        self.assertEqual(quiet["info"]["findings"], [])
        other = self.run_tool(
            "unexplained_events",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--events",
            self.events("CreateRole"),
            code=1,
        )
        self.assertEqual(
            other["info"]["findings"], [{"event_id": "ev-0", "event_name": "CreateRole"}]
        )  # an ordinary unexplained event has no reason

    def extend_journal(self, *rows) -> None:
        """Append rows to the started lane journal, rechaining each.

        The tool re-verifies the whole journal.
        """
        data = self.journal.read_bytes()
        last = e.load_json_line(data.split(b"\n")[-2] + b"\n")
        prev, seq = e.sha256_hex(data.split(b"\n")[-2] + b"\n"), last["seq"]
        for row in rows:
            seq += 1
            raw = (
                e.canonical(
                    dict(row, format=1, seq=seq, prev=prev, utc=f"2030-01-01T00:00:{seq:02d}Z")
                )
                + b"\n"
            )
            data += raw
            prev = e.sha256_hex(raw)
        self.journal.chmod(0o600)
        self.journal.write_bytes(data)

    def test_a_journal_that_cites_a_createuser_event_still_leaves_it_a_finding(self) -> None:
        self.start()
        self.book("w1", 1, init=True)
        tl.LaneTests.bind(self, "owner", "session-a", "bind-owner", "--epoch", "1")
        self.extend_journal(
            {
                "epoch": 1,
                "kind": "epoch",
                "action": "takeover",
                "actor": "owner",
                "decision_row": 2,
                "token_sha256": "a" * 64,
                "in_doubt": [],
            },
            {
                "epoch": 1,
                "kind": "before",
                "action": "x",
                "actor": "owner",
                "op": "create",
                "ids": ["i-0aaaaaaaaaaaaaaa1"],
                "decision_row": 1,
                "spend": 0,
            },
            {
                "epoch": 1,
                "kind": "after",
                "action": "x",
                "actor": "owner",
                "ref": 3,
                "result": "ok",
                "event_ids": ["ev-0"],
            },
        )
        for name, reason in (("CreateUser", "lane-forbidden"), ("CreateRole", None)):
            out = self.run_tool(
                "unexplained_events",
                "--journal",
                self.journal,
                "--profile",
                self.profile,
                "--events",
                self.events(name),
                code=1 if reason else 0,
            )
            self.assertEqual(
                [f.get("reason") for f in out["info"]["findings"]],
                [reason] if reason else [],
                name,
            )

    def test_the_event_source_field_may_be_capitalised(self) -> None:
        self.start()
        self.book("w1", 1, init=True)
        for source, flagged in (
            ("EventSource", "iam.amazonaws.com"),
            ("EventSource", "elasticache.amazonaws.com"),
        ):
            path = self.root / "src2.json"
            path.write_text(
                json.dumps({
                    "Events": [
                        {
                            "EventId": "ev-1",
                            "EventName": "CreateUser",
                            "ReadOnly": "false",
                            source: flagged,
                        }
                    ]
                })
            )
            out = self.run_tool(
                "unexplained_events",
                "--journal",
                self.journal,
                "--profile",
                self.profile,
                "--events",
                path,
                code=1,
            )
            self.assertEqual(
                out["info"]["findings"][0].get("reason") == "lane-forbidden",
                flagged.startswith("iam."),
            )

    def test_every_user_verb_is_flagged_by_iam_or_unsourced_events_only(self) -> None:
        self.start()
        self.book("w1", 1, init=True)
        for verb in e.IAM_USER_VERBS:
            for source, flagged in (
                (None, True),
                ("iam.amazonaws.com", True),
                ("cognito-idp.amazonaws.com", False),
            ):
                row = {"EventId": "ev-1", "EventName": verb, "ReadOnly": "false"}
                if source:
                    row["eventSource"] = source
                path = self.root / "src.json"
                path.write_text(json.dumps({"Events": [row]}))
                out = self.run_tool(
                    "unexplained_events",
                    "--journal",
                    self.journal,
                    "--profile",
                    self.profile,
                    "--events",
                    path,
                    code=1,
                )
                finding = out["info"]["findings"][0]
                self.assertEqual(
                    finding.get("reason") == "lane-forbidden", flagged, (verb, source)
                )


class PolicyTemplateTests(unittest.TestCase):
    def test_the_abac_template_denies_iam_createuser_and_stays_valid_json(self) -> None:
        text = (tc.SCRIPTS.parent / "references" / "aws.md").read_text()
        block = re.search(
            r"## Lane isolation policy template \(abac\).*?```json\n(.*?)```", text, re.S
        ).group(1)
        doc = json.loads(block)
        deny = next(x for x in doc["Statement"] if x["Sid"] == "NoIamUsers")
        self.assertEqual((deny["Effect"], deny["Resource"]), ("Deny", "*"))
        self.assertEqual(sorted(deny["Action"]), sorted("iam:" + v for v in e.IAM_USER_VERBS))
