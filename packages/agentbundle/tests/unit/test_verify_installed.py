"""`agentbundle verify-installed`: recorded files against their recorded SHA-256."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from agentbundle.cli import main
from agentbundle.config import PackState, State, dump_state
from agentbundle.safety import sha256_bytes

REPO_STATE = ".agentbundle-state.toml"
LOCAL_STATE = ".agentbundle-local-state.toml"


@pytest.fixture(autouse=True)
def _isolated_user_root(tmp_path_factory, monkeypatch):
    """Point the user scope at an empty directory so the developer's own state never leaks in."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("AGENTBUNDLE_USER_ROOT", str(home))
    monkeypatch.setenv("HOME", str(home))
    return home


def _write_state(path: Path, packs: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_state(State(packs=packs)), encoding="utf-8", newline="\n")


def _install(root: Path, files: dict, *, pack="core", adapter="claude-code", state=REPO_STATE):
    """Write each file and record its SHA, as an install would."""
    recorded = {}
    for rel, body in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        recorded[rel] = {"sha": sha256_bytes(body)}
    _write_state(root / state, {(pack, adapter): PackState(installed_version="1.0.0", files=recorded)})
    return recorded


def _run(capsys, root: Path, *extra: str):
    code = main(["verify-installed", "--root", str(root), *extra])
    out = capsys.readouterr()
    return code, out.out, out.err


def _json(capsys, root: Path, *extra: str):
    code, out, _ = _run(capsys, root, "--format", "json", *extra)
    return code, json.loads(out)


def test_matching_files_pass(tmp_path, capsys):
    _install(tmp_path, {"a/x.md": b"one\n", "b/y.py": b"two\n"})
    code, out, _ = _run(capsys, tmp_path)
    assert code == 0
    assert "2 files checked, 0 listed" in out


def test_changed_and_missing_fail_and_are_named(tmp_path, capsys):
    _install(tmp_path, {"a/x.md": b"one\n", "b/y.py": b"two\n", "c/z.sh": b"three\n"})
    (tmp_path / "a/x.md").write_bytes(b"edited\n")
    (tmp_path / "b/y.py").unlink()
    code, doc = _json(capsys, tmp_path)
    assert code == 1
    assert doc["ok"] is False
    assert doc["checked"] == 3
    assert doc["files"] == [
        {"status": "changed", "scope": "repo", "pack": "core", "adapter": "claude-code", "path": "a/x.md"},
        {"status": "missing", "scope": "repo", "pack": "core", "adapter": "claude-code", "path": "b/y.py"},
    ]


def test_table_lines_and_summary(tmp_path, capsys):
    _install(tmp_path, {"a/x.md": b"one\n"})
    (tmp_path / "a/x.md").write_bytes(b"edited\n")
    code, out, _ = _run(capsys, tmp_path)
    assert code == 1
    lines = out.strip().splitlines()
    assert lines[0].split() == ["STATUS", "SCOPE", "PACK", "ADAPTER", "PATH"]
    assert lines[1].split() == ["changed", "repo", "core", "claude-code", "a/x.md"]
    assert lines[-1] == "1 files checked, 1 listed"


def test_an_entry_without_a_sha_is_unverifiable(tmp_path, capsys):
    (tmp_path / "a").mkdir()
    (tmp_path / "a/x.md").write_bytes(b"one\n")
    _write_state(
        tmp_path / REPO_STATE,
        {("core", "claude-code"): PackState(installed_version="1.0.0", files={"a/x.md": {}})},
    )
    code, doc = _json(capsys, tmp_path)
    assert code == 1
    assert [f["status"] for f in doc["files"]] == ["unverifiable"]


@pytest.mark.parametrize("rel", ["../outside.md", "a/dir"])
def test_an_escaping_path_or_a_directory_is_unverifiable(tmp_path, capsys, rel):
    root = tmp_path / "repo"
    (root / "a/dir").mkdir(parents=True)
    (tmp_path / "outside.md").write_bytes(b"x\n")
    _write_state(
        root / REPO_STATE,
        {("core", "claude-code"): PackState(
            installed_version="1.0.0", files={rel: {"sha": sha256_bytes(b"x\n")}}
        )},
    )
    code, doc = _json(capsys, root)
    assert code == 1
    assert [f["status"] for f in doc["files"]] == ["unverifiable"]


def test_a_symlinked_file_is_unverifiable(tmp_path, capsys):
    _install(tmp_path, {"a/x.md": b"one\n"})
    (tmp_path / "real.md").write_bytes(b"one\n")
    (tmp_path / "a/x.md").unlink()
    try:
        Path(tmp_path / "a/x.md").symlink_to(tmp_path / "real.md")
    except OSError:
        pytest.skip("symlinks unavailable")
    code, doc = _json(capsys, tmp_path)
    assert code == 1
    assert [f["status"] for f in doc["files"]] == ["unverifiable"]


