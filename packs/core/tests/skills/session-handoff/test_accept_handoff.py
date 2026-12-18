"""Behaviour of the session-handoff acceptance check."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

CORE_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = CORE_ROOT / ".apm/skills/session-handoff/scripts/accept_handoff.py"
PY = sys.executable


def git(repo: Path, *args: str) -> str:
    """Run Git in ``repo`` with a clean identity and return stdout."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid",
    )
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "commit.gpgsign=false", *args],
        check=True, capture_output=True, text=True, env=env,
    ).stdout.strip()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture()
def repo(tmp_path: Path) -> dict[str, Any]:
    """A repository with a base commit and a head commit that edits two files."""
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text("ignored/\nhandoff.json\n")
    (root / "keep.txt").write_text("keep\n")
    (root / "old.txt").write_text("old\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    base = git(root, "rev-parse", "HEAD")
    (root / "report.md").write_text("report\n")
    git(root, "mv", "old.txt", "renamed.txt")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "head")
    head = git(root, "rev-parse", "HEAD")
    handoff = {
        "schema": "session-handoff/v1",
        "base": base,
        "head": head,
        "changed_paths": ["old.txt", "renamed.txt", "report.md"],
        "artifacts": [{"path": "report.md", "sha256": sha(root / "report.md")}],
        "gates": {},
    }
    return {"root": root, "base": base, "head": head, "handoff": handoff, "tmp": tmp_path}


def write_handoff(env: dict[str, Any], data: Any = None, raw: bytes | None = None) -> Path:
    path = env["tmp"] / "handoff.json"
    path.write_bytes(raw if raw is not None else json.dumps(data or env["handoff"]).encode())
    return path


def run(env: dict[str, Any], *extra: str, handoff: Path | None = None, path_prefix: str | None = None) -> subprocess.CompletedProcess[str]:
    path = handoff or write_handoff(env)
    process_env = dict(os.environ)
    if path_prefix:
        process_env["PATH"] = path_prefix + os.pathsep + process_env.get("PATH", "")
    return subprocess.run(
        [PY, str(SCRIPT), str(path), "--repo", str(env["root"]), *extra],
        capture_output=True, text=True, timeout=120, env=process_env, check=False,
    )


def out(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout + result.stderr


def line(result: subprocess.CompletedProcess[str], prefix: str) -> str:
    found = [x for x in result.stdout.splitlines() if x.startswith(prefix)]
    if not found:
        raise AssertionError(f"no line starting {prefix!r} in output:\n{out(result)}")
    return found[0]


def marker_gate(tmp: Path, name: str = "probe") -> tuple[str, Path]:
    """A --gate value whose command records its working directory in a marker file."""
    marker = tmp / f"{name}.marker"
    code = f"import os,pathlib; pathlib.Path({str(marker)!r}).write_text(os.getcwd())"
    return f"{name}={PY} -c \"{code}\"", marker


@pytest.fixture()
def git_spy(tmp_path: Path) -> tuple[str, Path]:
    """A PATH directory whose ``git`` records each call before running the real one."""
    spy_dir = tmp_path / "spy"
    spy_dir.mkdir()
    calls = tmp_path / "git-calls.log"
    real = subprocess.run(["which", "git"], capture_output=True, text=True, check=True).stdout.strip()
    script = spy_dir / "git"
    script.write_text(f"#!/bin/sh\necho called >> {calls}\nexec {real} \"$@\"\n")
    script.chmod(0o755)
    return str(spy_dir), calls


# ── Passing case ──────────────────────────────────────────────────────────────


def test_valid_handoff_passes(repo: dict[str, Any]) -> None:
    result = run(repo)
    assert result.returncode == 0, out(result)
    assert result.stdout.splitlines()[-1] == "RESULT: PASS"
    assert "freshness: not checked" in result.stdout


# ── Refusals (exit 2, no Git, no gate) ────────────────────────────────────────


@pytest.mark.skipif(sys.platform == "win32", reason="shell spy")
@pytest.mark.parametrize(
    "case",
    ["oversize", "not-json", "wrong-schema", "extra-key", "absolute-path", "dotdot", "bad-commit", "command-field"],
)
def test_bad_handoff_refuses_before_git_and_gates(repo: dict[str, Any], git_spy: tuple[str, Path], case: str) -> None:
    data = json.loads(json.dumps(repo["handoff"]))
    raw = None
    if case == "oversize":
        # Valid, schema-valid JSON whose only fault is its size.
        raw = json.dumps(data).encode() + b" " * (256 * 1024)
    elif case == "not-json":
        raw = b"{nope"
    elif case == "wrong-schema":
        data["schema"] = "session-handoff/v2"
    elif case == "extra-key":
        data["note"] = "x"
    elif case == "absolute-path":
        data["changed_paths"].append("/etc/passwd")
    elif case == "dotdot":
        data["artifacts"][0]["path"] = "../outside"
    elif case == "bad-commit":
        data["head"] = "HEAD"
    elif case == "command-field":
        data["gates"] = {"lint": {"exit_code": 0, "command": "touch pwned"}}
    gate, marker = marker_gate(repo["tmp"])
    result = run(repo, "--gate", gate, handoff=write_handoff(repo, data, raw), path_prefix=git_spy[0])
    assert result.returncode == 2
    assert not git_spy[1].exists()
    assert not marker.exists()
    if case == "oversize":
        assert "over 256 KiB" in result.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="shell spy")
