"""Inventory sweep diff on synthetic journals and sweep seals."""

import contextlib
import importlib
import io
import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import test_capture as tc

c, SCRIPTS = tc.c, tc.SCRIPTS

e = c.e
sys.path.insert(0, str(SCRIPTS))
import inventory as inv  # noqa: E402


def module(name):
    return importlib.import_module(name)


def chain(rows: list, environment="synthetic", lane=None) -> bytes:
    """A format-1 journal built by hand: start line, then each row with its hash link."""
    start = {
        "kind": "note",
        "action": "start",
        "actor": "owner",
        "environment": environment,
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


def before(op, ids):
    return {
        "kind": "before",
        "action": "x",
        "actor": "owner",
        "op": op,
        "ids": ids,
        "spend": 0,
        "decision_row": 1,
    }


def after(ref, result="ok"):
    return {
        "kind": "after",
        "action": "x",
        "actor": "owner",
        "ref": ref,
        "result": result,
        "request_ids": ["R1"],
    }


def adopt(ids):
    return {"kind": "adopt", "action": "x", "actor": "owner", "ids": ids, "note": "adopted"}


BODIES = {
    ("ec2", "describe-instances"): {
        "Reservations": [
            {
                "Instances": [
                    {"InstanceId": "i-0a1", "State": {"Name": "running"}},
                    {"InstanceId": "i-0dead", "State": {"Name": "terminated"}},
                ]
            }
        ]
    },
    ("ec2", "describe-volumes"): {
        "Volumes": [{"VolumeId": "vol-0a1"}, {"VolumeId": "vol-0orphan"}]
    },
    ("ec2", "describe-snapshots"): {
        "Snapshots": [
            {"SnapshotId": "snap-0a1", "VolumeId": "vol-0a1"},
            {"SnapshotId": "snap-0x", "VolumeId": "vol-0z"},
        ]
    },
    ("ec2", "describe-subnets"): {"Subnets": [{"SubnetId": "subnet-0def", "DefaultForAz": True}]},
    ("ec2", "describe-vpcs"): {"Vpcs": [{"VpcId": "vpc-0default", "IsDefault": True}]},
    ("ec2", "describe-security-groups"): {
        "SecurityGroups": [
            {"GroupId": "sg-0def", "GroupName": "default"},
            {"GroupId": "sg-0mine", "GroupName": "x"},
        ]
    },
    ("logs", "describe-log-groups"): {
        "logGroups": [
            {"logGroupName": "/aws/lambda/fn-a"},
            {"logGroupName": "/aws/other"},
            {"logGroupName": "/aws/lambda/fn-z"},
            {"logGroupName": "/custom/fn-a"},
        ]
    },
    ("rds", "describe-db-instances"): {"DBInstances": [{"DBInstanceIdentifier": "db-a"}]},
    ("rds", "describe-db-snapshots"): {
        "DBSnapshots": [{"DBSnapshotIdentifier": "rds-db-a-2026", "DBInstanceIdentifier": "db-a"}]
    },
    ("iam", "list-roles"): {
        "Roles": [
            {"RoleName": "AWSServiceRoleForX", "Path": "/aws-service-role/x/"},
            {"RoleName": "mine", "Path": "/"},
        ]
    },
    ("cloudformation", "list-stacks"): {
        "StackSummaries": [
            {"StackName": "s-live", "StackStatus": "CREATE_COMPLETE"},
            {"StackName": "s-old", "StackStatus": "DELETE_COMPLETE"},
        ]
    },
}


def seal_inventory(
    root: Path,
    seals: Path,
    name="inv-1",
    lane=None,
    environment="synthetic",
    begin=None,
    with_sweep=True,
    extra_begin=None,
    empty=False,
    sweep_environment=None,
    sweep_lane=None,
    claimed_begin=None,
    first_kind="begin",
) -> Path:
    """A sealed inventory.json naming sweep seals under `seals` (stand-ins: a chain.jsonl whose begin line carries the sweep time)."""
    import datetime as dt

    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: UP017 (dt.UTC needs Python 3.11; the tools run on 3.9)
    begin = begin or now
    hashes, begins = [], []
    for n, when in enumerate([begin] + ([extra_begin] if extra_begin else [])):
        src = root / f"src-{name}-{n}"
        src.mkdir()
        (src / "chain.jsonl").write_bytes(
            e.canonical({
                "kind": first_kind,
                "utc": when,
                "environment": sweep_environment or environment,
                "lane": sweep_lane,
                "note": f"{name}-{n}",
            })
            + b"\n"
        )
        sweep = seals / f"sweep-{name}-{n}"
        assert (
            module("envwrite")
            .write_seal(str(sweep), [str(src / "chain.jsonl")], subject=str(src / "chain.jsonl"))
            .ok
        )
        hashes.append(e.verify_seal(sweep).info["seal_sha256"])
        begins.append(claimed_begin or when)
        if not with_sweep:
            Path(sweep).chmod(0o700)
            for f in sweep.iterdir():
                Path(f).chmod(0o600)
            shutil.rmtree(sweep)
    if empty:
        hashes, begins = [], []
    src = root / ("src-" + name)
    src.mkdir()
    (src / "inventory.json").write_bytes(
        e.canonical({
            "format": 1,
            "environment": environment,
            "lane": lane,
            "classes": {},
            "sweep_seal_sha256": hashes,
            "sweep_begin_utc": begins,
            "families": [],
        })
        + b"\n"
    )
    dest = seals / name
    assert (
        module("envwrite")
        .write_seal(str(dest), [str(src / "inventory.json")], subject=str(src / "inventory.json"))
        .ok
    )
    return dest


class InventoryTests(unittest.TestCase):
    """A real sweep seal: a frozen plan of list steps, run through the capture runner with a fake provider, then sealed."""

    setUp, executor, frozen, run_one = (
        tc.CaptureTests.setUp,
        tc.CaptureTests.executor,
        tc.CaptureTests.frozen,
        tc.CaptureTests.run_one,
    )

    def sweep(self, bodies=BODIES, name="sweep", narrow=()) -> Path:
        self.plan["environment"] = self.profile["environment"] = "synthetic"
        self.plan["steps"] = [
            {"label": "{}-{}".format(*k), "service": k[0], "verb": k[1], "args": list(narrow)}
            for k in bodies
        ]

        def run(argv, env, timeout):
            if "get-caller-identity" in argv:
                return self.executor(argv, env, timeout)
            return 0, json.dumps(bodies[(argv[5], argv[6])]).encode(), b"", False

        for stale in (self.root / "run", self.root / "frozen.json", self.root / "source.json"):
            if stale.exists():
                if stale.is_dir():
                    for parent, dirs, _ in os.walk(stale):
                        for d in dirs:
                            (Path(parent) / d).chmod(0o700)
                    Path(stale).chmod(0o700)
                    shutil.rmtree(stale)
                else:
                    Path(stale).chmod(0o600)
                    stale.unlink()
        _, runfolder, result = self.run_one(run)
        self.assertTrue(result.ok, result.errors)
        dest = self.root / name
        seal_profile = tc.seal_profile(self.root, environment="synthetic")
        self.assertTrue(c.seal_capture(runfolder, dest, profile=seal_profile).ok)
        return dest

    def diff(self, journal: bytes, **kw):
        seal = kw.pop("sweep", None) or self.sweep()
        return inv.build(
            [seal],
            journal,
            "synthetic",
            kw.pop("lane", None),
            kw.pop("others", []),
            kw.pop("never_touch", ()),
        )

    def test_every_class(self) -> None:
        journal = chain([
            before("create", ["vol-0a1"]),
            after(2),  # live and present
            before("create", ["i-0a1"]),
            after(4),  # live and present
            before("create", ["i-0gone"]),
            after(6),  # live, absent: ghost
            before("create", ["sg-0old"]),
            after(8),
            before("delete", ["sg-0old"]),
            after(10),  # gone-ok
            before("create", ["vol-0oops"]),
            after(12),
            before("delete", ["vol-0oops"]),
            after(14),
            adopt(["fn-a"]),
            adopt(["db-a"]),
        ])
        doc = self.diff(journal, never_touch=["sg-0mine"])
        k = doc["classes"]
        self.assertEqual(k["live-journalled"], ["db-a", "i-0a1", "vol-0a1"])
        self.assertEqual(k["ghost"], ["i-0gone"])
        self.assertEqual(k["gone-ok"], ["sg-0old", "vol-0oops"])
        self.assertEqual(k["derived"], ["/aws/lambda/fn-a", "rds-db-a-2026", "snap-0a1"])
        self.assertEqual(k["protected"], ["sg-0mine"])
        self.assertEqual(
            k["provider-default"], ["AWSServiceRoleForX", "sg-0def", "subnet-0def", "vpc-0default"]
        )
        self.assertEqual(
            k["unexplained"],
            [
                "/aws/lambda/fn-z",
                "/aws/other",
                "/custom/fn-a",
                "mine",
                "s-live",
                "snap-0x",
                "vol-0orphan",
            ],
        )
        self.assertEqual(k["not-covered"], ["fn-a"])
        self.assertNotIn("i-0dead", sum(k.values(), []))  # terminated instances are absent
        self.assertNotIn("s-old", sum(k.values(), []))  # a deleted stack is absent
        self.assertEqual(set(inv.findings(doc)), {"ghost", "derived", "unexplained"})

    def test_a_journalled_name_does_not_hide_a_same_named_orphan_of_another_kind(self) -> None:
        seal = self.sweep({
            ("iam", "list-roles"): {"Roles": [{"RoleName": "e-l-app", "Path": "/"}]},
            ("s3api", "list-buckets"): {"Buckets": [{"Name": "e-l-app"}]},
        })
        doc = inv.build([seal], chain([adopt(["e-l-app"])]), "synthetic", None)
        self.assertEqual(doc["classes"]["ambiguous"], ["iam-role:e-l-app", "s3-bucket:e-l-app"])
        self.assertEqual(doc["classes"]["live-journalled"], [])
        self.assertIn("ambiguous", inv.findings(doc))
        # an ARN names its kind: the role is journalled, the bucket is the orphan
        doc = inv.build(
            [seal], chain([adopt(["arn:aws:iam::111111111111:role/e-l-app"])]), "synthetic", None
        )
        self.assertEqual(
            (doc["classes"]["live-journalled"], doc["classes"]["unexplained"]),
            (["iam-role:e-l-app"], ["s3-bucket:e-l-app"]),
        )

    def test_an_arn_only_matches_its_own_kind_and_name(self) -> None:
        seal = self.sweep({
            ("s3api", "list-buckets"): {"Buckets": [{"Name": "bkt"}]},
            ("iam", "list-roles"): {"Roles": [{"RoleName": "bkt", "Path": "/"}]},
        })
        doc = inv.build(
            [seal],
            chain([
                adopt(["arn:aws:s3:::other"]),
                adopt(["arn:aws:iam::111111111111:role/path/bkt"]),
            ]),
            "synthetic",
            None,
        )
        self.assertEqual(doc["classes"]["live-journalled"], ["iam-role:bkt"])
        self.assertEqual(doc["classes"]["unexplained"], ["s3-bucket:bkt"])
        self.assertEqual(doc["classes"]["not-covered"], [])
        self.assertEqual(doc["classes"]["ghost"], ["arn:aws:s3:::other"])  # a covered kind, absent

    def test_a_sweep_that_narrows_or_truncates_is_refused(self) -> None:
        for n, args in enumerate((
            ["--query", "Volumes[0]"],
            ["--filters", "Name=tag:x,Values=y"],
            ["--max-items", "1"],
            ["--owners", "all"],
            ["--page-size", "1"],
            ["--no-paginate"],
        )):
            seal = self.sweep(
                {("ec2", "describe-snapshots"): {"Snapshots": []}},
                narrow=args,
                name=f"narrow-{n}",
            )
            with self.assertRaises(inv.InventoryError, msg=args):
                inv.build([seal], chain([]), "synthetic", None)
        ok = self.sweep(
            {("ec2", "describe-snapshots"): {"Snapshots": []}},
            narrow=["--owner-ids", "self"],
            name="ok-sweep",
        )
        self.assertEqual(
            inv.build([ok], chain([]), "synthetic", None)["families"], ["ec2 describe-snapshots"]
        )
        trunc = self.sweep(
            {("ec2", "describe-volumes"): {"Volumes": [], "NextToken": "abc"}}, name="trunc"
        )
        with self.assertRaises(inv.InventoryError):
            inv.build([trunc], chain([]), "synthetic", None)

    def test_redacted_ids_refuse_the_diff(self) -> None:
        red = self.sweep(
            {("s3api", "list-buckets"): {"Buckets": [{"Name": "<redacted-name>"}]}}, name="red"
        )
        with self.assertRaises(inv.InventoryError):
            inv.build([red], chain([]), "synthetic", None)

    def test_iam_users_are_not_a_sweep_family(self) -> None:
        import aws_adapter

        self.assertNotIn(
            ("iam", "list-users"), aws_adapter.ALLOW
        )  # capture redaction merges every user into one item
        self.assertNotIn(("iam", "list-users"), inv.FAMILIES)

    def test_a_sweep_of_another_environment_or_lane_is_refused(self) -> None:
        seal = self.sweep()
        with self.assertRaises(inv.InventoryError):
            inv.build([seal], chain([], environment="elsewhere"), "elsewhere", None)
        inv.build(
            [seal], chain([], lane="alpha"), "synthetic", "alpha"
        )  # an account-wide sweep serves any lane
        src = self.root / "src-beta"
        src.mkdir()
        (src / "chain.jsonl").write_bytes(
            b'{"kind":"begin","utc":"2026-01-01T00:00:00Z","environment":"synthetic","lane":"beta"}\n'
        )
        beta = self.root / "beta-sweep"
        self.assertTrue(
            module("envwrite")
            .write_seal(str(beta), [str(src / "chain.jsonl")], subject=str(src / "chain.jsonl"))
            .ok
        )
        with self.assertRaises(inv.InventoryError):
            inv.build(
                [beta], chain([], lane="alpha"), "synthetic", "alpha"
            )  # another lane's sweep
        with self.assertRaises(inv.InventoryError):
            inv.build([beta], chain([]), "synthetic", None)
        doc = inv.build([seal], chain([]), "synthetic", None)
        self.assertEqual(doc["sweep_observer"], ["111111111111/observer-role"])

    def test_a_sweep_without_a_begin_time_is_refused(self) -> None:
        src = self.root / "src-nobegin"
        src.mkdir()
        (src / "chain.jsonl").write_bytes(b'{"kind":"end"}\n')
        seal = self.root / "nobegin"
        self.assertTrue(
            module("envwrite")
            .write_seal(str(seal), [str(src / "chain.jsonl")], subject=str(src / "chain.jsonl"))
            .ok
        )
        with self.assertRaises(inv.InventoryError):
            inv.build([seal], chain([]), "synthetic", None)

    def test_an_id_created_again_after_a_delete_and_gone_is_a_ghost(self) -> None:
        seal = self.sweep({("ec2", "describe-volumes"): {"Volumes": []}})
        journal = chain([
            before("create", ["vol-0r"]),
            after(2),
            before("delete", ["vol-0r"]),
            after(4),
            before("create", ["vol-0r"]),
            after(6),
        ])
        doc = inv.build([seal], journal, "synthetic", None)
        self.assertEqual((doc["classes"]["ghost"], doc["classes"]["gone-ok"]), (["vol-0r"], []))

    def test_an_aws_managed_key_seen_through_describe_key_is_a_provider_default(self) -> None:
        seal = self.sweep({
            ("kms", "describe-key"): {
                "KeyMetadata": {"KeyId": "key-aws-1", "KeyManager": "AWS"}
            },  # seen first, then listed
            ("kms", "list-keys"): {"Keys": [{"KeyId": "key-aws-1"}, {"KeyId": "key-mine"}]},
        })
        doc = inv.build([seal], chain([]), "synthetic", None)
        self.assertEqual(
            (doc["classes"]["provider-default"], doc["classes"]["unexplained"]),
            (["key-aws-1"], ["key-mine"]),
        )

    def test_a_deleted_id_still_present_is_a_finding(self) -> None:
        journal = chain([
            before("create", ["vol-0orphan"]),
            after(2),
            before("delete", ["vol-0orphan"]),
            after(4),
        ])
        doc = self.diff(journal)
        self.assertEqual(doc["classes"]["deleted-but-present"], ["vol-0orphan"])
        self.assertIn("deleted-but-present", inv.findings(doc))

    def test_other_lane_ids_are_not_unexplained_here(self) -> None:
        mine = chain([before("create", ["vol-0a1"]), after(2)], lane="alpha")
        theirs = chain([before("create", ["vol-0orphan"]), after(2)], lane="beta")
        doc = self.diff(mine, lane="alpha", others=[theirs])
        self.assertEqual(doc["classes"]["other-lane"], ["vol-0orphan"])
        self.assertNotIn("vol-0orphan", doc["classes"]["unexplained"])

    def test_the_diff_is_deterministic_and_pins_its_inputs(self) -> None:
        journal = chain([before("create", ["vol-0a1"]), after(2)])
        seal = self.sweep()
        a = inv.build([seal], journal, "synthetic", None)
        b = inv.build([seal], journal, "synthetic", None)
        self.assertEqual(e.canonical(a), e.canonical(b))
        self.assertEqual(
            a["journal_head_sha256"], e.sha256_hex(journal.rstrip(b"\n").split(b"\n")[-1] + b"\n")
        )
        self.assertEqual(a["sweep_seal_sha256"], [e.verify_seal(seal).info["seal_sha256"]])

    def test_a_tampered_sweep_is_refused(self) -> None:
        seal = self.sweep()
        Path(seal).chmod(0o700)
        Path(seal / "chain.jsonl").chmod(0o600)
        (seal / "chain.jsonl").write_bytes((seal / "chain.jsonl").read_bytes() + b" ")
        with self.assertRaises(inv.InventoryError):
            inv.build([seal], chain([]), "synthetic", None)

    def test_an_id_the_sweep_did_not_cover_is_not_a_ghost(self) -> None:
        seal = self.sweep({("ec2", "describe-volumes"): {"Volumes": []}})
        doc = inv.build(
            [seal],
            chain([before("create", ["i-0a1"]), after(2), before("create", ["vol-0q"]), after(4)]),
            "synthetic",
            None,
        )
        self.assertEqual(
            (doc["classes"]["not-covered"], doc["classes"]["ghost"]), (["i-0a1"], ["vol-0q"])
        )

    def test_the_cli_reports_findings_and_writes_inventory_json(self) -> None:
        seal = self.sweep()
        journal = self.root / "journal"
        journal.write_bytes(chain([before("create", ["vol-0a1"]), after(2)]))
        out = self.root / "inventory.json"
        argv = [
            "inventory_diff",
            "--sweep",
            str(seal),
            "--journal",
            str(journal),
            "--environment",
            "synthetic",
            "--out",
            str(out),
        ]
        buf = io.StringIO()
        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(buf):
            code = module("inventory_diff").main()
        report = json.loads(buf.getvalue())
        self.assertEqual((code, report["errors"]), (1, ["findings"]))
        self.assertIn("unexplained", report["info"]["findings"])
        doc = json.loads(out.read_text())
        self.assertEqual((doc["format"], doc["environment"]), (1, "synthetic"))
        self.assertEqual(out.stat().st_mode & 0o777, 0o600)
        again = io.StringIO()
        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(again):
            self.assertEqual(module("inventory_diff").main(), 1)
        self.assertEqual(
            json.loads(again.getvalue())["errors"], ["invalid input"]
        )  # --out never overwrites


class AgeGateTests(unittest.TestCase):
    from test_lanes import LaneTests as _L

    write_profile, set_local, run_tool, parsed = (
        _L.write_profile,
        _L.set_local,
        _L.run_tool,
        _L.parsed,
    )

    def setUp(self) -> None:
        import tempfile

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / "seals").mkdir(mode=0o700)
        self.journal, self.decisions = self.root / "journal", self.root / "decisions"
        self.local = self.root / "local.md"
        self.set_local("- environment: synthetic\n")
        self.write_profile(cap="5", extra="- inventory_max_age_hours: 24\n")

    def inventory_seal(self, name="inv-1", lane=None, environment="synthetic", **kw) -> Path:
        return seal_inventory(self.root, self.root / "seals", name, lane, environment, **kw)

    def test_a_before_needs_a_fresh_inventory_of_this_environment_and_lane(self) -> None:
        import envappend

        profile = self.parsed()
        with self.assertRaises(ValueError):
            envappend._check_inventory_age(profile)  # none at all
        self.inventory_seal("other-env", environment="elsewhere")
        self.inventory_seal("other-lane", lane="beta")
        with self.assertRaises(ValueError):
            envappend._check_inventory_age(profile)  # not ours
        self.inventory_seal("mine")
        envappend._check_inventory_age(profile)
        with (
            patch.object(inv, "age_seconds", return_value=24 * 3600 + 1),
            self.assertRaises(ValueError),
        ):
            envappend._check_inventory_age(profile)  # too old
        self.inventory_seal("stale-sweep", begin="2000-01-01T00:00:00Z")
        self.assertEqual(
            inv.newest_inventory_utc(profile) > "2020", True
        )  # the newer one still wins
        for bad in ("0", "-1", "x", "745", "<local>"):
            with self.assertRaises(ValueError):
                envappend._check_inventory_age(dict(profile, inventory_max_age_hours=bad))

    def test_the_age_is_the_sweep_time_and_the_named_sweeps_must_be_there(self) -> None:
        import envappend

        profile = self.parsed()
        self.inventory_seal("old-sweep", begin="2000-01-01T00:00:00Z")
        with self.assertRaises(ValueError):
            envappend._check_inventory_age(profile)  # sealed today, swept long ago
        self.inventory_seal("future", begin="2999-01-01T00:00:00Z")
        with self.assertRaises(ValueError):
            envappend._check_inventory_age(profile)  # a future time is no freshness
        self.inventory_seal("no-sweep", with_sweep=False)
        with self.assertRaises(ValueError):
            envappend._check_inventory_age(profile)  # its sweep seal is not in seals_dir
        self.inventory_seal("empty", empty=True)
        with self.assertRaises(ValueError):
            envappend._check_inventory_age(
                profile
            )  # an inventory that names no sweep proves nothing
        self.inventory_seal("two", begin=None, extra_begin="2000-01-01T00:00:00Z")
        with self.assertRaises(ValueError):
            envappend._check_inventory_age(profile)  # the oldest of its sweeps sets the age
        self.assertFalse(inv.age_ok("2999-01-01T00:00:00Z", 24))
        self.inventory_seal("good")
        envappend._check_inventory_age(profile)

    def test_the_gate_reads_each_sweep_s_own_begin_line_not_the_inventorys_claim(self) -> None:
        import envappend

        profile = self.parsed()
        self.inventory_seal(
            "lie", begin="2000-01-01T00:00:00Z", claimed_begin="2999-12-31T00:00:00Z"
        )
        import datetime as dt

        now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: UP017 (dt.UTC needs Python 3.11; the tools run on 3.9)
        self.inventory_seal("lie2", begin="2000-01-01T00:00:00Z", claimed_begin=now)
        with self.assertRaises(ValueError):
            envappend._check_inventory_age(
                profile
            )  # the claimed time is fresh, the sweep's own is not
        self.inventory_seal("other-env", sweep_environment="other-env")
        self.inventory_seal("other-lane", sweep_lane="beta")
        with self.assertRaises(ValueError):
            envappend._check_inventory_age(
                profile
            )  # a sweep of another environment or lane is no sweep of ours
        self.inventory_seal("own")
        envappend._check_inventory_age(profile)

    def test_a_tampered_inventory_seal_or_sweep_seal_does_not_count(self) -> None:
        import envappend

        profile = self.parsed()
        good = self.inventory_seal("good")
        envappend._check_inventory_age(profile)
        sweep = self.root / "seals" / "sweep-good-0"
        for victim, name in ((good, "inventory.json"), (sweep, "chain.jsonl")):
            Path(victim).chmod(0o700)
            Path(victim / name).chmod(0o600)
            original = (victim / name).read_bytes()
            (victim / name).write_bytes(original + b" ")
            with self.assertRaises(ValueError, msg=name):
                envappend._check_inventory_age(profile)
            (victim / name).write_bytes(original)
            Path(victim / name).chmod(0o400)
            Path(victim).chmod(0o500)
        envappend._check_inventory_age(profile)

    def test_a_named_chain_whose_first_line_is_not_a_begin_line_is_no_sweep(self) -> None:
        import envappend

        profile = self.parsed()
        self.inventory_seal("notbegin", first_kind="end")
        with self.assertRaises(ValueError):
            envappend._check_inventory_age(profile)
        self.inventory_seal("isbegin")
        envappend._check_inventory_age(profile)

    def test_unfilled_and_future_values_refuse_at_preflight_and_append(self) -> None:
        self.write_profile(cap="5", extra="- inventory_max_age_hours: <local>\n")
        errors = self.run_tool("preflight", "--profile", self.profile, code=1)["errors"]
        self.assertIn("inventory_max_age_hours must be between 0 and 744", errors)
        self.write_profile(cap="5", extra="- inventory_max_age_hours: 24\n")
        self.inventory_seal("future", begin="2999-01-01T00:00:00Z")
        self.assertTrue(
            any(
                x.startswith("no sealed inventory")
                for x in self.run_tool("preflight", "--profile", self.profile, code=1)["errors"]
            )
        )

    def test_preflight_reports_the_inventory_age(self) -> None:
        errors = self.run_tool("preflight", "--profile", self.profile, code=1)["errors"]
        self.assertTrue(any(x.startswith("no sealed inventory") for x in errors))
        self.inventory_seal()
        out = self.run_tool("preflight", "--profile", self.profile, code=1)
        self.assertFalse(any(x.startswith("no sealed inventory") for x in out["errors"]))
        self.assertLess(out["info"]["inventory_age_hours"], 1)
        with patch.object(inv, "age_seconds", return_value=25 * 3600):
            self.assertIn(
                "newest sealed inventory is older than inventory_max_age_hours",
                self.run_tool("preflight", "--profile", self.profile, code=1)["errors"],
            )

    def test_an_unset_key_asks_for_nothing(self) -> None:
        self.write_profile(cap="5")
        self.assertFalse(
            any(
                x.startswith("no sealed inventory")
                for x in self.run_tool("preflight", "--profile", self.profile, code=1)["errors"]
            )
        )


