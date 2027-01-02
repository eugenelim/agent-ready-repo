"""Synthetic capture tests. No cloud credentials or network required."""

import ast
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = (
    Path(__file__).resolve().parents[3] / ".apm" / "skills" / "shared-environment" / "scripts"
)


SCRIPT_FILES = {p.stem: p for p in SCRIPTS.glob("*.py")}


def load(name):
    spec = importlib.util.spec_from_file_location(
        "shared_environment_" + name + "_under_test", SCRIPT_FILES[name]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


sys.path.insert(0, str(SCRIPTS))
aws = load("aws_adapter")
c = load("capture")
v = load("capture_verify")
parity = load("observer_parity")


def seal_profile(
    root,
    *lines,
    environment="test",
    name="seal-profile",
    region="us-east-1",
    credential="observer",
):
    """A tracked profile file holding `lines`: the profile a run captured with the fixture's
    profile is sealed and verified against (the same environment, region and observer
    credential the runner recorded)."""
    path = Path(root) / name
    head = [
        "- environment: " + environment,
        "- region: " + region,
        "- observer_credential_ref: " + credential,
    ]
    path.write_text("".join(x + "\n" for x in [*head, *lines]))
    return path


def with_credential(profile, credential="observer", name="sealing-profile"):
    """A copy of a tracked profile file that also names the observer credential the runner
    recorded, for a suite whose own profile leaves it to the test's run profile."""
    copy = Path(profile).with_name(name)
    text = Path(profile).read_text(encoding="utf-8")
    copy.write_text(text + "- observer_credential_ref: " + credential + "\n", encoding="utf-8")
    return copy


def rewrite_chain(run, rows_edit=None, outputs=None, plan_edit=None):
    """Rewrite a run folder and re-link its chain, so only the rule under test fails.

    `outputs` maps an output file name to new bytes (the call row's digest and size follow);
    `plan_edit` changes the parsed plan, which is written back with the `begin` line's digest;
    `rows_edit` changes the parsed chain rows last. `prev` and `seq` are rebuilt.
    """
    run = Path(run)
    chain = run / "chain.jsonl"
    rows = [json.loads(x) for x in chain.read_text().splitlines()]
    for name, data in (outputs or {}).items():
        (run / "out" / name).chmod(0o600)
        (run / "out" / name).write_bytes(data)
        for row in rows:
            if row.get("stdout_file") == name:
                row["stdout_sha256"], row["bytes"] = c.e.sha256_hex(data), len(data)
    if plan_edit is not None:
        plan = json.loads((run / "plan.json").read_bytes())
        plan_edit(plan)
        (run / "plan.json").chmod(0o600)
        (run / "plan.json").write_bytes(json.dumps(plan).encode())
        rows[0]["plan_sha256"] = c.e.sha256_hex((run / "plan.json").read_bytes())
    if rows_edit:
        rows_edit(rows)
    prev, lines = "0" * 64, []
    for seq, row in enumerate(rows, 1):
        row["seq"], row["prev"] = seq, prev
        line = c.e.canonical(row) + b"\n"
        prev = c.e.sha256_hex(line)
        lines.append(line)
    run.chmod(0o700)
    chain.chmod(0o600)
    chain.write_bytes(b"".join(lines))


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.step = {
            "label": "instances",
            "service": "ec2",
            "verb": "describe-instances",
            "args": [],
        }
        self.plan = {"format": 1, "environment": "test", "steps": [self.step]}
        self.profile = {
            "environment": "test",
            "region": "us-east-1",
            "observer_identity": "111111111111/observer-role",
            "observer_credential_ref": "observer",
            "expected_identity": "111111111111/owner-role",
        }
        self.calls = []

    def executor(self, argv, env, timeout):
        self.calls.append((argv, env, timeout))
        data = (
            {"Arn": "arn:aws:sts::111111111111:assumed-role/observer-role/session"}
            if "get-caller-identity" in argv
            else {"Reservations": []}
        )
        return 0, json.dumps(data).encode(), b"", False

    def frozen(self):
        source = self.root / "source.json"
        source.write_text(json.dumps(self.plan))
        out = self.root / "frozen.json"
        result = c.plan_freeze(source, out)
        self.assertTrue(result.ok)
        self.assertEqual(result.info["sha256"], c.e.sha256_hex(out.read_bytes()))
        self.assertEqual(out.stat().st_mode & 0o777, 0o400)
        return out

    def run_one(self, executor=None):
        plan = self.frozen()
        run = self.root / "run"
        result = c.run_capture(plan, self.profile, run, executor or self.executor)
        return plan, run, result

    def test_policy(self):
        self.assertEqual(aws.check_step(self.step), (True, "ok"))
        self.assertEqual(aws.check_step(dict(self.step, verb="unknown"))[1], "not-allowed")
        for service, verb in aws.DENY_NOTES:
            self.assertEqual(
                aws.check_step(dict(self.step, service=service, verb=verb))[1], "denied-verb"
            )
        for opt in aws.GLOBAL_DENY:
            for args in ([opt, "v"], [opt + "=v"]):
                self.assertEqual(aws.check_step(dict(self.step, args=args))[1], "global-option")
        for value in ("file://x", "fileb://x"):
            self.assertEqual(
                aws.check_step(dict(self.step, args=["--filter", value]))[1], "file-value"
            )
        self.assertEqual(
            aws.check_step(dict(self.step, service="dynamodb", verb="get-item"))[1], "required-arg"
        )
        self.assertEqual(aws.check_step(dict(self.step, args=["x" * 1025]))[1], "bad-step")
        for service, verb in (("dynamodb", "list-tables"), ("ec2", "describe-nat-gateways")):
            self.assertEqual(
                aws.check_step(dict(self.step, service=service, verb=verb)), (True, "ok")
            )
        self.assertEqual(
            aws.check_step(dict(self.step, service="dynamodb", verb="scan"))[1], "not-allowed"
        )

    def test_hostile_and_large_plans(self):
        p = self.root / "bad.json"
        for raw in (
            b'{"format":1,"format":1}',
            b'{"x":NaN}',
            b'{"x":' + b"[" * 2000 + b"0" + b"]" * 2000 + b"}",
        ):
            p.write_bytes(raw)
            with self.assertRaises(ValueError):
                c.load_plan(p)
        p.write_text(json.dumps(dict(self.plan, steps=[self.step] * 201)))
        with self.assertRaises(ValueError):
            c.load_plan(p)

    def test_freeze_exclusive_and_expectations(self):
        self.frozen()
        with self.assertRaises(FileExistsError):
            c.plan_freeze(self.root / "source.json", self.root / "frozen.json")
        self.plan["expectations_sha256"] = "a" * 64
        p = self.root / "expect.json"
        p.write_text(json.dumps(self.plan))
        with self.assertRaises(ValueError):
            c.plan_freeze(p, self.root / "new.json")

    def test_run_and_literal_argv(self):
        self.step["args"] = ["--query", "$(touch nope); & |"]
        plan, run, r = self.run_one()
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(
            self.calls[1][0],
            [
                "aws",
                "--profile",
                "observer",
                "--region",
                "us-east-1",
                "ec2",
                "describe-instances",
                "--query",
                "$(touch nope); & |",
                "--output",
                "json",
                "--debug",
            ],
        )
        row = next(
            json.loads(x)
            for x in (run / "chain.jsonl").read_text().splitlines()
            if '"kind":"call"' in x
        )
        self.assertEqual(
            row["argv"][-2:], ["--output", "json"]
        )  # the chain records the planned argv; --debug is the runner's own
        self.assertNotIn("--debug", self.calls[0][0])  # the identity probe is not run with debug
        self.assertEqual(
            {k for k in self.calls[1][1] if k.startswith("AWS_")},
            {"AWS_PAGER", "AWS_EC2_METADATA_DISABLED"},
        )
        self.assertTrue(v.verify_capture(run, plan).ok)
        self.assertEqual(next((run / "out").iterdir()).stat().st_mode & 0o777, 0o400)
        self.assertFalse(c.run_capture(plan, self.profile, run, self.executor).ok)
        sealed = c.seal_capture(run, self.root / "seal", True, seal_profile(self.root))
        self.assertTrue(sealed.ok, sealed.errors)
        meta = json.loads((self.root / "seal" / "SEAL.json").read_bytes())
        self.assertEqual(meta["capture_plan_sha256"], c.e.sha256_hex(plan.read_bytes()))
        self.assertTrue(c.e.verify_seal(self.root / "seal").ok)
        (self.root / "seal").chmod(0o700)

    def test_identity_mismatch(self):
        def wrong(argv, env, timeout):
            self.calls.append(argv)
            return 0, b'{"Arn":"arn:aws:sts::111111111111:assumed-role/owner-role/s"}', b"", False

        plan, run, r = self.run_one(wrong)
        self.assertFalse(r.ok)
        self.assertEqual(len(self.calls), 1)
        rows = [json.loads(x) for x in (run / "chain.jsonl").read_bytes().splitlines()]
        self.assertEqual(rows[-2]["reason"], "identity-mismatch")
        self.assertEqual(rows[-1]["status"], "invalid")
        self.assertFalse(c.seal_capture(run, self.root / "seal", True, seal_profile(self.root)).ok)

    def test_profile_refusals(self):
        plan = self.frozen()
        for key in ("observer_identity", "observer_credential_ref"):
            for value in ("<local>", ""):
                self.assertFalse(
                    c.run_capture(
                        plan, dict(self.profile, **{key: value}), self.root / key, self.executor
                    ).ok
                )
        self.assertFalse(
            c.run_capture(
                plan,
                dict(self.profile, expected_identity=self.profile["observer_identity"]),
                self.root / "equal",
                self.executor,
            ).ok
        )

    def test_end_identity_mismatch(self):
        probes = 0

        def changing(argv, env, timeout):
            nonlocal probes
            if "get-caller-identity" in argv:
                probes += 1
                if probes == 2:
                    return (
                        0,
                        b'{"Arn":"arn:aws:sts::111111111111:assumed-role/owner-role/s"}',
                        b"",
                        False,
                    )
            return self.executor(argv, env, timeout)

        _, run, result = self.run_one(changing)
        self.assertFalse(result.ok)
        self.assertEqual(v.verify_capture(run).info["end"]["status"], "invalid")

    def test_environment_and_identity_parser(self):
        env = aws.child_env({
            "AWS_PROFILE": "owner",
            "AWS_ACCESS_KEY_ID": "synthetic",
            "PATH": "/bin",
            "OTHER": "drop",
        })
        self.assertNotIn("AWS_PROFILE", env)
        self.assertNotIn("AWS_ACCESS_KEY_ID", env)
        self.assertNotIn("OTHER", env)
        self.assertEqual(
            aws.parse_identity(b'{"Arn":"arn:aws:iam::111111111111:role/path/observer-role"}'),
            self.profile["observer_identity"],
        )
        self.assertEqual(
            aws.parse_identity(b'{"Arn":"arn:aws:iam::111111111111:root"}'),
            "111111111111/<non-role>",
        )

    def test_verified_expectations_seal(self):
        import envwrite

        evidence = self.root / "expectations.txt"
        evidence.write_bytes(b"synthetic expectations\n")
        seal = self.root / "expectations-seal"
        self.assertTrue(envwrite.write_seal(seal, [evidence], allow_unscanned=True).ok)
        self.plan["expectations_sha256"] = c.e.sha256_hex(evidence.read_bytes())
        source = self.root / "source.json"
        source.write_text(json.dumps(self.plan))
        frozen = self.root / "frozen.json"
        self.assertTrue(c.plan_freeze(source, frozen, seal).ok)
        run = self.root / "run"
        self.assertTrue(c.run_capture(frozen, self.profile, run, self.executor).ok)
        dest = self.root / "capture-seal"
        self.assertTrue(c.seal_capture(run, dest, True, seal_profile(self.root)).ok)
        self.assertEqual(
            json.loads((dest / "SEAL.json").read_bytes())["expectations_sha256"],
            self.plan["expectations_sha256"],
        )
        self.assertTrue(c.e.verify_seal(dest).ok)
        # Restore write permission for TemporaryDirectory cleanup.
        seal.chmod(0o700)
        dest.chmod(0o700)

    def test_refused_and_timeout(self):
        self.plan["steps"].append(dict(self.step, verb="unknown"))
        # Core deliberately rechecks plans; construct a frozen fixture containing a refusal.
        plan = self.root / "frozen.json"
        plan.write_text(json.dumps(self.plan))
        plan.chmod(0o400)
        run = self.root / "run"
        self.assertTrue(c.run_capture(plan, self.profile, run, self.executor).ok)
        self.assertEqual(v.verify_capture(run).info["end"]["refused"], 1)

        def timed(argv, env, timeout):
            return (
                (124, b"", b"", True)
                if "describe-instances" in argv
                else self.executor(argv, env, timeout)
            )

        self.assertFalse(c.run_capture(plan, self.profile, self.root / "timed", timed).ok)
        self.assertIn(b'"kind":"timeout"', (self.root / "timed" / "chain.jsonl").read_bytes())

    def test_verifier_tampering(self):
        plan, run, _ = self.run_one()
        output = next((run / "out").iterdir())
        old = output.read_bytes()
        output.chmod(0o600)
        output.write_bytes(b"changed")
        self.assertFalse(v.verify_capture(run).ok)
        output.write_bytes(old)
        extra = run / "out" / "extra.json"
        extra.write_bytes(b"{}")
        self.assertFalse(v.verify_capture(run).ok)
        extra.unlink()
        output.unlink()
        self.assertFalse(v.verify_capture(run).ok)
        output.write_bytes(old)
        other = self.root / "other.json"
        other.write_bytes(b"{}")
        self.assertFalse(v.verify_capture(run, other).ok)
        chain = run / "chain.jsonl"
        original = chain.read_bytes()
        chain.write_bytes(original.replace(b'"prev":"', b'"prev":"a', 1))
        self.assertFalse(v.verify_capture(run).ok)
        self.assertFalse(
            c.seal_capture(run, self.root / "broken", True, seal_profile(self.root)).ok
        )
        chain.write_bytes(b"\n".join(original.split(b"\n")[:-2]) + b"\n")
        self.assertFalse(v.verify_capture(run).ok)
        self.assertFalse(
            c.seal_capture(run, self.root / "missing", True, seal_profile(self.root)).ok
        )

    def test_read_only_imports(self):
        tree = ast.parse((SCRIPTS / "capture_verify.py").read_text())
        imports = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        }
        self.assertFalse(imports & {"envwrite", "capture"})

    def test_parity(self):
        _, run, _ = self.run_one()
        events = self.root / "events.json"
        rows = [
            {"EventId": str(i), "EventName": name, "Username": "arn:aws:sts::111111111111:assumed-role/observer-role/s"}
            for i, name in enumerate(("GetCallerIdentity", "DescribeInstances"))
        ]
        events.write_text(json.dumps({"Events": rows}))
        self.assertTrue(parity.parity(events, run, "observer-role").ok)
        events.write_text(json.dumps({"Records": []}))
        r = parity.parity(events, run, "observer-role")
        self.assertEqual(r.errors, ["no event matches the observer tag"])
        events.write_text(json.dumps({"Events": rows[:1]}))
        r = parity.parity(events, run, "observer-role")
        self.assertTrue(r.ok)
        self.assertTrue(r.warnings)
        rows.append({
            "EventId": "extra",
            "EventName": "DeleteVpc",
            "Username": "arn:aws:sts::111111111111:assumed-role/observer-role/s",
        })
        events.write_text(json.dumps({"Events": rows}))
        self.assertFalse(parity.parity(events, run, "observer-role").ok)
        events.write_bytes(b'{"Events":NaN}')
        self.assertEqual(parity.parity(events, run, "observer-role").errors, ["invalid input"])

    def test_writable_plan_sha_mismatch_and_timeout_bounds(self):
        plan = self.frozen()
        plan.chmod(0o620)
        self.assertFalse(c.run_capture(plan, self.profile, self.root / "w", self.executor).ok)
        plan.chmod(0o400)
        for bad in (0, -1, 601):
            self.assertFalse(
                c.run_capture(
                    plan, self.profile, self.root / (f"t{bad}"), self.executor, timeout=bad
                ).ok
            )
        self.assertEqual(self.calls, [])
        profile = self.root / "profile.md"
        profile.write_text("\n".join("- " + k + ": " + v for k, v in self.profile.items()))
        base = [
            sys.executable,
            str(SCRIPTS / "capture.py"),
            "run",
            "--plan",
            str(plan),
            "--profile",
            str(profile),
            "--run-dir",
            str(self.root / "cli"),
        ]
        result = subprocess.run(base + ["--plan-sha256", "0" * 64], capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertFalse((self.root / "cli").exists())
        self.assertEqual(
            subprocess.run(base + ["--timeout", "601"], capture_output=True).returncode, 2
        )

    def test_option_prefixes_are_refused(self):
        for args in (
            ["--prof", "x"],
            ["--endpoint=http://h"],
            ["--reg=eu-west-9"],
            ["--no-verify"],
            ["--outp", "text"],
            ["--debug"],
        ):
            self.assertFalse(aws.check_step(dict(self.step, args=args))[0], args)
        item = {"label": "i", "service": "dynamodb", "verb": "get-item"}
        for extra in ("--no-consistent", "--no-consistent-r", "--no-consistent-read"):
            self.assertFalse(
                aws.check_step(dict(item, args=["--consistent-read", extra]))[0], extra
            )
        self.assertTrue(
            aws.check_step(dict(self.step, args=["--instance-ids", "i-0123456789abcdef0"]))[0]
        )

    def test_real_subprocess_cli_and_missing_cli(self):
        fake = self.root / "aws"
        fake.write_text(
            "#!"
            + sys.executable
            + '\nimport json,sys\nprint(json.dumps({"Arn":"arn:aws:sts::111111111111:assumed-role/observer-role/s"} if "get-caller-identity" in sys.argv else {"Reservations":[]}))\n'
        )
        fake.chmod(0o755)
        profile = self.root / "profile.md"
        profile.write_text("\n".join("- " + k + ": " + value for k, value in self.profile.items()))
        plan = self.frozen()
        env = dict(os.environ, PATH=str(self.root))
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "capture.py"),
                "run",
                "--plan",
                str(plan),
                "--profile",
                str(profile),
                "--run-dir",
                str(self.root / "real"),
            ],
            env=env,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        fake.unlink()
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "capture.py"), "check"], env=env, capture_output=True
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn(aws.INSTALL_HINT.encode(), result.stdout)
