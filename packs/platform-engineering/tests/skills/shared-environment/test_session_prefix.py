"""The tracked `keep_session_prefix` profile setting, on synthetic records only."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

import test_capture as tc
import test_lanes as tl

e = tc.c.e
c = tc.c

SESSION = "arn:aws:sts::123456789012:assumed-role/lab-role/ci-window-1"
AROA = "AROA" + "A" * 17 + ":ci-window-1"
KEPT_SHAPES = (
    SESSION,
    '{"roleSessionName":"ci-window-1"}',
    '{"session_name":"ci-window-1"}',
    "RoleSessionName=ci-window-1",
    "SessionName=ci-window-1",
)
SKILL = Path(tc.SCRIPTS).parent
EVALS = SKILL / "evals" / "eval_queries.json"
TEXTS = {p.name: p for p in SKILL.rglob("*.md")}


class ProfileTests(unittest.TestCase):
    """AC1, AC2: the prefix comes from one valid tracked line only."""

    setUp, write_profile, set_local, parsed = (
        tl.LaneTests.setUp,
        tl.LaneTests.write_profile,
        tl.LaneTests.set_local,
        tl.LaneTests.parsed,
    )

    def with_tracked(self, *values: str) -> dict:
        extra = "".join(f"- keep_session_prefix: {v}\n" for v in values)
        self.write_profile(
            lanes=("alpha | 6", "beta | 4"),
            extra="- budget: 10\n- budget_period: month\n" + extra,
        )
        return self.parsed()

    def test_absent_key_keeps_nothing(self) -> None:
        p = self.with_tracked()
        self.assertIsNone(p["keep_session_prefix"])
        self.assertNotIn("keep_session_prefix", p["missing_required"])

    def test_one_valid_tracked_line_sets_the_prefix(self) -> None:
        for value in ("ci-", "dev-", "a1-", "abcdefghijklmnop-"):
            p = self.with_tracked(value)
            self.assertEqual(p["keep_session_prefix"], value)
            self.assertNotIn("keep_session_prefix", p["missing_required"])

    def test_invalid_or_repeated_values_keep_nothing_and_are_missing(self) -> None:
        for values in (
            ("",),
            ("a-",),
            ("CI-",),
            ("ci",),
            ("<local>",),
            ("ci_",),
            ("abcdefghijklmnopq-",),
            ("ci-", "ci-"),
            ("ci-", "dev-"),
        ):
            p = self.with_tracked(*values)
            self.assertIsNone(p["keep_session_prefix"], values)
            self.assertIn("keep_session_prefix", p["missing_required"], values)

    def test_a_local_line_never_sets_or_changes_the_prefix(self) -> None:
        self.set_local("- environment: synthetic\n- lane: alpha\n- keep_session_prefix: ci-\n")
        for tracked, expected, missing in (
            ((), None, False),
            (("dev-",), "dev-", False),
            (
                ("<local>",),
                None,
                True,
            ),
        ):
            p = self.with_tracked(*tracked)
            self.assertEqual(p["keep_session_prefix"], expected, tracked)
            self.assertIn("keep_session_prefix", p["ignored_local_keys"], tracked)
            self.assertEqual("keep_session_prefix" in p["missing_required"], missing, tracked)


class RedactionTests(unittest.TestCase):
    """AC3-AC6: reach, shape and validation of the kept prefix."""

    def test_entry_points_refuse_an_invalid_prefix(self) -> None:
        for bad in ("", "a", "a-", "CI-", "ci", "ci_", 3):
            with self.assertRaises(ValueError, msg=repr(bad)):
                e.scan_text(SESSION, keep_prefix=bad)
            with self.assertRaises(ValueError, msg=repr(bad)):
                e.redact_text(SESSION, keep_prefix=bad)

    def test_writers_refuse_an_invalid_prefix_and_write_nothing(self) -> None:
        import tempfile

        import envwrite

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.txt"
            src.write_text("fine\n", encoding="utf-8")
            for n, bad in enumerate(("", "a-", "CI-")):
                dest = Path(tmp) / f"s{n}"
                self.assertFalse(
                    envwrite.write_seal(
                        str(dest), [str(src)], keep_prefix=bad, profile_sha256="a" * 64
                    ).ok
                )
                self.assertFalse(dest.exists())
                unscanned = Path(tmp) / f"u{n}"
                self.assertFalse(
                    envwrite.write_seal(
                        str(unscanned), [str(src)], allow_unscanned=True, keep_prefix=bad
                    ).ok
                )
                self.assertFalse(unscanned.exists())
                self.assertFalse(envwrite.redact_file(str(src), (), bad).ok)
                self.assertFalse(Path(str(src) + "-ipredacted").exists())

    def test_session_names_with_the_prefix_are_kept(self) -> None:
        for text in KEPT_SHAPES:
            self.assertEqual(e.redact_text(text, keep_prefix="ci-"), (text, 0), text)
            self.assertEqual(e.scan_text(text, keep_prefix="ci-"), [], text)
        for text in (AROA, f'{{"principalId":"{AROA}"}}'):
            out, _ = e.redact_text(text, keep_prefix="ci-")
            self.assertEqual(out, text.replace(AROA[:21], "<redacted-principal>"), text)
            self.assertEqual(e.scan_text(text, keep_prefix="ci-"), [(1, "principal-id")], text)

    def test_everything_else_is_still_redacted(self) -> None:
        names = (
            "alice",
            "xci-window-1",
            "CI-window-1",
            "ci-x@example.com",
            "ci-a.b",
            "ci-a_b",
            "ci-a=b",
            "ci-a,b",
            "ci-a+b",
            "ci-",
            "ci-" + "a" * 48,
        )
        texts = [SESSION.replace("ci-window-1", name) for name in names] + [
            '{"roleSessionName":"ci-a b"}',
            "AIDA" + "A" * 17 + ":ci-bot",
            "AIPA" + "A" * 17 + ":ci-bot",
            '{"principalId":"ANPA' + "A" * 17 + ':ci-bot"}',
            "arn:aws:iam::123456789012:user/ci-bot",
            "arn:aws:sts::123456789012:federated-user/ci-bot",
            '{"principalId":"123456789012:ci-bot"}',
            '{"userName":"ci-bot"}',
            "UserName=ci-bot",
            '{"displayName":"ci-bot"}',
            '{"subject":"ci-bot"}',
            '{"subjectFromWebIdentityToken":"ci-bot"}',
            '{"ResourceType":"AWS::IAM::User","ResourceName":"ci-bot"}',
            '{"roleSessionName":"ci\\u002dwindow-1"}',
        ]
        for text in texts:
            out, count = e.redact_text(text, keep_prefix="ci-")
            self.assertGreater(count, 0, text)
            self.assertTrue(e.scan_text(text, keep_prefix="ci-"), text)
            self.assertNotIn("ci-", out.replace("<redacted-", ""), text)

    def test_a_seal_with_malformed_prefix_fields_fails(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "a.txt"
            src.write_text("fine\n")
            good = self.tampered(
                self.seal(src, root / "good"),
                {"kept_session_prefix": "ci-", "profile_sha256": "a" * 64},
            )
            self.assertTrue(good.ok)
            self.assertEqual(
                (good.info["kept_session_prefix"], good.info["profile_sha256"]), ("ci-", "a" * 64)
            )
            for n, fields in enumerate((
                {"kept_session_prefix": "a-", "profile_sha256": "a" * 64},
                {"kept_session_prefix": "ci-", "profile_sha256": "x"},
                {"kept_session_prefix": "ci-"},
                {"profile_sha256": "a" * 64},
            )):
                dest = root / f"s{n}"
                self.assertTrue(tc.c.e.verify_seal(self.seal(src, dest)).ok)
                self.assertFalse(self.tampered(dest, fields).ok, fields)

    @staticmethod
    def seal(src, dest):
        import envwrite

        envwrite.write_seal(str(dest), [str(src)])
        return dest

    @staticmethod
    def tampered(dest, fields):
        meta = json.loads((dest / "SEAL.json").read_text())
        raw = e.canonical(dict(meta, **fields)) + b"\n"
        dest.chmod(0o700)
        (dest / "SEAL.json").chmod(0o600)
        (dest / "SEAL.json").write_bytes(raw)
        sums = (dest / "SHA256SUMS").read_text().split("\n")
        sums = [
            e.sha256_hex(raw) + "  SEAL.json" if line.endswith("  SEAL.json") else line
            for line in sums
        ]
        (dest / "SHA256SUMS").chmod(0o600)
        (dest / "SHA256SUMS").write_text("\n".join(sums))
        return e.verify_seal(dest)

    def test_without_a_prefix_nothing_is_kept(self) -> None:
        for text in KEPT_SHAPES:
            out, count = e.redact_text(text)
            self.assertGreater(count, 0, text)
            self.assertNotIn("ci-window-1", out, text)


class ToolTests(unittest.TestCase):
    """AC7-AC9: the tools read the prefix from `--profile`, and the seal records it."""

    setUp, write_profile, set_local, parsed, run_tool = (
        tl.LaneTests.setUp,
        tl.LaneTests.write_profile,
        tl.LaneTests.set_local,
        tl.LaneTests.parsed,
        tl.LaneTests.run_tool,
    )

    def profile_with(self, value: str | None) -> Path:
        # A reviewer's tracked profile: no lane, `<local>` cap left unfilled.
        extra = "" if value is None else f"- keep_session_prefix: {value}\n"
        self.write_profile(extra=extra)
        self.assertIn("cap", self.parsed()["missing_required"])
        return self.profile

    def evidence(self, name: str = "evidence.txt") -> Path:
        path = self.root / name
        path.write_text(SESSION + "\n", encoding="utf-8")
        return path

    def test_seal_write_keeps_and_records_the_prefix(self) -> None:
        profile = self.profile_with("ci-")
        out = self.run_tool(
            "seal_write", "--dest", self.root / "s1", "--profile", profile, self.evidence()
        )
        meta = json.loads((self.root / "s1" / "SEAL.json").read_text())
        self.assertEqual(meta["kept_session_prefix"], "ci-")
        self.assertEqual(meta["profile_sha256"], e.sha256_hex(profile.read_bytes()))
        self.assertEqual(out["info"]["kept_session_prefix"], "ci-")
        self.assertEqual(
            e.verify_seal(self.root / "s1").info["profile_sha256"], meta["profile_sha256"]
        )
        self.run_tool("seal_write", "--dest", self.root / "s2", self.evidence("b.txt"), code=1)
        self.assertFalse((self.root / "s2").exists())
        self.run_tool(
            "seal_write",
            "--dest",
            self.root / "s3",
            "--allow-unscanned",
            "--profile",
            profile,
            self.evidence("c.txt"),
        )
        meta = json.loads((self.root / "s3" / "SEAL.json").read_text())
        self.assertNotIn("kept_session_prefix", meta)
        self.assertNotIn("profile_sha256", meta)

    def test_redact_and_scan_follow_the_profile(self) -> None:
        profile = self.profile_with("ci-")
        src = self.evidence()
        digest = e.sha256_hex(profile.read_bytes())
        out = self.run_tool("redact", "--in", src, "--profile", profile)
        self.assertEqual(Path(out["info"]["path"]).read_text(encoding="utf-8"), SESSION + "\n")
        self.assertEqual(
            (out["info"]["kept_session_prefix"], out["info"]["profile_sha256"]), ("ci-", digest)
        )
        out = self.run_tool("redaction_scan", "--json", "--in", src, "--profile", profile)
        self.assertEqual(
            (out["info"]["kept_session_prefix"], out["info"]["profile_sha256"]), ("ci-", digest)
        )
        self.run_tool("redaction_scan", "--json", "--in", src, code=1)
        other = self.evidence("other.txt")
        out = self.run_tool("redact", "--in", other)
        self.assertNotIn("ci-window-1", Path(out["info"]["path"]).read_text(encoding="utf-8"))

    def test_tools_refuse_a_profile_with_an_invalid_prefix(self) -> None:
        profile = self.profile_with("a-")
        src = self.evidence()
        for args in (
            ("seal_write", "--dest", self.root / "s1", "--profile", profile, src),
            ("redact", "--in", src, "--profile", profile),
            ("redaction_scan", "--json", "--in", src, "--profile", profile),
        ):
            self.run_tool(*args, code=1)
        self.assertFalse((self.root / "s1").exists())
        self.assertFalse(Path(str(src) + "-ipredacted").exists())

    def test_capture_run_and_seal_follow_the_profile(self) -> None:
        capture = tc.CaptureTests()
        capture.root = self.root
        capture.step = {
            "label": "instances",
            "service": "ec2",
            "verb": "describe-instances",
            "args": [],
        }
        capture.plan = {"format": 1, "environment": "synthetic", "steps": [capture.step]}
        plan = capture.frozen()
        body = json.dumps({"Sessions": [SESSION, SESSION.replace("ci-window-1", "alice")]})

        def executor(argv, env, timeout):
            if "get-caller-identity" in argv:
                arn = "arn:aws:sts::111111111111:assumed-role/observer-role/session"
                return 0, json.dumps({"Arn": arn}).encode(), b"", False
            return 0, body.encode(), b"", False

        profile = {
            "environment": "synthetic",
            "region": "test-region",  # the region of the tracked profile the seal reads
            "observer_identity": "111111111111/observer-role",
            "observer_credential_ref": "observer",
            "expected_identity": "111111111111/owner-role",
            "missing_required": [],
            "keep_session_prefix": "ci-",
        }
        run = self.root / "run"
        self.assertTrue(c.run_capture(plan, profile, run, executor).ok)
        text = "".join(p.read_text() for p in sorted((run / "out").iterdir()))
        self.assertIn("ci-window-1", text)
        self.assertNotIn("alice", text)
        bad = dict(profile, keep_session_prefix=None, missing_required=["keep_session_prefix"])
        calls = []
        refused = c.run_capture(
            plan, bad, self.root / "run-bad", lambda *a: calls.append(a) or executor(*a)
        )
        self.assertFalse(refused.ok)
        self.assertEqual(calls, [])
        self.assertFalse((self.root / "run-bad").exists())
        with self.assertRaises(SystemExit):  # --profile is required
            self.run_tool("capture", "seal", "--run-dir", run, "--dest", self.root / "s-no")
        self.run_tool(
            "capture",
            "seal",
            "--run-dir",
            run,
            "--dest",
            self.root / "s-bare",
            "--profile",
            tc.with_credential(self.profile_with(None)),
            code=1,
        )
        tracked = self.profile_with("ci-")
        self.run_tool(
            "capture", "seal", "--run-dir", run, "--dest", self.root / "s-ok", "--profile", tc.with_credential(tracked)
        )
        meta = json.loads((self.root / "s-ok" / "SEAL.json").read_text())
        self.assertEqual(meta["kept_session_prefix"], "ci-")


class SkillTextTests(unittest.TestCase):
    """AC10-AC12, AC14: the skill text admits the setting and passes the profile."""

    def test_floors_and_formats_admit_the_one_relaxation(self) -> None:
        skill = " ".join(TEXTS["SKILL.md"].read_text(encoding="utf-8").split())
        self.assertIn(
            "It never weakens these, with one exception: a tracked `keep_session_prefix`", skill
        )
        self.assertFalse("whatever its prefix" in TEXTS["aws.md"].read_text(encoding="utf-8"))
        formats = TEXTS["formats.md"].read_text(encoding="utf-8")
        section = formats.split("### Kept session prefix", 1)[1].split("\n### ", 1)[0]
        for pin in (
            "is the one profile setting that relaxes redaction",
            "`^[a-z][a-z0-9]{1,15}-$`",
            "**Tracked only.**",
            "**Session names only.**",
            "**Plain names only.**",
            "`kept_session_prefix` and `profile_sha256`",
        ):
            self.assertTrue(pin in section, pin)
        self.assertIn("except through a tracked `keep_session_prefix`", formats)

    def test_every_redaction_step_passes_the_profile(self) -> None:
        # A command written out with its flags; a bare tool name in prose describes, not instructs.
        command = re.compile(
            r"`((?:redact|redaction_scan|seal_write)\.py|capture\.py seal) --[^`]*`"
        )
        found = 0
        for name in ("SKILL.md", "owner.md", "review.md", "observe.md", "aws.md"):
            for m in command.finditer(TEXTS[name].read_text()):
                found += 1
                self.assertIn("--profile", m[0], name)
        self.assertGreaterEqual(found, 7)

    def test_an_activation_query_covers_the_kept_prefix(self) -> None:
        queries = json.loads(EVALS.read_text())
        self.assertTrue(
            any(
                q["should_trigger"] and "prefix" in q["query"].lower()
                for q in queries
                if q.get("skill", "shared-environment") == "shared-environment"
            )
        )