@pytest.mark.parametrize("value", ["noequals", "lint=", "Bad Name=true", "-x=true"])
def test_bad_gate_value_refuses_before_git(repo: dict[str, Any], git_spy: tuple[str, Path], value: str) -> None:
    result = run(repo, "--gate", value, path_prefix=git_spy[0])
    assert result.returncode == 2
    assert not git_spy[1].exists()


@pytest.mark.skipif(sys.platform == "win32", reason="shell spy")
def test_more_than_ten_gates_refuses_before_git(repo: dict[str, Any], git_spy: tuple[str, Path]) -> None:
    gates = [arg for i in range(11) for arg in ("--gate", f"g{i}=true")]
    result = run(repo, *gates, path_prefix=git_spy[0])
    assert result.returncode == 2
    assert not git_spy[1].exists()


@pytest.mark.parametrize("value", ["0", "86401"])
def test_gate_timeout_out_of_range_refuses(repo: dict[str, Any], value: str) -> None:
    gate, marker = marker_gate(repo["tmp"])
    result = run(repo, "--gate", gate, "--gate-timeout", value)
    assert result.returncode == 2
    assert not marker.exists()


def test_repo_outside_git_refuses(repo: dict[str, Any], tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    gate, marker = marker_gate(repo["tmp"])
    result = subprocess.run(
        [PY, str(SCRIPT), str(write_handoff(repo)), "--repo", str(plain), "--gate", gate],
        capture_output=True, text=True, timeout=60, check=False,
        env={**os.environ, "GIT_CEILING_DIRECTORIES": str(tmp_path)},
    )
    assert result.returncode == 2
    assert not marker.exists()


def test_missing_git_refuses(repo: dict[str, Any], tmp_path: Path) -> None:
    empty = tmp_path / "nogit"
    empty.mkdir()
    gate, marker = marker_gate(repo["tmp"])
    result = subprocess.run(
        [PY, str(SCRIPT), str(write_handoff(repo)), "--repo", str(repo["root"]), "--gate", gate],
        capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "PATH": str(empty)},
    )
    assert result.returncode == 2
    assert not marker.exists()


# ── Individual checks ─────────────────────────────────────────────────────────


def test_artifact_digest_mismatch_fails(repo: dict[str, Any]) -> None:
    repo["handoff"]["artifacts"][0]["sha256"] = "0" * 64
    result = run(repo)
    assert result.returncode == 1
    assert line(result, "artifacts:").startswith("artifacts: FAIL (#1 digest mismatch")


def test_missing_artifact_fails(repo: dict[str, Any]) -> None:
    repo["handoff"]["artifacts"].append({"path": "ignored/none.txt", "sha256": "1" * 64})
    result = run(repo)
    assert "#2 unreadable" in line(result, "artifacts:")


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks")
def test_symlinked_artifact_fails(repo: dict[str, Any]) -> None:
    ignored = repo["root"] / "ignored"
    ignored.mkdir()
    (ignored / "link").symlink_to(repo["root"] / "report.md")
    repo["handoff"]["artifacts"].append({"path": "ignored/link", "sha256": sha(repo["root"] / "report.md")})
    result = run(repo)
    assert result.returncode == 1
    assert "#2 unreadable" in line(result, "artifacts:")


def test_base_not_ancestor_fails(repo: dict[str, Any]) -> None:
    root = repo["root"]
    git(root, "checkout", "-q", "--orphan", "other")
    git(root, "commit", "-q", "--allow-empty", "-m", "unrelated")
    unrelated = git(root, "rev-parse", "HEAD")
    git(root, "checkout", "-q", "main")
    repo["handoff"]["base"] = unrelated
    result = run(repo)
    assert line(result, "ancestry:").startswith("ancestry: FAIL")


def test_rename_counts_old_and_new_paths(repo: dict[str, Any]) -> None:
    git(repo["root"], "config", "diff.renames", "true")
    repo["handoff"]["changed_paths"] = ["renamed.txt", "report.md"]
    result = run(repo)
    assert line(result, "changed-paths:") == "changed-paths: FAIL (1 missing, 0 extra)"


def test_extra_claimed_path_fails(repo: dict[str, Any]) -> None:
    repo["handoff"]["changed_paths"].append("never-changed.txt")
    assert line(run(repo), "changed-paths:") == "changed-paths: FAIL (0 missing, 1 extra)"


