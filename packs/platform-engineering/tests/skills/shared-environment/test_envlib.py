"""Contract tests for envlib and envappend. The caller runs these tests."""

import importlib.util
import os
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


if __name__ == "__main__":
    unittest.main()