def test_pack_filter_limits_the_check(tmp_path, capsys):
    _write_state(
        tmp_path / REPO_STATE,
        {
            ("core", "claude-code"): PackState(installed_version="1", files={"a.md": {"sha": "0" * 64}}),
            ("platform-engineering", "claude-code"): PackState(
                installed_version="1", files={"p.md": {"sha": sha256_bytes(b"p\n")}}
            ),
        },
    )
    (tmp_path / "p.md").write_bytes(b"p\n")
    code, doc = _json(capsys, tmp_path, "--pack", "platform-engineering")
    assert (code, doc["ok"], doc["checked"], doc["files"]) == (0, True, 1, [])
    code, doc = _json(capsys, tmp_path, "--pack", "platform-engineering", "--pack", "core")
    assert code == 1
    assert doc["files"][0]["pack"] == "core"


def test_an_uninstalled_pack_name_is_a_usage_error(tmp_path, capsys):
    _install(tmp_path, {"a.md": b"x\n"})
    assert "nope" in _refused(capsys, tmp_path, "--pack", "nope")


def test_scopes_and_scope_filter(tmp_path, capsys, _isolated_user_root):
    _install(tmp_path, {"r.md": b"r\n"})
    _install(tmp_path, {"l.md": b"l\n"}, state=LOCAL_STATE)
    _install(_isolated_user_root, {"u.md": b"u\n"}, state=".agentbundle/state.toml")
    for rel, base in (("r.md", tmp_path), ("l.md", tmp_path), ("u.md", _isolated_user_root)):
        (base / rel).write_bytes(b"edited\n")
    code, doc = _json(capsys, tmp_path)
    assert code == 1
    assert sorted(f["scope"] for f in doc["files"]) == ["local", "repo", "user"]
    code, doc = _json(capsys, tmp_path, "--scope", "local")
    assert [f["path"] for f in doc["files"]] == ["l.md"]


def _refused(capsys, root: Path, *extra: str, fmt="table"):
    code, out, err = _run(capsys, root, "--format", fmt, *extra)
    assert (code, out) == (2, "")
    return err


@pytest.mark.parametrize("fmt", ["table", "json"])
def test_nothing_to_check_is_refused(tmp_path, capsys, fmt):
    assert "nothing was verified" in _refused(capsys, tmp_path, fmt=fmt)
    _write_state(tmp_path / REPO_STATE, {("core", "claude-code"): PackState(installed_version="1")})
    assert "nothing was verified" in _refused(capsys, tmp_path, fmt=fmt)


def test_a_requested_scope_without_a_state_file_is_refused(tmp_path, capsys):
    _install(tmp_path, {"r.md": b"r\n"})
    assert LOCAL_STATE in _refused(capsys, tmp_path, "--scope", "local")


def test_a_state_path_that_is_a_link_or_a_directory_is_refused(tmp_path, capsys):
    (tmp_path / REPO_STATE).mkdir()
    assert REPO_STATE in _refused(capsys, tmp_path)
    (tmp_path / REPO_STATE).rmdir()
    try:
        Path(tmp_path / REPO_STATE).symlink_to(tmp_path / "absent.toml")
    except OSError:
        pytest.skip("symlinks unavailable")
    assert REPO_STATE in _refused(capsys, tmp_path)


def test_a_dangling_state_link_is_refused_even_beside_a_valid_scope(tmp_path, capsys):
    _install(tmp_path, {"l.md": b"l\n"}, state=LOCAL_STATE)
    try:
        Path(tmp_path / REPO_STATE).symlink_to(tmp_path / "absent.toml")
    except OSError:
        pytest.skip("symlinks unavailable")
    assert REPO_STATE in _refused(capsys, tmp_path)


def test_a_hard_linked_state_file_is_refused(tmp_path, capsys):
    _install(tmp_path, {"r.md": b"r\n"})
    try:
        os.link(tmp_path / REPO_STATE, tmp_path / "copy.toml")
    except OSError:
        pytest.skip("hard links unavailable")
    assert REPO_STATE in _refused(capsys, tmp_path)


@pytest.mark.parametrize("sha", ["", "A" * 64, "0" * 63])
def test_a_malformed_recorded_sha_is_unverifiable(tmp_path, capsys, sha):
    (tmp_path / "a.md").write_bytes(b"x\n")
    _write_state(
        tmp_path / REPO_STATE,
        {("core", "claude-code"): PackState(installed_version="1", files={"a.md": {"sha": sha}})},
    )
    code, doc = _json(capsys, tmp_path)
    assert (code, [f["status"] for f in doc["files"]]) == (1, ["unverifiable"])


def test_a_pack_name_and_a_schema_version_are_escaped(tmp_path, capsys):
    _write_state(
        tmp_path / REPO_STATE,
        {("co\x1bre\u202e", "claude-code"): PackState(installed_version="1", files={"a.md": {"sha": "0" * 64}})},
    )
    code, out, _ = _run(capsys, tmp_path)
    assert code == 1
    assert "\x1b" not in out and "\u202e" not in out
    (tmp_path / REPO_STATE).write_text('schema-version = "9\x1b[2K"\n'.replace("\x1b", "\\u001b"), encoding="utf-8")
    err = _refused(capsys, tmp_path)
    assert "\x1b" not in err


