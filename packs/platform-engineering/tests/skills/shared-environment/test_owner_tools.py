"""Exercise owner and reviewer CLIs with temporary synthetic records."""

from __future__ import annotations

import importlib.util
import json
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3] / ".apm" / "skills" / "shared-environment"
SCRIPTS = ROOT / "scripts"
REVIEW = SCRIPTS
sys.path.insert(0, str(SCRIPTS))
SCRIPT_FILES = {p.stem: p for p in SCRIPTS.glob("*.py")}


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPT_FILES[name])
    result = importlib.util.module_from_spec(spec)
    sys.modules[name] = result
    spec.loader.exec_module(result)
    return result


e = module("envlib")
a = module("envappend")
w = module("envwrite")
IDENTITY = "i-0123456789abcdef0"


class ToolsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.addCleanup(self.cleanup)
        self.lab = self.root / "lab"
        self.lab.mkdir()
        self.journal = self.lab / "journal"
        self.decisions = self.lab / "decisions"
        self.token = self.root / "token"
        self.profile = self.file(
            "profile",
            "".join(
                "- " + key + ": " + str(value) + "\n"
                for key, value in {
                    "environment": "synthetic",
                    "provider": "aws",
                    "region": "test-region",
                    "credential_ref": "fake",
                    "expected_identity": "synthetic-account",
                    "cap": 10,
                    "currency": "USD",
                    "cap_window": "all-time",
                    "journal_path": self.journal,
                    "decisions_path": self.decisions,
                    "seals_dir": self.lab / "seals",
                    "evidence_dir": self.lab / "evidence",
                    "observer_identity": "observer",
                    "never_touch": "i-protected",
                }.items()
            ),
        )

    def cleanup(self) -> None:
        for path in sorted(self.root.rglob("*"), key=lambda p: len(p.parts)):
            if not path.is_symlink():
                path.chmod(0o700 if path.is_dir() else 0o600)
        self.tmp.cleanup()

    def file(self, name: str, text: str) -> Path:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def invoke(self, name: str, *args, code: int = 0, review: bool = False) -> tuple[dict, str]:
        if name == "decisions_append" and "--profile" not in args and hasattr(self, "profile"):
            args = (*args, "--profile", self.profile)
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str((REVIEW if review else SCRIPTS) / (name + ".py")),
                *map(str, args),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return (json.loads(result.stdout) if result.stdout else {}), result.stdout + result.stderr

    def start(self) -> None:
        self.invoke("journal_start", "--journal", self.journal, "--environment", "synthetic")

    def seed_decisions(self) -> None:
        rows = [
            {
                "format": 1,
                "row": 0,
                "environment": "synthetic",
                "archive_sha256": "none",
                "utc": "2000-01-01T00:00:00Z",
            },
            {
                "format": 1,
                "row": 1,
                "utc": "2000-01-01T00:00:00Z",
                "question_id": "Q",
                "question": "Proceed?",
                "answer": "yes",
                "scope": "role-binding",
                "role": "owner",
                "binding": "synthetic session",
                "epoch": 1,
            },
            {
                "format": 1,
                "row": 2,
                "utc": "2000-01-01T00:00:00Z",
                "question_id": "G",
                "question": "Go?",
                "answer": "yes",
                "scope": "gate",
            },
        ]
        self.decisions.write_bytes(b"".join(e.canonical(row) + b"\n" for row in rows))

    def claim(
        self, code: int = 0, target: Path | None = None, decision_row: int = 1
    ) -> tuple[dict, str]:
        return self.invoke(
            "takeover",
            "claim",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--token-out",
            target or self.token,
            "--decision-row",
            decision_row,
            "--actor",
            "owner",
            code=code,
        )

    def bind_next_owner(self):
        self.invoke(
            "decisions_append",
            "--record",
            self.decisions,
            "--journal",
            self.journal,
            "--token-file",
            self.token,
            "--question-id",
            "binding",
            "--question",
            "Bind?",
            "--answer",
            "yes",
            "--scope",
            "role-binding",
            "--role",
            "owner",
            "--binding",
            "replacement session",
            "--epoch",
            2,
        )

    def ready(self) -> None:
        self.start()
        self.seed_decisions()
        self.claim()

    def append(self, kind: str, *args, code: int = 0, token: Path | None = None) -> dict:
        report, _ = self.invoke(
            "journal_append",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--token-file",
            token or self.token,
            "--kind",
            kind,
            "--action",
            "synthetic",
            "--actor",
            "owner",
            *args,
            code=code,
        )
        return report

    def before(self, *args, code: int = 0) -> dict:
        return self.append(
            "before",
            "--op",
            "create",
            "--decision-row",
            2,
            "--ids",
            IDENTITY,
            "--spend",
            1,
            *args,
            code=code,
        )

    def test_seal_modes_exclusive_and_verify(self) -> None:
        src = self.file("evidence", "synthetic evidence\n")
        dest = self.root / "seal"
        report, _ = self.invoke("seal_write", "--dest", dest, "--json", src)
        self.assertIn("seal_sha256", report["info"])
        self.assertTrue(e.verify_seal(dest).ok)
        self.assertEqual(stat.S_IMODE(dest.stat().st_mode), 0o500)
        for path in dest.iterdir():
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o400)
        original = (dest / "SHA256SUMS").read_bytes()
        self.invoke("seal_write", "--dest", dest, src, code=1)
        self.assertEqual((dest / "SHA256SUMS").read_bytes(), original)

    def test_seal_subject_and_live_prefix(self) -> None:
        self.start()
        snapshot = self.journal.read_bytes()
        dest = self.root / "seal"
        self.invoke("seal_write", "--dest", dest, "--subject", self.journal, self.journal)
        meta = json.loads((dest / "SEAL.json").read_bytes())
        self.assertEqual(meta["subject"], "journal")
        self.assertEqual(meta["subject_bytes"], len(snapshot))
        self.assertEqual(meta["subject_sha256"], e.sha256_hex(snapshot))
        self.assertEqual(
            meta["subject_head_sha256"], e.sha256_hex(snapshot.split(b"\n")[-2] + b"\n")
        )
        self.assertEqual((dest / "journal").read_bytes(), snapshot)
        self.assertTrue(e.verify_seal(dest, live=snapshot).ok)
        self.assertFalse(e.verify_seal(dest, live=b"changed\n").ok)
        a.append_journal(
            self.journal,
            {"kind": "hold", "action": "pause", "actor": "reviewer", "epoch": 0, "scope": "all"},
            allowed_kinds={"hold"},
        )
        self.assertTrue(e.verify_seal(dest, live=self.journal.read_bytes()).ok)

    def test_decisions_subject(self) -> None:
        self.seed_decisions()
        dest = self.root / "seal"
        self.assertTrue(w.write_seal(dest, [self.decisions], subject=self.decisions).ok)
        self.assertTrue(e.verify_seal(dest, live=self.decisions.read_bytes()).ok)

    def test_seal_dirty_override(self) -> None:
        src = self.file("dirty", "synthetic@example.invalid\n")
        dest = self.root / "seal"
        report, output = self.invoke("seal_write", "--dest", dest, src, code=1)
        self.assertNotIn("synthetic@example.invalid", output)
        self.assertFalse(dest.exists())
        self.invoke("seal_write", "--dest", dest, "--allow-unscanned", src)
        self.assertTrue(e.verify_seal(dest).ok)

    def test_redaction_failure_cleans_temp_and_target(self) -> None:
        src = self.file("input", "synthetic@example.invalid")
        with patch.object(e, "scan_text", return_value=[(1, "synthetic")]):
            self.assertFalse(w.redact_file(src).ok)
        self.assertFalse(Path(str(src) + "-ipredacted").exists())
        self.assertEqual(list(self.root.glob(".redact-*")), [])
        self.assertEqual(src.read_text(), "synthetic@example.invalid")

    def test_redaction_values_file_and_no_ip_option(self) -> None:
        src = self.file("input", "192.0.2.1 2001:db8::1 synthetic@example.invalid")
        listed = self.file("values", "192.0.2.1\n2001:db8::1\n")
        _, output = self.invoke("redact", "--in", src, "--listed-values-file", listed)
        text = Path(str(src) + "-ipredacted").read_text(encoding="utf-8")
        self.assertEqual(e.scan_text(text, ["192.0.2.1", "2001:db8::1"]), [])
        self.assertNotIn("192.0.2.1", text)
        self.assertNotIn("2001:db8::1", text)
        self.assertNotIn("synthetic@example.invalid", output)
        self.invoke("redact", "--in", src, "--ip", "192.0.2.1", code=2)
        self.invoke("redact", "--in", src, code=1)
        self.assertEqual(Path(str(src) + "-ipredacted").read_text(encoding="utf-8"), text)

    def test_redact_symlink_and_size_refused(self) -> None:
        src = self.file("input", "synthetic")
        link = self.root / "link"
        link.symlink_to(src)
        self.assertFalse(w.redact_file(link).ok)
        self.assertFalse(Path(str(link) + "-ipredacted").exists())
        with src.open("r+b") as stream:
            stream.truncate(64 * (1 << 20) + 1)
        self.assertFalse(w.redact_file(src).ok)

    def test_first_claim_private_token(self) -> None:
        self.start()
        self.seed_decisions()
        report, output = self.claim()
        self.assertEqual(e.verify_journal(self.journal).info["epoch"], 1)
        self.assertEqual(stat.S_IMODE(self.token.stat().st_mode), 0o600)
        self.assertNotIn(self.token.read_text(), output)
        self.assertEqual(report["info"]["token_file"], str(self.token))
        report, _ = self.invoke("takeover", "report", "--journal", self.journal)
        self.assertEqual(set(report["info"]), {"head", "epoch", "in_doubt", "holds", "spend"})

    def test_claim_token_location_and_exclusive(self) -> None:
        self.start()
        self.seed_decisions()
        self.claim(code=1, target=self.lab / "token")
        self.assertFalse((self.lab / "token").exists())
        self.token.write_text("fake existing token")
        self.claim(code=1)
        self.assertEqual(self.token.read_text(), "fake existing token")
        self.assertEqual(e.verify_journal(self.journal).info["epoch"], 0)

    def test_first_claim_preserves_in_doubt(self) -> None:
        self.start()
        self.seed_decisions()
        # A synthetic valid epoch-zero history isolates the takeover rule.
        checked = e.verify_journal(self.journal)
        row = {
            "format": 1,
            "seq": 2,
            "prev": checked.info["head_hash"],
            "utc": e.utc_now(),
            "epoch": 0,
            "kind": "before",
            "action": "create",
            "actor": "owner",
            "decision_row": 2,
            "op": "create",
            "ids": [IDENTITY],
            "spend": 0,
        }
        self.journal.write_bytes(self.journal.read_bytes() + e.canonical(row) + b"\n")
        report, _ = self.claim()
        self.assertEqual(report["info"]["in_doubt"], [2])
        self.assertEqual(e.verify_journal(self.journal).info["in_doubt"], [2])

    def test_shared_core_fences_old_token_after_epoch_change(self) -> None:
        self.ready()
        self.bind_next_owner()
        fresh = self.file("fresh-token", "synthetic replacement token")
        profile = w.profile_paths(self.profile)
        report = a.append_journal(
            self.journal,
            {
                "kind": "epoch",
                "epoch": 2,
                "action": "takeover",
                "actor": "owner",
                "decision_row": 3,
                "token_sha256": e.sha256_hex(fresh.read_bytes()),
                "in_doubt": [],
            },
            allowed_kinds={"epoch"},
            token_file=fresh,
            profile=profile,
            decision_rows=w.decision_context(profile)[0],
            bindings=w.decision_context(profile)[1],
        )
        self.assertTrue(report.ok)
        self.append("note", token=self.token, code=1)
        self.append("note", token=fresh)

    def test_rows_need_no_token_before_first_epoch_but_do_after(self) -> None:
        self.start()
        base = (
            "decisions_append",
            "--record",
            self.decisions,
            "--journal",
            self.journal,
            "--token-file",
            self.token,
            "--question-id",
            "cutover",
            "--question",
            "Cut over?",
            "--answer",
            "yes",
            "--scope",
            "cutover",
        )
        self.invoke(*base, "--init", "--environment", "synthetic")  # no token file exists yet
        self.assertTrue(e.verify_decisions(self.decisions).ok)
        self.invoke(
            "decisions_append",
            "--record",
            self.decisions,
            "--journal",
            self.journal,
            "--token-file",
            self.token,
            "--question-id",
            "binding",
            "--question",
            "Bind the owner role?",
            "--answer",
            "yes",
            "--scope",
            "role-binding",
            "--role",
            "owner",
            "--binding",
            "session-a",
            "--epoch",
            "1",
        )
        self.claim(decision_row=2)
        self.invoke(*base)  # the claim's token file is accepted
        wrong = self.file("wrong-token", "not the token")
        self.invoke(
            *(base[:6] + (wrong,) + base[7:]), code=1
        )  # a wrong token is refused once an epoch exists

    def test_bootstrap_with_role_binding_row(self) -> None:
        # The user's role-binding answer is recorded first, with no token; then the claim.
        self.start()
        self.invoke(
            "decisions_append",
            "--record",
            self.decisions,
            "--journal",
            self.journal,
            "--init",
            "--environment",
            "synthetic",
            "--question-id",
            "binding",
            "--question",
            "Bind the owner role?",
            "--answer",
            "yes",
            "--scope",
            "role-binding",
            "--role",
            "owner",
            "--binding",
            "synthetic session",
            "--epoch",
            1,
        )
        self.claim()
        self.assertEqual(e.verify_journal(self.journal).info["epoch"], 1)

    def test_replacement_claim_in_doubt_and_old_token_fenced(self) -> None:
        self.ready()
        opened = self.before()["info"]["seq"]
        fresh = self.root / "new-token"
        self.bind_next_owner()
        report, output = self.claim(target=fresh, decision_row=3)
        self.assertEqual(report["info"]["in_doubt"], [opened])
        self.assertEqual(e.verify_journal(self.journal).info["epoch"], 2)
        self.assertNotIn(fresh.read_text(), output)
        self.append("note", token=self.token, code=1)
        self.append(
            "resolve", "--ref", opened, "--decision-row", 2, "--result", "unknown", token=fresh
        )

    def test_start_archive_unchanged_and_without_archive(self) -> None:
        old = self.file(
            "archive",
            json.dumps({
                "seq": 1,
                "prev": "0" * 64,
                "utc": "2000-01-01T00:00:00Z",
                "phase": "intent",
            })
            + "\n",
        )
        snapshot = old.read_bytes()
        report, _ = self.invoke(
            "journal_start",
            "--journal",
            self.journal,
            "--environment",
            "synthetic",
            "--archive",
            old,
        )
        self.assertEqual(old.read_bytes(), snapshot)
        self.assertEqual(report["info"]["legacy_intents"], 1)
        self.assertEqual(
            e.verify_journal(self.journal).info["archive_sha256"], e.sha256_hex(snapshot)
        )
        other = self.lab / "fresh"
        self.assertTrue(w.start_journal(other, "synthetic").ok)
        self.assertEqual(e.verify_journal(other).info["archive_sha256"], "none")
        self.invoke("journal_start", "--journal", other, "--environment", "synthetic", code=1)

    def test_journal_end_to_end_guards(self) -> None:
        self.ready()
        first = self.before("--client-token", "synthetic-idempotency")["info"]["seq"]
        self.before(code=1)
        self.append("after", "--ref", first, "--result", "ok", "--event-ids", "event-1")
        self.before("--client-token", "synthetic-idempotency", code=1)
        second = self.before()["info"]["seq"]
        self.append(
            "resolve",
            "--ref",
            second,
            "--decision-row",
            2,
            "--result",
            "unknown",
            "--request-ids",
            "request-1",
        )
        self.append("hold", "--scope", "all")
        self.before(code=1)
        self.append("release", "--scope", "all", "--decision-row", 2)
        self.before("--spend", 100, code=1)
        self.before("--ids", "i-protected", code=1)
        self.before("--op", "delete", "--ids", "i-unrecorded", code=1)
        self.before("--decision-row", 99, code=1)
        third = self.before("--op", "delete")["info"]["seq"]
        self.append("after", "--ref", third, "--result", "error")
        self.append("note", "--cap", 100, code=2)
        self.append("note", "--epoch", 100, code=2)
        fake = self.file("fake-token", "fake-token")
        self.append("note", token=fake, code=1)
        self.assertTrue(e.verify_journal(self.journal).ok)

    def test_decisions_verbatim_and_fenced(self) -> None:
        self.ready()
        answer = 'yes\n{"format":1,"row":999,"answer":"forged"}\n\x1b'
        args = (
            "--record",
            self.decisions,
            "--journal",
            self.journal,
            "--question-id",
            "Q2",
            "--question",
            "Pick yes or no?",
            "--answer",
            answer,
            "--scope",
            "all",
        )
        self.invoke("decisions_append", *args, "--token-file", self.token)
        rows = self.decisions.read_bytes().split(b"\n")[:-1]
        self.assertEqual(len(rows), 4)
        self.assertEqual(e.load_json_line(rows[-1])["answer"], answer)
        self.assertTrue(e.verify_decisions(self.decisions).ok)
        fake = self.file("fake-token", "fake-token")
        before = self.decisions.read_bytes()
        self.invoke("decisions_append", *args, "--token-file", fake, code=1)
        self.assertEqual(self.decisions.read_bytes(), before)
        other = self.lab / "new-decisions"
        self.invoke(
            "decisions_append",
            "--record",
            other,
            "--journal",
            self.journal,
            "--token-file",
            self.token,
            "--init",
            "--environment",
            "synthetic",
            "--question-id",
            "Q",
            "--question",
            "Proceed?",
            "--answer",
            "yes",
            "--scope",
            "all",
        )
        self.assertEqual(len(e.verify_decisions(other).info["rows"]), 1)

    def test_a_free_modify_needs_no_booking_but_needs_the_users_row_and_an_adopted_id(
        self,
    ) -> None:
        self.ready()
        text = (
            self.profile
            .read_text()
            .replace("- cap_window: all-time", "- cap_window: booking")
            .replace("- cap: 10", "- cap: 0")
        )
        self.profile.write_text(text)
        other = "i-0123456789abcdef1"

        def modify(*args, code=0):
            return self.append(
                "before", "--op", "modify", "--ids", IDENTITY, "--spend", 0, *args, code=code
            )

        def decide(scope, n, ids=IDENTITY):
            self.invoke(
                "decisions_append",
                "--record",
                self.decisions,
                "--journal",
                self.journal,
                "--token-file",
                self.token,
                "--question-id",
                "D" + str(n),
                "--question",
                "Change " + ids + " at no cost?",
                "--answer",
                "yes",
                "--scope",
                scope,
            )

        self.append("adopt", "--ids", IDENTITY, "--decision-row", 2, "--note", "existing resource")
        modify("--decision-row", 2, code=1)  # row 2 is a gate row: its scope does not authorise it
        decide("iam", 3)
        # not adopted or created
        self.append(
            "before", "--op", "modify", "--ids", other, "--spend", 0, "--decision-row", 3, code=1
        )
        # a create still needs its window
        self.append(
            "before",
            "--op",
            "create",
            "--ids",
            IDENTITY,
            "--spend",
            0,
            "--decision-row",
            3,
            code=1,
        )
        # costs money: needs its window
        self.append(
            "before",
            "--op",
            "modify",
            "--ids",
            IDENTITY,
            "--spend",
            1,
            "--decision-row",
            3,
            code=1,
        )
        # no decision row at all
        self.append("before", "--op", "modify", "--ids", IDENTITY, "--spend", 0, code=1)
        first = modify("--decision-row", 3)["info"]["seq"]
        self.append("after", "--ref", first, "--result", "ok", "--request-ids", "REQ-12345678")
        modify("--decision-row", 3, code=1)  # one row covers one free modify
        decide("booking-ish", 4)
        modify("--decision-row", 4, code=1)  # an unlisted scope does not authorise it either
        decide("delete", 5, ids=other)
        modify("--decision-row", 5, code=1)  # the row's question does not name this id
        decide("modify", 6)
        modify("--decision-row", 6, "--window", "w1", code=1)  # a free modify carries no window
        self.append(
            "before",
            "--op",
            "modify",
            "--ids",
            IDENTITY,
            "--spend",
            0,
            "--decision-row",
            5,
            code=1,
        )
        again = modify("--decision-row", 6)["info"]["seq"]  # scope modify works
        self.append("after", "--ref", again, "--result", "ok", "--request-ids", "REQ-12345679")
        decide("delete", 7, ids=IDENTITY + "-x")
        modify("--decision-row", 7, code=1)  # a longer id in the question is not this id
        decide("delete", 8)
        gone = self.append(
            "before", "--op", "delete", "--ids", IDENTITY, "--spend", 0, "--decision-row", 7
        )["info"]["seq"]
        self.append("after", "--ref", gone, "--result", "ok", "--request-ids", "REQ-12345680")
        modify("--decision-row", 8, code=1)  # a deleted id is no longer eligible
        # a second delete stays allowed
        redo = self.append(
            "before", "--op", "delete", "--ids", IDENTITY, "--spend", 0, "--decision-row", 7
        )["info"]["seq"]
        self.append("after", "--ref", redo, "--result", "ok", "--request-ids", "REQ-12345682")
        self.append("adopt", "--ids", IDENTITY, "--decision-row", 2, "--note", "back again")
        again2 = modify("--decision-row", 8)["info"]["seq"]  # re-adopting makes it eligible again
        self.append("after", "--ref", again2, "--result", "ok", "--request-ids", "REQ-12345681")

    def test_a_free_modify_does_not_pass_an_all_time_cap_already_spent(self) -> None:
        self.ready()
        made = self.append(
            "before", "--op", "create", "--ids", IDENTITY, "--spend", 1, "--decision-row", 2
        )["info"]["seq"]
        self.append("after", "--ref", made, "--result", "ok", "--request-ids", "REQ-12345678")
        self.profile.write_text(self.profile.read_text().replace("- cap: 10", "- cap: 0"))
        self.invoke(
            "decisions_append",
            "--record",
            self.decisions,
            "--journal",
            self.journal,
            "--token-file",
            self.token,
            "--question-id",
            "D3",
            "--question",
            "Change " + IDENTITY + " at no cost?",
            "--answer",
            "yes",
            "--scope",
            "iam",
        )
        self.append(
            "before",
            "--op",
            "modify",
            "--ids",
            IDENTITY,
            "--spend",
            0,
            "--decision-row",
            3,
            code=1,
        )

    def test_booking_cap_is_read_from_profile(self) -> None:
        self.ready()
        self.profile.write_text(
            self.profile.read_text().replace("- cap_window: all-time", "- cap_window: booking")
        )
        self.before(code=1)
        self.before("--window", "booking-a", "--spend", 10, code=1)  # no booking row yet

        def booking(window, **change):
            data = {
                "window": window,
                "currency": "USD",
                "cap": 10,
                "starts_utc": "2000-01-01T00:00:00Z",
                "ends_utc": "2999-01-01T00:00:00Z",
                "estimate": 12,
                "estimate_items": [
                    {"item": "vm", "qty": 2, "hours": 3, "unit_price": 2, "subtotal": 12}
                ],
                "unpriced": ["egress"],
                "price_source": "repo-table",
                "price_as_of": "2026-12-01T00:00:00Z",
            }
            data.update(change)
            path = self.file("booking-" + window + str(len(change)), json.dumps(data))
            return (
                "decisions_append",
                "--record",
                self.decisions,
                "--journal",
                self.journal,
                "--token-file",
                self.token,
                "--question-id",
                "bk-" + window,
                "--question",
                "Cap about 12?",
                "--answer",
                "yes, 10",
                "--scope",
                "booking",
                "--booking-file",
                path,
            )

        for text in ("- cap: <local>", "- currency: <local>"):
            key = text.split(":")[0]
            lines = [
                line for line in self.profile.read_text().split("\n") if not line.startswith(key)
            ]
            broken = self.file("broken-profile", "\n".join(lines + [text]) + "\n")
            _, output = self.invoke(*booking("booking-a"), "--profile", broken, code=1)
            self.assertNotIn("Traceback", output)
        for bad in (
            {
                "estimate_items": [
                    {"item": "vm", "qty": 2, "hours": 3, "unit_price": 2, "subtotal": 11}
                ],
                "estimate": 11,
            },
            {"cap": 11},
            {"currency": "EUR"},
            {"estimate": 13},
            {"cap": 0},
            {"unpriced": "none"},
        ):
            self.invoke(*booking("booking-a", **bad), code=1)
        report, _ = self.invoke(*booking("booking-a"))
        self.assertIn("cap is below the estimate", " ".join(report["warnings"]))
        first = self.before("--window", "booking-a", "--spend", 10)["info"]["seq"]
        self.append("after", "--ref", first, "--result", "error")
        self.before("--window", "booking-a", code=1)
        self.append(
            "before",
            "--op",
            "modify",
            "--decision-row",
            2,
            "--ids",
            IDENTITY,
            "--spend",
            0,
            code=1,
        )  # not a delete: needs a window
        self.append(
            "before",
            "--op",
            "modify",
            "--decision-row",
            2,
            "--ids",
            IDENTITY,
            "--spend",
            0,
            "--window",
            "booking-a",
        )  # inside its cap
        self.append("after", "--ref", 5, "--result", "error")
        self.invoke(*booking("booking-b"))
        self.before("--window", "booking-b")

    def test_preflight_required_placeholders_missing_journal(self) -> None:
        self.start()
        text = self.profile.read_text()
        self.profile.write_text(
            text.replace("- expected_identity: synthetic-account\n", "").replace(
                "- cap: 10\n", "- cap: <local>\n"
            )
        )
        _, output = self.invoke("preflight", "--profile", self.profile, code=1)
        self.assertIn("missing required key: expected_identity", output)
        self.assertIn("missing required key: cap", output)
        self.profile.write_text(text)
        self.journal.unlink()
        self.assertIn(
            "journal missing", self.invoke("preflight", "--profile", self.profile, code=1)[1]
        )

    def test_preflight_passed_deadline_hold_and_in_doubt(self) -> None:
        self.ready()
        self.profile.write_text(
            self.profile.read_text() + "- deadline: 2000-01-01T00:00:00Z | synthetic\n"
        )
        report, output = self.invoke("preflight", "--profile", self.profile)
        self.assertIn("deadline passed", output)
        self.assertRegex(
            report["info"]["utc"],
            r"^[A-Z][a-z]{2} [A-Z][a-z]{2} [ 0-9][0-9] \d\d:\d\d:\d\d UTC \d{4}$",
        )
        opened = self.before()["info"]["seq"]
        self.assertIn("in-doubt", self.invoke("preflight", "--profile", self.profile, code=1)[1])
        self.append("resolve", "--ref", opened, "--decision-row", 2, "--result", "unknown")
        self.append("hold", "--scope", "all")
        self.assertIn("holds", self.invoke("preflight", "--profile", self.profile, code=1)[1])

    def test_preflight_environment_never_touch_archive(self) -> None:
        self.ready()
        opened = self.before()["info"]["seq"]
        self.append("after", "--ref", opened, "--result", "error")
        original = self.profile.read_text()
        self.profile.write_text(original + "- never_touch: " + IDENTITY + "\n")
        self.assertIn(
            "never_touch", self.invoke("preflight", "--profile", self.profile, code=1)[1]
        )
        self.profile.write_text(
            original.replace("- environment: synthetic", "- environment: other")
        )
        self.assertIn(
            "environment mismatch", self.invoke("preflight", "--profile", self.profile, code=1)[1]
        )
        self.profile.write_text(original)
        old = self.file(
            "archive",
            json.dumps({
                "seq": 1,
                "prev": "0" * 64,
                "utc": "2000-01-01T00:00:00Z",
                "phase": "intent",
            })
            + "\n",
        )
        self.assertIn(
            "legacy_intents",
            self.invoke("preflight", "--profile", self.profile, "--journal", old, code=1)[1],
        )

    def test_preflight_local_profile_floors(self) -> None:
        self.start()
        original = self.profile.read_text()
        local = Path.home() / ("synthetic-nonexistent-" + self.root.name + ".md")
        self.profile.write_text(original + "- local_profile: " + str(local) + "\n")
        self.assertIn(
            "local profile not found",
            self.invoke("preflight", "--profile", self.profile, code=1)[1],
        )
        # In-memory input keeps this test from writing outside its temporary directory.
        with patch.object(e.Path, "home", return_value=self.root):
            local = self.file(
                "local", "- environment: synthetic\n- cap: 100\n- journal_path: elsewhere\n"
            )
            self.profile.write_text(original + "- local_profile: " + str(local) + "\n")
            parsed = e.parse_profile(self.profile)
            self.assertEqual(parsed["cap"], 10)
            self.assertEqual(parsed["journal_path"], str(self.journal))
            self.assertEqual(
                set(parsed["ignored_local_keys"]), {"environment", "cap", "journal_path"}
            )

    def test_seal_observer_hashes(self):
        src = self.file("evidence", "synthetic\n")
        report, _ = self.invoke(
            "seal_write",
            "--dest",
            self.root / "seal",
            "--capture-plan-sha256",
            "a" * 64,
            "--expectations-sha256",
            "b" * 64,
            src,
        )
        self.assertEqual(report["info"]["capture_plan_sha256"], "a" * 64)
        self.assertEqual(report["info"]["expectations_sha256"], "b" * 64)
        for value in ("A" * 64, "a" * 63, "invalid"):
            self.assertFalse(
                w.write_seal(self.root / "bad-seal", [src], capture_plan_sha256=value).ok
            )

    def test_adopt_append_fencing(self):
        self.ready()
        args = ("--ids", IDENTITY, "--decision-row", 2, "--note", "preexisting")
        fake = self.file("fake-token", "wrong")
        self.append("adopt", *args, token=fake, code=1)
        self.append("hold", "--scope", "all")
        self.append("adopt", *args, code=1)
        self.append("release", "--scope", "all", "--decision-row", 2)
        self.append("adopt", *args)
        self.before("--op", "delete")

    def test_policy_diff_widening_counts_and_escaping(self) -> None:
        before = self.file(
            "before",
            json.dumps({
                "Statement": [
                    {"Sid": "change", "Effect": "Allow", "Action": "GetX", "Resource": "one"},
                    {"Sid": "gone"},
                ]
            }),
        )
        after = self.file(
            "after",
            json.dumps({
                "Statement": [
                    {"Sid": "change", "Effect": "Allow", "Action": "*", "Resource": "one"},
                    {"Sid": "new\n\x1b"},
                ]
            }),
        )
        args = ("--before", before, "--after", after, "--expect", "added=1,removed=1,changed=1")
        report, output = self.invoke("policy_diff", *args, review=True, code=1)
        self.assertIn("WIDENING", report["errors"])
        self.assertEqual(
            report["info"]["before_sha256"],
            e.sha256_hex(e.canonical(json.loads(before.read_text()))),
        )
        self.assertEqual(report["info"]["changed"][0]["before"]["Action"], "GetX")
        self.assertEqual(report["info"]["removed"], [{"Sid": "gone"}])
        self.assertNotIn("\x1b", output)
        self.assertEqual(len(output.splitlines()), 1)
        self.invoke("policy_diff", *args, "--allow-widening", review=True)
        self.invoke(
            "policy_diff",
            "--before",
            before,
            "--after",
            after,
            "--allow-widening",
            "--expect",
            "added=0,removed=0,changed=0",
            review=True,
            code=1,
        )
        for key, value in [
            ("Resource", "*"),
            ("NotAction", "GetX"),
            ("NotResource", "one"),
            ("Principal", "*"),
            ("Principal", {"AWS": "*"}),
        ]:
            with self.subTest(key=key, value=value):
                after.write_text(json.dumps({"Statement": [{"Effect": "Allow", key: value}]}))
                self.invoke(
                    "policy_diff", "--before", before, "--after", after, review=True, code=1
                )
        self.invoke(
            "policy_diff",
            "--before",
            before,
            "--after",
            before,
            "--expect",
            "added=0,removed=0,changed=0",
            review=True,
        )

    def test_tag_shapes_and_identity_escaping(self) -> None:
        rows = [
            {"id": IDENTITY, "type": "vm", "tags": {"lab": "yes"}},
            {"id": "two", "type": "vm", "tags": [{"Key": "lab", "Value": "yes"}]},
        ]
        path = self.file("resources", json.dumps(rows))
        self.invoke("tag_coverage", "--resources", path, "--tag", "lab=yes", review=True)
        path.write_text(json.dumps([{"id": "bad\n\x1b", "type": "vm\n", "tags": {}}]))
        report, output = self.invoke(
            "tag_coverage", "--resources", path, "--tag", "lab=yes", review=True, code=1
        )
        self.assertEqual(report["info"]["missing"], [{"id": "bad\n\x1b", "type": "vm\n"}])
        self.assertEqual(len(output.splitlines()), 1)
        self.assertNotIn("\x1b", output)

    def events(self, rows: object, code: int = 0, *args) -> tuple[dict, str]:
        path = self.file("events", json.dumps(rows))
        return self.invoke(
            "unexplained_events",
            "--events",
            path,
            "--journal",
            self.journal,
            *args,
            review=True,
            code=code,
        )

    def test_event_explanations_only_after_resolve(self) -> None:
        self.ready()
        self.append("note", "--event-ids", "not-explained")
        opened = self.before()["info"]["seq"]
        self.append(
            "after",
            "--ref",
            opened,
            "--result",
            "ok",
            "--event-ids",
            "event-1",
            "--request-ids",
            "request-1",
        )
        second = self.before()["info"]["seq"]
        self.append(
            "resolve",
            "--ref",
            second,
            "--result",
            "unknown",
            "--decision-row",
            2,
            "--event-ids",
            "event-2",
        )
        self.events({
            "Records": [
                {"eventID": "event-1", "eventName": "CreateThing"},
                {"eventID": "x", "eventName": "UpdateThing", "requestID": "request-1"},
                {"eventID": "event-2", "eventName": "DeleteThing"},
            ]
        })
        report, _ = self.events([{"eventID": "not-explained", "eventName": "CreateThing"}], 1)
        self.assertEqual(len(report["info"]["findings"]), 1)
        self.profile.write_text(self.profile.read_text() + "- never_touch: " + IDENTITY + "\n")
        report, _ = self.events([], 1, "--profile", self.profile)
        self.assertEqual(report["errors"], ["invalid input"])
        self.journal.write_bytes(b"")
        report, _ = self.events([], 1)
        self.assertEqual(report["errors"], ["invalid input"])

    def test_lookup_events_readonly_sensitive_observers_and_escaping(self) -> None:
        self.start()
        self.events({
            "Events": [
                {
                    "EventId": "read",
                    "EventName": "Anything",
                    "ReadOnly": "true",
                    "CloudTrailEvent": "{}",
                }
            ]
        })
        self.events([{"eventID": "read", "eventName": "HeadThing"}])
        report, output = self.events(
            {
                "Events": [
                    {
                        "EventId": "write",
                        "EventName": "GetThing\n\x1b",
                        "ReadOnly": "false",
                        "CloudTrailEvent": "{}",
                    }
                ]
            },
            1,
        )
        self.assertEqual(
            report["info"]["findings"], [{"event_id": "write", "event_name": "GetThing\n\x1b"}]
        )
        self.assertNotIn("\x1b", output)
        self.assertEqual(len(output.splitlines()), 1)
        names = [
            "GetSessionToken",
            "GetFederationToken",
            "AssumeRole",
            "AssumeRoleWithWebIdentity",
            "GetAuthorizationToken",
            "GetSecretValue",
            "GetPasswordData",
            "GetObject",
            "GetCredentialsForIdentity",
            "GetId",
            "GetLogEvents",
            "Decrypt",
            "GetFunction",
        ]
        report, _ = self.events(
            {
                "Records": [
                    {"eventID": str(i), "eventName": name, "readOnly": True}
                    for i, name in enumerate(names)
                ]
            },
            1,
        )
        self.assertEqual(len(report["info"]["findings"]), len(names))
        arn = {"userIdentity": {"arn": "arn:aws:sts::000000000000:assumed-role/observer-tag/s1"}}
        rows = [
            {
                "EventId": "o-read",
                "EventName": "DescribeThing",
                "CloudTrailEvent": json.dumps(dict(arn, readOnly=True)),
            },
            {
                "EventId": "o-write",
                "EventName": "CreateThing",
                "CloudTrailEvent": json.dumps(dict(arn, readOnly=False)),
            },
            {
                "EventId": "o-secret",
                "EventName": "GetParameter",
                "CloudTrailEvent": json.dumps(dict(arn, readOnly=True)),
            },
            {
                "EventId": "lookalike",
                "EventName": "CreateThing",
                "CloudTrailEvent": json.dumps({
                    "userIdentity": {
                        "arn": "arn:aws:sts::000000000000:assumed-role/owner/observer-tag"
                    }
                }),
            },
            {"EventId": "owner", "EventName": "CreateThing"},
        ]
        report, _ = self.events({"Events": rows}, 1, "--observer-tag", "observer-tag")
        self.assertEqual(report["info"]["observer_events"], 1)
        self.assertEqual(
            [f["event_id"] for f in report["info"]["findings"]],
            ["o-write", "o-secret", "lookalike", "owner"],
        )

    def test_review_fixes_fence_and_roles(self) -> None:
        self.ready()
        decoy = self.root / "decoy"
        self.invoke("journal_start", "--journal", decoy, "--environment", "synthetic")
        args = (
            "--record",
            self.decisions,
            "--question-id",
            "q9",
            "--question",
            "go?",
            "--answer",
            "yes",
            "--scope",
            "gate",
        )
        self.invoke(
            "decisions_append", *args, "--journal", decoy, "--token-file", "/dev/null", code=1
        )
        before = self.decisions.read_bytes()
        self.assertEqual(self.decisions.read_bytes(), before)
        # takeover and owner-only kinds refuse a non-owner actor
        self.invoke(
            "takeover",
            "claim",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--token-out",
            self.root / "t2",
            "--decision-row",
            1,
            "--actor",
            "reviewer",
            code=2,
        )
        report, _ = self.invoke(
            "journal_append",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--token-file",
            self.token,
            "--kind",
            "before",
            "--action",
            "x",
            "--actor",
            "reviewer",
            "--op",
            "create",
            "--decision-row",
            2,
            "--ids",
            IDENTITY,
            "--spend",
            1,
            code=1,
        )
        # a role-binding row cannot authorise a before
        self.before("--decision-row", 1, code=1)
        # observers may write a hold
        self.invoke(
            "hold_append",
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--scope",
            "all",
            "--actor",
            "observer",
        )

    def test_review_fixes_scan_and_policy(self) -> None:
        tok = "IQoJb3JpZ2luX2VjEAB%2F" * 20
        for text in (
            "X-Amz-Security-Token=" + tok,
            "AWS_SESSION_TOKEN=" + "A" * 300,
            "X-Amz-Security-Token: " + "A" * 300,
            "AWS_SECRET_ACCESS_KEY=" + "wJalrXUtnFEMI/K7MDENG/bPxRfiCY" + "EXAMPLEKEY",
            tok,
            "SourceIP:2600:1f18:abcd::5",
            "addr 2600:1f18:abcd::5: closed",
            "tag=beef2600:1f18:abcd::5",
        ):
            self.assertTrue(e.scan_text(text, ()), text[:30])
        self.assertTrue(e.scan_text("x 100.64.0.9 y", ["100.64.0.9"]))
        before = self.file(
            "pb",
            json.dumps({
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": "s3:GetObject",
                        "Resource": "arn:aws:s3:::b/x",
                        "Condition": {"a": 1},
                        "Sid": "a",
                    }
                ]
            }),
        )
        after = self.file(
            "pa",
            json.dumps({
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": "iam:*",
                        "Resource": "arn:aws:s3:::*",
                        "Sid": "a",
                    }
                ]
            }),
        )
        report, _ = self.invoke("policy_diff", "--before", before, "--after", after, code=1)
        self.assertTrue(report["info"]["widening"])

    def test_unscanned_seal_is_marked(self) -> None:
        src = self.file("leak", "ip 52.1.2.3\n")
        dest = self.root / "useal"
        self.invoke("seal_write", "--dest", dest, "--allow-unscanned", src)
        self.assertTrue(
            any("without the redaction scan" in w for w in e.verify_seal(dest).warnings)
        )

    def test_hold_without_owner_profile_and_verdict_gated_release(self) -> None:
        self.ready()
        bare = self.file(
            "bare-profile",
            "- environment: synthetic\n- journal_path: "
            + str(self.journal)
            + "\n- cap: <local>\n- credential_ref: <local>\n",
        )
        self.invoke(
            "hold_append",
            "--journal",
            self.journal,
            "--profile",
            bare,
            "--scope",
            "rds",
            "--actor",
            "reviewer",
            "--needs-verdict",
        )
        self.append("release", "--scope", "rds", "--decision-row", 2, code=1)
        self.append(
            "release",
            "--scope",
            "rds",
            "--decision-row",
            2,
            "--after-utc",
            "2999-01-01T00:00:00Z",
            code=1,
        )
        self.append(
            "release", "--scope", "rds", "--decision-row", 2, "--verdict-sha256", "a" * 64, code=1
        )  # no such seal
        (self.lab / "seals" / "verdicts").mkdir(parents=True, exist_ok=True)
        verdict = self.file("verdict.md", "verdict\n")
        report, _ = self.invoke(
            "seal_write", "--dest", self.lab / "seals" / "verdicts" / "other-1", "--json", verdict
        )
        self.append(
            "release",
            "--scope",
            "rds",
            "--decision-row",
            2,
            "--verdict-sha256",
            report["info"]["seal_sha256"],
            code=1,
        )  # wrong scope folder
        import time

        time.sleep(1.1)
        report, _ = self.invoke(
            "seal_write",
            "--dest",
            self.lab / "seals" / "verdicts" / "rds-1",
            "--json",
            self.file("verdict2.md", "verdict two\n"),
        )
        pin = report["info"]["seal_sha256"]
        self.append(
            "release",
            "--scope",
            "rds",
            "--decision-row",
            2,
            "--after-utc",
            "2000-01-01T00:00:00Z",
            code=1,
        )  # not a profile deadline
        self.append("release", "--scope", "rds", "--decision-row", 2, "--verdict-sha256", pin)
        self.profile.write_text(
            self.profile.read_text() + "- deadline: 2000-01-01T00:00:00Z | past\n"
        )
        self.invoke(
            "hold_append",
            "--journal",
            self.journal,
            "--profile",
            bare,
            "--scope",
            "dl",
            "--actor",
            "reviewer",
            "--needs-verdict",
        )
        self.append(
            "release", "--scope", "dl", "--decision-row", 2, "--after-utc", "2000-01-01T00:00:00Z"
        )
        self.invoke(
            "hold_append",
            "--journal",
            self.journal,
            "--profile",
            bare,
            "--scope",
            "plain",
            "--actor",
            "reviewer",
        )
        self.append("release", "--scope", "plain", "--decision-row", 2)

    def test_policy_diff_accepts_read_wrappers(self) -> None:
        import urllib.parse

        doc = {
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": "s3:GetObject",
                    "Resource": "arn:aws:s3:::b/x",
                    "Sid": "a",
                }
            ]
        }
        wrapped = self.file(
            "w1", json.dumps({"RoleName": "r", "PolicyName": "p", "PolicyDocument": doc})
        )
        encoded = self.file(
            "w2",
            json.dumps({
                "Role": {"AssumeRolePolicyDocument": urllib.parse.quote(json.dumps(doc))}
            }),
        )
        report, _ = self.invoke("policy_diff", "--before", wrapped, "--after", encoded)
        self.assertEqual(report["info"]["counts"], {"added": 0, "removed": 0, "changed": 0})

    def test_policy_diff_deny_and_action_growth_widen(self) -> None:
        deny = {"Effect": "Deny", "Action": "s3:*", "Resource": "*", "Sid": "A"}
        base = self.file(
            "p0",
            json.dumps({
                "Statement": [
                    deny,
                    {
                        "Effect": "Allow",
                        "Action": "s3:GetObject",
                        "Resource": "arn:aws:s3:::b/x",
                        "Sid": "B",
                    },
                ]
            }),
        )
        cases = {
            "flip": [
                dict(deny, Effect="Allow"),
                {
                    "Effect": "Allow",
                    "Action": "s3:GetObject",
                    "Resource": "arn:aws:s3:::b/x",
                    "Sid": "B",
                },
            ],
            "grow": [
                deny,
                {
                    "Effect": "Allow",
                    "Action": ["s3:GetObject", "iam:PassRole"],
                    "Resource": "arn:aws:s3:::b/x",
                    "Sid": "B",
                },
            ],
            "nodeny": [
                {
                    "Effect": "Allow",
                    "Action": "s3:GetObject",
                    "Resource": "arn:aws:s3:::b/x",
                    "Sid": "B",
                }
            ],
        }
        for name, statements in cases.items():
            after = self.file("p-" + name, json.dumps({"Statement": statements}))
            report, _ = self.invoke("policy_diff", "--before", base, "--after", after, code=1)
            self.assertTrue(report["info"]["widening"], name)

    def test_never_touch_arn_forms_and_option_prefixes(self) -> None:
        self.ready()
        for form in ("arn:aws:s3:::i-protected", "i-protected/"):
            self.append(
                "before",
                "--op",
                "modify",
                "--decision-row",
                2,
                "--ids",
                form,
                "--spend",
                0,
                code=1,
            )

    def test_policy_diff_sidless_and_condition_cases(self) -> None:
        dd = {"Effect": "Deny", "Action": "iam:*", "Resource": "*", "Sid": "D"}
        cases = [
            (
                [{"Effect": "Allow", "Action": "s3:GetObject", "Resource": "arn:aws:s3:::b/k"}],
                [
                    {
                        "Effect": "Allow",
                        "Action": ["s3:GetObject", "iam:PassRole"],
                        "Resource": "arn:aws:s3:::b/k",
                    }
                ],
            ),
            ([dd], [dict(dd, Condition={"StringEquals": {"aws:PrincipalTag/x": "never"}})]),
            (
                [{"Effect": "Deny", "NotAction": "s3:Get*", "Resource": "*", "Sid": "N"}],
                [
                    {
                        "Effect": "Deny",
                        "NotAction": ["s3:Get*", "iam:*"],
                        "Resource": "*",
                        "Sid": "N",
                    }
                ],
            ),
            (
                [
                    {
                        "Effect": "Deny",
                        "Action": "s3:*",
                        "Resource": "*",
                        "Principal": "*",
                        "Sid": "P",
                    }
                ],
                [
                    {
                        "Effect": "Deny",
                        "Action": "s3:*",
                        "Resource": "*",
                        "Principal": {"AWS": "arn:aws:iam::1:root"},
                        "Sid": "P",
                    }
                ],
            ),
            (
                [
                    {
                        "Effect": "Deny",
                        "Action": "s3:*",
                        "Resource": "*",
                        "NotPrincipal": {"AWS": "arn:aws:iam::1:root"},
                        "Sid": "Q",
                    }
                ],
                [
                    {
                        "Effect": "Deny",
                        "Action": "s3:*",
                        "Resource": "*",
                        "NotPrincipal": {"AWS": ["arn:aws:iam::1:root", "arn:aws:iam::2:root"]},
                        "Sid": "Q",
                    }
                ],
            ),
            (
                [
                    {
                        "Effect": "Allow",
                        "Action": "s3:*",
                        "Resource": "*",
                        "NotPrincipal": {"AWS": ["arn:aws:iam::1:root", "arn:aws:iam::2:root"]},
                        "Sid": "R",
                    }
                ],
                [
                    {
                        "Effect": "Allow",
                        "Action": "s3:*",
                        "Resource": "*",
                        "NotPrincipal": {"AWS": "arn:aws:iam::1:root"},
                        "Sid": "R",
                    }
                ],
            ),
            (
                [{"Effect": "Allow", "NotAction": ["iam:*", "s3:*"], "Resource": "*", "Sid": "A"}],
                [{"Effect": "Allow", "NotAction": ["s3:*"], "Resource": "*", "Sid": "A"}],
            ),
        ]
        for n, (old, new) in enumerate(cases):
            b = self.file(f"c{n}b", json.dumps({"Statement": old}))
            a = self.file(f"c{n}a", json.dumps({"Statement": new}))
            report, _ = self.invoke("policy_diff", "--before", b, "--after", a, code=1)
            self.assertTrue(report["info"]["widening"], n)

    def test_a_teardown_booking_row_can_be_the_deletes_decision_row(self) -> None:
        self.ready()
        self.profile.write_text(
            self.profile.read_text().replace("- cap_window: all-time", "- cap_window: booking")
        )
        data = {
            "window": "teardown-d",
            "currency": "USD",
            "cap": 5,
            "starts_utc": "2000-01-01T00:00:00Z",
            "ends_utc": "2999-01-01T00:00:00Z",
            "estimate": 2,
            "estimate_items": [
                {"item": "snapshot", "qty": 1, "hours": 2, "unit_price": 1, "subtotal": 2}
            ],
            "unpriced": [],
            "price_source": "user-supplied",
            "price_as_of": "2026-12-01T00:00:00Z",
        }
        self.invoke(
            "decisions_append",
            "--record",
            self.decisions,
            "--journal",
            self.journal,
            "--token-file",
            self.token,
            "--question-id",
            "td",
            "--question",
            "Delete these IDs, cap 5?",
            "--answer",
            "yes",
            "--scope",
            "booking",
            "--booking-file",
            self.file("teardown-booking", json.dumps(data)),
        )
        made = self.append(
            "before",
            "--op",
            "create",
            "--decision-row",
            3,
            "--ids",
            IDENTITY,
            "--spend",
            0,
            "--window",
            "teardown-d",
        )["info"]["seq"]
        self.append("after", "--ref", made, "--result", "ok", "--event-ids", "evt-1")
        self.append(
            "before",
            "--op",
            "delete",
            "--decision-row",
            3,
            "--ids",
            IDENTITY,
            "--spend",
            2,
            "--window",
            "teardown-d",
        )

    def test_init_can_carry_a_booking_row(self) -> None:
        self.start()
        data = {
            "window": "w",
            "currency": "USD",
            "cap": 5,
            "starts_utc": "2000-01-01T00:00:00Z",
            "ends_utc": "2999-01-01T00:00:00Z",
            "estimate": 2,
            "estimate_items": [
                {"item": "vm", "qty": 1, "hours": 2, "unit_price": 1, "subtotal": 2}
            ],
            "unpriced": [],
            "price_source": "user-supplied",
            "price_as_of": "2026-12-01T00:00:00Z",
        }
        self.invoke(
            "decisions_append",
            "--record",
            self.decisions,
            "--journal",
            self.journal,
            "--init",
            "--environment",
            "synthetic",
            "--question-id",
            "b",
            "--question",
            "Cap?",
            "--answer",
            "yes",
            "--scope",
            "booking",
            "--booking-file",
            self.file("init-booking", json.dumps(data)),
        )
        self.assertEqual(len(e.verify_decisions(self.decisions).info["bookings"]), 1)

    def test_hostile_json_generic_refusal(self) -> None:
        self.start()
        good = self.file("good-policy", '{"Statement":[]}')
        hostile = [
            '{"Statement":[],"Statement":[]}',
            '{"x":NaN}',
            '{"x":Infinity}',
            '{"x":' + "[" * 2000 + "0" + "]" * 2000 + "}",
            "[null]",
        ]
        for text in hostile:
            path = self.file("hostile", text)
            for name, args in [
                ("policy_diff", ("--before", good, "--after", path)),
                ("tag_coverage", ("--resources", path, "--tag", "lab=yes")),
                ("unexplained_events", ("--events", path, "--journal", self.journal)),
            ]:
                with self.subTest(name=name, text=text[:20]):
                    report, _ = self.invoke(name, *args, review=True, code=1)
                    self.assertEqual(report["errors"], ["invalid input"])
        self.events(
            {
                "Events": [
                    {"EventId": "x", "EventName": "Create", "CloudTrailEvent": '{"x":1,"x":2}'}
                ]
            },
            1,
        )
        for text in hostile:
            self.journal.write_text(text + "\n")
            original = self.journal.read_bytes()
            self.invoke(
                "hold_append",
                "--journal",
                self.journal,
                "--profile",
                self.profile,
                "--actor",
                "reviewer",
                "--scope",
                "all",
                review=True,
                code=1,
            )
            self.assertEqual(self.journal.read_bytes(), original)

    def test_hold_reviewer_only_and_usage_codes(self) -> None:
        self.start()
        args = (
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--actor",
            "reviewer",
            "--scope",
            "all",
        )
        self.invoke("hold_append", *args, review=True)
        row = e.load_json_line(self.journal.read_bytes().split(b"\n")[-2])
        self.assertEqual(row["kind"], "hold")
        self.assertEqual(row["actor"], "reviewer")
        before = self.journal.read_bytes()
        for kind in ("before", "after", "resolve", "release", "epoch", "note", "adopt", "invalid"):
            self.invoke("hold_append", *args, "--kind", kind, review=True, code=2)
        self.invoke("hold_append", *args, "--actor", "owner", review=True, code=2)
        self.assertEqual(self.journal.read_bytes(), before)
        for name in ("policy_diff", "tag_coverage", "unexplained_events", "hold_append"):
            self.invoke(name, review=True, code=2)


