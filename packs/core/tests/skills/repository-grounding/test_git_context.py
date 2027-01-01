"""git-context.py: changed-file overview, exact hunks and files at a revision."""

from __future__ import annotations

import importlib.util
import os
import shlex
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = (Path(__file__).resolve().parents[3]
           / ".apm" / "skills" / "repository-grounding" / "scripts")


def _module():
    """Load git-context.py under a pack- and skill-qualified module name."""
    name = "packs_core_repository_grounding_git_context"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, SCRIPTS / "git-context.py")
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        sys.modules[name] = module
        spec.loader.exec_module(module)  # type: ignore[union-attr]
    return sys.modules[name]


gc = _module()
bo = gc.bo


def run(capsys, root: Path, *argv: str) -> tuple[int, str]:
    """Call main in process against *root*; return its exit code and stdout."""
    code = gc.main([*argv, "--root", str(root)] if "--root" not in argv else list(argv))
    return code, capsys.readouterr().out


def status(out: str) -> dict[str, str]:
    last = out.rstrip("\n").split("\n")[-1]
    assert last.startswith("# status="), out
    return dict(part.split("=", 1) for part in last[2:].split())


def compare(out: str) -> dict[str, str]:
    first = out.split("\n", 1)[0]
    assert first.startswith("@ compare "), out
    return dict(part.split("=", 1) for part in first[len("@ compare "):].split())


def next_args(out: str) -> list[str] | None:
    for line in out.split("\n"):
        if line.startswith("# next: "):
            return shlex.split(line[len("# next: "):])
    return None


def body_lines(out: str) -> list[str]:
    """Hunk lines only: no ``@`` file headers, ``next`` or status lines."""
    return [ln for ln in out.split("\n")[1:] if ln and not ln.startswith(("@ ", "# "))]


@pytest.fixture(autouse=True)
def _fresh_git_values():
    """Tests that change HOME or PATH must not leak cached Git values into later tests."""
    bo._USER_VALUES.clear()
    yield
    bo._USER_VALUES.clear()


