"""Exercise shared-worktree launch admission, host reconciliation and writer release."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[3]
    / ".apm"
    / "skills"
    / "jira-delivery"
    / "scripts"
    / "launch.py"
)
SPEC = importlib.util.spec_from_file_location("atlassian_jira_delivery_launch", SCRIPT)
assert SPEC and SPEC.loader
launch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(launch)


@pytest.fixture
def binding(tmp_path: Path) -> dict:
    """Create a repository with an initially admitted, available writer."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return {
        "request": str(uuid4()),
        "site": "tracker.example.test",
        "issue_id": "123",
        "revision": "r1",
        "host": "local",
        "repository": tmp_path,
        "workspace": tmp_path,
        "admitted": True,
        "writer_available": True,
    }


def test_concurrent_recovery_and_lifecycle(binding: dict) -> None:
    """One caller receives dispatch and all retries recover the same session."""
    with ThreadPoolExecutor(max_workers=5) as pool:
        decisions = list(pool.map(lambda _: launch.prepare(**binding)["action"], range(10)))
    assert decisions.count("dispatch") == 1
    assert decisions.count("lookup") == 9
    second = binding | {"request": str(uuid4())}
    assert launch.prepare(**second)["action"] == "occupied"
    req, repo = binding["request"], binding["repository"]
    with pytest.raises(launch.LaunchError, match="transition"):
        launch.observe("finish", req, repo, "session-one")
    launch.observe("acknowledge", req, repo, "session-one")
    assert launch.prepare(**binding) == {
        "action": "resume",
        "request": req,
        "session": "session-one",
    }
    with pytest.raises(launch.LaunchError, match="mismatch"):
        launch.observe("finish", req, repo, "session-two")
    assert launch.observe("finish", req, repo, "session-one")["action"] == "finished"
    assert launch.prepare(**binding)["action"] == "finished"
    assert launch.prepare(**second)["action"] == "dispatch"


def test_binding_and_gate(binding: dict) -> None:
    """Unsupported hosts receive a manual handoff and stale bound revisions refuse."""
    assert launch.prepare(**(binding | {"writer_available": False}))["action"] == "manual"
    assert launch.prepare(**(binding | {"admitted": False}))["action"] == "manual"
    assert launch.prepare(**binding)["action"] == "dispatch"
    with pytest.raises(launch.LaunchError, match="different inputs"):
        launch.prepare(**(binding | {"revision": "r2"}))


def test_shared_worktrees(binding: dict, tmp_path_factory: pytest.TempPathFactory) -> None:
    """Separate worktrees share the ticket reservation but can admit unrelated work."""
    root = binding["repository"]
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.test",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "--allow-empty",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    work = tmp_path_factory.mktemp("linked")
    subprocess.run(["git", "-C", str(root), "worktree", "add", "--detach", str(work)], check=True)
    launch.prepare(**binding)
    peer = binding | {"workspace": work, "request": str(uuid4())}
    assert launch.prepare(**peer)["action"] == "occupied"
    assert launch.prepare(**(peer | {"issue_id": "456"}))["action"] == "dispatch"


def test_cli_refuses_symlinked_state(binding: dict, capsys: pytest.CaptureFixture) -> None:
    """A linked runtime directory fails closed before a launch or file write."""
    root = binding["repository"]
    (root / ".git" / "jira-delivery").symlink_to(root, target_is_directory=True)
    assert (
        launch.main([
            "prepare",
            "--repository",
            str(root),
            "--workspace",
            str(root),
            "--host",
            "local",
            "--site",
            "jira.test",
            "--issue-id",
            "1",
            "--revision",
            "r1",
            "--request",
            binding["request"],
            "--admitted",
            "--writer-available",
        ])
        == 1
    )
    assert json.loads(capsys.readouterr().err)["action"] == "refused"
    assert not (root / "claims.json").exists()


@pytest.mark.parametrize("replace_parent", [False, True])
def test_refuse_swapped_state(binding: dict, replace_parent: bool) -> None:
    """Replacing an opened ledger or its parent prevents commit and preserves the replacement."""
    launch.prepare(**binding)
    common = binding["repository"] / ".git"
    directory = common / "jira-delivery"
    ledger = directory / "claims.json"
    with (
        pytest.raises(launch.LaunchError, match="identity changed"),
        launch._transaction(common) as claims,
    ):
        claims.clear()
        if replace_parent:
            directory.rename(common / "moved")
            directory.mkdir(mode=0o700)
        else:
            ledger.rename(directory / "moved")
        ledger.write_text("external sentinel")
    assert ledger.read_text() == "external sentinel"


def test_held_claim_lock_returns_bounded_refusal(
    binding: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A held lock returns an actionable refusal and never creates a claim."""
    fcntl = pytest.importorskip("fcntl")
    common = binding["repository"] / ".git"
    fd = os.open(common, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        monkeypatch.setattr(launch, "_LOCK_WAIT_SECONDS", 0)
        with pytest.raises(launch.LaunchError, match="busy; retry with the same request ID"):
            launch.prepare(**binding)
        assert not (common / "jira-delivery").exists()
    finally:
        os.close(fd)
    assert launch.prepare(**binding)["action"] == "dispatch"
