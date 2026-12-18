"""Install, upgrade, diff and uninstall for the antigravity adapter.

Drives the real command entry points against a fixture pack shipping every
primitive, at both scopes. Antigravity keeps skills in the shared
`.agents/skills/` home and agents in `.agents/agents/` (repo) or
`~/.gemini/config/agents/` (user); everything else is dropped.

Spec: docs/specs/antigravity-adapter/spec.md (AC-0006, AC-0007, AC-0017 to
AC-0021, AC-0035)
"""

from __future__ import annotations

import contextlib
import hashlib
import io
from pathlib import Path

import pytest

from tests._support import cli_namespace, stage_installable_pack

PACK = "multi"
SKILL_REL = ".agents/skills/demo/SKILL.md"
SKILL_ASSET_REL = ".agents/skills/demo/assets/notes.md"
SKILL_ASSET = "Support file.\n"
# `stage_installable_pack` always adds this skill.
FIXTURE_SKILL_REL = ".agents/skills/dummy/SKILL.md"
REPO_AGENT_REL = ".agents/agents/helper.md"
USER_AGENT_REL = ".gemini/config/agents/helper.md"

PACK_TOML = """\
[pack]
name = "multi"
version = "{version}"
[pack.adapter-contract]
version = "0.8"
[pack.install]
default-scope = "repo"
allowed-scopes = ["repo", "user"]
allowed-adapters = ["gemini", "antigravity"]
"""

# Hook primitives, added only for repo-scope cases: agentbundle refuses a
# user-scope install of any pack that carries hooks, whatever the adapter.
HOOK_FILES = {
    "hooks/session-start.py": "print('hi')\n",
    "hook-wiring/session-start.toml": (
        '[[hooks.SessionStart]]\nhooks = [\n  { type = "command", '
        'command = "python tools/hooks/session-start.py" },\n]\n'
    ),
}


def _stage_pack(catalogue: Path, version: str = "0.1.0") -> Path:
    pack = stage_installable_pack(catalogue, PACK, PACK_TOML.format(version=version))
    apm = pack / ".apm"
    files = {
        "skills/demo/SKILL.md": "---\nname: demo\ndescription: Demo skill.\n---\nDemo.\n",
        "skills/demo/assets/notes.md": SKILL_ASSET,
        "agents/helper.md": "---\nname: helper\ndescription: Helps.\ntools: Read, Bash\nmodel: sonnet\n---\nBody.\n",
        "commands/run.md": "---\ndescription: Run.\n---\nRun it.\n",
    }
    _write(apm, files)
    return pack


