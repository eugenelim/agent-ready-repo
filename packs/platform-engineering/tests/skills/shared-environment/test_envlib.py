"""Contract tests for envlib and envappend. The caller runs these tests."""

import importlib.util
import ipaddress
import os
import random
import re
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = (
    Path(__file__).resolve().parents[3] / ".apm" / "skills" / "shared-environment" / "scripts"
)
sys.path.insert(0, str(SCRIPTS))
SCRIPT_FILES = {p.stem: p for p in SCRIPTS.glob("*.py")}


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPT_FILES[name])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


e = load("envlib")
a = load("envappend")
UTC = "2026-01-01T00:00:00Z"


class Contract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "journal"
        self.token = self.root / "token"
        self.token.write_bytes(b"synthetic fixture token")
        self.digest = e.sha256_hex(self.token.read_bytes())
        self.profile = {"cap": 3, "currency": "USD", "cap_window": "all-time"}
        self.start = {"kind": "note", "epoch": 0, "environment": "lab", "archive_sha256": "none"}
        self.epoch = {
            "kind": "epoch",
            "epoch": 1,
            "decision_row": 1,
            "token_sha256": self.digest,
            "in_doubt": [],
        }

    def data(self, *rows):
        data = b""
        for n, row in enumerate(rows, 1):
            obj = {
                "format": 1,
                "seq": n,
                "prev": e.sha256_hex(e._lines(data)[-1]) if data else "0" * 64,
                "utc": UTC,
                "epoch": 1,
                "action": "observe",
                "actor": "owner",
            }
            obj.update(row)
            data += e.canonical(obj) + b"\n"
        return data

    def verify(self, *rows, **kwargs):
        return e.verify_journal_bytes(self.data(self.start, self.epoch, *rows), **kwargs)

    def before(self, **kw):
        row = {
            "kind": "before",
            "op": "create",
            "ids": ["i-fixture"],
            "spend": 1,
            "decision_row": 1,
        }
        row.update(kw)
        return row

    def init(self):
        self.assertTrue(
            a.append_journal(self.path, {}, allowed_kinds={"note"}, init_environment="lab").ok
        )
        self.assertTrue(self.append(self.epoch).ok)

    def append(self, row, **kwargs):
        row = {"action": "observe", "actor": "owner", **row}
        return a.append_journal(
            self.path,
            row,
            allowed_kinds={"note", "epoch", "before", "after", "resolve", "hold", "release"},
            token_file=self.token,
            profile=self.profile,
            **kwargs,
        )

    def test_chain_break(self):
        data = self.data(self.start).replace(b'"prev":"' + b"0" * 64, b'"prev":"' + b"f" * 64)
        self.assertFalse(e.verify_journal_bytes(data).ok)

    def test_sequence_gap(self):
        self.assertFalse(
            e.verify_journal_bytes(self.data(self.start, {"kind": "note", "seq": 3})).ok
        )

    def test_non_format_line(self):
        first, second = e._lines(self.data(self.start, {"kind": "note", "epoch": 0}))
        data = first + second.replace(b'"format":1,', b"", 1)
        self.assertFalse(e.verify_journal_bytes(data).ok)

    def test_initial_note(self):
        self.assertFalse(
            e.verify_journal_bytes(self.data({"kind": "hold", "epoch": 0, "scope": "all"})).ok
        )

    def test_initial_environment_required(self):
        self.assertFalse(
            e.verify_journal_bytes(
                self.data({"kind": "note", "epoch": 0, "archive_sha256": "none"})
            ).ok
        )

    def test_environment_mismatch(self):
        self.assertFalse(self.verify(environment="other").ok)

    def test_note_higher_epoch(self):
        self.assertFalse(self.verify({"kind": "note", "epoch": 2}).ok)

    def test_epoch_needs_decision(self):
        row = dict(self.epoch)
        row.pop("decision_row")
        self.assertFalse(e.verify_journal_bytes(self.data(self.start, row)).ok)

    def test_epoch_increment(self):
        self.assertFalse(self.verify(dict(self.epoch, epoch=3)).ok)

    def test_stale_epoch(self):
        self.assertFalse(self.verify({"kind": "note", "epoch": 0}).ok)

    def test_hold_lower_epoch(self):
        self.assertTrue(self.verify({"kind": "hold", "epoch": 0, "scope": "all"}).ok)

    def test_hold_blocks(self):
        self.assertFalse(self.verify({"kind": "hold", "scope": "all"}, self.before()).ok)

    def test_release_unblocks(self):
        self.assertTrue(
            self.verify(
                {"kind": "hold", "scope": "all"},
                {"kind": "release", "scope": "all", "decision_row": 1},
                self.before(),
            ).ok
        )

    def test_in_doubt_blocks(self):
        self.assertFalse(self.verify(self.before(), self.before()).ok)

    def test_takeover_with_in_doubt(self):
        self.assertTrue(self.verify(self.before(), dict(self.epoch, epoch=2, in_doubt=[3])).ok)

    def test_token_mismatch(self):
        self.init()
        self.token.write_bytes(b"wrong fixture")
        self.assertFalse(self.append({"kind": "note", "epoch": 1}).ok)

    def test_token_never_from_argv(self):
        self.init()
        with patch.object(sys, "argv", ["tool", self.token.read_text()]):
            self.assertFalse(
                a.append_journal(
                    self.path, {"kind": "note", "epoch": 1}, allowed_kinds={"note"}
                ).ok
            )

    def test_cap_all_time(self):
        self.init()
        self.assertFalse(self.append(self.before(epoch=1, spend=4)).ok)

    def test_cap_booking(self):
        self.init()
        self.profile["cap_window"] = "booking"

        def booking(n, window):
            return {
                "format": 1,
                "row": n,
                "utc": UTC,
                "question_id": "b" + window,
                "question": "Cap?",
                "answer": "yes",
                "scope": "booking",
                "window": window,
                "currency": "USD",
                "cap": 2,
                "starts_utc": "2000-01-01T00:00:00Z",
                "ends_utc": "2999-01-01T00:00:00Z",
                "estimate": 2,
                "estimate_items": [
                    {"item": "vm", "qty": 1, "hours": 2, "unit_price": 1, "subtotal": 2}
                ],
                "unpriced": [],
                "price_source": "user-supplied",
                "price_as_of": UTC,
                "cap_below_estimate": False,
            }

        head = {"format": 1, "row": 0, "utc": UTC, "environment": "lab", "archive_sha256": "none"}
        decisions = self.root / "decisions"
        bind = {
            "format": 1,
            "row": 1,
            "utc": UTC,
            "question_id": "r",
            "question": "Bind?",
            "answer": "yes",
            "scope": "role-binding",
            "role": "owner",
            "binding": "s",
            "epoch": 1,
        }
        decisions.write_bytes(
            b"".join(
                e.canonical(r) + b"\n" for r in (head, bind, booking(2, "a"), booking(3, "b"))
            )
        )
        self.profile["decisions_path"] = str(decisions)
        self.assertTrue(self.append(self.before(decision_row=2, epoch=1, spend=2, window="a")).ok)
        self.assertTrue(
            self.append({
                "kind": "resolve",
                "epoch": 1,
                "ref": 3,
                "decision_row": 2,
                "result": "ok",
            }).ok
        )
        self.assertFalse(self.append(self.before(decision_row=2, epoch=1, spend=2, window="a")).ok)
        other = self.append(
            self.before(decision_row=2, epoch=1, spend=0, window="a", ids=["i-other"])
        )
        self.assertTrue(other.ok)  # spend 0 inside the cap
        self.assertTrue(
            self.append({
                "kind": "resolve",
                "epoch": 1,
                "ref": other.info["seq"],
                "decision_row": 2,
                "result": "ok",
            }).ok
        )
        self.assertFalse(
            self.append(self.before(decision_row=2, epoch=1, spend=2, window="zzz")).ok
        )  # no booking row
        made = self.append(
            self.before(decision_row=2, epoch=1, spend=2, window="b", ids=["i-del"])
        )
        self.assertTrue(made.ok)
        self.assertTrue(
            self.append({
                "kind": "after",
                "epoch": 1,
                "ref": made.info["seq"],
                "result": "ok",
                "event_ids": ["e1"],
            }).ok
        )
        for window in ({}, {"window": "zzz"}):
            self.assertFalse(
                self.append(
                    self.before(
                        decision_row=2, epoch=1, spend=0.5, op="delete", ids=["i-del"], **window
                    )
                ).ok
            )  # delete cost must land in a booked window
        self.assertTrue(
            self.append(
                self.before(
                    decision_row=2, epoch=1, spend=0.5, op="delete", ids=["i-del"], window="b"
                )
            ).ok
        )  # a delete is never blocked by cap or time, but a costed one names a booked window
        self.assertTrue(
            e.verify_decisions_bytes(
                decisions.read_bytes().replace(b'"cap":2', b'"cap":1' + b"0" * 400, 1)
            ).errors
        )  # an out-of-range number is a line error, not a crash

    def test_booking_requires_window(self):
        self.init()
        self.profile["cap_window"] = "booking"
        self.assertFalse(self.append(self.before(epoch=1)).ok)

    def test_never_touch(self):
        self.assertFalse(self.verify(self.before(), never_touch=["i-fixture"]).ok)

    def test_unjournalled_delete(self):
        self.assertFalse(self.verify(self.before(op="delete")).ok)

    def test_delete_provenance(self):
        delete = self.before(op="delete")
        self.assertFalse(self.verify({"kind": "note", "ids": ["i-fixture"]}, delete).ok)
        self.assertFalse(self.verify(self.before(), delete).ok)
        self.assertTrue(
            self.verify(
                self.before(),
                {"kind": "after", "ref": 3, "result": "ok", "event_ids": ["event"]},
                delete,
            ).ok
        )
        self.assertFalse(
            self.verify(
                self.before(),
                {"kind": "resolve", "ref": 3, "result": "ok", "decision_row": 1},
                delete,
            ).ok
        )
        self.assertTrue(
            self.verify(
                {"kind": "adopt", "ids": ["i-fixture"], "decision_row": 1, "note": "preexisting"},
                delete,
            ).ok
        )

    def test_adopt_guards(self):
        adopt = {"kind": "adopt", "ids": ["i-fixture"], "decision_row": 1, "note": "preexisting"}
        self.assertTrue(self.verify(self.before(), adopt).ok)
        self.assertFalse(self.verify({"kind": "hold", "scope": "all"}, adopt).ok)
        self.assertFalse(self.verify(adopt, never_touch=["i-fixture"]).ok)
        self.assertFalse(self.verify(dict(adopt, epoch=0)).ok)

    def test_epoch_owner_binding(self):
        self.assertFalse(self.verify(decision_rows={1: UTC}, bindings=None).ok)
        for binding in ({"role": "observer", "epoch": None}, {"role": "owner", "epoch": 2}):
            self.assertFalse(self.verify(decision_rows={1: UTC}, bindings={1: binding}).ok)
        report = self.verify(decision_rows={1: UTC}, bindings={1: {"role": "owner", "epoch": 1}})
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.info["owner_attested"], {"epoch_lines": [2]})

    def test_tag_selector(self):
        self.assertFalse(self.verify(self.before(ids=["tag:Name"])).ok)

    def test_star_selector(self):
        self.assertFalse(self.verify(self.before(ids=["i-*"])).ok)

    def test_comma_selector(self):
        self.assertFalse(self.verify(self.before(ids=["i-one,i-two"])).ok)

    def test_duplicate_client_token(self):
        self.assertFalse(
            self.verify(
                self.before(client_token="fixture"),
                {"kind": "after", "ref": 3, "result": "error"},
                self.before(client_token="fixture"),
            ).ok
        )

    def test_unknown_decision(self):
        self.assertFalse(self.verify(decision_rows={}, bindings={}).ok)

    def test_future_decision(self):
        self.assertFalse(
            self.verify(
                decision_rows={1: "2099-01-01T00:00:00Z"},
                bindings={1: {"role": "owner", "epoch": 1}},
            ).ok
        )

    def test_archive_bogus_epoch(self):
        data = self.data({"kind": "arbitrary", "epoch": {"legacy": True}, "phase": "intent"})
        data = data.replace(b'"format":1,', b"")
        r = e.verify_journal_bytes(data, archive=True)
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(r.info["legacy_intents"], 1)
        self.assertEqual(r.info["archive_sha256"], e.sha256_hex(data))

    def invalid_json(self, raw):
        with self.assertRaisesRegex(ValueError, "^invalid input$"):
            e.load_json_line(raw)

    def test_duplicate_json_keys(self):
        self.invalid_json(b'{"x":1,"x":2}')

    def test_nan(self):
        self.invalid_json(b'{"x":NaN}')

    def test_deep_nesting(self):
        self.invalid_json(b"[" * 200000)

    def test_non_dict(self):
        self.invalid_json(b"[]")

    def test_concurrent_append(self):
        self.init()
        barrier = threading.Barrier(3)
        reports = []

        def work():
            barrier.wait()
            reports.append(self.append({"kind": "note", "epoch": 1}))

        threads = [threading.Thread(target=work) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join()
        self.assertTrue(all(r.ok for r in reports))
        r = e.verify_journal(self.path)
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(r.info["head_seq"], 4)

    def test_symlink_journal(self):
        self.init()
        link = self.root / "link"
        link.symlink_to(self.path)
        self.assertFalse(a.append_journal(link, {}, allowed_kinds={"note"}).ok)

    def test_swapped_path_identity(self):
        self.init()
        original = a._read

        def swapped(fd):
            data = original(fd)
            self.path.rename(self.root / "old")
            self.path.write_bytes(data)
            return data

        with patch.object(a, "_read", swapped):
            self.assertFalse(self.append({"kind": "note", "epoch": 1}).ok)

    def decisions(self, answer="yes", row=1):
        header = {
            "format": 1,
            "row": 0,
            "utc": UTC,
            "environment": "lab",
            "archive_sha256": "none",
        }
        entry = {
            "format": 1,
            "row": row,
            "utc": UTC,
            "question_id": "q",
            "question": "Proceed?",
            "answer": answer,
            "scope": "all",
        }
        return e.canonical(header) + b"\n" + e.canonical(entry) + b"\n"

    def test_decision_header_rows(self):
        r = e.verify_decisions_bytes(self.decisions())
        self.assertTrue(r.ok)
        self.assertEqual(r.info["rows"], {1: UTC})

    def test_role_binding_fields(self):
        header, entry = e._lines(self.decisions())
        row = e.load_json_line(entry)

        def check(**changes):
            return e.verify_decisions_bytes(header + e.canonical(dict(row, **changes)) + b"\n")

        self.assertFalse(check(role="owner").ok)
        self.assertFalse(check(scope="role-binding").ok)
        for role in ("owner", "observer", "reviewer"):
            fields = {"scope": "role-binding", "role": role, "binding": "host session"}
            if role == "owner":
                fields["epoch"] = 1
            report = check(**fields)
            self.assertTrue(report.ok, report.errors)
            self.assertEqual(report.info["role_binding_rows"], [1])
            self.assertEqual(
                report.info["bindings"][1], {"role": role, "epoch": fields.get("epoch")}
            )
            for bad in ("", " ", "x" * 201):
                self.assertFalse(check(**dict(fields, binding=bad)).ok)
        for epoch in (0, True, "1"):
            self.assertFalse(
                check(scope="role-binding", role="owner", binding="session", epoch=epoch).ok
            )
        self.assertFalse(
            check(scope="role-binding", role="observer", binding="session", epoch=1).ok
        )

    def test_decision_forged_row(self):
        data = self.decisions('yes\n{"format":1,"row":2}')
        self.assertEqual(len(e._lines(data)), 2)
        self.assertTrue(e.verify_decisions_bytes(data).ok)

    def test_decision_gap(self):
        self.assertFalse(e.verify_decisions_bytes(self.decisions(row=2)).ok)

    def test_append_decision(self):
        self.init()
        path = self.root / "decisions"
        self.assertTrue(
            a.append_decision(
                path, {}, token_file=self.token, init_environment="lab", journal_path=self.path
            ).ok
        )
        self.assertTrue(
            a.append_decision(
                path,
                {"question_id": "q", "question": "?", "answer": "yes\nrow2", "scope": "all"},
                token_file=self.token,
                journal_path=self.path,
            ).ok
        )
        self.assertEqual(len(e.verify_decisions(path).info["rows"]), 1)

    def seal(self, data=None, **metadata):
        root = self.root / "seal"
        root.mkdir()
        data = self.decisions() if data is None else data
        (root / "decisions").write_bytes(data)
        meta = {
            "format": 1,
            "created_utc": UTC,
            "files": 1,
            "subject": "decisions",
            "subject_bytes": len(data),
            "subject_sha256": e.sha256_hex(data),
            "subject_head_sha256": e.sha256_hex(e._lines(data)[-1]) if data else e.sha256_hex(b""),
        }
        meta.update(metadata)
        (root / "SEAL.json").write_bytes(e.canonical(meta))
        sums = "".join(
            e.sha256_hex((root / name).read_bytes()) + "  " + name + "\n"
            for name in ("SEAL.json", "decisions")
        )
        (root / "SHA256SUMS").write_text(sums)
        return root

    def test_seal_tamper(self):
        root = self.seal()
        (root / "decisions").write_bytes(b"changed")
        self.assertFalse(e.verify_seal(root).ok)

    def test_seal_invalid_observer_hash(self):
        self.assertFalse(e.verify_seal(self.seal(expectations_sha256="A" * 64)).ok)

    def test_seal_extra(self):
        root = self.seal()
        (root / "extra").write_text("extra")
        self.assertFalse(e.verify_seal(root).ok)

    def test_seal_missing(self):
        root = self.seal()
        (root / "decisions").unlink()
        self.assertFalse(e.verify_seal(root).ok)

    def test_seal_fifo(self):
        root = self.seal()
        os.mkfifo(root / "fifo")
        self.assertFalse(e.verify_seal(root).ok)

    def test_seal_empty_dir(self):
        root = self.seal()
        (root / "empty").mkdir()
        self.assertFalse(e.verify_seal(root).ok)

    def test_seal_hardlink(self):
        root = self.seal()
        os.link(root / "decisions", self.root / "hardlink")
        self.assertFalse(e.verify_seal(root).ok)

    def test_seal_symlink(self):
        root = self.seal()
        (root / "link").symlink_to(root / "decisions")
        self.assertFalse(e.verify_seal(root).ok)

    def test_seal_escape(self):
        root = self.seal()
        (root / "SHA256SUMS").write_text("0" * 64 + "  ../escape\n")
        self.assertFalse(e.verify_seal(root).ok)

    def test_seal_hash(self):
        root = self.seal()
        r = e.verify_seal(root)
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(r.info["seal_sha256"], e.sha256_hex((root / "SHA256SUMS").read_bytes()))

    def test_seal_live_prefix(self):
        self.assertTrue(e.verify_seal(self.seal(), live=self.decisions() + b"next").ok)

    def test_seal_live_mismatch(self):
        self.assertFalse(e.verify_seal(self.seal(), live=b"wrong").ok)

    def test_seal_empty_subject(self):
        self.assertFalse(e.verify_seal(self.seal(b"")).ok)

    def test_seal_header_only(self):
        self.assertFalse(e.verify_seal(self.seal(self.decisions().split(b"\n")[0] + b"\n")).ok)

    def test_seal_truncated_subject(self):
        self.assertFalse(e.verify_seal(self.seal(self.decisions()[:-1])).ok)

    def profile_values(self, tracked, local=None):
        path = self.root / "profile"
        if local is not None:
            local_path = self.root / "local"
            local_path.write_text(local)
            tracked += "- local_profile: " + str(local_path) + "\n"
        path.write_text(tracked)
        with patch.object(Path, "home", return_value=self.root):
            return e.parse_profile(path)

    def test_placeholder_missing(self):
        self.assertIn("region", self.profile_values("- region: <local>\n")["missing_required"])

    def test_local_fills_placeholder(self):
        self.assertEqual(
            self.profile_values(
                "- environment: lab\n- region: <local>\n", "- environment: lab\n- region: west\n"
            )["region"],
            "west",
        )

    def test_local_cannot_override_journal(self):
        r = self.profile_values(
            "- environment: lab\n- journal_path: tracked\n",
            "- environment: lab\n- journal_path: changed\n",
        )
        self.assertEqual(r["journal_path"], "tracked")
        self.assertIn("journal_path", r["ignored_local_keys"])

    def test_local_cannot_raise_cap(self):
        self.assertEqual(
            self.profile_values(
                "- environment: lab\n- cap: 2\n", "- environment: lab\n- cap: 5\n"
            )["cap"],
            2,
        )

    def test_local_lowers_cap(self):
        self.assertEqual(
            self.profile_values(
                "- environment: lab\n- cap: 5\n", "- environment: lab\n- cap: 2\n"
            )["cap"],
            2,
        )

    def test_local_unions(self):
        r = self.profile_values(
            "- environment: lab\n- never_touch: i-one\n- deadline: first\n",
            "- environment: lab\n- never_touch: i-two\n- deadline: second\n",
        )
        self.assertEqual(r["never_touch"], ["i-one", "i-two"])
        self.assertEqual(r["deadline"], ["first", "second"])

    def test_local_environment_mismatch(self):
        for environment in ("", "- environment: other\n"):
            r = self.profile_values(
                "- environment: lab\n- region: <local>\n- cap: 5\n- never_touch: i-one\n",
                environment
                + "- region: west\n- cap: 1\n- never_touch: i-two\n- redact_value: hidden\n",
            )
            self.assertTrue(r["local_profile_mismatch"])
            self.assertIn("region", r["missing_required"])
            self.assertEqual(r["cap"], 5)
            self.assertEqual(r["never_touch"], ["i-one"])
            self.assertEqual(r["redact_value"], [])

    def test_local_outside_home(self):
        with self.assertRaises(ValueError):
            self.profile_values("- local_profile: /outside-home/local\n")

    def test_repeated_never_touch(self):
        self.assertEqual(
            self.profile_values("- never_touch: i-one\n- never_touch: i-two\n")["never_touch"],
            ["i-one", "i-two"],
        )

    def check_scan(self, text, kind, listed=()):
        hits = e.scan_text(text, listed)
        self.assertIn((1, kind), hits)
        self.assertNotIn(text, repr(hits))
        redacted, count = e.redact_text(text, listed)
        self.assertGreater(count, 0)
        self.assertEqual(e.scan_text(redacted, listed), [])

    def test_email(self):
        self.check_scan("fixture@example.invalid", "email")

    def test_aws_key_id(self):
        self.check_scan("AKIA" + "A" * 16, "aws-key-id")

    def test_secret_key(self):
        self.check_scan('SecretAccessKey="' + "A" * 40 + '"', "secret-key")

    def test_token(self):
        self.check_scan('sessionToken="' + "A" * 104 + '"', "security-token")

    def test_url_token(self):
        self.check_scan("X-Amz-Security-Token=" + "A" * 104, "security-token")

    def test_listed_values(self):
        path = self.root / "listed"
        path.write_text("# comment\n\n192.0.2.1\n2001:db8::1\n")
        self.assertEqual(e.load_listed_values(path), ["192.0.2.1", "2001:db8::1"])

    def test_invalid_listed_value(self):
        path = self.root / "listed"
        path.write_text("invalid-sensitive-fixture")
        with self.assertRaisesRegex(ValueError, "^invalid input$"):
            e.load_listed_values(path)

    def test_principal(self):
        self.check_scan("AROA" + "A" * 17, "principal-id")

    def test_listed_ip(self):
        self.check_scan("192.0.2.1", "listed-ip", ["192.0.2.1"])

    def test_public_ip_full_stop(self):
        self.check_scan("52.94.10.20.", "public-ip")

    def test_global_ipv6(self):
        self.check_scan("2606:4700:4700::1111", "public-ipv6")

    def test_listed_ipv6(self):
        self.check_scan("2001:0db8:0:0::1", "listed-ip", ["2001:db8::1"])

    def test_ec2_dns(self):
        self.check_scan("ec2-52-94-10-20.compute.example", "ec2-dns")

    def test_escaped_email(self):
        self.check_scan("fixture" + chr(92) + "u0040example.invalid", "email")

    def test_escaped_token(self):
        self.check_scan(
            '{"sessionToken":' + chr(92) + '"' + "A" * 104 + chr(92) + '"}', "security-token"
        )

    def test_wrapped_token(self):
        text = 'SessionToken="' + "A" * 60 + "\n" + "B" * 60 + '"'
        redacted, _ = e.redact_text(text)
        self.assertNotIn("B" * 60, redacted)
        self.assertFalse(e.scan_text(redacted))

    def test_exception_hides_input(self):
        with self.assertRaisesRegex(ValueError, "^invalid input$"):
            e.scan_text("fixture@example.invalid", ["invalid-sensitive-fixture"])

    def test_linear_scan(self):
        start = time.monotonic()
        self.assertEqual(e.scan_text("a" * (1 << 20)), [])
        self.assertLess(time.monotonic() - start, 2)

    def test_redact_leaves_no_hits(self):
        text = "fixture@example.invalid 52.94.10.20 AKIA" + "A" * 16
        self.assertFalse(e.scan_text(e.redact_text(text)[0]))


def cased_variants(text):
    """The text in lower, upper and mixed case, each with and without a `%zone` suffix."""
    mixed = "".join(c.upper() if i % 2 else c.lower() for i, c in enumerate(text))
    return [v + z for v in (text.lower(), text.upper(), mixed) for z in ("", "%eth0")]


# Made-up public values glued to other text (AC1).
GLUED_V6 = [
    "2600:1f18::1.abc",
    "2600:1f18::abcdef0",
    "2600:1f18::1xyz",
    "2600:1f18:0:0:0:0:0:1:beef",
    "abcdef2600:1f18::1",
    "qq2600:1f18::1",
    "::2600:1f18::1",
    "::2600:1f18:0:0:0:0:0:1",
    "AWS::EC2::Instance2600:1f18::1",
]
# Made-up values that carry a public IPv4 address in hex form, or sit in a kept 2001::/23 block.
EMBEDDED_V6 = [
    "::ffff:808:808",
    "::ffff:0:808:808",
    "::808:808",
    "2002:808:808::1",
    "2001:0:808:808:0:0:0:1",  # Teredo, public server
    "2001:0:a00:1:0:0:f7f7:f7f7",  # Teredo, private server, public client (8.8.8.8)
    "64:ff9b::808:808",
    "64:ff9b:1::808:808",
    "::ffff:808:808:1bb",
    "2001:1::1",
    "2001:1::2",
    "2001:3::",
    "2001:4:112::",
    "2001:20::",
    "2001:30::",
]
GLUED_V4 = ["9251.2.3.4", "981.2.3.4", "51.2.3.499", "51.2.3.4999", "051.2.3.4", "10.8.8.8.8"]
NOT_FLAGGED = [
    "fe80::1",
    "foo::bar",
    "AWS::EC2::Instance",
    "2001:db8::1",
    "cafe:babe::1",
    "ab:cd:ef:01:23:45:67:89:ab:cd:ef:01:23:45:67:89",
]


def hit_kinds(text, listed=()):
    return {kind for _, kind in e.scan_text(text, listed)}


class DetectorTests(unittest.TestCase):
    def assert_flagged(self, text, kind):
        with self.subTest(text=text):
            self.assertIn(kind, hit_kinds(text))

    def test_glued_public_ipv6(self):
        for base in GLUED_V6:
            for text in cased_variants(base):
                self.assert_flagged(text, "public-ipv6")

    def test_ipv6_with_public_ipv4_inside(self):
        for base in EMBEDDED_V6:
            for text in cased_variants(base):
                self.assert_flagged(text, "public-ipv6")

    def test_ordinary_text_is_not_flagged(self):
        for text in NOT_FLAGGED:
            with self.subTest(text=text):
                self.assertEqual(e.scan_text(text), [])

    def test_glued_and_overlapping_ipv4(self):
        for text in GLUED_V4:
            self.assert_flagged(text, "public-ip")

    def test_redaction_leaves_nothing(self):
        for base in GLUED_V6 + EMBEDDED_V6:
            for text in cased_variants(base):
                with self.subTest(text=text):
                    self.assertEqual(e.scan_text(e.redact_text(text)[0]), [])
        for text in GLUED_V4:
            with self.subTest(text=text):
                self.assertEqual(e.scan_text(e.redact_text(text)[0]), [])

    def test_existing_pins_keep_their_kind(self):
        for text, kind, listed in (
            ("52.94.10.20.", "public-ip", ()),
            ("2606:4700:4700::1111", "public-ipv6", ()),
            ("2001:0db8:0:0::1", "listed-ip", ["2001:db8::1"]),
            ("192.0.2.1", "listed-ip", ["192.0.2.1"]),
            ("FD00:0:0::1", "listed-ip", ["fd00::1"]),
            ("2600:1f18::1", "listed-ip", ["2600:1f18::1"]),
            ("ec2-52-94-10-20.compute.example", "ec2-dns", ()),
        ):
            with self.subTest(text=text):
                self.assertIn(kind, hit_kinds(text, listed))

    # AC9: each remaining limit, pinned at today's behaviour.
    def test_limit_encodings_are_not_decoded(self):
        for text in (
            "NTIuOTQuMTAuMjA=",  # base64 of a public IPv4 address
            "52%2E94%2E10%2E20",
            "52&#46;94&#46;10&#46;20",
        ):
            with self.subTest(text=text):
                self.assertEqual(e.scan_text(text), [])

    def test_limit_second_layer_of_json_unicode_escapes_is_not_decoded(self):
        # Only a second layer whose backslash is written as `\u005c` hides; a doubled backslash is decoded.
        self.assertEqual(e.scan_text(r"2600\u005cu003a1f18\u005cu003a\u005cu003a1"), [])
        self.assertIn("public-ipv6", hit_kinds(r"2600\\u003a1f18\\u003a\\u003a1"))

    def test_limit_ip6_arpa_name_is_not_read_as_ipv6(self):
        name = "1.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.8.1.f.1.0.0.6.2.ip6.arpa"
        self.assertNotIn("public-ipv6", hit_kinds(name))

    def test_limit_other_address_spellings_are_not_read(self):
        for text in (
            "134744072",  # whole-number IPv4
            "0x08080808",  # hex IPv4
            "8.8.2056",  # shortened IPv4
            "010.010.010.010",  # leading zeros read as decimal, so private
            "2600-1f18--1",  # IPv6 with hyphens
            "2600\uff1a1f18\uff1a\uff1a1",  # IPv6 with full-width colons
        ):
            with self.subTest(text=text):
                self.assertEqual(e.scan_text(text), [])

    def test_limit_typical_link_local_value_is_partly_flagged(self):
        # `::` starts a candidate, and `::8ff:fe12` reads as an IPv4-compatible public address.
        self.assertIn("public-ipv6", hit_kinds("fe80::8ff:fe12:3456"))
        self.assertEqual(e.redact_text("fe80::8ff:fe12:3456")[0], "fe8<redacted-ip>:3456")
        self.assertEqual(e.redact_text("fe80::1c2b:3cff:fe4d:5e6f")[0], "fe8<redacted-ip>:fe4d:5e6f")
        for text in ("fe80::1", "fe80::1:2"):
            with self.subTest(text=text):
                self.assertEqual(e.scan_text(text), [])

    def test_limit_non_public_ipv6_is_not_flagged(self):
        for text in ("ff02::1", "ff05::1:3", "fd12:abcd::1", "fe80::1", "2001:2::1", "2001:db8::1"):
            with self.subTest(text=text):
                self.assertEqual(e.scan_text(text), [])

    def test_limit_hex_text_that_parses_as_public_is_flagged(self):
        for text in ("x::5db8:d822", "2600:1f18::", "key=2a00:1450:4001:81b::"):
            self.assert_flagged(text, "public-ipv6")

    def test_public_ipv6_with_a_dotted_ipv4_tail(self):
        self.assert_flagged("2600:1f18::8.8.8.8", "public-ipv6")

    def test_redact_text_refuses_when_three_passes_cannot_clear(self):
        def always_a_hit(text, listed, _raw=False, keep_prefix=None):
            return [(0, 1, "public-ip", "ip")]

        with (
            patch.object(e, "_matches", always_a_hit),
            self.assertRaisesRegex(ValueError, "^invalid input$"),
        ):
            e.redact_text("abc")

    def test_listed_address_only_the_occurrence_loop_catches(self):
        # the address sits in a group longer than the pass's ends reach, so only the plain search
        # for the listed text finds it
        for text, tail in (("2001:db8::1f1", "f1"), ('9::":2001:db8::1a', "a")):
            with self.subTest(text=text):
                hits = [h[:3] for h in e._matches(text, ["2001:db8::1"])]
                start = text.index("2001")
                self.assertEqual(hits, [(start, start + 11, "listed-ip")])
                redacted, count = e.redact_text(text, ["2001:db8::1"])
                self.assertNotIn("2001:db8", redacted)
                self.assertTrue(redacted.endswith("<redacted-ip>" + tail))
                self.assertEqual(count, 1)

    def test_listed_address_inside_an_existing_hit_adds_no_hit(self):
        # `2600:1f18::1` is listed and sits inside the public value `2600:1f18::1f1`
        hits = [h[:3] for h in e._matches("2600:1f18::1f1", ["2600:1f18::1"])]
        self.assertEqual(hits, [(0, 14, "public-ipv6")])

    def test_ipv6_6to4_with_a_private_ipv4_is_not_flagged(self):
        for text in ("2002:a00:1::1", "2002:c0a8:1::1", "2002:7f00:1::1"):
            with self.subTest(text=text):
                self.assertEqual(e.scan_text(text), [])

    def test_longest_textual_ipv6_is_flagged_whole(self):
        value = "0000:0000:0000:0000:0000:ffff:208.208.208.208"
        self.assertEqual(len(value), e.MAX_IPV6_TEXT)
        self.assertIn((0, len(value), "public-ipv6"), [h[:3] for h in e._matches(value, [])])

    def test_one_layer_of_json_unicode_escapes_is_decoded_and_flagged(self):
        self.assert_flagged(r"2600\u003a1f18::1", "public-ipv6")
        self.assert_flagged(r"\u0038.8.8.8", "public-ip")


V4_DOCS = ("192.0.2.", "198.51.100.", "203.0.113.")
CORPUS_TOKENS = [
    "c000", "c633", "cb00", "0064:ff9b::", "64:ff9b:1::", "0064:ff9b:", "2001:20::", "2001:30::",
    "2001:3::", "2001:4:112::", "2001:1::", "2001:2::", "2001:db8::", "2001:0:a00:1:0:0:",
    "2001:0:808:808::", "f7f7", "192.0.0.", "192.0.0.9", "192.0.0.10", "10.8.8.8", "9", "8", "170",
    "051", "AWS::EC2::Instance", "x", "-", "g", "foo::bar", "5db8", "d822", "2600", "1f18", "::",
    ":", "ffff", "808", "64", "ff9b", "0", "00", "a", "2a", "1", "abc", "2002", "2001", "1bb", "fe80",
    "db8", "3fff", "4136", "e378", "8000", "63bf", "fdd2", "8.8.8.8", ".", "%eth0", "%en0",
    # one whole value per branch of the public rule, public and private
    "2002:808:808::1", "2002:a00:1::1", "2002:c0a8:1::1", "::ffff:0:808:808", "::ffff:0:a00:1",
    "::ffff:808:808", "::ffff:a00:1", "::808:808", "::a00:1", "64:ff9b::808:808", "64:ff9b::a00:1",
    "64:ff9b:1::808:808", "64:ff9b:1::a00:1", "2001:0:808:808:0:0:0:1", "2001:0:a00:1:0:0:0:1",
    "2001:0:a00:1:0:0:f7f7:f7f7", "2001:1::1", "2001:1::2", "2001:3::", "2001:4:112::",
    "2001:20::", "2001:30::", "2001:2:0:1::1", "2001:db8::1", "3fff::1", "3fff:fff::1", "2600:1f18::1",
    *V4_DOCS,
]  # fmt: skip

# The public rule below is written from the spec Outcome, on 128-bit integers, not from the
# detector's helpers. A prefix is (text of the first address, length in bits).
_KEPT_BLOCKS = (
    ("2001:1::1", 128), ("2001:1::2", 128), ("2001:3::", 32), ("2001:4:112::", 48),
    ("2001:20::", 28), ("2001:30::", 28),
)  # fmt: skip
_EXCLUDED_BLOCKS = (
    ("excluded-2001", "2001::", 23), ("excluded-db8", "2001:db8::", 32),
    ("excluded-2002", "2002::", 16), ("excluded-3fff", "3fff::", 20),
)  # fmt: skip
_HEXCHARS = frozenset("0123456789abcdefABCDEF")
_LOW32 = (1 << 32) - 1


def _inside(number, prefix, bits):
    return number >> (128 - bits) == int(ipaddress.IPv6Address(prefix)) >> (128 - bits)


def oracle_v4_public(value):
    try:
        # a leading zero is read as decimal (AC4)
        address = ipaddress.IPv4Address(".".join(str(int(o)) for o in value.split(".")))
    except ValueError:
        return False
    return address.is_global or int(address) in (0xC0000009, 0xC000000A)  # 192.0.0.9, 192.0.0.10


def oracle_v6(value):
    """(public, branch) for IPv6 text, or None when it does not parse."""
    try:
        n = int(ipaddress.IPv6Address(value))
    except ValueError:
        return None
    carried = []  # (branch, the IPv4 address it carries)
    if n >> 32 == 0xFFFF:
        carried.append(("mapped", n & _LOW32))
    if n >> 32 == 0xFFFF0000:
        carried.append(("translated", n & _LOW32))
    if n >> 32 == 0:
        carried.append(("compat", n & _LOW32))
    if n >> 112 == 0x2002:
        carried.append(("6to4", (n >> 80) & _LOW32))
    if n >> 96 == 0x20010000:
        carried += [("teredo-server", (n >> 64) & _LOW32), ("teredo-client", ~n & _LOW32)]
    if n >> 32 == 0x64FF9B << 64:
        carried.append(("nat64-96", n & _LOW32))
    if n >> 80 == 0x64FF9B0001:
        carried.append(("nat64-48", n & _LOW32))
    for branch, v4 in carried:
        if oracle_v4_public(str(ipaddress.IPv4Address(v4))):
            return True, branch + "-public"
    if carried:
        return False, carried[0][0] + "-private"
    if not _inside(n, "2000::", 3):
        return False, "outside-2000"
    if any(_inside(n, prefix, bits) for prefix, bits in _KEPT_BLOCKS):
        return True, "kept-2001"
    for branch, prefix, bits in _EXCLUDED_BLOCKS:
        if _inside(n, prefix, bits):
            return False, branch
    return True, "global"


def oracle_spans(run, branches=None):
    """Every (start, end) of a substring that reads as a public address under the spec rule. When
    ``branches`` is a set, it collects the rule branch of every IPv6 substring that parses."""
    found = []
    n = len(run)
    for start in range(n):
        for end in range(start + 2, min(n, start + e.MAX_IPV6_TEXT) + 1):
            sub = run[start:end]
            if end - start <= 15 and re.fullmatch(r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}", sub):
                # digits glued to an IPv4 address are cut at any length (AC4)
                if oracle_v4_public(sub):
                    found.append((start, end))
                continue
            if end < n and run[end] in _HEXCHARS and run[end - 1] in _HEXCHARS:
                # an end inside a hex group counts only when the whole group is over four digits
                lo, hi = end, end
                while hi < n and run[hi] in _HEXCHARS:
                    hi += 1
                while lo > 0 and run[lo - 1] in _HEXCHARS:
                    lo -= 1
                if hi - lo <= 4:
                    continue
            if sub.count(":") >= 2 and re.fullmatch(r"[0-9A-Fa-f:.]+", sub):
                verdict = oracle_v6(sub)
                if verdict is not None and branches is not None:
                    branches.add(verdict[1])
                if verdict and verdict[0]:
                    found.append((start, end))
    return found


def corpus(count, seed):
    rng = random.Random(seed)
    runs = []
    for _ in range(count):
        run = "".join(rng.choice(CORPUS_TOKENS) for _ in range(rng.randint(1, 9)))
        runs.append(run.upper() if rng.random() < 0.3 else run)
    return runs


CORPUS_RUNS, CORPUS_SEED = 2400, 20261229
EVERY_RULE_BRANCH = (
    "6to4-public", "6to4-private", "translated-public", "compat-public", "mapped-public",
    "nat64-96-public", "nat64-48-public", "teredo-server-public", "teredo-client-public",
    "kept-2001", "excluded-2001", "excluded-db8", "excluded-3fff", "global",
)  # fmt: skip
MIN_RUNS_PER_BRANCH = 25


class DetectorOracleTests(unittest.TestCase):
    def test_hits_agree_with_brute_force_oracle(self):
        with_oracle_hit = 0
        runs_per_branch = dict.fromkeys(EVERY_RULE_BRANCH, 0)
        for run in corpus(CORPUS_RUNS, CORPUS_SEED):
            hits = [
                (a, b)
                for a, b, kind, _ in e._matches(run, [])
                if kind in ("public-ip", "public-ipv6")
            ]
            branches = set()
            expected = oracle_spans(run, branches)
            for branch in branches & runs_per_branch.keys():
                runs_per_branch[branch] += 1
            with_oracle_hit += bool(expected)
            covered = {i for a, b in hits for i in range(a, b)}
            for a, b in expected:
                sub = run[a:b].split("%")[0].rstrip(".")
                missing = [i for i in range(a, a + len(sub)) if i not in covered]
                self.assertFalse(missing, (run, run[a:b]))
            for a, b in hits:
                self.assertTrue(any(x < b and a < y for x, y in expected), (run, run[a:b]))
        self.assertGreater(with_oracle_hit, 400)
        thin = {k: v for k, v in runs_per_branch.items() if v < MIN_RUNS_PER_BRANCH}
        self.assertEqual(thin, {}, "rule branches the corpus barely reaches")


class ParseCostTests(unittest.TestCase):
    def count_parses(self, text):
        real = ipaddress.ip_address
        calls = {"v6": 0, "v4": 0}

        def counting(value):
            self.assertLessEqual(len(str(value)), e.MAX_IPV6_TEXT)
            calls["v6" if ":" in str(value) else "v4"] += 1
            return real(value)

        with patch.object(e.ipaddress, "ip_address", counting):
            e._matches(text, [])
        return calls

    def test_parse_attempts_are_bounded_per_character(self):
        v6_runs = (":", "::", "::1", "::f:", "0:", "2aaa:", "::ffff:", "2600:1f18::1.")
        for unit in v6_runs:
            text = unit * (100_000 // len(unit))
            calls = self.count_parses(text)
            with self.subTest(unit=unit):
                self.assertLessEqual(calls["v6"], 15 * len(text))
                self.assertLessEqual(calls["v4"], 4 * len(text))
        for unit in ("1.", "0.0.0.0"):
            text = unit * (100_000 // len(unit))
            calls = self.count_parses(text)
            with self.subTest(unit=unit):
                self.assertLessEqual(calls["v4"], 4 * len(text))
                self.assertLessEqual(calls["v6"], 15 * len(text))

    def test_corpus_stays_within_the_bounds(self):
        for run in corpus(CORPUS_RUNS, CORPUS_SEED):
            calls = self.count_parses(run)
            self.assertLessEqual(calls["v6"], 15 * len(run))
            self.assertLessEqual(calls["v4"], 4 * len(run))

    def test_listed_address_coverage_is_one_bisect_per_occurrence(self):
        # dense hits plus a listed IPv4 and IPv6 address: checking each occurrence against every
        # hit would be quadratic, so the check must be one bisect over the hits sorted once
        unit = "8.8.8.8 2600:1f18::1 192.0.2.1 2001:db8::1 "
        text = unit * 2000
        listed = ["192.0.2.1", "2001:db8::1"]
        occurrences = text.count("192.0.2.1") + text.count("2001:db8::1")
        real = e.bisect_right
        calls = []

        def counting(spans, value):
            calls.append(len(spans))
            return real(spans, value)

        with patch.object(e, "bisect_right", counting):
            hits = e._matches(text, listed)
        self.assertGreater(len(hits), 2 * occurrences)
        self.assertEqual(len(calls), occurrences)
        self.assertLessEqual(max(calls), len(hits))
