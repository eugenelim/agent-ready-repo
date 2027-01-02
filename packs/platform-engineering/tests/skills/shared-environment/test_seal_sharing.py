"""Seal clean-up after a refused write, and the observer-parity limit, size cap and tag check."""

import errno
import importlib.util
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = (
    Path(__file__).resolve().parents[3] / ".apm" / "skills" / "shared-environment" / "scripts"
)

SCRIPT_FILES = {p.stem: p for p in SCRIPTS.glob("*.py")}


def load(name):
    spec = importlib.util.spec_from_file_location(
        "platform_engineering_shared_environment_" + name + "_sharing_test",
        SCRIPT_FILES[name],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


sys.path.insert(0, str(SCRIPTS))
envwrite = load("envwrite")
parity = load("observer_parity")
e = envwrite.e
MAY_REMAIN = "seal folder may remain"
NOT_NEW = "destination is not a new private folder: write seals on a local disk"


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    def write(self, name: str, data: bytes) -> str:
        path = self.root / name
        path.write_bytes(data)
        return str(path)


class SealCleanupTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.subject = self.write("journal", b'{"x":1}\n')
        self.note = self.write("note.txt", b"hello\n")
        self.dest = self.root / "seal"

    def seal(self):
        return envwrite.write_seal(str(self.dest), [self.subject, self.note], subject=self.subject)

    def refuse_with(self, action):
        """Run a seal whose final check first does `action(dest)` and then refuses."""

        def final_check(root):
            action(Path(root))
            return e.Report(errors=["invalid seal"])

        with patch.object(e, "verify_seal", final_check):
            return self.seal()

    def outside(self, names=("journal", "note.txt", "SEAL.json", "SHA256SUMS")) -> Path:
        folder = self.root / "outside"
        folder.mkdir()
        folder.chmod(0o750)
        for name in names:
            (folder / name).write_bytes(b"keep " + name.encode())
            (folder / name).chmod(0o640)
        return folder

    def assert_outside_kept(self, folder: Path, names) -> None:
        for name in names:
            self.assertEqual((folder / name).read_bytes(), b"keep " + name.encode())
            self.assertEqual(stat.S_IMODE((folder / name).stat().st_mode), 0o640)

    def test_a_subject_that_is_not_json_lines_leaves_no_folder(self) -> None:
        text = self.write("plain.txt", b"just some words\n")
        r = envwrite.write_seal(str(self.dest), [text], subject=text)
        self.assertFalse(r.ok)
        self.assertFalse(self.dest.exists() or self.dest.is_symlink())
        self.assertNotIn(MAY_REMAIN, json.dumps(r.errors))

    def test_an_existing_destination_is_refused_and_left_as_it_was(self) -> None:
        self.dest.mkdir()
        (self.dest / "mine").write_bytes(b"mine")
        (self.dest / "mine").chmod(0o640)
        r = self.seal()
        self.assertFalse(r.ok)
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()), ["mine"])
        self.assertEqual(
            ((self.dest / "mine").read_bytes(), stat.S_IMODE((self.dest / "mine").stat().st_mode)),
            (b"mine", 0o640),
        )
        self.assertNotIn(MAY_REMAIN, json.dumps(r.errors))

    def test_a_destination_swapped_for_a_link_leaves_the_linked_folder_alone(self) -> None:
        outside = self.outside()

        def swap(root: Path) -> None:
            root.rename(self.root / "moved")
            root.symlink_to(outside)

        r = self.refuse_with(swap)
        self.assertIn(MAY_REMAIN, r.errors)
        self.assert_outside_kept(outside, ("journal", "note.txt", "SEAL.json", "SHA256SUMS"))
        self.assertEqual(len(list(outside.iterdir())), 4)
        self.assertEqual(stat.S_IMODE(outside.stat().st_mode), 0o750)

    def test_a_destination_swapped_for_another_real_folder_stays(self) -> None:
        def swap(root: Path) -> None:
            root.rename(self.root / "moved")
            root.mkdir(mode=0o700)

        r = self.refuse_with(swap)
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertTrue(self.dest.is_dir() and not self.dest.is_symlink())
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_entries_added_inside_the_folder_are_never_removed(self) -> None:
        outside = self.root / "outside-file"
        outside.write_bytes(b"outside")
        outside.chmod(0o640)
        links = {}

        def add(root: Path) -> None:
            root.chmod(0o700)
            (root / "foreign").write_bytes(b"foreign")
            (root / "foreign").chmod(0o640)
            (root / "soft").symlink_to(outside)
            os.link(outside, root / "hard")
            links["nlink"] = outside.stat().st_nlink

        r = self.refuse_with(add)
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()), ["foreign", "hard", "soft"])
        self.assertEqual(stat.S_IMODE((self.dest / "foreign").stat().st_mode), 0o640)
        self.assertTrue((self.dest / "soft").is_symlink())
        self.assertEqual(outside.read_bytes(), b"outside")
        self.assertEqual(stat.S_IMODE(outside.stat().st_mode), 0o640)
        self.assertEqual(outside.stat().st_nlink, links["nlink"])
        self.assertEqual(stat.S_IMODE((self.dest / "hard").lstat().st_mode), 0o640)

    def test_files_put_over_the_written_names_are_never_removed(self) -> None:
        outside = self.root / "outside-file"
        outside.write_bytes(b"outside")
        outside.chmod(0o640)
        links = {}

        def replace(root: Path) -> None:
            root.chmod(0o700)
            (root / "foreign").write_bytes(b"foreign")
            (root / "foreign").replace(root / "note.txt")
            (root / "journal").unlink()
            os.link(outside, root / "journal")
            links["nlink"] = outside.stat().st_nlink

        r = self.refuse_with(replace)
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()), ["journal", "note.txt"])
        self.assertEqual((self.dest / "note.txt").read_bytes(), b"foreign")
        self.assertEqual(outside.read_bytes(), b"outside")
        self.assertEqual(outside.stat().st_nlink, links["nlink"])

    def test_a_new_folder_that_fails_to_open_is_not_called_a_swap(self) -> None:
        real_open = os.open

        def failing_open(path, flags, *args, **kwargs):
            if kwargs.get("dir_fd") is not None and flags & os.O_DIRECTORY:
                raise OSError(errno.EMFILE, "too many open files")
            return real_open(path, flags, *args, **kwargs)

        with patch.object(envwrite.os, "open", failing_open):
            r = self.seal()
        self.assertEqual(r.errors, ["invalid input", MAY_REMAIN])

    def test_a_plain_refusal_after_the_folder_exists_removes_it(self) -> None:
        r = self.refuse_with(lambda root: None)
        self.assertEqual(r.errors, ["invalid seal"])
        self.assertFalse(self.dest.exists())

    def test_a_failed_clean_up_step_says_the_folder_may_remain(self) -> None:
        with patch.object(envwrite.os, "rmdir", side_effect=OSError):
            r = self.refuse_with(lambda root: None)
        self.assertIn(MAY_REMAIN, r.errors)

    def test_an_error_listing_the_new_folder_removes_it(self) -> None:
        with patch.object(envwrite, "_is_empty", side_effect=OSError):
            r = self.seal()
        self.assertEqual(r.errors, ["invalid input"])
        self.assertFalse(self.dest.exists())

    def test_an_error_reading_the_new_folder_says_it_may_remain(self) -> None:
        real_fstat = os.fstat

        def failing_on_folders(fd):
            st = real_fstat(fd)
            if stat.S_ISDIR(st.st_mode):
                raise OSError
            return st

        with patch.object(envwrite.os, "fstat", failing_on_folders):
            r = self.seal()
        self.assertEqual(r.errors, ["invalid input", MAY_REMAIN])

    def swap_after_mkdir(self, mode: int, content: bool = False, uid_shift: int = 0):
        """Run a seal whose destination is swapped, right after mkdir, for another real folder of
        `mode` (holding one file when `content`); `uid_shift` makes the caller look like another
        owner. Returns the report."""
        real_mkdir = os.mkdir

        def swapping_mkdir(path, *args, **kwargs):
            real_mkdir(path, *args, **kwargs)
            if Path(path) == self.dest or str(path) == self.dest.name:
                self.dest.rename(self.root / "moved")
                real_mkdir(self.dest)
                if content:
                    (self.dest / "keep").write_bytes(b"keep")
                    (self.dest / "keep").chmod(0o640)
                self.dest.chmod(mode)

        real_uid = os.getuid()
        with (
            patch.object(envwrite.os, "mkdir", swapping_mkdir),
            patch.object(envwrite.os, "getuid", lambda: real_uid + uid_shift),
        ):
            return self.seal()

    def assert_refused_untouched(self, r, mode: int, names: list) -> None:
        self.assertFalse(r.ok)
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertIn(NOT_NEW, r.errors)
        self.assertTrue(self.dest.is_dir() and not self.dest.is_symlink())
        self.assertEqual(stat.S_IMODE(self.dest.stat().st_mode), mode)
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()), names)
        for name in names:
            self.assertEqual((self.dest / name).read_bytes(), b"keep")
            self.assertEqual(stat.S_IMODE((self.dest / name).stat().st_mode), 0o640)

    def test_a_swapped_folder_open_to_the_group_is_not_touched(self) -> None:
        self.assert_refused_untouched(self.swap_after_mkdir(0o750), 0o750, [])

    def test_a_swapped_folder_that_is_not_empty_is_not_touched(self) -> None:
        self.assert_refused_untouched(self.swap_after_mkdir(0o700, content=True), 0o700, ["keep"])

    def test_a_swapped_folder_of_another_owner_is_not_touched(self) -> None:
        self.assert_refused_untouched(self.swap_after_mkdir(0o700, uid_shift=1), 0o700, [])

    def test_a_listing_error_never_changes_a_swapped_folder_that_is_not_empty(self) -> None:
        self.addCleanup(lambda: self.dest.chmod(0o700))
        with patch.object(envwrite, "_is_empty", side_effect=OSError):
            r = self.swap_after_mkdir(0o500, content=True)
        self.assertEqual(r.errors, ["invalid input", MAY_REMAIN])
        self.assertEqual(stat.S_IMODE(self.dest.stat().st_mode), 0o500)
        self.assertEqual([p.name for p in self.dest.iterdir()], ["keep"])
        self.assertEqual((self.dest / "keep").read_bytes(), b"keep")

    def test_a_listing_error_never_removes_a_folder_swapped_in_after_the_check(self) -> None:
        def swap_then_fail(dirfd):
            self.dest.rename(self.root / "moved")
            self.dest.mkdir(mode=0o700)
            raise OSError

        with patch.object(envwrite, "_is_empty", swap_then_fail):
            r = self.seal()
        self.assertEqual(r.errors, ["invalid input", MAY_REMAIN])
        self.assertTrue(self.dest.is_dir())
        self.assertTrue((self.root / "moved").is_dir())

    def test_a_link_or_file_swapped_in_after_mkdir_is_not_the_new_folder(self) -> None:
        other = self.root / "other"
        other.mkdir(mode=0o750)
        real_mkdir = os.mkdir
        for make in (lambda p: p.symlink_to(other), lambda p: p.write_bytes(b"x")):

            def swapping_mkdir(path, *args, _make=make, **kwargs):
                real_mkdir(path, *args, **kwargs)
                os.rmdir(path, dir_fd=kwargs.get("dir_fd"))
                _make(self.dest)

            with self.subTest(make=make):
                with patch.object(envwrite.os, "mkdir", swapping_mkdir):
                    r = self.seal()
                self.dest.unlink()
                self.assertIn(MAY_REMAIN, r.errors)
                self.assertIn(NOT_NEW, r.errors)
                self.assertEqual(stat.S_IMODE(other.stat().st_mode), 0o750)
                self.assertEqual(list(other.iterdir()), [])

    def test_a_written_file_changed_in_place_is_never_removed(self) -> None:
        """Same device and inode, other bytes: what a file system that reuses a freed inode
        number can show for a file made later under a written name."""

        def change(root: Path) -> None:
            root.chmod(0o700)
            (root / "note.txt").chmod(0o600)
            (root / "note.txt").write_bytes(b"HELLO\n")  # same length as what was written

        r = self.refuse_with(change)
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertEqual((self.dest / "note.txt").read_bytes(), b"HELLO\n")

    def test_a_link_put_over_a_written_name_is_never_removed(self) -> None:
        outside = self.root / "outside-file"
        outside.write_bytes(b"outside")
        outside.chmod(0o640)

        def link(root: Path) -> None:
            root.chmod(0o700)
            (root / "note.txt").unlink()
            (root / "note.txt").symlink_to(outside)

        r = self.refuse_with(link)
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertTrue((self.dest / "note.txt").is_symlink())
        self.assertEqual(os.readlink(self.dest / "note.txt"), str(outside))
        self.assertEqual(outside.read_bytes(), b"outside")
        self.assertEqual(stat.S_IMODE(outside.stat().st_mode), 0o640)

    def test_a_link_to_the_written_file_put_over_its_name_is_never_removed(self) -> None:
        def link(root: Path) -> None:
            root.chmod(0o700)
            (root / "note.txt").rename(self.root / "moved-note")
            (root / "note.txt").symlink_to(self.root / "moved-note")

        r = self.refuse_with(link)
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertTrue((self.dest / "note.txt").is_symlink())
        self.assertEqual((self.root / "moved-note").read_bytes(), b"hello\n")

    def test_a_hard_link_to_the_written_file_put_back_under_its_name_is_never_removed(
        self,
    ) -> None:
        def relink(root: Path) -> None:
            root.chmod(0o700)
            (root / "note.txt").rename(self.root / "moved-note")
            os.link(self.root / "moved-note", root / "note.txt")

        r = self.refuse_with(relink)
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertEqual((self.dest / "note.txt").read_bytes(), b"hello\n")
        self.assertEqual((self.root / "moved-note").stat().st_nlink, 2)

    def test_a_fifo_put_over_a_written_name_is_kept_without_blocking(self) -> None:
        def fifo(root: Path) -> None:
            root.chmod(0o700)
            (root / "note.txt").unlink()
            os.mkfifo(root / "note.txt", 0o600)

        done: list = []
        worker = threading.Thread(target=lambda: done.append(self.refuse_with(fifo)), daemon=True)
        worker.start()
        worker.join(timeout=10)
        blocked = worker.is_alive()
        if blocked:  # release the reader so a failing run ends instead of hanging
            os.close(os.open(self.dest / "note.txt", os.O_WRONLY | os.O_NONBLOCK))
            worker.join(timeout=10)
        self.assertFalse(blocked, "write_seal blocked on the FIFO")
        r = done[0]
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertTrue(stat.S_ISFIFO((self.dest / "note.txt").lstat().st_mode))

    def test_a_copy_with_the_same_bytes_put_over_a_written_name_is_never_removed(self) -> None:
        def copy(root: Path) -> None:
            root.chmod(0o700)
            (root / "copy").write_bytes((root / "note.txt").read_bytes())
            (root / "copy").replace(root / "note.txt")

        r = self.refuse_with(copy)
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertEqual((self.dest / "note.txt").read_bytes(), b"hello\n")

    def test_a_seal_never_holds_more_than_a_few_files_open(self) -> None:
        names = [self.write(f"f{i:03d}.txt", b"line\n") for i in range(40)]
        real_open, real_close = os.open, os.close
        live: set[int] = set()
        peak = [0]

        def counting_open(*args, **kwargs):
            fd = real_open(*args, **kwargs)
            live.add(fd)
            peak[0] = max(peak[0], len(live))
            return fd

        def counting_close(fd):
            live.discard(fd)
            real_close(fd)

        for refuse in (False, True):
            with self.subTest(refuse=refuse):
                live.clear()
                peak[0] = 0
                dest = self.root / ("many-refused" if refuse else "many")
                final = (lambda root: e.Report(errors=["invalid seal"])) if refuse else None
                with (
                    patch.object(envwrite.os, "open", counting_open),
                    patch.object(envwrite.os, "close", counting_close),
                    patch.object(e, "verify_seal", final or e.verify_seal),
                ):
                    r = envwrite.write_seal(str(dest), names)
                self.assertEqual(r.ok, not refuse, r.errors)
                self.assertLessEqual(peak[0], 4)
                self.assertEqual(live, set())

    def test_a_write_error_never_removes_a_file_put_over_the_name_being_written(self) -> None:
        real_fsync = os.fsync
        calls = []

        def replacing_fsync(fd):
            calls.append(fd)
            if len(calls) == 2:
                ino = os.fstat(fd).st_ino
                target = next(p for p in self.dest.iterdir() if p.stat().st_ino == ino)
                (self.root / "foreign").write_bytes(b"foreign")
                (self.root / "foreign").replace(target)
                raise OSError("disk full")
            real_fsync(fd)

        with patch.object(envwrite.os, "fsync", replacing_fsync):
            r = self.seal()
        self.assertIn(MAY_REMAIN, r.errors)
        kept = [p for p in self.dest.iterdir() if p.read_bytes() == b"foreign"]
        self.assertEqual(len(kept), 1)

    def test_a_write_error_never_removes_a_name_put_back_as_a_hard_link(self) -> None:
        real_fsync = os.fsync
        calls = []
        moved = self.root / "moved-out"

        def relinking_fsync(fd):
            calls.append(fd)
            if len(calls) == 2:
                ino = os.fstat(fd).st_ino
                target = next(p for p in self.dest.iterdir() if p.stat().st_ino == ino)
                target.rename(moved)
                os.link(moved, target)
                raise OSError("disk full")
            real_fsync(fd)

        with patch.object(envwrite.os, "fsync", relinking_fsync):
            r = self.seal()
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertEqual(moved.stat().st_nlink, 2)

    def fail_second_fsync(self, action) -> object:
        """Run a seal whose second `fsync` does `action(path of the file being written)` and
        then fails. Returns the report."""
        real_fsync = os.fsync
        calls = []

        def failing_fsync(fd):
            calls.append(fd)
            if len(calls) == 2:
                ino = os.fstat(fd).st_ino
                action(next(p for p in self.dest.iterdir() if p.stat().st_ino == ino))
                raise OSError("disk full")
            real_fsync(fd)

        with patch.object(envwrite.os, "fsync", failing_fsync):
            return self.seal()

    def test_a_write_error_never_removes_a_file_changed_in_place(self) -> None:
        kept = {}

        def change(path: Path) -> None:  # other bytes of the same length, same inode
            kept["name"] = path.name
            kept["data"] = bytes(255 - b for b in path.read_bytes())
            path.write_bytes(kept["data"])

        r = self.fail_second_fsync(change)
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertEqual((self.dest / kept["name"]).read_bytes(), kept["data"])

    def test_a_write_error_never_removes_a_link_put_over_the_name(self) -> None:
        kept = {}

        def link(path: Path) -> None:
            kept["name"] = path.name
            path.rename(self.root / "moved-out")
            path.symlink_to(self.root / "moved-out")

        r = self.fail_second_fsync(link)
        self.assertIn(MAY_REMAIN, r.errors)
        self.assertTrue((self.dest / kept["name"]).is_symlink())

    def test_a_write_error_after_a_file_was_written_removes_the_folder(self) -> None:
        calls = []
        real_fsync = os.fsync

        def failing_fsync(fd):
            calls.append(fd)
            if len(calls) == 2:
                raise OSError("disk full")
            real_fsync(fd)

        with patch.object(envwrite.os, "fsync", failing_fsync):
            r = self.seal()
        self.assertFalse(r.ok)
        self.assertGreaterEqual(len(calls), 2)
        self.assertFalse(self.dest.exists() or self.dest.is_symlink())
        self.assertNotIn(MAY_REMAIN, json.dumps(r.errors))

    def test_a_good_seal_is_still_written(self) -> None:
        r = self.seal()
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(stat.S_IMODE(self.dest.stat().st_mode), 0o500)


class ParityTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.run = self.root / "run"
        self.run.mkdir()
        rows = [
            {"kind": "identity", "verb": "get-caller-identity"},
            {"kind": "call", "verb": "describe-instances"},
        ]
        (self.run / "chain.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))

    def events(
        self,
        tag="observer-role",
        pad=0,
        names=("GetCallerIdentity", "DescribeInstances"),
        session="s",
        principal=None,
    ):
        """Write an events file whose rows are by `principal`, by default the assumed role `tag`
        with session `session`."""
        who = principal or "arn:aws:sts::111111111111:assumed-role/" + tag + "/" + session
        rows = [{"EventId": str(i), "EventName": n, "Username": who} for i, n in enumerate(names)]
        if pad:
            rows[0]["Padding"] = "x" * pad
        return self.write("events.json", json.dumps({"Events": rows}).encode())

    def test_an_events_file_over_one_mebibyte_gives_a_report(self) -> None:
        path = self.events(pad=(1 << 20) + 10)
        self.assertGreater(Path(path).stat().st_size, 1 << 20)
        r = parity.parity(path, self.run, "observer-role")
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(r.warnings, [])

    def test_a_file_over_the_size_cap_is_refused_before_parsing(self) -> None:
        path = self.write("big.json", b"{" + b"x" * 300)  # not JSON: only the cap can name it
        with patch.object(parity.e, "CAPTURE_FILE_LIMIT", 100):
            r = parity.parity(path, self.run, "observer-role")
        self.assertEqual(r.errors, ["events file too large"])

    def test_a_linked_events_file_is_refused_like_any_unreadable_one(self) -> None:
        link = self.root / "link.json"
        link.symlink_to(self.events())
        r = parity.parity(link, self.run, "observer-role")
        self.assertEqual(r.errors, ["invalid input"])

    def test_a_file_that_grows_after_the_size_check_is_never_read_past_the_cap(self) -> None:
        path = self.events(pad=400)
        real_fstat = os.fstat

        def small_fstat(fd):
            st = real_fstat(fd)
            return os.stat_result((st.st_mode, *st[1:6], 1, *st[7:]))

        real_read = os.read
        asked: list[int] = []

        events_ino = Path(path).stat().st_ino

        def counting_read(fd, size):
            if real_fstat(fd).st_ino == events_ino:
                asked.append(size)
            return real_read(fd, size)

        with (
            patch.object(parity.e, "CAPTURE_FILE_LIMIT", 100),
            patch.object(parity.os, "fstat", small_fstat),
            patch.object(parity.os, "read", counting_read),
        ):
            r = parity.parity(path, self.run, "observer-role")
        self.assertEqual(r.errors, ["events file too large"])
        self.assertLessEqual(sum(asked), 101)

    def test_a_file_at_the_cap_is_read(self) -> None:
        path = self.events()
        with patch.object(parity.e, "CAPTURE_FILE_LIMIT", Path(path).stat().st_size):
            self.assertTrue(parity.parity(path, self.run, "observer-role").ok)

    def test_a_tag_that_matches_no_event_is_refused(self) -> None:
        r = parity.parity(self.events(tag="someone-else"), self.run, "observer-role")
        self.assertEqual(r.errors, ["no event matches the observer tag"])

    def test_a_tag_that_is_only_part_of_the_role_name_matches_nothing(self) -> None:
        r = parity.parity(self.events(tag="observer-role-2"), self.run, "observer-role")
        self.assertEqual(r.errors, ["no event matches the observer tag"])
        r = parity.parity(self.events(tag="observer-role"), self.run, "observer")
        self.assertEqual(r.errors, ["no event matches the observer tag"])

    def test_a_session_name_equal_to_the_tag_is_not_the_observer(self) -> None:
        path = self.events(tag="other-role", session="observer-role")
        r = parity.parity(path, self.run, "observer-role")
        self.assertEqual(r.errors, ["no event matches the observer tag"])

    def test_a_role_name_that_only_ends_with_the_tag_is_not_the_observer(self) -> None:
        r = parity.parity(self.events(tag="x-observer-role"), self.run, "observer-role")
        self.assertEqual(r.errors, ["no event matches the observer tag"])

    def test_an_iam_user_named_like_the_tag_is_not_the_observer(self) -> None:
        for user in ("user/observer-role", "user/observer-role/example-user"):
            with self.subTest(user=user):
                path = self.events(principal="arn:aws:iam::111111111111:" + user)
                r = parity.parity(path, self.run, "observer-role")
                self.assertEqual(r.errors, ["no event matches the observer tag"])

    def lookup_events(self, names=("GetCallerIdentity", "DescribeInstances")):
        """Write events in the `aws cloudtrail lookup-events` shape: `Username` holds only the
        session name and the role ARN is only in `CloudTrailEvent.userIdentity.arn`."""
        arn = "arn:aws:sts::111111111111:assumed-role/observer-role/s"
        inner = {"userIdentity": {"type": "AssumedRole", "arn": arn}}
        rows = [
            {
                "EventId": str(i),
                "EventName": n,
                "Username": "s",
                "CloudTrailEvent": json.dumps({**inner, "eventName": n}),
            }
            for i, n in enumerate(names)
        ]
        return self.write("events.json", json.dumps({"Events": rows}).encode())

    def test_the_role_in_the_cloudtrail_event_alone_matches(self) -> None:
        r = parity.parity(self.lookup_events(), self.run, "observer-role")
        self.assertTrue(r.ok, r.errors)
        self.assertEqual(r.warnings, [])

    def test_a_call_outside_capture_is_found_from_the_cloudtrail_event_alone(self) -> None:
        path = self.lookup_events(names=("GetCallerIdentity", "DescribeInstances", "DeleteBucket"))
        r = parity.parity(path, self.run, "observer-role")
        self.assertEqual(r.errors, ["observer events outside capture"])
        self.assertEqual(r.info["findings"], [{"event_id": "2", "event_name": "DeleteBucket"}])

    def test_the_role_in_a_records_user_identity_alone_matches(self) -> None:
        arn = "arn:aws:sts::111111111111:assumed-role/observer-role/s"
        rows = [
            {
                "eventID": str(i),
                "eventName": n,
                "userIdentity": {"type": "AssumedRole", "arn": arn},
            }
            for i, n in enumerate(("GetCallerIdentity", "DescribeInstances", "DeleteBucket"))
        ]
        path = self.write("events.json", json.dumps({"Records": rows}).encode())
        r = parity.parity(path, self.run, "observer-role")
        self.assertEqual(r.errors, ["observer events outside capture"])
        self.assertEqual(r.info["findings"], [{"event_id": "2", "event_name": "DeleteBucket"}])

    def test_no_match_is_fine_when_the_chain_has_no_call_or_identity_row(self) -> None:
        (self.run / "chain.jsonl").write_text(json.dumps({"kind": "start"}) + "\n")
        r = parity.parity(self.events(tag="someone-else"), self.run, "observer-role")
        self.assertTrue(r.ok, r.errors)


class Python39Tests(unittest.TestCase):
    def test_no_script_needs_python_3_10_to_import(self) -> None:
        """The skill supports Python 3.9, which evaluates annotations at definition time: a
        `X | Y` annotation needs `from __future__ import annotations`. This guard covers
        annotations only; a `X | Y` type alias outside one fails on 3.9 even with that import."""
        import ast

        for path in sorted(SCRIPTS.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            future = any(
                isinstance(n, ast.ImportFrom)
                and n.module == "__future__"
                and any(a.name == "annotations" for a in n.names)
                for n in tree.body
            )
            annotations = [
                a
                for n in ast.walk(tree)
                for a in (
                    [
                        n.returns,
                        *[
                            x.annotation
                            for x in n.args.posonlyargs
                            + n.args.args
                            + n.args.kwonlyargs
                            + [v for v in (n.args.vararg, n.args.kwarg) if v]
                        ],
                    ]
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                    else [n.annotation]
                    if isinstance(n, ast.AnnAssign)
                    else []
                )
                if a is not None
            ]
            union = any(
                isinstance(x, ast.BinOp) and isinstance(x.op, ast.BitOr)
                for a in annotations
                for x in ast.walk(a)
            )
            with self.subTest(script=path.name):
                self.assertFalse(union and not future)