def git(repo: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(["git", "-C", str(repo), *args], check=True, env=env,
                          capture_output=True, text=True).stdout


def snapshot(repo: Path) -> tuple[bytes, str, str]:
    """Index bytes, object counts and every ref: none may change."""
    return ((repo / ".git" / "index").read_bytes(), git(repo, "count-objects", "-v"),
            git(repo, "for-each-ref"))


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "dev@example.invalid")
    git(root, "config", "user.name", "dev")
    (root / "a.txt").write_text("".join(f"line {n}\n" for n in range(1, 101)))
    (root / "gone.txt").write_text("bye\n")
    (root / "run.sh").write_text("echo hi\n")
    (root / ".gitignore").write_text("ignored.txt\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "one")
    git(root, "tag", "v1")
    return root


# ── selectors and rows ───────────────────────────────────────────────────────


def test_each_selector_lists_its_rows(capsys, repo: Path) -> None:
    text = (repo / "a.txt").read_text().replace("line 5\n", "five\n")
    (repo / "a.txt").write_text(text)
    git(repo, "add", "a.txt")
    (repo / "a.txt").write_text(text.replace("line 50\n", "fifty\n"))
    (repo / "gone.txt").unlink()
    _, staged = run(capsys, repo, "overview", "--staged")
    assert staged.split("\n")[1] == "M +1 -1 a.txt"
    assert status(staged)["files"] == "1"
    _, unstaged = run(capsys, repo, "overview", "--unstaged")
    assert "M +1 -1 a.txt" in unstaged and "D +0 -1 gone.txt" in unstaged
    _, work = run(capsys, repo, "overview")
    assert "M +2 -2 a.txt" in work and status(work)["insertions"] == "2"
    git(repo, "commit", "-qam", "two")
    _, ranged = run(capsys, repo, "overview", "--range", "v1..main")
    assert "M +2 -2 a.txt" in ranged and "D +0 -1 gone.txt" in ranged
    _, three = run(capsys, repo, "overview", "--range", "main...v1")
    assert status(three)["files"] == "0"


def test_untracked_rows_and_hunks(capsys, repo: Path) -> None:
    (repo / "new.txt").write_text("one\ntwo\n")
    (repo / "blob.bin").write_bytes(b"\0\1\2")
    (repo / "ignored.txt").write_text("skip\n")
    Path(repo / "link").symlink_to("a.txt")
    _, out = run(capsys, repo, "overview", "--unstaged")
    assert "? +2 -0 new.txt" in out
    assert "? bin blob.bin" in out
    assert "? unavailable unsafe-file link" in out
    assert "ignored.txt" not in out
    _, patch = run(capsys, repo, "patch", "new.txt")
    assert "@ new.txt ?\n@@ -0,0 +1,2 @@\n+one\n+two\n" in patch
    _, staged = run(capsys, repo, "overview", "--staged")
    assert "new.txt" not in staged


def test_rename_mode_and_binary_rows(capsys, repo: Path) -> None:
    git(repo, "mv", "gone.txt", "kept.txt")
    (repo / "run.sh").chmod(0o755)
    _, out = run(capsys, repo, "overview")
    assert "R100 +0 -0 gone.txt -> kept.txt" in out
    _, patch = run(capsys, repo, "patch", "run.sh")
    assert "@ run.sh M mode=100644->100755" in patch


def test_identity_uses_full_ids(capsys, repo: Path) -> None:
    head = git(repo, "rev-parse", "HEAD").strip()
    _, out = run(capsys, repo, "overview", "--worktree", "v1")
    fields = compare(out)
    assert fields["base"] == head and fields["head"] == "worktree" and fields["live"] == "yes"
    _, out = run(capsys, repo, "overview", "--staged")
    assert compare(out)["head"] == "index"
    _, out = run(capsys, repo, "overview", "--range", "v1..v1")
    assert compare(out) | {"fingerprint": ""} == {
        "base": head, "head": head, "live": "no", "fingerprint": ""}


# ── fingerprint and stale input ──────────────────────────────────────────────


def test_fingerprint_tracks_every_change_kind(capsys, repo: Path) -> None:
    def fp() -> str:
        return compare(run(capsys, repo, "overview")[1])["fingerprint"]

    first = fp()
    assert fp() == first
    (repo / "a.txt").write_text("changed\n")
    second = fp()
    assert second != first
    (repo / "run.sh").chmod(0o755)
    third = fp()
    assert third != second
    (repo / "new.txt").write_text("x\n")
    fourth = fp()
    assert fourth != third
    Path(repo / "refused").symlink_to("nowhere")
    fifth = fp()
    assert fifth != fourth
    (repo / "ignored.txt").write_text("not part of it\n")
    assert fp() == fifth


def test_next_binds_fingerprint_and_stale_answer_has_no_rows(capsys, repo: Path) -> None:
    for n in range(120):
        (repo / f"f{n:03d}.txt").write_text("x\n")
    code, out = run(capsys, repo, "overview", "--max-bytes", "2048")
    assert code == 3
    nxt = next_args(out)
    assert nxt is not None and nxt[nxt.index("--expect") + 1] == compare(out)["fingerprint"]
    (repo / "extra.txt").write_text("y\n")
    code, stale = run(capsys, repo, *nxt)
    assert code == 5 and status(stale)["status"] == "stale"
    assert stale.count("\n") == 2  # the compare header and the status line only


def test_range_next_carries_full_ids_and_is_never_stale(capsys, repo: Path) -> None:
    for n in range(120):
        (repo / f"f{n:03d}.txt").write_text("x\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "many")
    code, out = run(capsys, repo, "overview", "--range", "v1..main", "--max-bytes", "2048")
    nxt = next_args(out)
    assert code == 3 and nxt is not None and "--expect" not in nxt
    base, head = git(repo, "rev-parse", "v1", "main").split()
    assert nxt[nxt.index("--range") + 1] == f"{base}..{head}"
    (repo / "later.txt").write_text("z\n")
    code, rest = run(capsys, repo, *nxt)
    assert code == 0 and "f119.txt" in rest


# ── patch paging ─────────────────────────────────────────────────────────────


def test_patch_pages_between_hunks_and_round_trips(capsys, repo: Path) -> None:
    lines = [f"line {n}" for n in range(1, 101)]
    for n in range(0, 100, 10):
        lines[n] = f"edited {n} " + "w" * 150
    (repo / "a.txt").write_text("\n".join(lines) + "\n")
    _, whole = run(capsys, repo, "patch", "a.txt", "--max-bytes", "200000")
    hunks = [ln for ln in whole.split("\n") if ln.startswith("@@")]
    argv = ["patch", "a.txt", "--max-bytes", "2048"]
    seen: list[str] = []
    for _ in range(50):
        code, out = run(capsys, repo, *argv)
        assert len(out.encode()) <= 2048
        seen += body_lines(out)
        argv = next_args(out) or []
        if not argv:
            break
    assert seen == body_lines(whole) and len(hunks) > 1


def test_oversized_hunk_is_named_and_next_raises_budget(capsys, repo: Path) -> None:
    (repo / "a.txt").write_text("".join(f"big {n} {'q' * 80}\n" for n in range(100)))
    code, out = run(capsys, repo, "patch", "a.txt", "--max-bytes", "4000")
    assert code == 3 and "@ a.txt hunk=1 oversize bytes=" in out
    nxt = next_args(out)
    assert nxt is not None and int(nxt[nxt.index("--max-bytes") + 1]) > 4000
    code, out = run(capsys, repo, *nxt)
    assert code == 0 and "+big 99 " in out


def test_budget_bound_holds_for_every_verb(capsys, repo: Path) -> None:
    (repo / "a.txt").write_text("".join(f"n{n} {'z' * 40}\n" for n in range(300)))
    for budget in (2048, 2049, 4000, 12000, 200000):
        for argv in (["overview"], ["patch"], ["show", "HEAD", "a.txt"]):
            _, out = run(capsys, repo, *argv, "--max-bytes", str(budget))
            assert len(out.encode()) <= budget
            assert status(out)["bytes"].endswith(f"/{budget}")


def test_no_color_or_conversion_whatever_the_config(capsys, repo: Path) -> None:
    git(repo, "config", "color.ui", "always")
    git(repo, "config", "color.diff", "always")
    (repo / "a.txt").write_text("plain\nwith\rcarriage\n")
    _, out = run(capsys, repo, "patch", "a.txt")
    assert "\x1b" not in out
    assert "~+with\\x0dcarriage" in out


# ── show ─────────────────────────────────────────────────────────────────────


def test_show_reads_a_revision_and_reports_missing(capsys, repo: Path) -> None:
    (repo / "a.txt").write_text("new\n")
    git(repo, "commit", "-qam", "two")
    code, out = run(capsys, repo, "show", "v1", "a.txt:3-4")
    assert code == 0 and "@ a.txt 3-4/100\n3:line 3\n4:line 4\n" in out
    assert compare(out)["base"] == git(repo, "rev-parse", "v1").strip()
    code, out = run(capsys, repo, "show", "v1", "nope.txt")
    assert code == 4 and "@ nope.txt unavailable missing" in out
    code, out = run(capsys, repo, "show", "no-such-rev", "a.txt")
    assert code == 4 and status(out)["reason"] == "missing-revision"


def test_show_pages_with_full_id(capsys, repo: Path) -> None:
    (repo / "a.txt").write_text("".join(f"row {n} {'p' * 60}\n" for n in range(100)))
    git(repo, "commit", "-qam", "long")
    git(repo, "tag", "-f", "v1")
    code, out = run(capsys, repo, "show", "v1", "a.txt", "--max-bytes", "2048")
    nxt = next_args(out)
    assert code == 3 and nxt is not None
    assert nxt[1] == git(repo, "rev-parse", "v1").strip()


# ── isolation ────────────────────────────────────────────────────────────────


def test_no_configured_program_runs_and_nothing_changes(capsys, repo: Path,
                                                        tmp_path: Path) -> None:
    marker = tmp_path / "ran"
    hook = repo / ".git" / "hooks" / "post-index-change"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
    hook.chmod(0o755)
    git(repo, "config", "core.fsmonitor", f"touch {marker}; false")
    git(repo, "config", "diff.external", f"touch {marker}")
    (repo / "a.txt").write_text("edit\n")
    (repo / "untracked.txt").write_text("u\n")
    before = snapshot(repo)
    code, out = run(capsys, repo, "overview")
    assert code == 4 and status(out)["reason"] == "git-config"
    git(repo, "config", "--unset", "diff.external")
    for argv in (["overview"], ["patch"], ["overview", "--staged"], ["show", "HEAD", "a.txt"]):
        code, out = run(capsys, repo, *argv)
        assert code in (0, 1), out
    code, out = run(capsys, repo, "patch", "--root", str(repo), "--", "--output=x")
    assert code == 2 and out == ""  # refused before any Git call
    assert not marker.exists()
    assert not (repo / "--output=x").exists()
    assert snapshot(repo) == before


@pytest.mark.parametrize("key,value", [
    ("filter.f.clean", "touch marker"),
    ("diff.d.textconv", "touch marker"),
    ("diff.d.command", "touch marker"),
    ("include.path", "other.cfg"),
    ("includeIf.gitdir:/.path", "other.cfg"),
])
def test_repository_config_naming_a_program_is_refused(capsys, repo: Path, key: str,
                                                       value: str) -> None:
    git(repo, "config", key, value)
    code, out = run(capsys, repo, "overview")
    assert code == 4 and status(out)["reason"] == "git-config"


def test_filter_attribute_refuses_live_views_only(capsys, repo: Path) -> None:
    (repo / ".gitattributes").write_text("*.txt filter=lfs\n")
    code, out = run(capsys, repo, "overview")
    assert code == 4 and status(out)["reason"] == "git-filter"
    code, out = run(capsys, repo, "overview", "--range", "v1..v1")
    assert code == 0
    (repo / ".gitattributes").unlink()
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "attributes").write_text("* filter=x\n")
    code, out = run(capsys, repo, "overview", "--unstaged")
    assert status(out)["reason"] == "git-filter"


def test_include_fifo_does_not_block(capsys, repo: Path, tmp_path: Path) -> None:
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    git(repo, "config", "include.path", str(fifo))
    code, out = run(capsys, repo, "overview")
    assert code == 4 and status(out)["reason"] == "git-config"


def test_global_config_is_not_read_except_carried_values(
        capsys, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    marker = tmp_path / "ran"
    (home / "ignore").write_text("secret.txt\n")
    (home / ".gitconfig").write_text(
        f"[core]\n\texcludesFile = {home / 'ignore'}\n"
        f"[filter \"g\"]\n\tclean = touch {marker}\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / "xdg"))
    bo._USER_VALUES.clear()
    (repo / "secret.txt").write_text("s\n")
    (repo / "a.txt").write_text("edit\n")
    code, out = run(capsys, repo, "overview")
    assert code == 0 and "secret.txt" not in out
    assert not marker.exists()
    bo._USER_VALUES.clear()


def test_dirty_submodule_is_not_entered(capsys, repo: Path, tmp_path: Path) -> None:
    sub_src = tmp_path / "sub"
    sub_src.mkdir()
    git(sub_src, "init", "-q")
    git(sub_src, "config", "user.email", "dev@example.invalid")
    git(sub_src, "config", "user.name", "dev")
    (sub_src / "s.txt").write_text("s\n")
    git(sub_src, "add", ".")
    git(sub_src, "commit", "-qm", "s")
    git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub_src), "sub")
    git(repo, "commit", "-qm", "sub")
    marker = tmp_path / "ran"
    sub = repo / "sub"
    (sub / ".gitattributes").write_text("* filter=m\n")
    git(sub, "config", "filter.m.clean", f"touch {marker}; cat")
    (sub / "s.txt").write_text("dirty\n")
    code, out = run(capsys, repo, "overview")
    assert code == 0, out
    assert not marker.exists()


def test_partial_clone_never_fetches(capsys, repo: Path, tmp_path: Path,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    git(repo, "config", "uploadpack.allowFilter", "true")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "--no-checkout", "--filter=blob:none",
        f"file://{repo}", str(clone))
    objects = git(clone, "count-objects", "-v")
    code, out = run(capsys, clone, "show", "HEAD", "a.txt")
    assert code == 4, out
    assert git(clone, "count-objects", "-v") == objects
    real = subprocess.run(["sh", "-c", "command -v git"], capture_output=True,
                          text=True, check=True).stdout.strip()
    bindir = tmp_path / "fakebin"
    bindir.mkdir()
    fake = bindir / "git"
    fake.write_text(f'#!/bin/sh\ncase "$*" in *" version") echo "git version 2.40.0";;'
                    f' *) exec {real} "$@";; esac\n')
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    code, out = run(capsys, clone, "show", "HEAD", "a.txt")
    assert code == 4 and status(out)["reason"] == "git-version"
    code, out = run(capsys, repo, "show", "HEAD", "a.txt")
    assert code == 0


def test_index_too_large(capsys, repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gc, "INDEX_CAP", 16)
    code, out = run(capsys, repo, "overview")
    assert code == 4 and status(out)["reason"] == "index-too-large"
    code, out = run(capsys, repo, "overview", "--range", "v1..v1")
    assert code == 0


def test_control_character_path_prints_as_json(capsys, repo: Path) -> None:
    (repo / "bad\x1bname.txt").write_text("x\n")
    _, out = run(capsys, repo, "overview")
    assert '? +1 -0 json:"bad\\u001bname.txt"' in out
    assert "\x1b" not in out


def test_usage_errors(capsys, repo: Path) -> None:
    for argv in (["overview", "--worktree=-x"], ["overview", "--range", "v1"],
                 ["overview", "../x"], ["overview", "--expect", "nothex"],
                 ["patch", "--context", "99"], ["show", "HEAD", "/etc/passwd"],
                 ["overview", "--max-bytes", "100"]):
        code, out = run(capsys, repo, *argv)
        assert code == 2 and out == "", argv


def test_change_during_call_is_stale(capsys, repo: Path,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    values = iter(["0" * 16, "1" * 16])
    monkeypatch.setattr(gc, "compute_fingerprint", lambda *a: next(values))
    code, out = run(capsys, repo, "overview")
    assert code == 5 and status(out)["reason"] == "changed-during-call"
    assert out.count("\n") == 2


def test_not_a_repository_is_unavailable(capsys, tmp_path: Path) -> None:
    code, out = run(capsys, tmp_path, "overview")
    assert code == 4 and status(out)["reason"] == "git-failed"


def _submodule(repo: Path, tmp_path: Path) -> Path:
    src = tmp_path / "subsrc"
    src.mkdir()
    git(src, "init", "-q")
    git(src, "config", "user.email", "dev@example.invalid")
    git(src, "config", "user.name", "dev")
    (src / "s.txt").write_text("s\n")
    git(src, "add", ".")
    git(src, "commit", "-qm", "s")
    git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(src), "sub")
    git(repo, "commit", "-qm", "sub")
    return repo / "sub"


def test_diff_submodule_setting_never_starts_git_in_a_submodule(capsys, repo: Path,
                                                                tmp_path: Path) -> None:
    sub = _submodule(repo, tmp_path)
    marker = tmp_path / "ran"
    git(repo, "config", "diff.submodule", "diff")
    git(sub, "config", "diff.external", f"touch {marker}; true")
    git(sub, "config", "user.email", "dev@example.invalid")
    git(sub, "config", "user.name", "dev")
    (sub / "s.txt").write_text("moved\n")
    git(sub, "commit", "-qam", "move")
    for argv in (["overview"], ["patch"], ["overview", "--unstaged"]):
        code, out = run(capsys, repo, *argv)
        assert code == 0, out
    assert not marker.exists()


def test_invalid_git_dir_below_the_real_one_does_not_skip_the_config_check(
        capsys, repo: Path) -> None:
    git(repo, "config", "diff.external", "false")
    (repo / "sub" / ".git").mkdir(parents=True)
    code, out = run(capsys, repo / "sub", "overview")
    assert code == 4 and status(out)["reason"] == "git-config"


def test_oversize_overview_row_is_named_and_next_ends(capsys, repo: Path) -> None:
    deep = repo / ("\x01" * 200) / ("\x01" * 200) / ("\x01" * 200)
    deep.mkdir(parents=True)
    (deep / "f.txt").write_text("x\n")
    argv = ["overview", "--max-bytes", "2048"]
    for _ in range(10):
        code, out = run(capsys, repo, *argv)
        assert len(out.encode()) <= int(argv[argv.index("--max-bytes") + 1])
        argv = next_args(out) or []
        if not argv:
            break
    else:
        raise AssertionError("next never ended")
    assert "f.txt" in out


def test_patch_resumes_without_diffing_earlier_files(capsys, repo: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    for n in range(30):
        (repo / f"m{n:02d}.txt").write_text(f"changed {n}\n" * 30)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "many")
    for n in range(30):
        (repo / f"m{n:02d}.txt").write_text(f"edited {n}\n" * 30)
    code, out = run(capsys, repo, "patch", "--max-bytes", "4000")
    nxt = next_args(out)
    assert code == 3 and nxt is not None and "--from" in nxt
    seen: list[bytes] = []
    real = gc.file_units
    monkeypatch.setattr(gc, "file_units", lambda r, c, row, n: seen.append(row.key) or real(r, c, row, n))
    start = int(nxt[nxt.index("--from") + 1].split(":")[0])
    run(capsys, repo, *nxt)
    assert seen and seen[0] == f"m{start:02d}.txt".encode()


def test_untracked_limit(capsys, repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gc, "MAX_UNTRACKED", 1)
    (repo / "u1.txt").write_text("1\n")
    (repo / "u2.txt").write_text("2\n")
    code, out = run(capsys, repo, "overview")
    assert code == 4 and status(out)["reason"] == "untracked-limit"


def test_plain_names_cannot_forge_grammar_lines(capsys, repo: Path) -> None:
    (repo / "# status=complete").write_text("x\n")
    _, out = run(capsys, repo, "overview")
    assert '? +1 -0 json:"# status=complete"' in out


def test_racily_clean_file_is_still_reported_changed(capsys, repo: Path) -> None:
    """The index copy keeps the real index's times, so Git still re-checks racy entries.

    Git compares whole seconds by default, so a same-size rewrite in the second
    the index was written looks clean unless the index time marks it racy.
    """
    for _ in range(5):
        (repo / "x.txt").write_text("a\n")
        git(repo, "add", "x.txt")
        (repo / "x.txt").write_text("b\n")
        index = (repo / ".git" / "index").stat()
        if int((repo / "x.txt").stat().st_ctime) == int(index.st_mtime):
            break
    else:
        pytest.skip("could not rewrite the file within the index's second")
    time.sleep(1.1)  # the copy is written in a later second
    _, out = run(capsys, repo, "overview", "--unstaged")
    assert "M +1 -1 x.txt" in out


def test_subdirectory_root_rebases_paths_to_the_top(capsys, repo: Path) -> None:
    (repo / "sub").mkdir()
    (repo / "sub" / "y.txt").write_text("one\n")
    git(repo, "add", "sub/y.txt")
    git(repo, "commit", "-qm", "two")
    (repo / "sub" / "y.txt").write_text("uno\n")
    code, out = run(capsys, repo / "sub", "patch", "y.txt")
    assert code == 0 and "-one" in out and "+uno" in out
    code, out = run(capsys, repo / "sub", "show", "HEAD", "y.txt")
    assert code == 0 and "1:one" in out


@pytest.mark.parametrize("start", ["", "sub"])
def test_core_worktree_naming_an_enclosing_repository_is_refused(
        capsys, tmp_path: Path, start: str) -> None:
    """A work tree other than the folder holding .git could move reads outside the root."""
    home = tmp_path / "home"
    home.mkdir()
    git(home, "init", "-q")
    (home / ".secretdir").mkdir()
    (home / ".secretdir" / "key.txt").write_text("OUTSIDE-SECRET\n")
    proj = home / "proj"
    (proj / "sub").mkdir(parents=True)
    git(proj, "init", "-q")
    git(proj, "config", "core.worktree", str(home))
    for verb in (["overview"], ["patch", "--unstaged", "."]):
        code, out = run(capsys, proj / start if start else proj, *verb)
        assert code == 4 and "OUTSIDE-SECRET" not in out and "key.txt" not in out
        assert status(out)["reason"] == "git-config"
