"""Tests for arm overlays (core spec AC40, AC41)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import arms
import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent


def test_dir_arm_digest_is_stable(tmp_path: Path) -> None:
    a = arms.build(
        "minimal", {"kind": "dir", "path": "arms/minimal"}, "claude-code", tmp_path / "a", HERE
    )
    b = arms.build(
        "minimal", {"kind": "dir", "path": "arms/minimal"}, "claude-code", tmp_path / "b", HERE
    )
    assert a.digest == b.digest
    assert (a.root / "AGENTS.md").exists()


def test_dir_arm_escape_is_refused(tmp_path: Path) -> None:
    """AC41."""
    arm = tmp_path / "evil"
    arm.mkdir()
    Path(arm / "etc").symlink_to("/etc")
    with pytest.raises(arms.ArmError):
        arms.build(
            "evil", {"kind": "dir", "path": str(arm)}, "claude-code", tmp_path / "out", tmp_path
        )


def test_protected_paths_cover_hooks_and_inputs(tmp_path: Path) -> None:
    root = tmp_path / "o"
    (root / ".claude").mkdir(parents=True)
    (root / "tools" / "hooks").mkdir(parents=True)
    (root / "tools" / "hooks" / "s.py").write_text("", encoding="utf-8")
    (root / ".claude" / "settings.json").write_text(
        json.dumps({
            "hooks": {
                "SessionStart": [
                    {
                        "hooks": [
                            {
                                "type": "command",
                                "command": 'python "${CLAUDE_PROJECT_DIR:-.}/tools/hooks/s.py"',
                            }
                        ]
                    }
                ]
            }
        }),
        encoding="utf-8",
    )
    protected = arms.protected_paths(root, "claude-code", ["docs/knowledge"])
    assert {
        "tools/hooks",
        "docs/knowledge",
        "AGENTS.md",
        ".claude",
        ".git/config",
        ".git/hooks",
    } <= set(protected)
    assert "tools/hooks" not in arms.protected_paths(root, "codex", ["docs/knowledge"])


@pytest.fixture(scope="module")
def core_overlays(tmp_path_factory: pytest.TempPathFactory) -> dict[str, arms.Overlay]:
    base = tmp_path_factory.mktemp("core")
    spec = {
        "kind": "agentbundle",
        "pack": "core",
        "catalogue": str(REPO),
        "hook_inputs": ["docs/knowledge", ".adapt-install-marker.toml"],
    }
    return {b: arms.build("core", spec, b, base / b, REPO) for b in ("claude-code", "codex")}


def test_core_claude_overlay_merges_local_settings(core_overlays: dict[str, arms.Overlay]) -> None:
    """AC40 (Claude)."""
    overlay = core_overlays["claude-code"]
    settings = json.loads((overlay.root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "SessionStart" in settings["hooks"]
    assert not (overlay.root / ".claude" / "settings.local.json").exists()
    assert overlay.hooks == "loaded"
    assert {"tools/hooks", "docs/knowledge", ".adapt-install-marker.toml"} <= set(
        overlay.protected
    )
    assert "work-loop" in overlay.skills


def test_core_codex_overlay_strips_hooks(core_overlays: dict[str, arms.Overlay]) -> None:
    """AC40 (Codex)."""
    overlay = core_overlays["codex"]
    assert not (overlay.root / ".codex" / "hooks.json").exists()
    assert overlay.hooks == "stripped"


def test_gemini_overlay_strips_hook_key(tmp_path: Path) -> None:
    """Antigravity AC8."""
    root = tmp_path / "o"
    (root / ".gemini").mkdir(parents=True)
    (root / ".gemini" / "settings.json").write_text(
        json.dumps({"hooks": {"a": 1}, "keep": True}), encoding="utf-8"
    )
    arms.strip_hooks(root)
    assert json.loads((root / ".gemini" / "settings.json").read_text(encoding="utf-8")) == {
        "keep": True
    }


def _git(repo: Path, *args: str) -> str:
    import subprocess

    env = {
        "PATH": os.environ["PATH"],
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_AUTHOR_NAME": "b",
        "GIT_AUTHOR_EMAIL": "b@x.invalid",
        "GIT_COMMITTER_NAME": "b",
        "GIT_COMMITTER_EMAIL": "b@x.invalid",
        "HOME": str(repo),
    }
    return subprocess.run(
        ["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True
    ).stdout.strip()


def test_export_ref_pins_a_commit(tmp_path: Path) -> None:
    """AC56: a ref exports that commit's tree, not the working tree."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "f.txt").write_text("one\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "one")
    first = _git(repo, "rev-parse", "HEAD")
    (repo / "f.txt").write_text("two\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "two")
    out = tmp_path / "out"
    out.mkdir()
    assert arms.export_ref(repo, first, out) == first
    assert (out / "f.txt").read_text(encoding="utf-8") == "one\n"


@pytest.mark.parametrize("ref", ["--upload-pack=x", "main;rm", "no-such-ref"])
def test_bad_refs_are_refused(tmp_path: Path, ref: str) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    with pytest.raises(arms.ArmError):
        arms.export_ref(repo, ref, tmp_path)


def test_ref_arm_installs_from_the_commit(tmp_path: Path) -> None:
    """AC56: a ref arm builds from the exported commit and records it."""
    head = _git(REPO, "rev-parse", "HEAD")
    spec = {"kind": "agentbundle", "pack": "core", "catalogue": str(REPO), "ref": "HEAD"}
    overlay = arms.build("core-head", spec, "claude-code", tmp_path / "o", REPO)
    meta = json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))
    assert meta["ref"] == "HEAD" and meta["commit"] == head
    assert "work-loop" in overlay.skills


