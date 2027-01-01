"""Records bucket tools against an in-memory fake of the provider CLI. No cloud calls, no credentials."""

import base64
import hashlib
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from test_lanes import LaneTests
from test_owner_tools import e, module

records = module("records")
capture = module("capture")
IDENTITY = "111111111111/records-role"


def b64(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode()


class FakeProvider:
    """Stands in for the AWS CLI: a dict of objects, conditional puts, checksums, and a log of every s3api verb used."""

    def __init__(self, help_ok=True, who="arn:aws:sts::111111111111:assumed-role/records-role/s"):
        self.objects, self.verbs, self.help_ok, self.who = {}, [], help_ok, who
        self.tamper = None  # key -> bytes returned instead of the stored object
        self.put_error = None

    def __call__(self, argv, env, timeout):
        if argv[:4] == ["aws", "s3api", "put-object", "help"]:
            return (
                0,
                (b"--if-none-match --checksum-sha256" if self.help_ok else b"--body"),
                b"",
                False,
            )
        if "get-caller-identity" in argv:
            return 0, json.dumps({"Arn": self.who}).encode(), b"", False
        verb = argv[argv.index("s3api") + 1]
        self.verbs.append(verb)

        def opt(name):
            return argv[argv.index(name) + 1]

        if verb == "put-object":
            if self.put_error:
                return 1, b"", self.put_error, False
            key = opt("--key")
            if key in self.objects:
                return (
                    1,
                    b"",
                    b"An error occurred (PreconditionFailed) when calling the PutObject operation",
                    False,
                )
            assert opt("--if-none-match") == "*" and opt("--checksum-algorithm") == "SHA256"
            data = Path(opt("--body")).read_bytes()
            assert opt("--checksum-sha256") == b64(data)
            self.objects[key] = data
            return 0, b"{}", b"", False
        if verb == "head-object":
            data = self.objects.get(opt("--key"))
            if data is None:
                return 1, b"", b"NotFound", False
            return (
                0,
                json.dumps({"ChecksumSHA256": b64(data), "ContentLength": len(data)}).encode(),
                b"",
                False,
            )
        if verb == "list-objects-v2":
            items = [
                {"Key": k, "Size": len(v)}
                for k, v in sorted(self.objects.items())
                if k.startswith(opt("--prefix"))
            ]
            return 0, json.dumps({"Contents": items} if items else {}).encode(), b"", False
        if verb == "get-object":
            key = opt("--key")
            data = self.tamper.get(key, self.objects[key]) if self.tamper else self.objects[key]
            Path(argv[-3]).write_bytes(data)
            return 0, json.dumps({"ChecksumSHA256": b64(self.objects[key])}).encode(), b"", False
        raise AssertionError("unexpected verb " + verb)


class RecordsTests(unittest.TestCase):
    # the lane test helpers, without inheriting (and so re-running) the lane tests themselves
    write_profile, set_local, run_tool = (
        LaneTests.write_profile,
        LaneTests.set_local,
        LaneTests.run_tool,
    )

    def start(self) -> None:
        with patch.object(records, "has_earlier_chain", return_value=False):
            self.run_tool("journal_start", "--profile", self.profile, "--records-check")

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / "lab").mkdir()
        self.journal, self.decisions = (
            self.root / "lab" / "journal",
            self.root / "lab" / "decisions",
        )
        self.local = self.root / "local.md"
        self.set_local("- environment: synthetic\n- lane: alpha\n")
        self.write_profile(
            lanes=("alpha | 6", "beta | 4", "shared | 1"),
            extra="- budget: 11\n- budget_period: month\n"
            + "".join(
                "- {}: {}\n".format(*kv)
                for kv in {
                    "records_bucket": "synthetic-records",
                    "records_credential_ref": "rec",
                    "records_region": "test-region",
                    "records_identity": IDENTITY,
                }.items()
            ),
        )
        self.fake = FakeProvider()

    def seal(self, name="seal-1", files=None) -> Path:
        src = self.root / ("src-" + name)
        src.mkdir()
        for fname, body in (files or {"journal": b'{"x":1}\n', "note.txt": b"hello\n"}).items():
            (src / fname).write_bytes(body)
        dest = self.root / name
        self.assertTrue(
            module("envwrite")
            .write_seal(
                str(dest),
                [str(src / f) for f in sorted(p.name for p in src.iterdir())],
                subject=str(src / "journal")
                if "journal" in {p.name for p in src.iterdir()}
                else None,
            )
            .ok
        )
        return dest

    def profile_dict(self) -> dict:
        with patch.object(Path, "home", return_value=self.root):
            return e.parse_profile(self.profile)

    def test_push_is_write_once_checked_and_sends_the_seal_file_last(self) -> None:
        seal = self.seal()
        r = records.push(self.profile_dict(), str(seal), self.fake)
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(
            sorted(self.fake.objects),
            sorted("synthetic/alpha/seal-1/" + n for n in (p.name for p in seal.iterdir())),
        )
        self.assertEqual(r.info["pushed"][-1], "SEAL.json")
        self.assertEqual(set(self.fake.verbs), {"put-object", "head-object"})
        # a second push is idempotent: every object exists with the same checksum, nothing is overwritten
        again = records.push(self.profile_dict(), str(seal), self.fake)
        self.assertTrue(again.ok, again.errors)
        self.assertEqual(
            (again.info["pushed"], len(again.info["existing"])), ([], len(list(seal.iterdir())))
        )

    def test_an_existing_object_with_other_bytes_is_an_error_and_is_not_replaced(self) -> None:
        seal = self.seal()
        key = "synthetic/alpha/seal-1/note.txt"
        self.fake.objects[key] = b"someone else\n"
        r = records.push(self.profile_dict(), str(seal), self.fake)
        self.assertEqual(r.errors, ["existing object differs"])
        self.assertEqual(self.fake.objects[key], b"someone else\n")

    def test_push_refusals(self) -> None:
        seal = self.seal()
        profile = self.profile_dict()
        for label, fake, mutate, error in (
            ("cli", FakeProvider(help_ok=False), None, "aws cli lacks conditional writes"),
            (
                "identity",
                FakeProvider(who="arn:aws:sts::111111111111:assumed-role/other-role/s"),
                None,
                "records identity mismatch",
            ),
            (
                "put",
                self.fake,
                lambda: setattr(self.fake, "put_error", b"AccessDenied"),
                "put failed",
            ),
        ):
            if mutate:
                mutate()
            r = records.push(profile, str(seal), fake)
            self.assertEqual(r.errors, [error], label)
        self.assertEqual(self.fake.objects, {})
        for key in ("records_bucket", "records_credential_ref", "records_identity"):
            broken = dict(profile)
            broken[key] = "<local>" if key != "records_bucket" else "Bad_Bucket"
            self.assertTrue(records.push(broken, str(seal), FakeProvider()).errors, key)
        # an unsealed folder is refused before any call
        bare = self.root / "bare"
        bare.mkdir()
        (bare / "x").write_text("x")
        fake = FakeProvider()
        self.assertEqual(records.push(profile, str(bare), fake).errors, ["seal invalid"])
        self.assertEqual(fake.verbs, [])

    def test_a_read_back_mismatch_is_an_error(self) -> None:
        seal = self.seal()
        fake = self.fake
        real = fake.__call__

        def corrupt(argv, env, timeout):
            code, out, err, timed = real(argv, env, timeout)
            if "head-object" in argv:
                out = json.dumps({"ChecksumSHA256": b64(b"other"), "ContentLength": 1}).encode()
            return code, out, err, timed

        self.assertEqual(
            records.push(self.profile_dict(), str(seal), corrupt).errors, ["read-back mismatch"]
        )

    def test_only_these_provider_verbs_exist_and_nothing_creates_or_deletes(self) -> None:
        text = (Path(records.__file__)).read_text(encoding="utf-8")
        for banned in (
            "create-bucket",
            "delete-object",
            "delete-bucket",
            "copy-object",
            "put-bucket",
            "put-bucket-policy",
        ):
            self.assertNotIn(banned, text)
        self.assertEqual(
            records.VERBS, ("put-object", "head-object", "get-object", "list-objects-v2")
        )

    def test_pull_verifies_each_seal_and_refuses_a_tampered_download(self) -> None:
        self.assertTrue(records.push(self.profile_dict(), str(self.seal()), self.fake).ok)
        dest = self.root / "pulled"
        r = records.pull(self.profile_dict(), str(dest), self.fake)
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(r.info["seals"], ["seal-1"])
        self.assertEqual((dest / "seal-1" / "note.txt").read_bytes(), b"hello\n")
        self.assertTrue(e.verify_seal(dest / "seal-1").ok)
        self.assertEqual(
            (dest.stat().st_mode & 0o777, (dest / "seal-1" / "note.txt").stat().st_mode & 0o777),
            (0o500, 0o400),
        )
        Path(dest).chmod(0o700)
        Path(dest / "seal-1").chmod(0o700)
        # tampered bytes: the stored checksum does not match what arrived, and nothing is left behind
        self.fake.tamper = {"synthetic/alpha/seal-1/note.txt": b"HELLO\n"}
        bad = self.root / "pulled2"
        self.assertEqual(
            records.pull(self.profile_dict(), str(bad), self.fake).errors,
            ["download does not match its stored checksum"],
        )
        self.assertFalse(bad.exists())
        # an existing destination is refused
        self.assertTrue(records.pull(self.profile_dict(), str(dest), self.fake).errors)

    def unscanned_seal(self, name="seal-u") -> Path:
        src = self.root / ("src-" + name)
        src.mkdir()
        (src / "journal").write_bytes(b'{"x":1}\n')
        dest = self.root / name
        r = module("envwrite").write_seal(
            str(dest), [str(src / "journal")], subject=str(src / "journal"), allow_unscanned=True
        )
        self.assertTrue(r.ok, r.errors)
        return dest

    def reseal_with(self, seal: Path, meta_edit: dict, name: str) -> Path:
        """A copy of `seal` whose SEAL.json has `meta_edit` applied and SHA256SUMS recomputed."""
        out = self.root / name
        out.mkdir(mode=0o700)
        for p in seal.iterdir():
            (out / p.name).write_bytes(p.read_bytes())
        meta = json.loads((out / "SEAL.json").read_text())
        meta.update(meta_edit)
        (out / "SEAL.json").write_bytes(e.canonical(meta) + b"\n")
        sums = "".join(
            hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n"
            for p in sorted(out.iterdir())
            if p.name != "SHA256SUMS"
        )
        (out / "SHA256SUMS").write_text(sums)
        for p in out.iterdir():
            p.chmod(0o400)
        out.chmod(0o500)
        return out

    def test_push_refuses_an_unscanned_seal_before_any_provider_call(self) -> None:
        seal = self.unscanned_seal()
        self.assertTrue(e.verify_seal(seal).ok)
        r = records.push(self.profile_dict(), str(seal), self.fake)
        self.assertEqual(r.errors, ["seal unscanned"])
        self.assertEqual((self.fake.verbs, self.fake.objects), ([], {}))

    def test_verify_seal_fails_an_unscanned_value_other_than_true(self) -> None:
        base = self.unscanned_seal()
        for n, value in enumerate((1, "true", False, None, [True])):
            bad = self.reseal_with(base, {"unscanned": value}, f"bad-{n}")
            self.assertFalse(e.verify_seal(bad).ok, repr(value))
            self.assertEqual(
                records.push(self.profile_dict(), str(bad), self.fake).errors, ["seal invalid"]
            )
        self.assertEqual(self.fake.verbs, [])

    def test_pull_warns_for_each_unscanned_seal_it_fetches(self) -> None:
        plain, flagged = self.seal("seal-p"), self.unscanned_seal("seal-u")
        for seal in (plain, flagged):
            for p in seal.iterdir():
                self.fake.objects[f"synthetic/alpha/{seal.name}/{p.name}"] = p.read_bytes()
        r = records.pull(self.profile_dict(), str(self.root / "pulled-u"), self.fake)
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(r.info["seals"], ["seal-p", "seal-u"])
        self.assertEqual(
            [w for w in r.warnings if w.startswith("unscanned")], ["unscanned seal: seal-u"]
        )

    def test_pull_refuses_keys_off_the_layout_and_other_lanes_unless_asked(self) -> None:
        for key in (
            "synthetic/alpha/seal-1",
            "synthetic/alpha/seal-1/a/b",
            "synthetic/alpha/seal-1/.hidden",
            "synthetic/alpha/../x/y",
        ):
            self.fake.objects = {key: b"x"}
            self.assertEqual(
                records.pull(self.profile_dict(), str(self.root / "p"), self.fake).errors,
                ["unexpected object key"],
                key,
            )
        self.fake.objects = {"synthetic/beta/s/SEAL.json": b"x"}
        self.assertEqual(
            records.pull(self.profile_dict(), str(self.root / "p2"), self.fake).info["seals"], []
        )  # alpha prefix: nothing

    def chain_seal(
        self, name, lane="alpha", environment="synthetic", archive=None, file="journal"
    ) -> Path:
        """A sealed real journal header of the given lane (written through journal_start's writer)."""
        src = self.root / ("chain-" + name)
        src.mkdir()
        module("envwrite").start_journal(str(src / file), environment, archive, lane, None, None)
        dest = self.root / name
        self.assertTrue(
            module("envwrite").write_seal(str(dest), [str(src / file)], subject=str(src / file)).ok
        )
        return dest

    def test_has_earlier_chain_finds_any_sealed_chain_of_this_environment_and_lane(self) -> None:
        profile = self.profile_dict()
        self.assertFalse(records.has_earlier_chain(profile, self.fake))
        self.assertTrue(
            records.push(profile, str(self.seal("s-note", {"note.txt": b"n\n"})), self.fake).ok
        )
        self.assertFalse(
            records.has_earlier_chain(profile, self.fake)
        )  # a seal with no subject is not a chain
        self.assertTrue(records.push(profile, str(self.seal()), self.fake).ok)
        self.assertFalse(
            records.has_earlier_chain(profile, self.fake)
        )  # a subject that is not a format-1 header is not one either
        self.assertTrue(
            records.push(
                dict(profile, lane="beta"), str(self.chain_seal("s-beta", "beta")), self.fake
            ).ok
        )
        self.assertFalse(
            records.has_earlier_chain(profile, self.fake)
        )  # another lane's prefix is separate
        self.assertTrue(
            records.push(
                profile, str(self.chain_seal("s-renamed", file="old-journal-name")), self.fake
            ).ok
        )
        self.assertTrue(
            records.has_earlier_chain(profile, self.fake)
        )  # the file name does not matter

    def test_a_decisions_header_and_a_non_subject_file_count_as_chains(self) -> None:
        profile = self.profile_dict()
        header = (
            json.dumps(
                {
                    "format": 1,
                    "row": 0,
                    "environment": "synthetic",
                    "lane": "alpha",
                    "archive_sha256": "none",
                    "utc": "2000-01-01T00:00:00Z",
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            + b"\n"
        )
        self.assertTrue(
            records.push(
                profile,
                str(self.seal("s-dec", {"decisions": header, "note.txt": b"n\n"})),
                self.fake,
            ).ok
        )  # no subject at all
        self.assertTrue(records.has_earlier_chain(profile, self.fake))

    def test_journal_start_passes_its_archive_to_the_bucket_check(self) -> None:
        seen = []
        with patch.object(
            records,
            "has_earlier_chain",
            lambda profile, executor=None, archive=None: seen.append(archive) or False,
        ):
            self.run_tool(
                "journal_start",
                "--profile",
                self.profile,
                "--records-check",
                "--archive",
                self.root / "x",
                code=1,
            )
        self.assertEqual(seen, [str(self.root / "x")])

    def test_a_chain_of_another_environment_does_not_count(self) -> None:
        profile = self.profile_dict()
        self.assertTrue(
            records.push(
                profile, str(self.chain_seal("s-other", environment="elsewhere")), self.fake
            ).ok
        )
        self.assertFalse(records.has_earlier_chain(profile, self.fake))

    def test_archive_start_refuses_when_the_bucket_holds_a_newer_chain(self) -> None:
        profile = self.profile_dict()
        old = self.chain_seal("old")
        archive = old / "old-journal"
        archive = next(p for p in old.iterdir() if p.name not in ("SEAL.json", "SHA256SUMS"))
        self.assertFalse(records.has_earlier_chain(profile, self.fake, str(archive)))
        self.assertTrue(records.push(profile, str(old), self.fake).ok)
        self.assertFalse(
            records.has_earlier_chain(profile, self.fake, str(archive))
        )  # the archive's own seal is not newer
        time.sleep(1.1)
        newer = self.chain_seal("newer")
        self.assertTrue(records.push(profile, str(newer), self.fake).ok)
        self.assertTrue(records.has_earlier_chain(profile, self.fake, str(archive)))
        # a successor naming the archive is also refused, whatever the clock says
        self.fake.objects = {}
        src = self.root / "src-succ"
        src.mkdir()
        line = {
            "action": "start",
            "actor": "owner",
            "archive_sha256": e.sha256_hex(archive.read_bytes()),
            "environment": "synthetic",
            "epoch": 0,
            "format": 1,
            "kind": "note",
            "lane": "alpha",
            "prev": "0" * 64,
            "seq": 1,
            "utc": "2000-01-01T00:00:00Z",
        }
        (src / "journal").write_bytes(
            json.dumps(line, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        )
        succ = self.root / "succ"
        self.assertTrue(
            module("envwrite")
            .write_seal(str(succ), [str(src / "journal")], subject=str(src / "journal"))
            .ok
        )
        self.assertTrue(records.push(profile, str(succ), self.fake).ok)
        self.assertTrue(records.has_earlier_chain(profile, self.fake, str(archive)))

    def test_journal_start_checks_the_bucket_for_a_lane_start(self) -> None:
        real = records.has_earlier_chain
        with patch.object(
            records,
            "has_earlier_chain",
            lambda profile, executor=None, archive=None: real(profile, self.fake, archive),
        ):
            self.run_tool(
                "journal_start", "--profile", self.profile, code=1
            )  # records bucket set: --records-check required
            self.run_tool(
                "journal_start", "--profile", self.profile, "--records-check"
            )  # empty bucket: first journal starts
            self.assertTrue(self.journal.exists())
        self.journal.unlink()
        with patch.object(
            records, "has_earlier_chain", lambda profile, executor=None, archive=None: True
        ):
            out = self.run_tool(
                "journal_start", "--profile", self.profile, "--records-check", code=1
            )
            self.assertEqual(out["errors"], ["an earlier chain is sealed in the records bucket"])
            out = self.run_tool(
                "journal_start",
                "--profile",
                self.profile,
                "--records-check",
                "--archive",
                self.root / "x",
                code=1,
            )
            self.assertEqual(
                out["errors"], ["the records bucket holds a newer chain than the archive"]
            )
        self.assertFalse(self.journal.exists())

    def shared_pull(self, *journals) -> Path:
        """A pull folder of shared-lane journals, each a seal; every later journal extends the first by `rows` holds."""
        out = self.root / "pull"
        out.mkdir(mode=0o700)
        first = None
        for name, hold in journals:
            src = self.root / ("src-" + name)
            src.mkdir()
            if first is None:
                module("envwrite").start_journal(
                    str(src / "journal"), "synthetic", None, "shared", None, None
                )
                first = (src / "journal").read_bytes()
            else:  # same start bytes, so a slow run cannot cross a second boundary
                (src / "journal").write_bytes(first)
                (src / "journal").chmod(0o600)
            if hold:
                holder = self.root / "holder.md"
                holder.write_text(
                    self.profile.read_text().replace(
                        f"journal_path: {self.journal}",
                        "journal_path: %s" % (src / "journal"),
                    )
                )
                self.run_tool(
                    "hold_append",
                    "--journal",
                    src / "journal",
                    "--profile",
                    holder,
                    "--scope",
                    "all",
                    "--actor",
                    "observer",
                    "--note",
                    "stop",
                )
            self.assertTrue(
                module("envwrite")
                .write_seal(str(out / name), [str(src / "journal")], subject=str(src / "journal"))
                .ok
            )
        Path(out).chmod(0o500)
        return out

    def test_preflight_needs_a_fresh_verified_shared_pull_without_holds(self) -> None:
        self.start()
        self.assertIn(
            "records bucket set: pass --shared-pull (records_pull.py --lane shared)",
            self.run_tool("preflight", "--profile", self.profile, code=1)["errors"],
        )
        pull = self.shared_pull(("a", False))
        self.assertTrue(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", pull)["ok"]
        )
        old = pull.stat().st_mtime - 7200
        os.utime(pull, (old, old))
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", pull, code=1)[
                "errors"
            ],
            ["shared pull is older than an hour: pull it again"],
        )
        self.assertEqual(
            self.run_tool(
                "preflight",
                "--profile",
                self.profile,
                "--shared-pull",
                self.root / "absent",
                code=1,
            )["errors"],
            ["shared pull unreadable"],
        )
        empty = self.root / "empty"
        empty.mkdir(mode=0o500)
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", empty, code=1)[
                "errors"
            ],
            ["shared pull holds no shared journal"],
        )

    def test_a_tampered_shared_pull_is_refused(self) -> None:
        self.start()
        pull = self.shared_pull(("a", False))
        Path(pull / "a").chmod(0o700)
        Path(pull / "a" / "journal").chmod(0o600)
        (pull / "a" / "journal").write_bytes((pull / "a" / "journal").read_bytes() + b"garbage\n")
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", pull, code=1)[
                "errors"
            ],
            ["shared pull does not verify"],
        )

    def test_a_hold_in_the_shared_pull_stops_every_lane(self) -> None:
        self.start()
        pull = self.shared_pull(("a", True))
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", pull, code=1)[
                "errors"
            ],
            ["shared hold: stop"],
        )

    def test_an_older_shared_seal_without_the_hold_does_not_hide_the_newer_one(self) -> None:
        self.start()
        pull = self.shared_pull(
            ("a", False), ("b", True)
        )  # the same start, later extended by a hold: one chain
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", pull, code=1)[
                "errors"
            ],
            ["shared hold: stop"],
        )

    def test_the_newest_shared_journal_is_found_whatever_the_seal_names_sort_like(self) -> None:
        self.start()
        pull = self.shared_pull(("z", False), ("a", True))
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", pull, code=1)[
                "errors"
            ],
            ["shared hold: stop"],
        )

    def test_a_header_naming_another_lane_or_environment_under_this_prefix_is_not_counted(
        self,
    ) -> None:
        profile = self.profile_dict()
        for name, lane in (("s-lane", "beta"),):
            seal = self.chain_seal(name, lane)
            for f in (p.name for p in seal.iterdir()):
                self.fake.objects[f"synthetic/alpha/{name}/{f}"] = (seal / f).read_bytes()
        self.assertFalse(records.has_earlier_chain(profile, self.fake))

    def test_a_shared_seal_that_is_not_a_journal_is_ignored(self) -> None:
        self.start()
        out = self.shared_pull(("a", False))
        Path(out).chmod(0o700)
        src = self.root / "src-note"
        src.mkdir()
        (src / "chain.jsonl").write_bytes(b'{"kind":"begin"}\n')
        self.assertTrue(
            module("envwrite")
            .write_seal(
                str(out / "b"), [str(src / "chain.jsonl")], subject=str(src / "chain.jsonl")
            )
            .ok
        )
        Path(out).chmod(0o500)
        self.assertTrue(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", out)["ok"]
        )

    def rotated_pull(
        self, hold_in_new: bool, hold_in_old: bool = False, successor_of=None
    ) -> Path:
        """Old shared chain (seal 'a'), then a rotation (seal 'b') whose line 1 names the old journal's sha256."""
        out = self.shared_pull(("a", hold_in_old))
        old = (out / "a" / "journal").read_bytes()
        Path(out).chmod(0o700)
        src = self.root / "src-rot"
        src.mkdir()
        line = {
            "action": "start",
            "actor": "owner",
            "archive_sha256": successor_of or e.sha256_hex(old),
            "environment": "synthetic",
            "epoch": 0,
            "format": 1,
            "kind": "note",
            "lane": "shared",
            "prev": "0" * 64,
            "seq": 1,
            "utc": "2099-01-01T00:00:00Z",
        }
        (src / "journal").write_bytes(
            json.dumps(line, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        )
        if hold_in_new:
            holder = self.root / "holder2.md"
            holder.write_text(
                self.profile.read_text().replace(
                    f"journal_path: {self.journal}", "journal_path: %s" % (src / "journal")
                )
            )
            self.run_tool(
                "hold_append",
                "--journal",
                src / "journal",
                "--profile",
                holder,
                "--scope",
                "all",
                "--actor",
                "observer",
                "--note",
                "stop",
            )
        self.assertTrue(
            module("envwrite")
            .write_seal(str(out / "b"), [str(src / "journal")], subject=str(src / "journal"))
            .ok
        )
        Path(out).chmod(0o500)
        return out

    def test_a_rotated_shared_chain_is_judged_by_its_newest_journal(self) -> None:
        self.start()
        out = self.rotated_pull(hold_in_new=False)
        self.assertTrue(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", out)["ok"]
        )

    def test_rotating_the_shared_journal_over_an_open_hold_does_not_lift_it(self) -> None:
        self.start()
        out = self.rotated_pull(hold_in_new=False, hold_in_old=True)
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", out, code=1)[
                "errors"
            ],
            ["shared journals do not form one chain"],
        )

    def test_a_hold_in_the_new_shared_chain_stops_every_lane(self) -> None:
        self.start()
        out = self.rotated_pull(hold_in_new=True)
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", out, code=1)[
                "errors"
            ],
            ["shared hold: stop"],
        )

    def test_a_rotation_that_names_no_journal_of_the_pull_is_a_fork(self) -> None:
        self.start()
        out = self.rotated_pull(hold_in_new=False, successor_of="f" * 64)
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", out, code=1)[
                "errors"
            ],
            ["shared journals do not form one chain"],
        )

    def test_a_broken_shared_journal_is_refused_not_skipped(self) -> None:
        self.start()
        out = self.shared_pull(("a", False))
        Path(out).chmod(0o700)
        src = self.root / "src-bad"
        src.mkdir()
        line = {
            "action": "start",
            "actor": "owner",
            "archive_sha256": "none",
            "environment": "synthetic",
            "epoch": 0,
            "format": 1,
            "kind": "note",
            "lane": "shared",
            "prev": "1" * 64,
            "seq": 1,
            "utc": "2099-01-01T00:00:00Z",
        }
        (src / "journal").write_bytes(
            json.dumps(line, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        )
        self.assertTrue(
            module("envwrite")
            .write_seal(str(out / "b"), [str(src / "journal")], subject=str(src / "journal"))
            .ok
        )
        Path(out).chmod(0o500)
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", out, code=1)[
                "errors"
            ],
            ["shared journal does not verify"],
        )

    def holds_pull(self, fork: bool = False, stale_rotation: bool = False) -> Path:
        """Base journal 'a'; 'b' = base plus a hold; then either 'c' = a longer fork from the base without the hold, or a rotation naming 'a'."""
        out = self.shared_pull(("a", False), ("b", True))
        Path(out).chmod(0o700)
        base = (out / "a" / "journal").read_bytes()
        src = self.root / "src-x"
        src.mkdir()
        if fork:
            second = {
                "action": "note",
                "actor": "owner",
                "epoch": 0,
                "format": 1,
                "kind": "note",
                "lane": "shared",
                "seq": 2,
                "prev": e.sha256_hex(base),
                "utc": "2099-01-01T00:00:00Z",
                "environment": "synthetic",
            }
            body = (
                base + json.dumps(second, sort_keys=True, separators=(",", ":")).encode() + b"\n"
            )
            (src / "journal").write_bytes(body)
        else:
            line = {
                "action": "start",
                "actor": "owner",
                "archive_sha256": e.sha256_hex(base),
                "environment": "synthetic",
                "epoch": 0,
                "format": 1,
                "kind": "note",
                "lane": "shared",
                "prev": "0" * 64,
                "seq": 1,
                "utc": "2099-01-01T00:00:00Z",
            }
            (src / "journal").write_bytes(
                json.dumps(line, sort_keys=True, separators=(",", ":")).encode() + b"\n"
            )
        self.assertTrue(
            module("envwrite")
            .write_seal(str(out / "c"), [str(src / "journal")], subject=str(src / "journal"))
            .ok
        )
        Path(out).chmod(0o500)
        return out

    def test_a_fork_inside_one_shared_chain_is_refused(self) -> None:
        self.start()
        pull = self.holds_pull(fork=True)
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", pull, code=1)[
                "errors"
            ],
            ["shared journals do not form one chain"],
        )

    def test_a_rotation_from_a_stale_copy_does_not_clear_a_hold(self) -> None:
        self.start()
        pull = self.holds_pull()
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", pull, code=1)[
                "errors"
            ],
            ["shared journals do not form one chain"],
        )

    def test_unrelated_shared_journals_are_not_one_chain(self) -> None:
        self.start()
        out = self.shared_pull(("a", False))
        Path(out).chmod(0o700)
        time.sleep(1.1)
        src = self.root / "src-c"
        src.mkdir()
        module("envwrite").start_journal(
            str(src / "journal"), "synthetic", None, "shared", None, None
        )
        self.assertTrue(
            module("envwrite")
            .write_seal(str(out / "c"), [str(src / "journal")], subject=str(src / "journal"))
            .ok
        )
        Path(out).chmod(0o500)
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", out, code=1)[
                "errors"
            ],
            ["shared journals do not form one chain"],
        )

    def test_only_the_precondition_error_code_means_existing(self) -> None:
        self.fake.put_error = b"An error occurred (AccessDenied): arn 444444444444 denied"
        self.assertEqual(
            records.push(self.profile_dict(), str(self.seal()), self.fake).errors, ["put failed"]
        )

    def test_a_download_larger_than_its_listed_size_is_refused_before_it_is_read(self) -> None:
        profile = self.profile_dict()
        self.assertTrue(records.push(profile, str(self.seal()), self.fake).ok)
        self.fake.tamper = {"synthetic/alpha/seal-1/note.txt": b"hello and a lot more\n"}
        r = records.pull(profile, str(self.root / "pp"), self.fake)
        self.assertEqual(r.errors, ["download does not match its stored checksum"])
        self.assertFalse((self.root / "pp").exists())

    def test_pull_skips_an_interrupted_push_and_a_repush_completes_it(self) -> None:
        profile = self.profile_dict()
        seal = self.seal()
        self.assertTrue(records.push(profile, str(seal), self.fake).ok)
        del self.fake.objects[
            "synthetic/alpha/seal-1/SEAL.json"
        ]  # as if the last put never happened
        r = records.pull(profile, str(self.root / "p1"), self.fake)
        self.assertEqual((r.errors, r.info["seals"], r.info["incomplete"]), ([], [], ["seal-1"]))
        again = records.push(profile, str(seal), self.fake)
        self.assertEqual((again.errors, again.info["pushed"]), ([], ["SEAL.json"]))
        self.assertEqual(
            records.pull(profile, str(self.root / "p2"), self.fake).info["seals"], ["seal-1"]
        )

    def test_pull_verifies_every_seal_and_checks_identity_first(self) -> None:
        profile = self.profile_dict()
        seal = self.seal()
        for f in (
            p.name for p in seal.iterdir()
        ):  # stored consistently, but the seal does not verify
            data = (seal / f).read_bytes()
            self.fake.objects["synthetic/alpha/seal-1/" + f] = (
                data + b"x" if f == "note.txt" else data
            )
        r = records.pull(profile, str(self.root / "p1"), self.fake)
        self.assertEqual(r.errors, ["pulled seal does not verify"])
        self.assertFalse((self.root / "p1").exists())
        other = FakeProvider(who="arn:aws:sts::111111111111:assumed-role/other-role/s")
        self.assertEqual(
            records.pull(profile, str(self.root / "p2"), other).errors,
            ["records identity mismatch"],
        )
        self.assertEqual(other.verbs, [])

    def test_a_shared_pull_of_another_lane_is_not_a_shared_journal(self) -> None:
        self.start()
        out = self.root / "pull"
        out.mkdir(mode=0o700)
        src = self.root / "src-x"
        src.mkdir()
        module("envwrite").start_journal(
            str(src / "journal"), "synthetic", None, "beta", None, None
        )
        self.assertTrue(
            module("envwrite")
            .write_seal(str(out / "x"), [str(src / "journal")], subject=str(src / "journal"))
            .ok
        )
        Path(out).chmod(0o500)
        self.assertEqual(
            self.run_tool("preflight", "--profile", self.profile, "--shared-pull", out, code=1)[
                "errors"
            ],
            ["shared pull holds no shared journal"],
        )

    def test_a_records_profile_without_a_shared_lane_says_so(self) -> None:
        self.start()
        text = self.profile.read_text()
        self.profile.write_text(text.replace("- lane: shared | 1\n", ""))
        self.assertIn(
            "records bucket set: the profile must list a shared lane",
            self.run_tool("preflight", "--profile", self.profile, code=1)["errors"],
        )

    def test_pull_and_push_clis_exist_and_check_flag(self) -> None:
        with patch.object(records, "check_cli", return_value=True):
            self.assertEqual(
                self.run_tool("records_push", "--profile", self.profile, "--check"),
                {"errors": [], "info": {}, "ok": True, "warnings": []},
            )
        with patch.object(records, "check_cli", return_value=False):
            self.assertEqual(
                self.run_tool("records_push", "--profile", self.profile, "--check", code=1)[
                    "errors"
                ],
                ["aws cli lacks conditional writes"],
            )
        with self.assertRaises(SystemExit) as ctx:
            self.run_tool("records_push", "--profile", self.profile)  # neither --seal nor --check
        self.assertEqual(ctx.exception.code, 2)

    def test_the_cli_help_check_reads_the_documented_flags(self) -> None:
        self.assertTrue(records.check_cli(FakeProvider()))
        self.assertFalse(records.check_cli(FakeProvider(help_ok=False)))
        self.assertFalse(
            records.check_cli(lambda argv, env, timeout: (0, b"--if-none-match only", b"", False))
        )
        self.assertFalse(
            records.check_cli(
                lambda argv, env, timeout: (1, b"--if-none-match --checksum-sha256", b"", False)
            )
        )
        self.assertFalse(
            records.check_cli(
                lambda argv, env, timeout: (0, b"--if-none-match --checksum-sha256", b"", True)
            )
        )