def test_a_state_file_that_is_not_utf8_is_refused(tmp_path, capsys):
    (tmp_path / REPO_STATE).write_bytes(b"\xff\xfe not utf-8")
    assert REPO_STATE in _refused(capsys, tmp_path)


def test_a_hard_linked_file_is_unverifiable(tmp_path, capsys):
    _install(tmp_path, {"a/x.md": b"one\n"})
    try:
        os.link(tmp_path / "a/x.md", tmp_path / "second.md")
    except OSError:
        pytest.skip("hard links unavailable")
    code, doc = _json(capsys, tmp_path)
    assert code == 1
    assert [f["status"] for f in doc["files"]] == ["unverifiable"]


def test_a_symlinked_parent_directory_is_unverifiable(tmp_path, capsys):
    root = tmp_path / "repo"
    (tmp_path / "real").mkdir()
    (tmp_path / "real/x.md").write_bytes(b"one\n")
    root.mkdir()
    try:
        Path(root / "a").symlink_to(tmp_path / "real")
    except OSError:
        pytest.skip("symlinks unavailable")
    _write_state(
        root / REPO_STATE,
        {("core", "claude-code"): PackState(
            installed_version="1", files={"a/x.md": {"sha": sha256_bytes(b"one\n")}}
        )},
    )
    code, doc = _json(capsys, root)
    assert code == 1
    assert [f["status"] for f in doc["files"]] == ["unverifiable"]


def test_state_derived_values_are_escaped_in_the_table(tmp_path, capsys):
    rel = "a\n1 files checked, 0 listed\x1b[2K\u202egnp.md"
    _write_state(
        tmp_path / REPO_STATE,
        {("core", "claude-code"): PackState(installed_version="1", files={rel: {"sha": "0" * 64}})},
    )
    code, out, _ = _run(capsys, tmp_path)
    assert code == 1
    lines = out.splitlines()
    assert len(lines) == 3
    assert "\x1b" not in out and "\u202e" not in out
    assert "\\u000a" in lines[1] and "\\u202e" in lines[1]
    code, doc = _json(capsys, tmp_path)
    assert doc["files"][0]["path"] == rel


def test_an_unreadable_state_file_is_an_error(tmp_path, capsys):
    (tmp_path / REPO_STATE).write_text("not = [valid", encoding="utf-8")
    assert REPO_STATE in _refused(capsys, tmp_path)


def test_the_command_writes_nothing(tmp_path, capsys):
    _install(tmp_path, {"a/x.md": b"one\n"})
    (tmp_path / "a/x.md").write_bytes(b"edited\n")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    _run(capsys, tmp_path)
    after = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert after == before


@pytest.mark.skipif(sys.platform == "win32", reason="Windows reports a path under a file as absent, not as unreadable")
def test_a_state_path_that_cannot_be_examined_is_a_read_error(tmp_path, capsys):
    """An lstat failure other than absence says the file cannot be read, not that there is none."""
    root = tmp_path / "not-a-directory"
    root.write_bytes(b"x\n")
    assert "cannot read state file" in _refused(capsys, root, "--scope", "repo")


@pytest.mark.parametrize(
    "body",
    [
        'schema-version = "0.4"\n[pack.p.adapters.claude-code]\nprimitives = 5\n',
        'schema-version = "0.4"\nx = ' + "[" * 5000 + "]" * 5000 + "\n",
    ],
)
def test_a_malformed_state_file_refuses_rather_than_crashing(tmp_path, capsys, body):
    (tmp_path / REPO_STATE).write_text(body, encoding="utf-8")
    assert REPO_STATE in _refused(capsys, tmp_path)


@pytest.mark.parametrize("entry", ['"<sha>"', "5"])
def test_a_file_entry_that_is_not_a_table_refuses_beside_a_matching_one(tmp_path, capsys, entry):
    """A corrupted entry must not drop out of the check while a good one passes."""
    (tmp_path / "ok.md").write_bytes(b"ok\n")
    sha = sha256_bytes(b"ok\n")
    body = (
        'schema-version = "0.4"\n[pack.p.adapters.claude-code]\ninstalled-version = "1"\n'
        f'[pack.p.adapters.claude-code.files]\n"ok.md" = {{ sha = "{sha}" }}\n"bad.md" = {entry.replace("<sha>", sha)}\n'
    )
    (tmp_path / REPO_STATE).write_text(body, encoding="utf-8")
    assert "bad.md" in _refused(capsys, tmp_path)


def test_an_oversized_state_file_is_refused(tmp_path, capsys, monkeypatch):
    from agentbundle.commands import verify_installed

    _install(tmp_path, {"r.md": b"r\n"})
    monkeypatch.setattr(verify_installed, "STATE_FILE_LIMIT", 16)
    assert REPO_STATE in _refused(capsys, tmp_path)