class AppendGateTests(unittest.TestCase):
    import test_owner_tools as _t

    (setUp, cleanup, file, invoke, start, seed_decisions, claim, ready, append, before) = (
        _t.ToolsTests.setUp,
        _t.ToolsTests.cleanup,
        _t.ToolsTests.file,
        _t.ToolsTests.invoke,
        _t.ToolsTests.start,
        _t.ToolsTests.seed_decisions,
        _t.ToolsTests.claim,
        _t.ToolsTests.ready,
        _t.ToolsTests.append,
        _t.ToolsTests.before,
    )

    def test_journal_append_refuses_a_before_without_a_fresh_inventory(self) -> None:
        self.profile.write_text(self.profile.read_text() + "- inventory_max_age_hours: 24\n")
        self.ready()
        (self.lab / "seals").mkdir()
        self.before(code=1)  # no inventory sealed yet
        seal_inventory(self.root, self.lab / "seals")
        self.assertTrue(self.before()["ok"])
        self.append("after", "--ref", 3, "--result", "error")
        self.profile.write_text(
            self.profile.read_text().replace(
                "inventory_max_age_hours: 24", "inventory_max_age_hours: 0.0000001"
            )
        )
        self.before(code=1)  # the seal is now older than the profile allows
        self.profile.write_text(
            self.profile.read_text().replace(
                "inventory_max_age_hours: 0.0000001", "inventory_max_age_hours: <local>"
            )
        )
        self.before(code=1)  # an unfilled value refuses instead of switching the gate off