def _commit_index(repo: Path, entries: dict[str, tuple[str, str]]) -> str:
    """Commit exactly these (mode, content) entries through the index; return the commit."""
    repo.mkdir()
    _git(repo, "init", "-q")
    for path, (mode, content) in entries.items():
        blob = subprocess.run(
            ["git", "hash-object", "-w", "--stdin"], cwd=repo, input=content, text=True,
            capture_output=True, check=True,
        ).stdout.strip()  # fmt: skip
        _git(repo, "update-index", "--add", "--cacheinfo", f"{mode},{blob},{path}")
    _git(repo, "commit", "-qm", "crafted")
    return _git(repo, "rev-parse", "HEAD")


@pytest.mark.parametrize(
    "entries",
    [
        {"p/q": ("120000", ".."), "r": ("120000", "p/q/..")},
        {"p/q/s": ("120000", "../.."), "p/q/up": ("120000", "s/..")},
        {"p/q/s": ("120000", "../.."), "p/q/UP": ("120000", "s/.."),
         "p/q/up/evil": ("120000", "planted")},
    ],
    ids=["two-link chain", "nested chain", "case-colliding parent"],
)  # fmt: skip
def test_export_refuses_links_that_leave_the_tree_together(
    tmp_path: Path, entries: dict[str, tuple[str, str]]
) -> None:
    """AC62: links that each look contained but escape through one another are refused."""
    commit = _commit_index(tmp_path / "repo", entries)
    out = tmp_path / "area" / "out"
    out.mkdir(parents=True)
    with pytest.raises(arms.ArmError, match="leaving the tree|two entries"):
        arms.export_ref(tmp_path / "repo", commit, out)
    assert not (tmp_path / "area" / "evil").is_symlink()


def test_export_keeps_links_inside_the_tree(tmp_path: Path) -> None:
    """AC62: an in-tree link, including one reached through another link, is kept."""
    entries = {"d/f.txt": ("100644", "x\n"), "a": ("120000", "d"), "b": ("120000", "a/f.txt")}
    commit = _commit_index(tmp_path / "repo", entries)
    out = tmp_path / "out"
    out.mkdir()
    arms.export_ref(tmp_path / "repo", commit, out)
    assert (out / "b").is_symlink() and (out / "b").read_text() == "x\n"


def test_export_refuses_a_missing_blob(tmp_path: Path) -> None:
    """AC62: an unreadable object fails the build as an ArmError, never a crash."""
    commit = _commit_index(tmp_path / "repo", {"f.txt": ("100644", "gone\n")})
    blob = _git(tmp_path / "repo", "rev-parse", f"{commit}:f.txt")
    (tmp_path / "repo" / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(arms.ArmError, match="no blob"):
        arms.export_ref(tmp_path / "repo", commit, out)