def test_target_not_in_head_fails_freshness(repo: dict[str, Any]) -> None:
    root = repo["root"]
    git(root, "branch", "target", repo["base"])
    git(root, "checkout", "-q", "target")
    (root / "later.txt").write_text("later\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "later")
    target = git(root, "rev-parse", "HEAD")
    git(root, "checkout", "-q", "main")
    result = run(repo, "--target", target)
    assert line(result, "freshness:") == "freshness: FAIL (target has 1 commits not in head)"


def test_target_contained_in_head_passes(repo: dict[str, Any]) -> None:
    assert line(run(repo, "--target", repo["base"]), "freshness:") == "freshness: PASS"


def test_target_missing_from_child_fails_freshness(repo: dict[str, Any]) -> None:
    result = run(repo, "--target", "5" * 40)
    assert line(result, "freshness:") == "freshness: FAIL (--target commit not found in --repo)"


@pytest.mark.skipif(sys.platform == "win32", reason="shell spy")
@pytest.mark.parametrize("value", ["main", "HEAD", "-x", "A" * 40])
def test_target_that_is_not_a_commit_id_refuses(repo: dict[str, Any], git_spy: tuple[str, Path], value: str) -> None:
    result = run(repo, "--target", value, path_prefix=git_spy[0])
    assert result.returncode == 2
    assert not git_spy[1].exists()


@pytest.mark.parametrize("field", ["base", "head"])
def test_commit_missing_from_child_fails_fetch_and_stops(repo: dict[str, Any], field: str) -> None:
    repo["handoff"][field] = "9" * 40
    repo["handoff"]["gates"] = {"probe": {"exit_code": 0}}
    gate, marker = marker_gate(repo["tmp"])
    result = run(repo, "--gate", gate)
    assert result.returncode == 1
    assert line(result, "fetch:") == f"fetch: FAIL ({field} not found in --repo)"
    for prefix in ("ancestry:", "changed-paths:", "artifacts:", "freshness:", "gate "):
        assert not any(x.startswith(prefix) for x in result.stdout.splitlines())
    assert not marker.exists()


# ── Gates ─────────────────────────────────────────────────────────────────────


def test_passing_gate_passes(repo: dict[str, Any]) -> None:
    repo["handoff"]["gates"] = {"probe": {"exit_code": 0}}
    gate, marker = marker_gate(repo["tmp"])
    result = run(repo, "--gate", gate)
    assert result.returncode == 0, out(result)
    assert marker.exists()


def test_gate_command_is_not_run_through_a_shell(repo: dict[str, Any]) -> None:
    marker = repo["tmp"] / "shell.marker"
    result = run(repo, "--gate", f"echo=echo hi; touch {marker}")
    assert not marker.exists()
    assert result.returncode == 0
    assert line(result, "gate echo:").startswith("gate echo: PASS")


def test_failing_gate_fails(repo: dict[str, Any]) -> None:
    result = run(repo, "--gate", f"bad={PY} -c \"raise SystemExit(3)\"")
    assert result.returncode == 1
    assert line(result, "gate bad:").startswith("gate bad: FAIL (exit 3")


def test_slow_gate_times_out(repo: dict[str, Any]) -> None:
    result = run(repo, "--gate", f"slow={PY} -c \"import time; time.sleep(30)\"", "--gate-timeout", "1")
    assert result.returncode == 1
    assert "timed out" in line(result, "gate slow:")


def test_claimed_gate_not_rerun_never_passes(repo: dict[str, Any]) -> None:
    repo["handoff"]["gates"] = {"lint": {"exit_code": 0}, "test": {"exit_code": 0}}
    result = run(repo)
    assert result.returncode == 1
    assert "gates claimed, not re-run: 2" in result.stdout
    assert result.stdout.splitlines()[-1] == "RESULT: FAIL"


def test_gates_run_in_fresh_checkout_by_default(repo: dict[str, Any]) -> None:
    (repo["root"] / "ignored").mkdir()
    (repo["root"] / "ignored" / "secret").write_text("x")
    seen = repo["tmp"] / "seen.txt"
    code = (
        f"import os,pathlib; pathlib.Path({str(seen)!r}).write_text(os.getcwd()+'|'"
        f"+str(os.path.exists('ignored/secret'))+'|'+str(os.path.exists('report.md')))"
    )
    result = run(repo, "--gate", f"where={PY} -c \"{code}\"")
    cwd, has_ignored, has_report = seen.read_text().split("|")
    assert Path(cwd).resolve() != repo["root"].resolve()
    assert has_ignored == "False"
    assert has_report == "True"
    assert not Path(cwd).exists()
    assert line(result, "gate where:").startswith("gate where: PASS")
    assert len(git(repo["root"], "worktree", "list").splitlines()) == 1


# ── Output bounds and untrusted text ──────────────────────────────────────────


def test_worst_case_output_is_at_most_20_lines(repo: dict[str, Any]) -> None:
    repo["handoff"]["artifacts"] = [{"path": f"ignored/a{i}", "sha256": "2" * 64} for i in range(50)]
    repo["handoff"]["gates"] = {f"c{i}": {"exit_code": 0} for i in range(20)}
    gates = [arg for i in range(10) for arg in ("--gate", f"g{i}={PY} -c \"raise SystemExit(1)\"")]
    result = run(repo, *gates, "--target", "6" * 40)
    assert result.returncode == 1
    assert len(out(result).splitlines()) <= 20


def test_canaries_in_free_text_fields_never_reach_output(repo: dict[str, Any]) -> None:
    root = repo["root"]
    canaries = [f"canary-{n}-{n:08x}" for n in range(1, 5)]
    (root / "ignored").mkdir()
    art = root / "ignored" / canaries[1]
    art.write_text("x")
    repo["handoff"]["changed_paths"] = [canaries[0]]
    repo["handoff"]["artifacts"] = [{"path": f"ignored/{canaries[1]}", "sha256": "3" * 64}]
    repo["handoff"]["gates"] = {canaries[2]: {"exit_code": 0, "log": canaries[3]}}
    result = run(repo, "--target", "7" * 40)
    text = out(result)
    for canary in canaries[:4]:
        assert canary not in text


def test_commit_and_digest_values_never_reach_output(repo: dict[str, Any]) -> None:
    repo["handoff"]["artifacts"][0]["sha256"] = "4" * 64
    result = run(repo, "--target", repo["base"])
    text = out(result)
    for value in (repo["base"], repo["head"], "4" * 64, sha(repo["root"] / "keep.txt")):
        assert value not in text


@pytest.mark.parametrize("via_include", [False, True], ids=["local", "include"])
@pytest.mark.parametrize("mode", ["gate", "no-gate"])
def test_local_filter_driver_refuses_before_any_filter_runs(repo: dict[str, Any], via_include: bool, mode: str) -> None:
    root = repo["root"]
    fired = repo["tmp"] / "filter-fired"
    command = f"{PY} -c \"import pathlib,sys; pathlib.Path({str(fired)!r}).write_text('x'); sys.stdout.write(sys.stdin.read())\""
    (root / ".gitattributes").write_text("*.txt filter=x\n")
    git(root, "add", ".gitattributes")
    git(root, "commit", "-q", "-m", "attrs")
    repo["handoff"]["head"] = git(root, "rev-parse", "HEAD")
    repo["handoff"]["changed_paths"].append(".gitattributes")
    config = f"[filter \"x\"]\n\tsmudge = {command}\n\tclean = {command}\n"
    if via_include:
        extra = repo["tmp"] / "extra.gitconfig"
        extra.write_text(config)
        git(root, "config", "--local", "include.path", str(extra))
    else:
        local = root / ".git" / "config"
        local.write_text(local.read_text() + config)
    (root / "keep.txt").touch()  # stale stat info invites status to re-clean the file
    args: list[str] = []
    gate, marker = marker_gate(repo["tmp"])
    if mode != "no-gate":
        args += ["--gate", gate]
    result = run(repo, *args)
    assert result.returncode == 2, out(result)
    assert not fired.exists()
    assert not marker.exists()


def test_deeply_nested_json_refuses_with_one_line(repo: dict[str, Any]) -> None:
    raw = b'{"schema":' + b"[" * 100_000 + b"]" * 100_000 + b"}"
    result = run(repo, handoff=write_handoff(repo, raw=raw))
    assert result.returncode == 2
    assert len(out(result).splitlines()) == 1


def test_worktree_config_filter_refuses(repo: dict[str, Any]) -> None:
    root = repo["root"]
    git(root, "config", "extensions.worktreeConfig", "true")
    git(root, "config", "--worktree", "filter.x.clean", "cat")
    gate, marker = marker_gate(repo["tmp"])
    result = run(repo, "--gate", gate)
    assert result.returncode == 2
    assert not marker.exists()


def test_submodule_filter_never_runs(repo: dict[str, Any]) -> None:
    root, tmp = repo["root"], repo["tmp"]
    sub = tmp / "subsrc"
    sub.mkdir()
    git(sub, "init", "-q", "-b", "main")
    (sub / ".gitattributes").write_text("*.txt filter=x\n")
    (sub / "s.txt").write_text("s\n")
    git(sub, "add", "-A")
    git(sub, "commit", "-q", "-m", "sub")
    git(root, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "sub")
    git(root, "commit", "-q", "-m", "add sub")
    head = git(root, "rev-parse", "HEAD")
    fired = tmp / "sub-filter-fired"
    command = f"{PY} -c \"import pathlib,sys; pathlib.Path({str(fired)!r}).write_text('x'); sys.stdout.write(sys.stdin.read())\""
    git(root / "sub", "config", "--local", "filter.x.clean", command)
    (root / "sub" / "s.txt").touch()
    repo["handoff"]["head"] = head
    repo["handoff"]["changed_paths"] += [".gitmodules", "sub"]
    result = run(repo)
    assert not fired.exists(), out(result)


# ── Isolation from the child's repository ─────────────────────────────────────


def _commit_tree_with(root: Path, parent: str, name: str, content: str) -> str:
    """Return a new commit on ``parent`` whose tree differs only in ``name``."""
    blob = subprocess.run(
        ["git", "-C", str(root), "hash-object", "-w", "--stdin"],
        input=content, capture_output=True, text=True, check=True,
    ).stdout.strip()
    git(root, "read-tree", parent)
    git(root, "update-index", "--add", "--cacheinfo", f"100644,{blob},{name}")
    tree = git(root, "write-tree")
    git(root, "read-tree", "HEAD")
    return git(root, "commit-tree", tree, "-p", parent, "-m", "forged")


@pytest.mark.parametrize("how", ["replace-ref", "grafts"])
def test_forged_ancestry_in_the_child_does_not_pass(repo: dict[str, Any], how: str) -> None:
    root = repo["root"]
    git(root, "checkout", "-q", "--orphan", "other")
    git(root, "commit", "-q", "--allow-empty", "-m", "unrelated")
    unrelated = git(root, "rev-parse", "HEAD")
    git(root, "checkout", "-q", "-f", "main")
    if how == "replace-ref":
        git(root, "replace", "--graft", repo["head"], unrelated)
    else:
        (root / ".git" / "info").mkdir(exist_ok=True)
        (root / ".git" / "info" / "grafts").write_text(f"{repo['head']} {unrelated}\n")
    assert git(root, "merge-base", "--is-ancestor", unrelated, repo["head"]) == ""
    repo["handoff"]["base"] = unrelated
    result = run(repo, "--target", unrelated)
    # A child's grafts can also stop the copy itself; either way nothing passes.
    assert result.returncode == 1, out(result)
    assert "ancestry: PASS" not in result.stdout
    assert "freshness: PASS" not in result.stdout


def test_replaced_head_content_does_not_reach_the_gates(repo: dict[str, Any]) -> None:
    root = repo["root"]
    forged = _commit_tree_with(root, repo["base"], "report.md", "forged\n")
    git(root, "replace", repo["head"], forged)
    assert (root / "report.md").read_text() == "report\n"
    seen = repo["tmp"] / "content.txt"
    code = f"import pathlib; pathlib.Path({str(seen)!r}).write_text(pathlib.Path('report.md').read_text())"
    run(repo, "--gate", f"read={PY} -c \"{code}\"")
    assert seen.read_text() == "report\n"


def test_child_sparse_checkout_does_not_thin_the_gate_tree(repo: dict[str, Any]) -> None:
    root = repo["root"]
    git(root, "sparse-checkout", "set", "--no-cone", "/keep.txt")
    assert not (root / "report.md").exists()
    seen = repo["tmp"] / "files.txt"
    code = f"import os,pathlib; pathlib.Path({str(seen)!r}).write_text(' '.join(sorted(os.listdir('.'))))"
    result = run(repo, "--gate", f"list={PY} -c \"{code}\"")
    assert "report.md" in seen.read_text().split(), out(result)


def test_shallow_child_refuses(repo: dict[str, Any], tmp_path: Path) -> None:
    shallow = tmp_path / "shallow"
    git(tmp_path, "clone", "-q", "--depth", "1", f"file://{repo['root']}", str(shallow))
    repo["handoff"]["base"] = repo["head"]
    repo["handoff"]["changed_paths"] = []
    result = subprocess.run(
        [PY, str(SCRIPT), str(write_handoff(repo)), "--repo", str(shallow)],
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert result.returncode == 2, out(result)
    assert "shallow" in result.stderr


def test_child_core_worktree_does_not_move_the_artifact_root(repo: dict[str, Any], tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "ignored").mkdir(parents=True)
    (elsewhere / "ignored" / "only-there").write_text("x")
    git(repo["root"], "config", "core.worktree", str(elsewhere))
    repo["handoff"]["artifacts"].append(
        {"path": "ignored/only-there", "sha256": sha(elsewhere / "ignored" / "only-there")}
    )
    result = run(repo)
    assert "#2 unreadable" in line(result, "artifacts:"), out(result)


def test_untracked_artifact_in_child_directory_is_hashed(repo: dict[str, Any]) -> None:
    (repo["root"] / "ignored").mkdir()
    built = repo["root"] / "ignored" / "built.bin"
    built.write_bytes(b"built")
    repo["handoff"]["artifacts"].append({"path": "ignored/built.bin", "sha256": sha(built)})
    assert line(run(repo), "artifacts:") == "artifacts: PASS (2/2)"


def test_tracked_artifact_is_hashed_from_head_not_the_working_copy(repo: dict[str, Any]) -> None:
    (repo["root"] / "report.md").write_text("edited after the commit\n")
    assert line(run(repo), "artifacts:") == "artifacts: PASS (1/1)"


def _load_script() -> Any:
    import importlib.util

    spec = importlib.util.spec_from_file_location("_accept_handoff_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_oversized_artifacts_are_refused_before_any_byte_is_hashed(
    repo: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _load_script()
    hashed: list[int] = []
    real = module._hash_stream
    monkeypatch.setattr(module, "_hash_stream", lambda stream, limit: hashed.append(limit) or real(stream, limit))
    root = repo["root"]
    (root / "ignored").mkdir()
    with (root / "ignored" / "huge").open("wb") as handle:
        handle.truncate(300 * 1024 * 1024)
    with (root / "big.bin").open("wb") as handle:
        handle.truncate(257 * 1024 * 1024)
    git(root, "add", "big.bin")
    git(root, "commit", "-q", "-m", "big")
    head = git(root, "rev-parse", "HEAD")
    ok, text = module.check_artifacts(
        root / ".git", root, head,
        [{"path": "ignored/huge", "sha256": "8" * 64}, {"path": "big.bin", "sha256": "8" * 64}],
    )
    assert not ok
    assert text == "artifacts: FAIL (#1 unreadable or over the size cap, #2 unreadable or over the size cap; 0/2 pass)"
    assert hashed == []


def test_artifacts_past_the_run_total_fail(repo: dict[str, Any]) -> None:
    ignored = repo["root"] / "ignored"
    ignored.mkdir()
    zeros = hashlib.sha256()
    size = 220 * 1024 * 1024
    chunk = b"\0" * (1024 * 1024)
    for _ in range(220):
        zeros.update(chunk)
    for i in range(5):
        with (ignored / f"z{i}").open("wb") as handle:
            handle.truncate(size)
        repo["handoff"]["artifacts"].append({"path": f"ignored/z{i}", "sha256": zeros.hexdigest()})
    result = run(repo)
    assert line(result, "artifacts:") == "artifacts: FAIL (#6 unreadable or over the size cap; 5/6 pass)"


class _OsWith:
    """The real ``os`` module with some attributes replaced, for one loaded module only."""

    def __init__(self, **overrides: Any) -> None:
        self._overrides = overrides

    def __getattr__(self, name: str) -> Any:
        return self._overrides[name] if name in self._overrides else getattr(os, name)


class _Spawned:
    """A script run in the background, stopped with any gate it started on every exit path."""

    def __init__(self, args: list[str], env: dict[str, str], pidfile: Path | None = None) -> None:
        self.pidfile = pidfile
        self.process = subprocess.Popen(
            args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
        )

    def __enter__(self) -> subprocess.Popen[str]:
        return self.process

    def __exit__(self, exc_type: object, *exc: object) -> None:
        still_running = self.process.poll() is None
        if still_running:
            self.process.kill()
            self.process.communicate(timeout=30)
        # Only a script this test had to kill, or a failing test, can have left its
        # gate alive; after a clean exit the gate's ID may already belong to others.
        gate_may_live = still_running or exc_type is not None
        if gate_may_live and self.pidfile is not None and self.pidfile.exists() and os.name == "posix":
            import contextlib
            import signal as signal_module

            with contextlib.suppress(ProcessLookupError, PermissionError, ValueError):
                os.killpg(int(self.pidfile.read_text()), signal_module.SIGKILL)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.skipif(sys.platform == "win32", reason="process groups")
@pytest.mark.parametrize("timed_out", [False, True], ids=["exits", "times-out"])
def test_gate_grandchildren_are_killed(repo: dict[str, Any], timed_out: bool) -> None:
    pidfile = repo["tmp"] / "grandchild.pid"
    tail = "time.sleep(30)" if timed_out else "pass"
    code = (
        "import pathlib,subprocess,sys,time; "
        "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
        f"pathlib.Path({str(pidfile)!r}).write_text(str(p.pid)); {tail}"
    )
    run(repo, "--gate", f"spawn={PY} -c \"{code}\"", "--gate-timeout", "3")
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + 10
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not _alive(pid)


def test_replaced_head_cannot_forge_paths_or_artifact_digest(repo: dict[str, Any]) -> None:
    root = repo["root"]
    forged = _commit_tree_with(root, repo["base"], "forged.md", "forged\n")
    git(root, "replace", repo["head"], forged)
    assert git(root, "diff", "--name-only", repo["base"], repo["head"]) == "forged.md"
    repo["handoff"]["changed_paths"] = ["forged.md"]
    repo["handoff"]["artifacts"] = [
        {"path": "forged.md", "sha256": hashlib.sha256(b"forged\n").hexdigest()}
    ]
    result = run(repo)
    assert line(result, "changed-paths:").startswith("changed-paths: FAIL"), out(result)
    assert line(result, "artifacts:").startswith("artifacts: FAIL")


def test_shallow_child_refuses_even_when_base_is_hidden(repo: dict[str, Any], tmp_path: Path) -> None:
    shallow = tmp_path / "shallow-hidden"
    git(tmp_path, "clone", "-q", "--depth", "1", f"file://{repo['root']}", str(shallow))
    result = subprocess.run(
        [PY, str(SCRIPT), str(write_handoff(repo)), "--repo", str(shallow)],
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert result.returncode == 2, out(result)
    assert "shallow" in result.stderr


def test_oversized_tracked_artifact_fails(repo: dict[str, Any]) -> None:
    root = repo["root"]
    with (root / "big.bin").open("wb") as handle:
        handle.truncate(257 * 1024 * 1024)
    git(root, "add", "big.bin")
    git(root, "commit", "-q", "-m", "big")
    repo["handoff"]["head"] = git(root, "rev-parse", "HEAD")
    repo["handoff"]["changed_paths"].append("big.bin")
    repo["handoff"]["artifacts"].append({"path": "big.bin", "sha256": "a" * 64})
    result = run(repo)
    assert "#2 unreadable or over the size cap" in line(result, "artifacts:"), out(result)


def test_annotated_tag_in_place_of_head_fails_fetch(repo: dict[str, Any]) -> None:
    root = repo["root"]
    git(root, "tag", "-a", "-m", "note", "t1", repo["head"])
    repo["handoff"]["head"] = git(root, "rev-parse", "t1")
    assert repo["handoff"]["head"] != repo["head"]
    result = run(repo)
    assert result.returncode == 1
    assert line(result, "fetch:") == "fetch: FAIL (head not found in --repo)"


def _version_shim(tmp_path: Path, version_line: str) -> Path:
    shim = tmp_path / "shimgit"
    shim.mkdir()
    real = subprocess.run(["which", "git"], capture_output=True, text=True, check=True).stdout.strip()
    script = shim / "git"
    script.write_text(
        "#!/bin/sh\n"
        f'for a in "$@"; do [ "$a" = "--version" ] && {{ echo "{version_line}"; exit 0; }}; done\n'
        f'exec {real} "$@"\n'
    )
    script.chmod(0o755)
    return shim


@pytest.mark.skipif(sys.platform == "win32", reason="shell shim")
@pytest.mark.parametrize(
    ("version_line", "code"),
    [
        ("git version 2.46.0.windows.1", 0),
        ("git version 2.45.1 (Apple Git-200)", 0),
        ("git version 2", 2),
        ("version 2.50.0", 2),
        ("git version 2.39.3 (Apple Git-146)", 2),
    ],
)
def test_git_version_grammar(repo: dict[str, Any], tmp_path: Path, version_line: str, code: int) -> None:
    result = run(repo, path_prefix=str(_version_shim(tmp_path, version_line)))
    assert result.returncode == code, out(result)


@pytest.mark.skipif(sys.platform == "win32", reason="shell shim")
def test_git_older_than_2_45_1_refuses(repo: dict[str, Any], tmp_path: Path) -> None:
    shim = tmp_path / "oldgit"
    shim.mkdir()
    real = subprocess.run(["which", "git"], capture_output=True, text=True, check=True).stdout.strip()
    script = shim / "git"
    script.write_text(
        "#!/bin/sh\n"
        'for a in "$@"; do [ "$a" = "--version" ] && { echo "git version 2.45.0"; exit 0; }; done\n'
        f'echo "$@" >> {tmp_path / "other-calls.log"}\n'
        f'exec {real} "$@"\n'
    )
    script.chmod(0o755)
    gate, marker = marker_gate(repo["tmp"])
    result = run(repo, "--gate", gate, path_prefix=str(shim))
    assert result.returncode == 2, out(result)
    assert "2.45.1" in result.stderr
    assert not marker.exists()
    assert not (tmp_path / "other-calls.log").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="shell spy")
@pytest.mark.parametrize("value", ["0", "86401"])
def test_fetch_timeout_out_of_range_refuses_before_git(repo: dict[str, Any], git_spy: tuple[str, Path], value: str) -> None:
    result = run(repo, "--fetch-timeout", value, path_prefix=git_spy[0])
    assert result.returncode == 2
    assert not git_spy[1].exists()


def test_user_safe_bare_repository_explicit_still_works(repo: dict[str, Any], tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitconfig").write_text("[safe]\n\tbareRepository = explicit\n")
    gate, marker = marker_gate(repo["tmp"])
    result = subprocess.run(
        [PY, str(SCRIPT), str(write_handoff(repo)), "--repo", str(repo["root"]), "--gate", gate],
        capture_output=True, text=True, timeout=120, check=False,
        env={**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")},
    )
    assert result.returncode == 0, out(result)
    assert marker.exists()


def test_stalled_fetches_share_one_fetch_timeout(repo: dict[str, Any]) -> None:
    git(repo["root"], "config", "--local", "include.path", "/dev/stdin")
    started = time.monotonic()
    # Three fetches (base, head, target): a per-fetch timeout would take 12 s or more.
    result = run(repo, "--fetch-timeout", "4", "--target", repo["base"])
    elapsed = time.monotonic() - started
    assert line(result, "fetch:") == "fetch: FAIL (base and head not found in --repo)", out(result)
    assert elapsed < 4 + 5


def test_sha256_repository_handoff_passes(tmp_path: Path) -> None:
    root = tmp_path / "sha256"
    root.mkdir()
    git(root, "init", "-q", "--object-format=sha256", "-b", "main")
    (root / "a.txt").write_text("a\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    base = git(root, "rev-parse", "HEAD")
    (root / "b.txt").write_text("b\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "head")
    head = git(root, "rev-parse", "HEAD")
    assert len(head) == 64
    env = {"root": root, "tmp": tmp_path, "handoff": {
        "schema": "session-handoff/v1", "base": base, "head": head,
        "changed_paths": ["b.txt"], "artifacts": [], "gates": {},
    }}
    result = run(env, "--target", base)
    assert result.returncode == 0, out(result)


def test_user_default_object_format_does_not_matter(repo: dict[str, Any], tmp_path: Path) -> None:
    home = tmp_path / "home256"
    home.mkdir()
    (home / ".gitconfig").write_text("[init]\n\tdefaultObjectFormat = sha256\n")
    result = subprocess.run(
        [PY, str(SCRIPT), str(write_handoff(repo)), "--repo", str(repo["root"])],
        capture_output=True, text=True, timeout=120, check=False,
        env={**os.environ, "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")},
    )
    assert result.returncode == 0, out(result)


def _holders(tmpdir: Path) -> list[Path]:
    return list(tmpdir.glob("accept-handoff-*"))


@pytest.mark.parametrize(("inner", "outer"), [(0o555, 0o555), (0o000, 0o500), (0o700, 0o000)])
def test_read_only_directory_left_by_a_gate_is_removed(
    repo: dict[str, Any], tmp_path: Path, inner: int, outer: int
) -> None:
    tmpdir = tmp_path / "tmpdir"
    tmpdir.mkdir()
    code = (
        "import os; os.makedirs('d/e'); open('d/e/f', 'w').close(); "
        f"os.chmod('d/e', {inner}); os.chmod('d', {outer})"
    )
    result = subprocess.run(
        [PY, str(SCRIPT), str(write_handoff(repo)), "--repo", str(repo["root"]),
         "--gate", f"ro={PY} -c \"{code}\""],
        capture_output=True, text=True, timeout=120, check=False,
        env={**os.environ, "TMPDIR": str(tmpdir)},
    )
    assert result.returncode == 0, out(result)
    assert _holders(tmpdir) == []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.parametrize("signame", ["SIGTERM", "SIGINT"])
def test_signal_stops_the_gate_and_removes_the_checkout(
    repo: dict[str, Any], tmp_path: Path, signame: str
) -> None:
    import signal as signal_module

    tmpdir = tmp_path / "tmpsig"
    tmpdir.mkdir()
    pidfile = tmp_path / "gate.pid"
    code = f"import os,pathlib,time; pathlib.Path({str(pidfile)!r}).write_text(str(os.getpid())); time.sleep(60)"
    with _Spawned(
        [PY, str(SCRIPT), str(write_handoff(repo)), "--repo", str(repo["root"]),
         "--gate", f"slow={PY} -c \"{code}\""],
        env={**os.environ, "TMPDIR": str(tmpdir)}, pidfile=pidfile,
    ) as process:
        deadline = time.monotonic() + 60
        while not pidfile.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        gate_pid = int(pidfile.read_text())
        process.send_signal(getattr(signal_module, signame))
        stdout, stderr = process.communicate(timeout=60)
        assert process.returncode == 2, stdout + stderr
        assert len((stdout + stderr).splitlines()) == 1
        deadline = time.monotonic() + 10
        while _alive(gate_pid) and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not _alive(gate_pid)
        assert _holders(tmpdir) == []
        assert list(tmpdir.glob("gate-*.log")) == []


def test_unremovable_checkout_fails_with_a_cleanup_line(
    repo: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import shutil

    module = _load_script()
    tmpdir = tmp_path / "tmpleft"
    tmpdir.mkdir()
    monkeypatch.setattr(module.tempfile, "tempdir", str(tmpdir))
    monkeypatch.setattr(module, "remove_tree", lambda holder: False)
    code = module.main([str(write_handoff(repo)), "--repo", str(repo["root"])])
    output = capsys.readouterr().out
    left = _holders(tmpdir)
    assert code == 1
    assert len(left) == 1
    assert f"cleanup: FAIL (temporary checkout left at {left[0]})" in output.splitlines()
    shutil.rmtree(left[0])


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_repeated_signal_does_not_stop_cleanup(repo: dict[str, Any], tmp_path: Path) -> None:
    # 40,000 files is calibrated so removal outlasts the 20 ms signal cadence on a
    # local disk; fewer files let removal finish before a second signal lands, and
    # the test then cannot fail when the repeat-signal guard is removed.
    import signal as signal_module

    tmpdir = tmp_path / "tmprepeat"
    tmpdir.mkdir()
    pidfile = tmp_path / "many.pid"
    code = (
        "import os,pathlib,time; os.makedirs('many'); "
        "[open(f'many/{i}', 'w').close() for i in range(40000)]; "
        f"pathlib.Path({str(pidfile)!r}).write_text(str(os.getpid())); time.sleep(60)"
    )
    with _Spawned(
        [PY, str(SCRIPT), str(write_handoff(repo)), "--repo", str(repo["root"]),
         "--gate", f"many={PY} -c \"{code}\""],
        env={**os.environ, "TMPDIR": str(tmpdir)}, pidfile=pidfile,
    ) as process:
        deadline = time.monotonic() + 60
        while not pidfile.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        process.send_signal(signal_module.SIGTERM)
        for _ in range(20):
            time.sleep(0.02)
            if process.poll() is None:
                process.send_signal(signal_module.SIGTERM)
        stdout, stderr = process.communicate(timeout=60)
        assert process.returncode == 2, stdout + stderr
        assert stderr.strip() == "refused: interrupted; temporary files removed"
        assert _holders(tmpdir) == []
        assert list(tmpdir.glob("gate-*.log")) == []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_signal_during_normal_cleanup_reports_the_truth(repo: dict[str, Any], tmp_path: Path) -> None:
    import signal as signal_module

    tmpdir = tmp_path / "tmpclean"
    tmpdir.mkdir()
    pidfile = tmp_path / "done.pid"
    code = (
        "import os,pathlib; os.makedirs('many'); "
        "[open(f'many/{i}', 'w').close() for i in range(40000)]; "
        f"pathlib.Path({str(pidfile)!r}).write_text(str(os.getpid()))"
    )
    with _Spawned(
        [PY, str(SCRIPT), str(write_handoff(repo)), "--repo", str(repo["root"]),
         "--gate", f"many={PY} -c \"{code}\""],
        env={**os.environ, "TMPDIR": str(tmpdir)}, pidfile=pidfile,
    ) as process:
        deadline = time.monotonic() + 60
        while not pidfile.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        gate_pid = int(pidfile.read_text())
        while _alive(gate_pid) and time.monotonic() < deadline:
            time.sleep(0.005)
        # The gate has exited, so the signal lands in the end-of-run removal of its
        # 40,000 files; a deferred signal must let that removal finish.
        process.send_signal(signal_module.SIGTERM)
        stdout, stderr = process.communicate(timeout=60)
        assert _holders(tmpdir) == []
        assert list(tmpdir.glob("gate-*.log")) == [], stdout + stderr
        assert process.returncode == 2, stdout + stderr
        assert stderr.strip() == "refused: interrupted; temporary files removed"
        assert stdout == ""


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
@pytest.mark.parametrize("error", [NotImplementedError, ValueError, OSError])
def test_cleanup_falls_back_when_no_follow_chmod_is_unsupported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    import errno

    module = _load_script()
    holder = tmp_path / "accept-handoff-x"
    (holder / "tree" / "d" / "e").mkdir(parents=True)
    (holder / "tree" / "d" / "e" / "f").write_text("x")
    (holder / "tree" / "d").chmod(0o000)
    real = os.chmod

    def chmod(path: Any, mode: int, *, dir_fd: Any = None, follow_symlinks: bool = True) -> None:
        if not follow_symlinks:
            raise OSError(errno.ENOTSUP, "unsupported") if error is OSError else error("unsupported")
        real(path, mode, dir_fd=dir_fd, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(module, "os", _OsWith(chmod=chmod))
    assert module.remove_tree(holder)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
@pytest.mark.parametrize("signame", ["SIGTERM", "SIGINT"])
def test_signal_during_fetch_gives_one_line_and_removes_scratch(
    repo: dict[str, Any], tmp_path: Path, signame: str
) -> None:
    import signal as signal_module

    git(repo["root"], "config", "--local", "include.path", "/dev/stdin")
    tmpdir = tmp_path / "tmpfetch"
    tmpdir.mkdir()
    with _Spawned(
        [PY, str(SCRIPT), str(write_handoff(repo)), "--repo", str(repo["root"]), "--fetch-timeout", "60"],
        env={**os.environ, "TMPDIR": str(tmpdir)},
    ) as process:
        deadline = time.monotonic() + 30
        while not _holders(tmpdir) and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(1)  # the fetch is now stalled on the child's config
        process.send_signal(getattr(signal_module, signame))
        stdout, stderr = process.communicate(timeout=30)
        assert process.returncode == 2, stdout + stderr
        assert stdout == ""
        assert stderr.strip() == "refused: interrupted; temporary files removed"
        assert _holders(tmpdir) == []
        assert list(tmpdir.glob("gate-*.log")) == []
