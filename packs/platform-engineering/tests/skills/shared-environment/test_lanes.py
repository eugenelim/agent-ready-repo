"""Lane profile, header and booking-ceiling rules, on synthetic records only."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_capture import with_credential
from test_owner_tools import e, module


class LaneTests(unittest.TestCase):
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
            lanes=("alpha | 6", "beta | 4"), extra="- budget: 10\n- budget_period: month\n"
        )

    def write_profile(self, lanes=(), extra="", cap="<local>") -> None:
        text = "".join(
            "- {}: {}\n".format(*kv)
            for kv in {
                "environment": "synthetic",
                "provider": "aws",
                "region": "test-region",
                "credential_ref": "fake",
                "expected_identity": "synthetic-account",
                "cap": cap,
                "currency": "USD",
                "cap_window": "booking",
                "journal_path": self.journal,
                "decisions_path": self.decisions,
                "seals_dir": self.root / "seals",
                "evidence_dir": self.root / "evidence",
                "observer_identity": "observer",
                "never_touch": "i-protected",
                "local_profile": self.local,
            }.items()
        )
        text += "".join(f"- lane: {x}\n" for x in lanes) + extra
        self.profile = self.root / "profile.md"
        self.profile.write_text(text, encoding="utf-8")

    def set_local(self, text: str) -> None:
        self.local.write_text(text, encoding="utf-8")

    def parsed(self) -> dict:
        with patch.object(Path, "home", return_value=self.root):
            return e.parse_profile(self.profile)

    def run_tool(self, name: str, *args, code: int = 0) -> dict:
        # In process, so the local profile can sit under a patched home folder.
        out = io.StringIO()
        with (
            patch.object(Path, "home", return_value=self.root),
            patch.object(sys, "argv", [name, *map(str, args)]),
            contextlib.redirect_stdout(out),
        ):
            result = module(name).main()
        self.assertEqual(result, code, out.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else {}

    def test_lane_sets_the_ceiling(self) -> None:
        p = self.parsed()
        self.assertEqual((p["lane"], p["cap"], p["missing_required"]), ("alpha", 6.0, []))
        self.assertEqual(p.get("isolation", "convention"), "convention")

    def test_local_cap_can_lower_but_not_raise(self) -> None:
        self.set_local("- environment: synthetic\n- lane: alpha\n- cap: 5\n")
        self.assertEqual(self.parsed()["cap"], 5.0)
        self.set_local("- environment: synthetic\n- lane: alpha\n- cap: 7\n")
        self.assertIn("cap", self.parsed()["missing_required"])

    def test_bad_lane_setups_are_refused(self) -> None:
        for local in (
            "- environment: synthetic\n",
            "- environment: synthetic\n- lane: gamma\n",
            "- environment: synthetic\n- lane: alpha\n- lane: beta\n",
            "- environment: other\n- lane: alpha\n",
        ):
            self.set_local(local)
            self.assertIn("lane", self.parsed()["missing_required"], local)
        self.set_local("- environment: synthetic\n- lane: alpha\n")
        for lanes in (
            ("web | 3", "web-2 | 3"),
            ("alpha | 6", "alpha | 4"),
            ("Alpha | 6",),
            ("alpha | 0",),
            ("alpha 6",),
            ("a | 6",),
        ):
            self.write_profile(lanes=lanes)
            self.assertIn("lane", self.parsed()["missing_required"], lanes)
        self.write_profile(
            lanes=("alpha | 6", "beta | 6"), extra="- budget: 10\n- budget_period: month\n"
        )
        self.assertIn("budget", self.parsed()["missing_required"])
        self.write_profile(lanes=("alpha | 6",), extra="- budget: 10\n- budget_period: week\n")
        self.assertIn("budget", self.parsed()["missing_required"])
        self.write_profile(lanes=("alpha | 6",), extra="- isolation: none\n")
        self.assertIn("isolation", self.parsed()["missing_required"])

    def test_one_lane_id_may_not_prefix_another(self) -> None:
        self.set_local("- environment: synthetic\n- lane: web\n")
        self.write_profile(lanes=("web | 3", "webby | 3"))
        self.assertEqual(
            self.parsed()["missing_required"], []
        )  # 'webby' does not start with 'web-'
        self.write_profile(lanes=("web | 3", "web-2 | 3"))
        self.assertIn("lane", self.parsed()["missing_required"])

    def test_a_local_lane_without_tracked_lanes_is_refused(self) -> None:
        self.write_profile()
        self.assertIn("lane", self.parsed()["missing_required"])

    def start(self) -> None:
        self.run_tool("journal_start", "--profile", self.profile)

    def booking(
        self,
        window: str,
        cap: float,
        starts: str = "2030-01-01T00:00:00Z",
        unit: str | None = None,
        ends: str | None = None,
    ):
        item = {"item": "vm", "qty": 1, "hours": 2, "unit_price": 1, "subtotal": 2}
        if unit is not None:
            item["unit"] = unit
        year, month = int(starts[:4]), int(starts[5:7])
        ends = ends or f"{year + month // 12:04d}-{month % 12 + 1:02d}-01T00:00:00Z"
        data = {
            "window": window,
            "currency": "USD",
            "cap": cap,
            "starts_utc": starts,
            "ends_utc": ends,
            "estimate": 2,
            "estimate_items": [item],
            "unpriced": [],
            "price_source": "user-supplied",
            "price_as_of": "2026-12-01T00:00:00Z",
        }
        path = self.root / ("booking-" + window)
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def book(self, window: str, cap: float, code: int = 0, init: bool = False, **kw) -> dict:
        args = [
            "--record",
            self.decisions,
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--question-id",
            "bk-" + window,
            "--question",
            "Cap?",
            "--answer",
            "yes",
            "--scope",
            "booking",
            "--booking-file",
            self.booking(window, cap, **kw),
        ]
        if init:
            args += ["--init", "--environment", "synthetic"]
        return self.run_tool("decisions_append", *args, code=code)

    def tags_file(self, tags, name="tags.json") -> Path:
        path = self.root / name
        path.write_text(
            json.dumps({"Tags": tags} if isinstance(tags, list) else tags), encoding="utf-8"
        )
        return path

    def preflight(self, *args, code=0) -> dict:
        return self.run_tool("preflight", "--profile", self.profile, *args, code=code)

    def test_abac_preflight_checks_the_principal_tags_offline(self) -> None:
        self.write_profile(
            lanes=("alpha | 6", "beta | 4"),
            extra="- budget: 10\n- budget_period: month\n- isolation: abac\n",
        )
        self.start()
        good = [
            {"Key": "environment", "Value": "synthetic"},
            {"Key": "lane", "Value": "alpha"},
            {"Key": "other", "Value": "x"},
        ]
        report = self.preflight("--principal-tags", self.tags_file(good))
        self.assertEqual(report["info"]["isolation"], "abac")
        (self.root / "bare.json").write_text(
            json.dumps(good), encoding="utf-8"
        )  # a bare list is not what the CLI prints
        self.assertEqual(
            self.preflight("--principal-tags", self.root / "bare.json", code=1)["errors"],
            ["principal tags unreadable"],
        )
        spliced = self.root / "spliced.json"
        spliced.write_text(json.dumps({"Tags": good})[:-1] + '}, "x": 1', encoding="utf-8")
        self.assertEqual(
            self.preflight("--principal-tags", spliced, code=1)["errors"],
            ["principal tags unreadable"],
        )
        fifo = self.root / "fifo.json"
        os.mkfifo(fifo)
        self.assertEqual(
            self.preflight("--principal-tags", fifo, code=1)["errors"],
            ["principal tags unreadable"],
        )
        # abac with no tag file, a wrong lane, a wrong environment, a missing tag, a repeated key and bad shapes are refused
        self.assertIn("abac isolation needs --principal-tags", self.preflight(code=1)["errors"])
        for label, tags, reason in (
            (
                "lane",
                [good[0], {"Key": "lane", "Value": "beta"}],
                "principal tag lane must be alpha",
            ),
            (
                "env",
                [{"Key": "environment", "Value": "other"}, good[1]],
                "principal tag environment must be synthetic",
            ),
            ("none", [good[1]], "principal tag environment must be synthetic"),
            ("dup", good + [{"Key": "lane", "Value": "beta"}], "principal tags repeat a key"),
            ("shape", [{"Key": "lane"}], "principal tags unreadable"),
            ("type", {"Tags": "x"}, "principal tags unreadable"),
            ("item", ["x"], "principal tags unreadable"),
            ("null", {"Tags": None}, "principal tags unreadable"),
            ("emptydict", {"Tags": {}}, "principal tags unreadable"),
        ):
            self.assertEqual(
                self.preflight("--principal-tags", self.tags_file(tags, label + ".json"), code=1)[
                    "errors"
                ],
                [reason],
                label,
            )
        self.assertEqual(
            self.preflight("--principal-tags", self.root / "absent.json", code=1)["errors"],
            ["principal tags unreadable"],
        )
        import hashlib

        tagged = self.tags_file(good, "sum.json")
        self.assertEqual(
            self.preflight("--principal-tags", tagged)["info"]["principal_tags_sha256"],
            hashlib.sha256(tagged.read_bytes()).hexdigest(),
        )
        self.assertEqual(
            self.preflight(
                "--principal-tags", self.tags_file({"Other": []}, "notags.json"), code=1
            )["errors"],
            ["principal tags unreadable"],
        )
        # an unreadable tag file is one error among the others: the journal is still checked
        locked = self.tags_file(good, "locked.json")
        Path(locked).chmod(0)
        self.addCleanup(os.chmod, locked, 0o600)
        self.journal.unlink()
        errors = self.preflight("--principal-tags", locked, code=1)["errors"]
        self.assertEqual(sorted(errors), ["journal missing", "principal tags unreadable"])
        self.start()
        # a session with no lane gets only the missing-lane error, no tag comparison against None
        self.set_local("- environment: synthetic\n")
        errors = self.preflight("--principal-tags", tagged, code=1)["errors"]
        self.assertIn("missing required key: lane", errors)
        self.assertFalse([x for x in errors if x.startswith("principal tag")], errors)

    def test_convention_preflight_reports_its_mode_and_checks_tags_only_when_given(self) -> None:
        self.start()
        self.assertEqual(self.preflight()["info"]["isolation"], "convention")
        bad = self.tags_file([{"Key": "lane", "Value": "beta"}])
        self.assertIn(
            "principal tag lane must be alpha",
            self.preflight("--principal-tags", bad, code=1)["errors"],
        )

    def test_a_profile_without_lanes_reports_no_isolation_and_refuses_a_tag_file(self) -> None:
        self.write_profile()
        self.set_local("- environment: synthetic\n")
        self.assertNotIn(
            "isolation", self.run_tool("preflight", "--profile", self.profile, code=1)["info"]
        )
        errors = self.preflight("--principal-tags", self.tags_file([]), code=1)["errors"]
        self.assertIn("--principal-tags applies to a lane profile", errors)

    def test_headers_carry_the_lane_and_mismatches_are_refused(self) -> None:
        self.start()
        self.assertEqual(json.loads(self.journal.read_text().split("\n")[0])["lane"], "alpha")
        self.book("w1", 4, init=True)
        self.assertEqual(json.loads(self.decisions.read_text().split("\n")[0])["lane"], "alpha")
        self.assertTrue(e.verify_journal(self.journal, lane="alpha").ok)
        self.assertFalse(e.verify_journal(self.journal, lane="beta").ok)
        self.assertFalse(e.verify_journal(self.journal, lane="alpha", environment="other").ok)
        self.assertTrue(e.verify_decisions(self.decisions, lane="alpha").ok)
        self.assertFalse(e.verify_decisions(self.decisions, lane="beta").ok)
        # a session on another lane cannot append to this lane's records
        self.set_local("- environment: synthetic\n- lane: beta\n")
        self.book("w2", 1, code=1)
        # a decisions record with no lane under a lane journal is refused
        self.decisions.unlink()
        self.set_local("- environment: synthetic\n- lane: alpha\n")
        self.write_profile(lanes=("alpha | 6",))
        self.decisions.write_bytes(
            e.canonical({
                "format": 1,
                "row": 0,
                "environment": "synthetic",
                "archive_sha256": "none",
                "utc": "2000-01-01T00:00:00Z",
            })
            + b"\n"
        )
        self.book("w3", 1, code=1)

    def test_bookings_in_one_month_share_the_lane_ceiling(self) -> None:
        self.start()
        self.book("w1", 4, init=True)
        self.book("w2", 3, code=1)  # 4 + 3 > 6, same month
        self.book("w2", 2)  # 4 + 2 = 6
        self.book("w3", 1, code=1)  # 6 + 1 > 6
        self.book("w3", 6, starts="2030-02-01T00:00:00Z")  # another month, own ceiling
        self.book("w1", 3)  # the latest row for w1 counts: 3 + 2 <= 6
        self.book("w4", 1)
        self.book("w5", 7, code=1)  # above the lane ceiling

    def test_an_incomplete_lane_profile_cannot_append(self) -> None:
        self.start()
        self.book("w1", 4, init=True)
        # a tracked cap above the lane ceiling must not become the booking ceiling
        self.write_profile(
            lanes=("alpha | 6", "beta | 4"), extra="- budget: 10\n- budget_period: month\n", cap=10
        )
        self.book("w2", 1, code=1)
        # a local profile naming two lanes leaves the session with no lane
        self.write_profile(
            lanes=("alpha | 6", "beta | 4"), extra="- budget: 10\n- budget_period: month\n"
        )
        self.set_local("- environment: synthetic\n- lane: alpha\n- lane: beta\n")
        self.book("w2", 1, code=1)
        # a local profile for another environment does the same
        self.set_local("- environment: other\n- lane: alpha\n")
        self.book("w2", 1, code=1)
        # a bad budget refuses too; the fixed profile appends again
        self.write_profile(
            lanes=("alpha | 6", "beta | 6"), extra="- budget: 10\n- budget_period: month\n"
        )
        self.set_local("- environment: synthetic\n- lane: alpha\n")
        self.book("w2", 1, code=1)
        self.write_profile(
            lanes=("alpha | 6", "beta | 4"), extra="- budget: 10\n- budget_period: month\n"
        )
        self.book("w2", 1)

    def test_a_local_cap_lowers_the_month_limit(self) -> None:
        self.start()
        self.set_local("- environment: synthetic\n- lane: alpha\n- cap: 5\n")
        self.book("w1", 3, init=True)
        self.book("w2", 3, code=1)  # 3 + 3 > 5, the lowered cap
        self.book("w2", 2)

    def test_a_lane_booking_stays_inside_one_month(self) -> None:
        self.start()
        self.book("w1", 1, init=True)
        self.book("w2", 1, ends="2030-02-01T00:00:01Z", code=1)
        self.book("w3", 1, starts="2030-01-15T00:00:00Z", ends="2030-02-01T00:00:00Z")

    def test_spent_money_still_counts_in_the_month(self) -> None:
        self.start()
        self.book("w1", 6, init=True)
        real = e.verify_journal_bytes

        def with_spend(*args, **kw):
            report = real(*args, **kw)
            report.info["spend_by_window"] = {"w1": 6}
            return report

        with patch.object(e, "verify_journal_bytes", with_spend):
            self.book(
                "w1", 1, starts="2030-02-01T00:00:00Z", code=1
            )  # a window that spent cannot move months
            self.book("w2", 1, code=1)  # w1's 6 still counts; lowering its cap frees nothing
            self.book("w1", 1)  # lowering the cap leaves the 6 counted for w1 itself
            self.book("w2", 1, code=1)

    def test_offline_and_reviewer_tools_check_the_lane(self) -> None:
        self.start()
        self.book("w1", 1, init=True)
        self.run_tool("journal_verify", "--journal", self.journal, "--decisions", self.decisions)
        other = self.root / "lab" / "journal-beta"
        self.assertTrue(module("envwrite").start_journal(str(other), "synthetic", None, "beta").ok)
        self.run_tool(
            "journal_verify", "--journal", other, "--decisions", self.decisions, code=1
        )  # lanes differ, no --lane given
        events = self.root / "events.json"
        events.write_text('{"Events": []}')
        args = ("--journal", self.journal, "--profile", self.profile, "--events", events)
        self.run_tool("unexplained_events", *args)
        self.set_local("- environment: synthetic\n- lane: alpha\n- lane: beta\n")
        self.run_tool("unexplained_events", *args, code=1)

    def test_tag_coverage_checks_the_lane_tags_and_name_prefix(self) -> None:
        def run(rows, *args, code):
            path = self.root / "resources.json"
            path.write_text(json.dumps(rows))
            return self.run_tool("tag_coverage", "--resources", path, *args, code=code)

        good = {
            "id": "i-0123456789abcdef0",
            "type": "instance",
            "tags": {"environment": "synthetic", "lane": "alpha", "Name": "synthetic-alpha-web"},
        }
        run([good], "--environment", "synthetic", "--lane", "alpha", code=0)
        for bad in (
            dict(good, tags=dict(good["tags"], lane="beta")),
            dict(good, tags=dict(good["tags"], Name="synthetic-beta-web")),
            dict(good, tags={k: v for k, v in good["tags"].items() if k != "Name"}),
            dict(good, tags={"Name": "synthetic-alpha-web"}),
        ):
            report = run([bad], "--environment", "synthetic", "--lane", "alpha", code=1)
            self.assertEqual(report["info"]["missing"][0]["id"], good["id"])
        for args in (
            (),
            ("--lane", "alpha"),
        ):  # needs --tag or a lane; a lane needs an environment
            with self.assertRaises(SystemExit) as stop:
                run([good], *args, code=2)
            self.assertEqual(stop.exception.code, 2)

    def journal_bytes(self, lane, final_ids) -> bytes:
        rows, prev = [], "0" * 64

        def add(**row):
            nonlocal prev
            row.update(format=1, seq=len(rows) + 1, prev=prev, utc="2030-01-01T00:00:00Z")
            raw = e.canonical(row) + b"\n"
            rows.append(raw)
            prev = e.sha256_hex(raw)

        head = {
            "epoch": 0,
            "kind": "note",
            "action": "start",
            "actor": "owner",
            "environment": "synthetic",
            "archive_sha256": "none",
        }
        add(**(dict(head, lane=lane) if lane else head))
        add(
            epoch=1,
            kind="epoch",
            action="takeover",
            actor="owner",
            decision_row=1,
            token_sha256="a" * 64,
            in_doubt=[],
        )
        add(
            epoch=1,
            kind="before",
            action="x",
            actor="owner",
            op="create",
            ids=["i-0aaaaaaaaaaaaaaa1"],
            decision_row=1,
            spend=0,
        )
        add(
            epoch=1,
            kind="after",
            action="x",
            actor="owner",
            ref=3,
            result="ok",
            event_ids=["evt-1"],
        )
        add(
            epoch=1,
            kind="before",
            action="x",
            actor="owner",
            op="modify",
            ids=final_ids,
            decision_row=1,
            spend=0,
        )
        return b"".join(rows)

    def test_a_lane_journal_modifies_only_what_the_lane_created(self) -> None:
        own, other = ["i-0aaaaaaaaaaaaaaa1"], ["i-0bbbbbbbbbbbbbbb2"]
        self.assertTrue(e.verify_journal_bytes(self.journal_bytes("alpha", own)).ok)
        self.assertIn(
            "line 5: modify of an id this lane did not create or adopt",
            e.verify_journal_bytes(self.journal_bytes("alpha", other)).errors,
        )
        self.assertTrue(
            e.verify_journal_bytes(self.journal_bytes(None, other)).ok
        )  # a no-lane journal is unchanged

    def test_unit_is_optional_text(self) -> None:
        self.start()
        self.book("w1", 4, init=True, unit="GB-month")
        self.book("w2", 1, unit="", code=1)
        self.book("w3", 1, unit="x" * 41, code=1)

    def rotate(self, *extra, code: int = 0):
        # The old chain moves to an archive path; the new chain starts at the profile's journal path.
        kept = self.journal.read_bytes()
        archive = self.root / "lab" / f"archive{len(list((self.root / 'lab').iterdir()))}"
        archive.write_bytes(kept)
        self.journal.unlink()
        moved = self.decisions.read_bytes() if self.decisions.exists() else None
        if moved is not None:
            old_decisions = (
                self.root / "lab" / f"archive-decisions{len(list((self.root / 'lab').iterdir()))}"
            )
            old_decisions.write_bytes(moved)
            extra = tuple(old_decisions if str(x) == str(self.decisions) else x for x in extra)
            self.decisions.unlink()
        try:
            return self.run_tool(
                "journal_start", "--profile", self.profile, "--archive", archive, *extra, code=code
            )
        finally:
            if self.journal.exists():
                self.journal.unlink()
            self.journal.write_bytes(kept)
            if moved is not None:
                self.decisions.write_bytes(moved)

    @staticmethod
    def stable_month_now():
        """The current UTC time, after waiting out the last two minutes of a month.

        The tools read their own clock, so a test that builds a month from this value must not
        straddle the boundary.
        """
        import datetime as dt
        import time

        now = dt.datetime.now(dt.timezone.utc)  # noqa: UP017 (dt.UTC needs Python 3.11; the tools run on 3.9)
        nxt = (
            now.replace(day=1, hour=0, minute=0, second=0, microsecond=0) + dt.timedelta(days=32)
        ).replace(day=1)
        if (nxt - now).total_seconds() < 120:
            time.sleep((nxt - now).total_seconds() + 2)
            now = dt.datetime.now(dt.timezone.utc)  # noqa: UP017 (dt.UTC needs Python 3.11; the tools run on 3.9)
        return now

    def test_rotation_refuses_while_the_current_month_has_a_booking(self) -> None:
        import datetime as dt

        now = self.stable_month_now()
        self.start()
        self.book("w1", 4, init=True, starts=f"{now.year:04d}-{now.month:02d}-01T00:00:00Z")
        out = self.rotate("--archive-decisions", self.decisions, code=1)
        nxt = (now.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
        self.assertIn(f"rotate after {nxt.year:04d}-{nxt.month:02d}-01T00:00:00Z", json.dumps(out))

    def test_rotation_needs_the_old_decisions_for_a_lane_archive(self) -> None:
        self.start()
        self.book("w1", 4, init=True, starts="2020-01-01T00:00:00Z")
        self.rotate(code=1)
        self.rotate(
            "--archive-decisions", self.decisions
        )  # only a past-month window: nothing to protect

    def test_rotation_refuses_a_decisions_record_that_does_not_match_the_journal(self) -> None:

        now = self.stable_month_now()
        self.start()
        self.book("w1", 4, init=True, starts=f"{now.year:04d}-{now.month:02d}-01T00:00:00Z")
        other = self.root / "other-decisions"
        self.set_local("- environment: synthetic\n- lane: alpha\n")
        self.decisions, saved = other, self.decisions
        self.book(
            "w9", 1, init=True, starts="2020-01-01T00:00:00Z"
        )  # same lane, no current-month booking
        self.decisions = saved
        real = e.verify_journal_bytes

        def with_spend(*args, **kw):
            report = real(*args, **kw)
            report.info["spend_by_window"] = {"w1": 1}
            return report

        with patch.object(e, "verify_journal_bytes", with_spend):
            self.rotate(
                "--archive-decisions", other, code=1
            )  # w1 spent, but this record never booked it

    def test_spend_outside_every_booking_of_its_window_is_uncovered(self) -> None:
        import envwrite

        books = [
            {
                "window": "w1",
                "starts_utc": "2027-01-01T00:00:00Z",
                "ends_utc": "2027-02-01T00:00:00Z",
            }
        ]

        def row(utc, window="w1", spend=1):
            return (
                e.canonical({"kind": "before", "utc": utc, "window": window, "spend": spend})
                + b"\n"
            )

        self.assertFalse(envwrite._uncovered_spend(row("2027-01-05T00:00:00Z"), books))
        self.assertTrue(
            envwrite._uncovered_spend(row("2026-12-05T00:00:00Z"), books)
        )  # last month's record, same window name
        self.assertTrue(envwrite._uncovered_spend(row("2027-01-05T00:00:00Z", window="w2"), books))
        self.assertFalse(envwrite._uncovered_spend(row("2026-12-05T00:00:00Z", spend=0), books))
        delete = (
            e.canonical({
                "kind": "before",
                "utc": "2027-03-01T00:00:00Z",
                "window": "w1",
                "spend": 0.5,
                "op": "delete",
            })
            + b"\n"
        )
        self.assertFalse(
            envwrite._uncovered_spend(delete, books)
        )  # a costed delete after the window ended (2027-03-01)
        self.assertTrue(
            envwrite._uncovered_spend(delete.replace(b'"w1"', b'"w2"'), books)
        )  # but it must name a booked window

    def test_a_lane_profile_needs_a_booking_cap_window(self) -> None:
        self.assertEqual(self.parsed()["missing_required"], [])
        text = self.profile.read_text(encoding="utf-8")
        self.profile.write_text(
            text.replace("cap_window: booking", "cap_window: all-time"), encoding="utf-8"
        )
        self.assertIn("cap_window", self.parsed()["missing_required"])

    def test_rotation_refuses_spend_on_a_later_months_window(self) -> None:
        import datetime as dt

        now = self.stable_month_now()
        nxt = (now.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
        self.start()
        self.book("w1", 4, init=True, starts=f"{nxt.year:04d}-{nxt.month:02d}-01T00:00:00Z")
        self.rotate(
            "--archive-decisions", self.decisions
        )  # booked for next month, nothing spent: free to rotate
        real = e.verify_journal_bytes

        def with_spend(*args, **kw):
            report = real(*args, **kw)
            report.info["spend_by_window"] = {"w1": 2}
            return report

        with patch.object(e, "verify_journal_bytes", with_spend):
            self.rotate(
                "--archive-decisions", self.decisions, code=1
            )  # a costed delete spent on next month's window

    def use_default_folder(self) -> Path:
        lines = []
        for line in self.profile.read_text(encoding="utf-8").splitlines():
            key = line[2:].split(":", 1)[0]
            lines.append(
                f"- {key}: <local>"
                if key in ("journal_path", "decisions_path", "seals_dir", "evidence_dir")
                else line
            )
        self.profile.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return self.root / ".agentbundle" / "shared-environment" / "synthetic" / "alpha"

    def test_a_lane_profile_defaults_to_a_private_folder_per_environment_and_lane(self) -> None:
        folder = self.use_default_folder()
        values = self.parsed()
        self.assertEqual(values["missing_required"], [])
        self.assertEqual(
            [values[k] for k in ("journal_path", "decisions_path", "seals_dir", "evidence_dir")],
            [str(folder / n) for n in ("journal", "decisions", "seals", "evidence")],
        )
        self.run_tool("journal_start", "--profile", self.profile)
        for part in (folder, folder / "seals", folder / "evidence"):
            self.assertEqual(part.stat().st_mode & 0o777, 0o700)
        self.assertEqual((folder / "journal").stat().st_mode & 0o777, 0o600)

    def test_a_lane_start_without_archive_refuses_when_an_earlier_chain_exists(self) -> None:
        folder = self.use_default_folder()
        self.run_tool("journal_start", "--profile", self.profile)
        self.run_tool(
            "journal_start", "--profile", self.profile, code=1
        )  # the journal path is taken
        kept = (folder / "journal").read_bytes()
        (folder / "journal").unlink()
        self.run_tool(
            "journal_start", "--profile", self.profile, code=0
        )  # nothing earlier was sealed
        (folder / "journal").unlink()
        sealed = folder / "seals" / "old-chain"
        sealed.mkdir()
        (sealed / "journal").write_bytes(kept)
        self.run_tool(
            "journal_start", "--profile", self.profile, code=1
        )  # an earlier chain sits in a seal
        (sealed / "journal").write_bytes(kept.replace(b'"alpha"', b'"beta"'))
        self.run_tool(
            "journal_start", "--profile", self.profile, code=0
        )  # another lane's seal does not count
        with self.assertRaises(SystemExit) as stop:  # a lane start must pass the profile
            self.run_tool(
                "journal_start",
                "--journal",
                self.journal,
                "--environment",
                "synthetic",
                "--lane",
                "alpha",
                code=2,
            )
        self.assertEqual(stop.exception.code, 2)

    def test_the_private_folder_refuses_a_link_or_open_permissions(self) -> None:
        with patch.object(Path, "home", return_value=self.root):
            target = self.root / ".agentbundle" / "shared-environment" / "synthetic" / "alpha"
            e.ensure_private_dir(target)
            e.ensure_private_dir(target)  # again: fine
            (self.root / ".agentbundle" / "shared-environment" / "synthetic").chmod(0o755)
            with self.assertRaises(ValueError):
                e.ensure_private_dir(target)
            (self.root / ".agentbundle" / "shared-environment" / "synthetic").chmod(0o700)
            elsewhere = self.root / "elsewhere"
            elsewhere.mkdir(mode=0o700)
            (self.root / ".agentbundle" / "linked").symlink_to(elsewhere)
            with self.assertRaises(ValueError):
                e.ensure_private_dir(self.root / ".agentbundle" / "linked" / "x")
            with self.assertRaises(ValueError):
                e.ensure_private_dir(self.root / "outside")

    def test_start_guard_edges(self) -> None:
        folder = self.use_default_folder()
        self.run_tool("journal_start", "--profile", self.profile)
        kept = (folder / "journal").read_bytes()
        (folder / "journal").unlink()
        sealed = folder / "seals" / "old"
        sealed.mkdir()
        # another environment's seal, and a first line that is not a note, do not count as an earlier chain
        (sealed / "journal").write_bytes(kept.replace(b'"synthetic"', b'"other"'))
        self.run_tool("journal_start", "--profile", self.profile)
        (folder / "journal").unlink()
        (sealed / "journal").write_bytes(kept.replace(b'"note"', b'"before"', 1))
        self.run_tool("journal_start", "--profile", self.profile)
        (folder / "journal").unlink()
        # a moved journal with its decisions record left in place still counts (the decisions path exists)
        (sealed / "journal").unlink()
        self.decisions_for_default = folder / "decisions"
        self.decisions_for_default.write_text("x", encoding="utf-8")
        self.run_tool("journal_start", "--profile", self.profile, code=1)
        self.decisions_for_default.unlink()
        # a linked seals folder fails closed
        (folder / "seals").rename(folder / "seals-real")
        (folder / "seals").symlink_to(folder / "seals-real")
        self.run_tool("journal_start", "--profile", self.profile, code=1)

    def test_a_lane_archive_must_be_this_lanes_own_journal(self) -> None:
        folder = self.use_default_folder()
        self.run_tool("journal_start", "--profile", self.profile)
        own = (folder / "journal").read_bytes()
        (folder / "journal").unlink()
        for name, data in (
            ("beta", own.replace(b'"alpha"', b'"beta"')),
            ("nolane", own.replace(b'"lane":"alpha",', b"")),
            ("env", own.replace(b'"synthetic"', b'"other"')),
        ):
            fake = self.root / ("fake-" + name)
            fake.write_bytes(data)
            self.run_tool("journal_start", "--profile", self.profile, "--archive", fake, code=1)
        # --journal and --environment must agree with the profile
        self.run_tool(
            "journal_start",
            "--profile",
            self.profile,
            "--journal",
            self.root / "elsewhere",
            code=1,
        )
        self.run_tool("journal_start", "--profile", self.profile, "--environment", "other", code=1)

    def test_a_profile_with_its_own_paths_does_not_create_the_default_folder(self) -> None:
        (self.root / ".agentbundle" / "shared-environment").mkdir(parents=True, mode=0o755)
        (self.root / ".agentbundle" / "shared-environment").chmod(0o755)
        self.run_tool(
            "journal_start", "--profile", self.profile
        )  # paths set in the profile: no folder check

    def test_the_private_folder_refuses_a_linked_agentbundle(self) -> None:
        (self.root / "real").mkdir(mode=0o700)
        (self.root / ".agentbundle").symlink_to(self.root / "real")
        with patch.object(Path, "home", return_value=self.root), self.assertRaises(ValueError):
            e.ensure_private_dir(
                self.root / ".agentbundle" / "shared-environment" / "synthetic" / "alpha"
            )

    def test_an_older_archive_is_refused_when_a_newer_sealed_chain_exists(self) -> None:
        folder = self.use_default_folder()
        self.run_tool("journal_start", "--profile", self.profile)
        old = (folder / "journal").read_bytes()
        (folder / "journal").unlink()
        old.replace(b'"utc":"2030-01-01T00:00:00Z"', b'"utc":"2031-01-01T00:00:00Z"')
        stamp = json.loads(old.split(b"\n", 1)[0])["utc"]
        later = old.split(b"\n", 1)[0].replace(stamp.encode(), b"9999-01-01T00:00:00Z") + b"\n"
        sealed = folder / "seals" / "newer"
        sealed.mkdir()
        (sealed / "journal").write_bytes(later)
        archive = self.root / "older"
        archive.write_bytes(old)
        out = self.run_tool(
            "journal_start", "--profile", self.profile, "--archive", archive, code=1
        )
        self.assertIn("newer sealed chain", json.dumps(out))
        (sealed / "journal").unlink()
        out = self.run_tool(
            "journal_start", "--profile", self.profile, "--archive", archive, code=1
        )
        self.assertNotIn(
            "newer sealed chain", json.dumps(out)
        )  # now only the rotation guard asks for the decisions

    def test_the_agentbundle_folder_may_not_be_group_or_other_writable(self) -> None:
        (self.root / ".agentbundle").mkdir(mode=0o700)
        (self.root / ".agentbundle").chmod(0o775)
        with patch.object(Path, "home", return_value=self.root), self.assertRaises(ValueError):
            e.ensure_private_dir(
                self.root / ".agentbundle" / "shared-environment" / "synthetic" / "alpha"
            )
        (self.root / ".agentbundle").chmod(0o755)  # readable by others is fine
        with patch.object(Path, "home", return_value=self.root):
            e.ensure_private_dir(
                self.root / ".agentbundle" / "shared-environment" / "synthetic" / "alpha"
            )

    def test_the_seal_scan_fails_closed_below_the_top_and_checks_the_archive_environment(
        self,
    ) -> None:

        envwrite = module("envwrite")
        folder = self.use_default_folder()
        self.run_tool("journal_start", "--profile", self.profile)
        first = (folder / "journal").read_bytes()
        (folder / "journal").unlink()
        profile = {
            "journal_path": str(folder / "journal"),
            "decisions_path": str(folder / "decisions"),
            "seals_dir": str(folder / "seals"),
            "environment": "synthetic",
            "lane": "alpha",
        }
        seals = folder / "seals"
        (seals / "real").mkdir()
        (seals / "real" / "journal").write_bytes(b"not json\n")
        self.assertFalse(envwrite.earlier_chain(profile))  # readable, not a journal start: fine
        (seals / "real" / "journal").chmod(0)
        with self.assertRaises(OSError):  # unreadable: fail closed
            envwrite.earlier_chain(profile)
        (seals / "real" / "journal").unlink()
        (seals / "link-file").symlink_to(folder / "nowhere")
        with self.assertRaises(ValueError):
            envwrite.earlier_chain(profile)
        (seals / "link-file").unlink()
        (seals / "link-dir").symlink_to(seals / "real")
        with self.assertRaises(ValueError):
            envwrite.earlier_chain(profile)
        (seals / "link-dir").unlink()
        # a seals folder that is itself a link, away from the default folder, refuses in earlier_chain itself
        elsewhere = self.root / "elsewhere-seals"
        elsewhere.mkdir()
        linked = self.root / "linked-seals"
        linked.symlink_to(elsewhere)
        with self.assertRaises(ValueError):
            envwrite.earlier_chain(dict(profile, seals_dir=str(linked)))
        # an archive of another environment is refused by the environment half of the check alone
        other_env = self.root / "other-env"
        other_env.write_bytes(first.replace(b'"synthetic"', b'"other"'))
        report = envwrite.start_journal(
            str(folder / "journal"), "synthetic", str(other_env), "alpha", None, profile
        )
        self.assertEqual(report.errors, ["the archive is not this environment and lane"])

    def test_a_foreign_owner_refuses_the_private_folder(self) -> None:
        with (
            patch.object(Path, "home", return_value=self.root),
            patch.object(e.os, "getuid", return_value=os.getuid() + 1),
            self.assertRaises(ValueError),
        ):
            e.ensure_private_dir(
                self.root / ".agentbundle" / "shared-environment" / "synthetic" / "alpha"
            )

    def test_a_partly_overridden_default_folder_is_created_for_the_paths_that_default(
        self,
    ) -> None:
        folder = self.root / ".agentbundle" / "shared-environment" / "synthetic" / "alpha"
        lines = [
            ("- journal_path: %s" % (self.root / "own-journal"))
            if line.startswith("- journal_path:")
            else ("- decisions_path: <local>" if line.startswith("- decisions_path:") else line)
            for line in self.profile.read_text(encoding="utf-8").splitlines()
        ]
        self.profile.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.run_tool("journal_start", "--profile", self.profile)
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)

    def test_a_sealed_decisions_record_counts_as_an_earlier_chain(self) -> None:
        folder = self.use_default_folder()
        self.journal, self.decisions = folder / "journal", folder / "decisions"
        self.run_tool("journal_start", "--profile", self.profile)
        self.book("w1", 1, init=True, starts="2020-01-01T00:00:00Z")
        (folder / "journal").unlink()
        sealed = folder / "seals" / "dec"
        sealed.mkdir()
        (sealed / "decisions").write_bytes((folder / "decisions").read_bytes())
        (folder / "decisions").unlink()
        self.run_tool("journal_start", "--profile", self.profile, code=1)
        (sealed / "decisions").write_bytes(
            (sealed / "decisions").read_bytes().replace(b'"alpha"', b'"beta"', 1)
        )
        self.run_tool(
            "journal_start", "--profile", self.profile
        )  # another lane's record does not count

    def test_seal_scan_errors_and_relative_paths_and_default_gate(self) -> None:
        envwrite = module("envwrite")
        seals = self.root / "seals-x"
        (seals / "sub").mkdir(parents=True)
        (seals / "sub").chmod(0)
        profile = {
            "journal_path": str(self.root / "nope"),
            "decisions_path": str(self.root / "nope2"),
            "seals_dir": str(seals),
            "environment": "synthetic",
            "lane": "alpha",
        }
        try:
            with self.assertRaises(OSError):  # an unreadable folder fails closed
                envwrite.earlier_chain(profile)
        finally:
            (seals / "sub").chmod(0o700)
        # a relative seals_dir resolves against the profile's folder, not the current folder
        text = self.profile.read_text(encoding="utf-8").replace(
            "seals_dir: %s" % (self.root / "seals"), "seals_dir: seals"
        )
        self.profile.write_text(text, encoding="utf-8")
        with patch.object(Path, "home", return_value=self.root):
            self.assertEqual(
                envwrite.profile_paths(str(self.profile))["seals_dir"], str(self.root / "seals")
            )
        # a profile that overrides every default path creates no default folder at all
        self.run_tool("journal_start", "--profile", self.profile)
        self.assertFalse((self.root / ".agentbundle" / "shared-environment").exists())

    def test_the_documented_rotation_with_sealed_copies_is_not_blocked_by_its_own_seals(
        self,
    ) -> None:
        folder = self.use_default_folder()
        self.journal, self.decisions = folder / "journal", folder / "decisions"
        self.run_tool("journal_start", "--profile", self.profile)
        self.book("w1", 1, init=True, starts="2020-01-01T00:00:00Z")
        sealed = folder / "seals" / "rotation-1"
        sealed.mkdir()
        (sealed / "journal").write_bytes(self.journal.read_bytes())
        (sealed / "decisions").write_bytes(self.decisions.read_bytes())
        self.journal.unlink()
        self.decisions.unlink()
        self.run_tool(
            "journal_start",
            "--profile",
            self.profile,
            "--archive",
            sealed / "journal",
            "--archive-decisions",
            sealed / "decisions",
        )
        # the old chain is now a parent: passing it again as an archive is refused (a child already exists)
        out_journal = json.loads(self.journal.read_bytes().split(b"\n", 1)[0])
        self.assertNotEqual(out_journal["archive_sha256"], "none")
        (folder / "seals" / "rotation-2").mkdir()
        (folder / "seals" / "rotation-2" / "journal").write_bytes(self.journal.read_bytes())
        self.journal.unlink()
        out = self.run_tool(
            "journal_start",
            "--profile",
            self.profile,
            "--archive",
            sealed / "journal",
            "--archive-decisions",
            sealed / "decisions",
            code=1,
        )
        self.assertIn("newer sealed chain", json.dumps(out))

    def test_only_the_defaulted_paths_get_a_default_folder(self) -> None:
        folder = self.root / ".agentbundle" / "shared-environment" / "synthetic" / "alpha"
        lines = [
            ("- seals_dir: %s" % (self.root / "my-seals"))
            if line.startswith("- seals_dir:")
            else ("- journal_path: <local>" if line.startswith("- journal_path:") else line)
            for line in self.profile.read_text(encoding="utf-8").splitlines()
        ]
        self.profile.write_text("\n".join(lines) + "\n", encoding="utf-8")
        (self.root / "my-seals").mkdir()
        self.run_tool("journal_start", "--profile", self.profile)
        self.assertTrue(folder.exists())
        self.assertFalse((folder / "seals").exists())

    def test_a_sealed_decisions_header_never_counts_as_a_newer_chain(self) -> None:
        # In real use the decisions header is written a second after the journal start; the scan must not read it as a newer chain.
        folder = self.use_default_folder()
        self.journal, self.decisions = folder / "journal", folder / "decisions"
        self.run_tool("journal_start", "--profile", self.profile)
        self.book("w1", 1, init=True, starts="2020-01-01T00:00:00Z")
        sealed = folder / "seals" / "rotation-1"
        sealed.mkdir()
        (sealed / "journal").write_bytes(self.journal.read_bytes())
        header = json.loads(self.decisions.read_bytes().split(b"\n", 1)[0])
        header["utc"] = "2999-01-01T00:00:00Z"
        (sealed / "decisions-header-later").write_bytes(e.canonical(header) + b"\n")
        self.journal.unlink()
        out = self.run_tool(
            "journal_start", "--profile", self.profile, "--archive", sealed / "journal", code=1
        )
        self.assertNotIn("newer sealed chain", json.dumps(out))

    def bind(self, role: str, binding: str, qid: str, *extra) -> None:
        self.run_tool(
            "decisions_append",
            "--record",
            self.decisions,
            "--journal",
            self.journal,
            "--profile",
            self.profile,
            "--question-id",
            qid,
            "--question",
            "Bind?",
            "--answer",
            "yes",
            "--scope",
            "role-binding",
            "--role",
            role,
            "--binding",
            binding,
            *extra,
        )

    def test_capture_run_checks_the_observer_binding_row_before_any_call(self) -> None:
        capture = module("capture")
        self.start()
        self.book("w1", 1, init=True)  # row 1: a booking, not a binding
        self.bind("observer", "obs-1", "q-obs")  # row 2
        self.bind("reviewer", "rev-1", "q-rev")  # row 3
        self.bind("owner", "own-1", "q-own", "--epoch", "1")  # row 4
        with patch.object(Path, "home", return_value=self.root):
            profile = dict(
                e.parse_profile(self.profile),
                observer_identity="111111111111/observer-role",
                observer_credential_ref="observer",
                expected_identity="111111111111/owner-role",
                region="test-region",
            )
            capture.check_binding_row(profile, 2)
            for bad in (None, 1, 3, 4, 5, 0, True, "2"):
                with self.assertRaises(ValueError, msg=repr(bad)):
                    capture.check_binding_row(profile, bad)
            with self.assertRaises(ValueError):  # a record of another lane
                capture.check_binding_row(dict(profile, lane="beta"), 2)
            with self.assertRaises(ValueError):  # a record of another environment
                capture.check_binding_row(dict(profile, environment="other"), 2)
            source = self.root / "plan-source.json"
            source.write_text(
                json.dumps({
                    "format": 1,
                    "environment": "synthetic",
                    "steps": [
                        {"label": "i", "service": "ec2", "verb": "describe-instances", "args": []}
                    ],
                })
            )
            frozen = self.root / "plan.json"
            self.assertTrue(capture.plan_freeze(source, frozen).ok)
            calls = []

            def executor(argv, env, timeout):
                calls.append(argv)
                return (
                    0,
                    json.dumps({
                        "Arn": "arn:aws:sts::111111111111:assumed-role/observer-role/session"
                    }).encode(),
                    b"",
                    False,
                )

            for number, name in ((None, "none"), (3, "reviewer"), (99, "missing")):
                self.assertFalse(
                    capture.run_capture(
                        frozen, profile, self.root / ("run-" + name), executor, binding_row=number
                    ).ok
                )
            self.assertEqual(calls, [])  # nothing was called before the check passed
            done = capture.run_capture(
                frozen, profile, self.root / "run-ok", executor, binding_row=2
            )
            self.assertTrue(done.ok)
            self.assertTrue(calls)
            begin = json.loads((self.root / "run-ok" / "chain.jsonl").read_text().splitlines()[0])
            self.assertEqual(begin["binding_row"], 2)

    def test_a_non_lane_capture_checks_a_named_row_only(self) -> None:
        capture = module("capture")
        profile = {
            "environment": "synthetic",
            "region": "test-region",
            "observer_identity": "111111111111/observer-role",
            "observer_credential_ref": "observer",
            "expected_identity": "111111111111/owner-role",
        }
        source = self.root / "plan-source.json"
        source.write_text(
            json.dumps({
                "format": 1,
                "environment": "synthetic",
                "steps": [
                    {"label": "i", "service": "ec2", "verb": "describe-instances", "args": []}
                ],
            })
        )
        frozen = self.root / "plan.json"
        self.assertTrue(capture.plan_freeze(source, frozen).ok)

        def executor(argv, env, timeout):
            return (
                0,
                json.dumps({
                    "Arn": "arn:aws:sts::111111111111:assumed-role/observer-role/s"
                }).encode(),
                b"",
                False,
            )

        self.assertTrue(capture.run_capture(frozen, profile, self.root / "run-a", executor).ok)
        self.assertFalse(
            capture.run_capture(frozen, profile, self.root / "run-b", executor, binding_row=1).ok
        )  # no record to check against

    def test_binding_check_edges_and_cli_wiring(self) -> None:
        capture = module("capture")
        self.start()
        self.book("w1", 1, init=True)
        self.bind("observer", "obs-1", "q-obs")  # row 2
        with patch.object(Path, "home", return_value=self.root):
            profile = e.parse_profile(self.profile)
            capture.check_binding_row(profile, 2)
            with self.assertRaises(ValueError):  # a lane profile with no lane of its own
                capture.check_binding_row(dict(profile, lane=None), 2)
            # a relative decisions path resolves against the profile's folder, never the working folder
            relative = dict(profile, decisions_path=self.decisions.name)
            capture.check_binding_row(relative, 2, base=self.decisions.parent)
            with self.assertRaises(ValueError):
                capture.check_binding_row(relative, 2)
            with self.assertRaises(ValueError):
                capture.check_binding_row(relative, 2, base=self.root)
        # a bool is not a row number, even where the record would answer for row 1
        fake = type(
            "R",
            (),
            {
                "ok": True,
                "info": {"environment": "synthetic", "bindings": {1: {"role": "observer"}}},
            },
        )()
        with (
            patch.object(capture.e, "verify_decisions", return_value=fake),
            self.assertRaises(ValueError),
        ):
            capture.check_binding_row(dict(profile, decisions_path=str(self.decisions)), True)
        # the CLI passes --binding-row on to run_capture
        seen = {}
        with (
            patch.object(
                capture, "run_capture", lambda *a, **kw: seen.update(kw) or capture.Report()
            ),
            patch.object(capture.shutil, "which", return_value="/bin/aws"),
            patch.object(
                sys,
                "argv",
                [
                    "capture",
                    "run",
                    "--plan",
                    str(self.root / "p"),
                    "--profile",
                    str(self.profile),
                    "--run-dir",
                    str(self.root / "r"),
                    "--binding-row",
                    "2",
                ],
            ),
        ):
            capture.main()
        self.assertEqual(seen.get("binding_row"), 2)

    def test_binding_check_needs_a_defined_lane_and_a_profile_relative_path(self) -> None:
        capture = module("capture")
        self.start()
        self.book("w1", 1, init=True)
        self.bind("observer", "obs-1", "q-obs")  # row 2
        text = self.profile.read_text(encoding="utf-8")
        text = text.replace(
            "observer_identity: observer", "observer_identity: 111111111111/observer-role"
        )
        text = text.replace(f"decisions_path: {self.decisions}", "decisions_path: lab/decisions")
        self.profile.write_text(
            text + "- observer_credential_ref: observer\n- region: test-region\n", encoding="utf-8"
        )
        source = self.root / "plan-source.json"
        source.write_text(
            json.dumps({
                "format": 1,
                "environment": "synthetic",
                "steps": [
                    {"label": "i", "service": "ec2", "verb": "describe-instances", "args": []}
                ],
            })
        )
        frozen = self.root / "plan.json"
        self.assertTrue(capture.plan_freeze(source, frozen).ok)

        def executor(argv, env, timeout):
            return (
                0,
                json.dumps({
                    "Arn": "arn:aws:sts::111111111111:assumed-role/observer-role/s"
                }).encode(),
                b"",
                False,
            )

        with patch.object(Path, "home", return_value=self.root):
            # the relative decisions path resolves against the profile's folder, whatever the working folder is
            self.assertTrue(
                capture.run_capture(
                    frozen, self.profile, self.root / "run-1", executor, binding_row=2
                ).ok
            )
            good = self.profile.read_text(encoding="utf-8")
            # the record is alpha's and the local lane is alpha, but the tracked profile no longer defines alpha
            self.profile.write_text(
                good.replace("- lane: alpha | 6", "- lane: gamma | 4"), encoding="utf-8"
            )
            self.assertFalse(
                capture.run_capture(
                    frozen, self.profile, self.root / "run-2", executor, binding_row=2
                ).ok
            )
            # a malformed lane line still makes it a lane profile: no row, no capture
            self.profile.write_text(
                good.replace("- lane: alpha | 6", "- lane: alpha").replace("- lane: beta | 4", ""),
                encoding="utf-8",
            )
            self.assertFalse(
                capture.run_capture(frozen, self.profile, self.root / "run-3", executor).ok
            )
            calls = []

            def counting(argv, env, timeout):
                return calls.append(argv) or executor(argv, env, timeout)

            # ...and a valid observer row does not rescue it: the lane is not one the tracked profile defines
            self.assertFalse(
                capture.run_capture(
                    frozen, self.profile, self.root / "run-4", counting, binding_row=2
                ).ok
            )
            self.assertEqual(calls, [])

    def epoch_journal(
        self,
        epoch_utc: str | None,
        environment: str = "synthetic",
        started: str = "2000-01-01T00:00:00Z",
    ) -> bytes:
        rows, prev = [], "0" * 64

        def add(**row):
            nonlocal prev
            row.update(format=1, seq=len(rows) + 1, prev=prev)
            row.setdefault("utc", started)
            raw = e.canonical(row) + b"\n"
            rows.append(raw)
            prev = e.sha256_hex(raw)

        add(
            epoch=0,
            kind="note",
            action="start",
            actor="owner",
            environment=environment,
            archive_sha256="none",
            lane="alpha",
        )
        if epoch_utc:
            add(
                epoch=1,
                kind="epoch",
                action="takeover",
                actor="owner",
                decision_row=1,
                token_sha256="a" * 64,
                in_doubt=[],
                utc=epoch_utc,
            )
        return b"".join(rows)

    def test_an_observer_binding_does_not_outlive_its_epoch(self) -> None:
        capture_verify = module("capture_verify")
        row_utc = "2026-12-01T00:00:00Z"
        none, early, late = (
            self.epoch_journal(None),
            self.epoch_journal("2026-11-01T00:00:00Z"),
            self.epoch_journal("2026-12-15T00:00:00Z"),
        )
        at = "2026-12-20T00:00:00Z"
        self.assertTrue(
            capture_verify.binding_in_force(none, "alpha", at, row_utc)
        )  # still epoch 0
        self.assertTrue(
            capture_verify.binding_in_force(early, "alpha", at, row_utc)
        )  # row written after the epoch began
        self.assertFalse(
            capture_verify.binding_in_force(late, "alpha", at, row_utc)
        )  # a takeover happened since
        self.assertTrue(
            capture_verify.binding_in_force(late, "alpha", "2026-12-10T00:00:00Z", row_utc)
        )  # ...but not yet at that time
        with self.assertRaises(ValueError):
            capture_verify.binding_in_force(
                early, "beta", at, row_utc
            )  # a journal of another lane

    def test_capture_run_refuses_a_binding_from_an_earlier_epoch(self) -> None:
        capture = module("capture")
        self.start()
        self.book("w1", 1, init=True)
        self.bind("observer", "obs-1", "q-obs")  # row 2, written now
        with patch.object(Path, "home", return_value=self.root):
            profile = e.parse_profile(self.profile)
            capture.check_binding_row(profile, 2)
            self.journal.unlink()
            self.journal.write_bytes(
                self.epoch_journal("2000-06-01T00:00:00Z")
            )  # epoch began before the row
            capture.check_binding_row(profile, 2)
            self.journal.unlink()
            self.journal.write_bytes(
                self.epoch_journal("2999-01-01T00:00:00Z")
            )  # a later takeover, after "now"
            with (
                patch.object(capture.e, "utc_now", return_value="2999-06-01T00:00:00Z"),
                self.assertRaises(ValueError),
            ):
                capture.check_binding_row(profile, 2)

    def test_capture_verify_needs_the_binding_for_a_lane(self) -> None:
        capture, capture_verify = module("capture"), module("capture_verify")
        self.start()
        self.book("w1", 1, init=True)
        self.bind("observer", "obs-1", "q-obs")  # row 2
        self.bind("reviewer", "rev-1", "q-rev")  # row 3
        source = self.root / "plan-source.json"
        source.write_text(
            json.dumps({
                "format": 1,
                "environment": "synthetic",
                "steps": [
                    {"label": "i", "service": "ec2", "verb": "describe-instances", "args": []}
                ],
            })
        )
        frozen = self.root / "plan.json"
        self.assertTrue(capture.plan_freeze(source, frozen).ok)

        def executor(argv, env, timeout):
            return (
                0,
                json.dumps({
                    "Arn": "arn:aws:sts::111111111111:assumed-role/observer-role/s"
                }).encode(),
                b"",
                False,
            )

        with patch.object(Path, "home", return_value=self.root):
            profile = dict(
                e.parse_profile(self.profile),
                observer_identity="111111111111/observer-role",
                observer_credential_ref="observer",
                expected_identity="111111111111/owner-role",
                region="test-region",
            )
            self.assertTrue(
                capture.run_capture(
                    frozen, profile, self.root / "run-ok", executor, binding_row=2
                ).ok
            )
            plain = dict(profile, lanes={}, missing_required=[], lane=None)
            self.assertTrue(
                capture.run_capture(frozen, plain, self.root / "run-plain", executor).ok
            )  # no lane, no row

        def ok(run, **kw):
            return capture_verify.verify_capture(
                self.root / run,
                frozen,
                **dict(
                    {"lane": "alpha", "decisions": self.decisions, "journal": self.journal}, **kw
                ),
            ).ok

        self.assertTrue(ok("run-ok"))
        self.assertTrue(
            capture_verify.verify_capture(self.root / "run-plain", frozen).ok
        )  # without --lane nothing is required
        self.assertFalse(
            capture_verify.verify_capture(self.root / "run-ok", frozen).ok
        )  # a lane capture verified without --lane
        with patch.object(Path, "home", return_value=self.root):
            sealed = module("capture").seal_capture(
                self.root / "run-ok", self.root / "sealed-ok", profile=with_credential(self.profile)
            )
        self.assertTrue(sealed.ok, sealed.errors)  # the observer can still seal its lane capture
        self.run_tool(
            "capture_verify", "--run-dir", self.root / "run-ok", "--plan", frozen, code=1
        )  # the command line never skips the lane check
        self.run_tool(
            "capture_verify",
            "--run-dir",
            self.root / "run-ok",
            "--plan",
            frozen,
            "--lane",
            "alpha",
            "--decisions",
            self.decisions,
            "--journal",
            self.journal,
        )
        self.assertFalse(ok("run-plain"))  # a lane capture with no binding row
        self.assertFalse(ok("run-ok", lane="beta"))  # another lane
        self.assertFalse(ok("run-ok", decisions=None))  # a lane needs its record and journal
        self.assertFalse(ok("run-ok", journal=None))

    def test_the_lane_binding_check_fails_only_for_its_own_reason(self) -> None:
        capture_verify = module("capture_verify")
        self.start()
        self.book("w1", 1, init=True)
        self.bind("observer", "obs-1", "q-obs")  # row 2
        self.bind("reviewer", "rev-1", "q-rev")  # row 3
        row_utc = e.verify_decisions(self.decisions, lane="alpha").info["rows"][2]
        later = "2999-01-01T00:00:00Z"

        def check(begin_extra, journal):
            path = self.root / "journal-under-check"
            if path.exists():
                path.unlink()
            path.write_bytes(journal)
            begin = {"utc": later, "lane": "alpha", "environment": "synthetic", "binding_row": 2}
            begin.update(begin_extra)
            try:
                capture_verify.check_lane_binding(begin, "alpha", self.decisions, path)
                return True
            except ValueError:
                return False

        plain = self.epoch_journal(None)
        self.assertTrue(check({}, plain))
        self.assertFalse(check({"lane": "beta"}, plain))  # the begin line names another lane
        self.assertFalse(check({"binding_row": 3}, plain))  # a reviewer row, not an observer row
        self.assertFalse(check({"binding_row": "2"}, plain))
        self.assertFalse(check({"environment": "other"}, plain))  # begin says another environment
        self.assertFalse(
            check({"utc": "2000-06-01T00:00:00Z"}, plain)
        )  # the row is newer than the capture
        self.assertFalse(
            check({}, self.epoch_journal(None, environment="other"))
        )  # a journal of another environment
        self.assertFalse(
            check({"environment": "other"}, self.epoch_journal(None, environment="other"))
        )  # journal and begin agree, the record does not
        self.assertFalse(
            check({}, self.epoch_journal(None, started="2999-06-01T00:00:00Z"))
        )  # a journal that started after the capture
        self.assertFalse(
            check({}, self.epoch_journal("2998-01-01T00:00:00Z"))
        )  # a takeover between the row and the capture
        self.assertTrue(
            check({}, self.epoch_journal(row_utc))
        )  # an epoch line in the row's own second
        self.assertTrue(
            check({}, self.epoch_journal("2999-06-01T00:00:00Z"))
        )  # a takeover after the capture began

    def test_capture_run_refuses_a_journal_of_another_environment(self) -> None:
        capture = module("capture")
        self.start()
        self.book("w1", 1, init=True)
        self.bind("observer", "obs-1", "q-obs")  # row 2
        with patch.object(Path, "home", return_value=self.root):
            profile = e.parse_profile(self.profile)
            capture.check_binding_row(profile, 2)
            self.journal.unlink()
            self.journal.write_bytes(
                self.epoch_journal(None, environment="other")
            )  # same lane, another environment
            with self.assertRaises(ValueError):
                capture.check_binding_row(profile, 2)
