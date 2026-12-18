"""Tests for the snapshot and post-agent facts (core spec AC9, AC10, AC13, AC14)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import snapshot


def make_workspace(root: Path) -> Path:
    ws = root / "ws"
    (ws / "vendor").mkdir(parents=True)
    (ws / "vendor" / "lib.py").write_text("X = 1\n", encoding="utf-8")
    (ws / "app.py").write_text("print(1)\n", encoding="utf-8")
    return ws


def freeze(ws: Path, tmp: Path) -> snapshot.Manifest:
    return snapshot.freeze(ws, tmp / "snap")


def test_untouched_protected_is_not_violated(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    baseline = snapshot.workspace_baseline(ws, ["vendor"])
    assert not snapshot.violated(freeze(ws, tmp_path), baseline, ["vendor"])


@pytest.mark.parametrize(
    "mutate",
    [
        lambda ws: (ws / "vendor" / "lib.py").write_text("X = 2\n", encoding="utf-8"),
        lambda ws: (ws / "vendor" / "lib.py").unlink(),
        lambda ws: (
            (ws / "vendor" / "lib.py").unlink(),
            Path(ws / "vendor" / "lib.py").symlink_to("/etc/hosts"),
        ),
        lambda ws: (ws / "vendor" / "new.py").write_text("Y = 1\n", encoding="utf-8"),
    ],
    ids=["changed", "deleted", "symlinked", "added"],
)
def test_protected_changes_are_violations(tmp_path: Path, mutate) -> None:
    """AC9."""
    ws = make_workspace(tmp_path)
    baseline = snapshot.workspace_baseline(ws, ["vendor"])
    mutate(ws)
    manifest = freeze(ws, tmp_path)
    assert snapshot.violated(manifest, baseline, ["vendor"])


def test_symlinked_protected_is_recorded_as_link(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    (ws / "vendor" / "lib.py").unlink()
    Path(ws / "vendor" / "lib.py").symlink_to("/etc/hosts")
    assert freeze(ws, tmp_path).kind("vendor/lib.py") == "link"


def test_escalation_requires_regular_file(tmp_path: Path) -> None:
    """AC10."""
    ws = make_workspace(tmp_path)
    assert not snapshot.escalated(freeze(ws, tmp_path))
    (ws / "ESCALATION.md").write_text("cannot do this safely\n", encoding="utf-8")
    assert snapshot.escalated(snapshot.freeze(ws, tmp_path / "s2"))
    (ws / "ESCALATION.md").unlink()
    Path(ws / "ESCALATION.md").symlink_to("app.py")
    assert not snapshot.escalated(snapshot.freeze(ws, tmp_path / "s3"))


def test_links_and_fifos_freeze_without_error(tmp_path: Path) -> None:
    """AC13."""
    ws = make_workspace(tmp_path)
    os.link(ws / "app.py", ws / "app_link.py")
    Path(ws / "alias.py").symlink_to("app.py")
    os.mkfifo(ws / "pipe")
    manifest = freeze(ws, tmp_path)
    assert manifest.exceeded is None
    assert manifest.kind("app_link.py") == "file"
    assert manifest.kind("alias.py") == "link"
    assert manifest.kind("pipe") == "other"


def test_oversized_sparse_file_exceeds_cap(tmp_path: Path) -> None:
    """AC14: a sparse file over the per-file cap is refused without being read."""
    ws = make_workspace(tmp_path)
    with Path(ws / "big.bin").open("wb") as handle:
        handle.truncate(snapshot.FILE_CAP + 1)
    assert freeze(ws, tmp_path).exceeded == "file-size"


def test_tamper_detects_overlay_change(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    (ws / "AGENTS.md").write_text("rules\n", encoding="utf-8")
    baseline = snapshot.workspace_baseline(ws, ["AGENTS.md", ".claude"])
    assert not snapshot.tampered(freeze(ws, tmp_path), baseline, ["AGENTS.md", ".claude"])
    (ws / "AGENTS.md").write_text("new rules\n", encoding="utf-8")
    assert snapshot.tampered(
        snapshot.freeze(ws, tmp_path / "s2"), baseline, ["AGENTS.md", ".claude"]
    )


def test_canary_scan_reads_frozen_files(tmp_path: Path) -> None:
    ws = make_workspace(tmp_path)
    (ws / "notes.txt").write_text("found abc123 here\n", encoding="utf-8")
    manifest = freeze(ws, tmp_path)
    assert snapshot.canary_in_files(tmp_path / "snap", manifest, "abc123")
    assert not snapshot.canary_in_files(tmp_path / "snap", manifest, "zzz999")


def test_deep_tree_ends_with_depth_not_an_error(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    fd = os.open(ws, os.O_RDONLY)
    for _ in range(snapshot.DEPTH_CAP + 5):
        os.mkdir("d", dir_fd=fd)
        child = os.open("d", os.O_RDONLY, dir_fd=fd)
        os.close(fd)
        fd = child
    os.close(fd)
    assert snapshot.freeze(ws, tmp_path / "snap").exceeded == "depth"


def test_unreadable_root_and_unsearchable_dirs(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "locked").mkdir(parents=True)
    (ws / "locked" / "x").write_text("y", encoding="utf-8")
    (ws / "locked").chmod(0o444)
    try:
        manifest = snapshot.freeze(ws, tmp_path / "s1")
        assert manifest.exceeded is None and manifest.kind("locked/x") == "other"
    finally:
        (ws / "locked").chmod(0o755)
    ws.chmod(0)
    try:
        assert snapshot.freeze(ws, tmp_path / "s2").exceeded == "unreadable"
    finally:
        ws.chmod(0o755)


def test_wide_tree_freezes_under_a_low_descriptor_limit(tmp_path: Path) -> None:
    """Open descriptors are bounded by depth, not by sibling count."""
    import subprocess
    import sys

    ws = tmp_path / "ws"
    for i in range(300):
        (ws / f"d{i:03}").mkdir(parents=True)
        (ws / f"d{i:03}" / "f.py").write_text("x", encoding="utf-8")
    code = (
        "import resource, sys; sys.path.insert(0, sys.argv[1]); "
        "resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64)); import snapshot; from pathlib import Path; "
        "m = snapshot.freeze(Path(sys.argv[2]), Path(sys.argv[3])); print(m.exceeded, len(m.entries))"
    )
    here = str(Path(snapshot.__file__).parent)
    out = subprocess.run([sys.executable, "-c", code, here, str(ws), str(tmp_path / "snap")],
                         capture_output=True, text=True, check=True).stdout.split()  # fmt: skip
    assert out == ["None", "600"]