def _write(apm: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        path = apm / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")


def _run(command: str, *argv: str) -> tuple[int, str, str]:
    from agentbundle.commands import diff, install, uninstall, upgrade

    module = {"install": install, "upgrade": upgrade, "uninstall": uninstall, "diff": diff}[command]
    if command == "install":
        install._clear_dropped_warning_seen()
        install._clear_inband_detection_seen()
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = module.run(cli_namespace(command, *argv))
    return rc, out.getvalue(), err.getvalue()


class Env:
    """A catalogue, a repository and an isolated home for one test."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.tmp = tmp_path
        self.catalogue = tmp_path / "catalogue"
        self.repo = tmp_path / "repo"
        self.home = tmp_path / "home"
        self.repo.mkdir()
        self.home.mkdir()
        monkeypatch.setenv("HOME", str(self.home))
        monkeypatch.setenv("USERPROFILE", str(self.home))
        monkeypatch.setenv("AGENTBUNDLE_USER_ROOT", str(self.home))
        self.pack = _stage_pack(self.catalogue)

    def root(self, scope: str) -> Path:
        return self.home if scope == "user" else self.repo

    def install(self, scope: str, adapter: str = "antigravity") -> tuple[int, str, str]:
        return _run(
            "install", str(self.catalogue), "--pack", PACK, "--output", str(self.repo),
            "--scope", scope, "--adapter", adapter,
        )

    def upgrade(self, scope: str, adapter: str = "antigravity") -> tuple[int, str, str]:
        return _run(
            "upgrade", str(self.catalogue), "--pack", PACK, "--root", str(self.repo),
            "--scope", scope, "--adapter", adapter, "--yes",
        )

    def uninstall(self, scope: str, adapter: str = "antigravity") -> tuple[int, str, str]:
        return _run(
            "uninstall", "--pack", PACK, "--root", str(self.repo), "--scope", scope,
            "--adapter", adapter, "--yes",
        )

    def diff(self, scope: str, adapter: str = "antigravity") -> tuple[int, str, str]:
        return _run(
            "diff", str(self.pack), "--root", str(self.repo), "--scope", scope, "--adapter", adapter,
        )

    def bump(self, version: str) -> None:
        (self.pack / "pack.toml").write_text(PACK_TOML.format(version=version), encoding="utf-8", newline="\n")

    def files(self, scope: str) -> set[str]:
        root = self.root(scope)
        return {
            p.relative_to(root).as_posix()
            for p in root.rglob("*")
            if p.is_file() and not p.is_symlink()
        }


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    return Env(tmp_path, monkeypatch)


def _ok(result: tuple[int, str, str]) -> str:
    rc, out, err = result
    assert rc == 0, f"rc={rc}\nstdout={out}\nstderr={err}"
    return err


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _bookkeeping(rel: str) -> bool:
    """Engine records every repo-scope install writes, whatever the adapter."""
    return rel.startswith(".agentbundle/") or rel in (".agentbundle-state.toml", ".adapt-install-marker.toml")


# ---------------------------------------------------------------------------
# AC-0006, AC-0007, AC-0019: what an install writes
# ---------------------------------------------------------------------------


def test_repo_scope_install_writes_only_skills_and_agents(env: Env) -> None:
    """AC-0006 and AC-0019."""
    _write(env.pack / ".apm", HOOK_FILES)
    err = _ok(env.install("repo"))
    written = {rel for rel in env.files("repo") if not _bookkeeping(rel)}
    assert written == {SKILL_REL, SKILL_ASSET_REL, FIXTURE_SKILL_REL, REPO_AGENT_REL}
    assert (env.repo / SKILL_ASSET_REL).read_text(encoding="utf-8") == SKILL_ASSET
    agent = (env.repo / REPO_AGENT_REL).read_text(encoding="utf-8")
    assert 'tools: ["read_file", "run_command"]' in agent
    assert 'model: "flash"' in agent
    warning = err.split("projects as 'dropped'")[0]
    for primitive in ("command", "hook-body", "hook-wiring"):
        assert primitive in warning, err


def test_user_scope_install_writes_agents_under_gemini_config(env: Env) -> None:
    """AC-0007."""
    _ok(env.install("user"))
    written = {rel for rel in env.files("user") if not rel.startswith(".agentbundle/")}
    assert written == {SKILL_REL, SKILL_ASSET_REL, FIXTURE_SKILL_REL, USER_AGENT_REL}
    assert not (env.home / ".agents" / "agents").exists()
    assert not any(env.repo.iterdir()), "user-scope install wrote into the repository"


# ---------------------------------------------------------------------------
# AC-0017, AC-0035: upgrade and diff at user scope
# ---------------------------------------------------------------------------


def test_user_scope_upgrade_keeps_the_user_scope_path(env: Env) -> None:
    """AC-0017."""
    _ok(env.install("user"))
    (env.pack / ".apm" / "agents" / "helper.md").write_text(
        "---\nname: helper\ndescription: Helps more.\n---\nBody two.\n", encoding="utf-8", newline="\n"
    )
    env.bump("0.2.0")
    _ok(env.upgrade("user"))
    assert "Helps more." in (env.home / USER_AGENT_REL).read_text(encoding="utf-8")
    assert not (env.home / ".agents" / "agents").exists()


def test_user_scope_diff_reports_drift_only_after_edit(env: Env) -> None:
    """AC-0035."""
    _ok(env.install("user"))
    rc, out, err = env.diff("user")
    assert rc == 0, f"clean install reported drift:\n{out}\n{err}"
    assert USER_AGENT_REL not in out
    with (env.home / USER_AGENT_REL).open("a", encoding="utf-8") as handle:
        handle.write("edited\n")
    rc, out, err = env.diff("user")
    assert USER_AGENT_REL in out + err, f"rc={rc}\n{out}\n{err}"


# ---------------------------------------------------------------------------
# AC-0020, AC-0021: co-installed with gemini
# ---------------------------------------------------------------------------


def _owned(env: Env, scope: str, adapter: str) -> set[str]:
    from agentbundle.config import load_state

    path = env.home / ".agentbundle" / "state.toml" if scope == "user" else env.repo / ".agentbundle-state.toml"
    row = load_state(path).row(PACK, adapter)
    return set() if row is None else set(row.files)


@pytest.mark.parametrize("scope", ["repo", "user"])
@pytest.mark.parametrize("first", ["gemini", "antigravity"])
@pytest.mark.parametrize("action", ["reinstall", "upgrade", "uninstall"])
def test_co_installed_adapters_leave_each_other_intact(env: Env, scope: str, first: str, action: str) -> None:
    """AC-0020: acting on one adapter leaves the other's files and shared skills."""
    second = "antigravity" if first == "gemini" else "gemini"
    root = env.root(scope)
    _ok(env.install(scope, first))
    if action == "reinstall":
        # Install refuses a same-version reinstall, so the reinstall case is
        # the second adapter's install landing on the first one's files.
        before = {rel: _sha(root / rel) for rel in _owned(env, scope, first) if rel != SKILL_REL}
        _ok(env.install(scope, second))
        after_owned = _owned(env, scope, first)
        assert {rel: _sha(root / rel) for rel in before} == before
        assert (root / SKILL_REL).is_file() and SKILL_REL in after_owned
        return
    _ok(env.install(scope, second))
    env.bump("0.2.0")
    for actor, other in ((first, second), (second, first)):
        other_only = _owned(env, scope, other) - _owned(env, scope, actor)
        before = {rel: _sha(root / rel) for rel in other_only}
        if action == "upgrade":
            _ok(env.upgrade(scope, actor))
        else:
            _ok(env.uninstall(scope, actor))
        assert {rel: _sha(root / rel) for rel in other_only} == before, (actor, action)
        assert (root / SKILL_REL).is_file()
        assert SKILL_REL in _owned(env, scope, other)
        if action == "uninstall":
            break


@pytest.mark.parametrize("scope", ["repo", "user"])
def test_uninstall_removes_matching_keeps_edited(env: Env, scope: str) -> None:
    """AC-0021: removal is by digest; an edited agent survives."""
    _ok(env.install(scope))
    agent_rel = USER_AGENT_REL if scope == "user" else REPO_AGENT_REL
    root = env.root(scope)
    with (root / agent_rel).open("a", encoding="utf-8") as handle:
        handle.write("adopter edit\n")
    _ok(env.uninstall(scope))
    assert (root / agent_rel).is_file()
    assert not (root / SKILL_REL).exists()


@pytest.mark.parametrize("scope", ["repo", "user"])
def test_uninstall_keeps_skill_after_gemini_upgrade_and_uninstall(env: Env, scope: str) -> None:
    """AC-0021: a skill gemini rewrote is no longer antigravity's digest, so it is kept."""
    _ok(env.install(scope, "antigravity"))
    _ok(env.install(scope, "gemini"))
    (env.pack / ".apm" / "skills" / "demo" / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Demo skill v2.\n---\nDemo two.\n", encoding="utf-8", newline="\n"
    )
    env.bump("0.2.0")
    _ok(env.upgrade(scope, "gemini"))
    _ok(env.uninstall(scope, "gemini"))
    _ok(env.uninstall(scope, "antigravity"))
    assert (env.root(scope) / SKILL_REL).is_file()


# ---------------------------------------------------------------------------
# AC-0018: symlinks resolving outside the declared prefixes
# ---------------------------------------------------------------------------


def _symlink(link: Path, target: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    target.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks unavailable")


@pytest.mark.parametrize(
    ("scope", "link_rel"),
    [
        ("repo", ".agents/agents"),
        ("repo", ".agents"),
        ("user", ".gemini/config/agents"),
        ("user", ".gemini/config"),
        ("user", ".gemini"),
    ],
)
def test_install_refuses_symlinked_agent_folders(env: Env, scope: str, link_rel: str) -> None:
    """AC-0018: install never writes through a symlinked agent folder or its parent."""
    outside = env.tmp / "outside"
    _symlink(env.root(scope) / link_rel, outside)
    rc, out, err = env.install(scope)
    assert rc != 0, f"install wrote through a symlink:\n{out}\n{err}"
    assert "symlink" in err or "outside" in err or "jail" in err, err
    assert not any(p.is_file() for p in outside.rglob("*"))


@pytest.mark.parametrize(
    ("scope", "link_rel"),
    [("repo", ".agents/agents"), ("user", ".gemini/config/agents"), ("user", ".gemini")],
)
def test_upgrade_and_user_uninstall_refuse_symlinked_folder(env: Env, scope: str, link_rel: str) -> None:
    """AC-0018: a folder swapped for a symlink after install is never written or emptied."""
    import shutil

    _ok(env.install(scope))
    root = env.root(scope)
    outside = env.tmp / "outside"
    shutil.copytree(root / link_rel, outside)
    shutil.rmtree(root / link_rel)
    _symlink(root / link_rel, outside)
    snapshot = {p.relative_to(outside).as_posix(): p.read_bytes() for p in outside.rglob("*") if p.is_file()}
    env.bump("0.2.0")
    rc, out, err = env.upgrade(scope)
    assert rc != 0, f"upgrade wrote through a symlink:\n{out}\n{err}"
    if scope == "user":
        env.uninstall(scope)
    after = {p.relative_to(outside).as_posix(): p.read_bytes() for p in outside.rglob("*") if p.is_file()}
    assert after == snapshot


@pytest.mark.parametrize("link_rel", [".agents/agents", ".agents"])
def test_repo_uninstall_refuses_symlinked_folder(env: Env, link_rel: str) -> None:
    """AC-0018: repo-scope uninstall never deletes through a folder symlinked outside the repo."""
    import shutil

    _ok(env.install("repo"))
    outside = env.tmp / "outside"
    shutil.copytree(env.repo / link_rel, outside)
    shutil.rmtree(env.repo / link_rel)
    _symlink(env.repo / link_rel, outside)
    snapshot = {p.relative_to(outside).as_posix(): p.read_bytes() for p in outside.rglob("*") if p.is_file()}
    assert snapshot, "the moved folder must hold installed files"
    env.uninstall("repo")
    after = {p.relative_to(outside).as_posix(): p.read_bytes() for p in outside.rglob("*") if p.is_file()}
    assert after == snapshot


@pytest.mark.parametrize("scope", ["repo", "user"])
def test_upgrade_and_uninstall_refuse_symlinked_agent_file(env: Env, scope: str) -> None:
    _ok(env.install(scope))
    agent_rel = USER_AGENT_REL if scope == "user" else REPO_AGENT_REL
    root = env.root(scope)
    outside_file = env.tmp / "outside" / "helper.md"
    outside_file.parent.mkdir(parents=True)
    outside_file.write_bytes((root / agent_rel).read_bytes())
    (root / agent_rel).unlink()
    try:
        (root / agent_rel).symlink_to(outside_file)
    except OSError:
        pytest.skip("symlinks unavailable")
    snapshot = outside_file.read_bytes()
    env.bump("0.2.0")
    env.upgrade(scope)
    assert outside_file.read_bytes() == snapshot
    env.uninstall(scope)
    assert outside_file.exists() and outside_file.read_bytes() == snapshot


@pytest.mark.parametrize("scope", ["repo", "user"])
def test_each_skip_and_drop_line_prints_once_per_run(env: Env, scope: str) -> None:
    """AC-0011, AC-0016 and AC-0034: one line per agent, through the real commands."""
    _write(env.pack / ".apm", {
        "agents/fetcher.md": "---\nname: fetcher\ndescription: Fetches.\ntools: Read, WebFetch\n---\nBody.\n",
        "agents/bad.md": "---\nname: bad\ndescription: Bad.\ntools: WebFetch\n---\nBody.\n",
    })
    drop = "antigravity: agent 'fetcher': dropping tool 'WebFetch'"
    skip = "antigravity: skipping agent 'bad':"
    err = _ok(env.install(scope))
    assert (err.count(drop), err.count(skip)) == (1, 1), err
    env.bump("0.2.0")
    err = _ok(env.upgrade(scope))
    assert (err.count(drop), err.count(skip)) == (1, 1), err