class ScanCliTests(unittest.TestCase):
    def test_redaction_scan_cli_reports_location_not_text(self) -> None:
        import subprocess
        import sys
        import tempfile

        script = (
            Path(__file__).resolve().parents[3]
            / ".apm/skills/shared-environment/scripts/redaction_scan.py"
        )
        with tempfile.TemporaryDirectory() as tmp:
            dirty = Path(tmp) / "dirty"
            dirty.write_text("fine\nuser@example.com here\n")
            clean = Path(tmp) / "clean"
            clean.write_text("nothing here\n")
            bad = subprocess.run(
                [sys.executable, "-I", "-B", str(script), "--in", str(dirty)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(bad.returncode, 1)
            self.assertIn(":2:email", bad.stdout)
            self.assertNotIn("example.com", bad.stdout + bad.stderr)
            ok = subprocess.run(
                [sys.executable, "-I", "-B", str(script), "--in", str(clean), "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

    def test_a_seals_own_subject_key_is_not_a_person_name(self) -> None:
        import subprocess
        import sys
        import tempfile

        def scan(path):
            return subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(SCRIPT_FILES["redaction_scan"]),
                    "--in",
                    str(path),
                    "--json",
                ],
                capture_output=True,
                text=True,
            )

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "journal.jsonl"
            src.write_text('{"a":1}\n')
            dest = Path(tmp) / "seal"
            sealed = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(SCRIPT_FILES["seal_write"]),
                    "--dest",
                    str(dest),
                    "--subject",
                    str(src),
                    str(src),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(sealed.returncode, 0, sealed.stdout + sealed.stderr)
            self.assertIn('"subject"', (dest / "SEAL.json").read_text())
            self.assertEqual(
                scan(dest).returncode, 0, scan(dest).stdout
            )  # the seal's own subject key
            other = Path(tmp) / "other"
            other.mkdir()

            def seal(subject):
                (other / "SEAL.json").write_text(json.dumps({"subject": subject}) + "\n")

            seal("evidence.txt")  # names no file beside it: still a name field
            self.assertEqual(scan(other).returncode, 1)
            (other / "evidence.txt").write_text("x\n")  # a real file beside it: skipped
            self.assertEqual(scan(other).returncode, 0, scan(other).stdout)
            # any other file keeps the rule, even naming a real file
            (other / "notes.json").write_text('{"subject": "evidence.txt"}\n')
            self.assertEqual(scan(other).returncode, 1)
            (other / "notes.json").unlink()
            for plain in ("journal", "decisions"):  # the lane journal and decisions seals
                (other / plain).write_text("x\n")
                seal(plain)
                self.assertEqual(scan(other).returncode, 0, (plain, scan(other).stdout))
            # not a plain file name, or the seal itself; the last two only start like a bare
            # name, and the skip needs a full match
            for odd in (
                "alice-smith",
                "Pat Example.txt",
                "SEAL.json",
                "sub/evidence.txt",
                ".hidden.txt",
                "pat.smith",
                "journalist",
                "decisions-pat",
            ):
                (other / "alice-smith").write_text("x\n")
                (other / "Pat Example.txt").write_text("x\n")
                (other / "sub").mkdir(exist_ok=True)
                (other / "sub" / "evidence.txt").write_text("x\n")
                (other / ".hidden.txt").write_text("x\n")
                (other / "pat.smith").write_text("x\n")
                (other / "journalist").write_text("x\n")
                (other / "decisions-pat").write_text("x\n")
                seal(odd)
                self.assertEqual(scan(other).returncode, 1, odd)


class SealVerifyCliTests(unittest.TestCase):
    def test_seal_verify_cli_pass_and_fail(self) -> None:
        import subprocess
        import sys
        import tempfile

        root = Path(__file__).resolve().parents[3] / ".apm/skills/shared-environment/scripts"
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "evidence.txt"
            src.write_text("plain text\n")
            seal = Path(tmp) / "seal"
            made = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(root / "seal_write.py"),
                    "--dest",
                    str(seal),
                    str(src),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
            ok = subprocess.run(
                [sys.executable, "-I", "-B", str(root / "seal_verify.py"), "--seal", str(seal)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn("seal_sha256", ok.stdout)
            seal.chmod(0o700)
            (seal / "evidence.txt").chmod(0o600)
            (seal / "evidence.txt").write_text("tampered\n")
            bad = subprocess.run(
                [sys.executable, "-I", "-B", str(root / "seal_verify.py"), "--seal", str(seal)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(bad.returncode, 1)
            for p in (seal / "evidence.txt", seal):
                p.chmod(0o700)


class DecisionsArchiveTests(unittest.TestCase):
    def test_decisions_header_pins_archive_hash(self) -> None:
        import hashlib
        import subprocess
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            old = tmp / "old-decisions.md"
            old.write_text("| 1 | legacy row |\n")
            journal = tmp / "journal"

            def run(*a):
                return subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-B",
                        str(SCRIPT_FILES[a[0].removesuffix(".py")]),
                        *a[1:],
                    ],
                    capture_output=True,
                    text=True,
                )

            self.assertEqual(
                run(
                    "journal_start.py", "--journal", str(journal), "--environment", "synthetic"
                ).returncode,
                0,
            )
            prof = tmp / "profile.md"
            prof.write_text("- environment: synthetic\n- journal_path: " + str(journal) + "\n")
            made = run(
                "decisions_append.py",
                "--profile",
                str(prof),
                "--init",
                "--environment",
                "synthetic",
                "--archive",
                str(old),
                "--record",
                str(tmp / "new"),
                "--journal",
                str(journal),
                "--token-file",
                str(tmp / "none"),
                "--question-id",
                "q",
                "--question",
                "Cut over?",
                "--answer",
                "yes",
                "--scope",
                "cutover",
            )
            self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
            header = e_load((tmp / "new").read_bytes().split(b"\n")[0])
            self.assertEqual(
                header["archive_sha256"], hashlib.sha256(old.read_bytes()).hexdigest()
            )


def e_load(raw: bytes) -> dict:
    import json

    return json.loads(raw)
