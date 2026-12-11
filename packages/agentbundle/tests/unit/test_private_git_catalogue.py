"""Regression tests for resolving a private Git catalogue with native Git."""

from __future__ import annotations

import shutil
import subprocess
import urllib.error
from email.message import Message
from pathlib import Path
from typing import NoReturn
from unittest.mock import patch

import pytest
from agentbundle.catalogue import CatalogueError, resolve_catalogue


def _http_error(url: str, status: int) -> NoReturn:
    """Simulate GitHub concealing a private repository or a service outage."""
    raise urllib.error.HTTPError(url, status, "archive unavailable", Message(), None)


@pytest.mark.skipif(shutil.which("git") is None, reason="requires Git")
@pytest.mark.parametrize(
    "remote",
    [
        "https://github.com/example/catalogue",
        "https://gitlab.com/example/team/catalogue",
        "https://bitbucket.org/example/catalogue",
    ],
)
def test_private_catalogue_fetches_requested_ref(
    remote: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run real Git against a fixture with two versions, replacing only the network transport."""
    git = shutil.which("git")
    assert git is not None
    repo = tmp_path / "catalogue"
    repo.mkdir()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Fixture")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Fixture")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "fixture@example.invalid")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "fixture@example.invalid")

    def run_git(*args: str) -> None:
        subprocess.run([git, *args], cwd=repo, check=True, capture_output=True)

    run_git("init", "-b", "main")
    manifest = repo / "catalogue.toml"
    manifest.write_text("version = 1\n", encoding="utf-8")
    run_git("add", "catalogue.toml")
    run_git("commit", "-m", "First version")
    run_git("tag", "v1")
    manifest.write_text("version = 2\n", encoding="utf-8")
    run_git("commit", "-am", "Second version")

    # The resolver restricts Git's protocols. Override that restriction only
    # in this test process and redirect the synthetic HTTPS URL to the fixture.
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "https:ssh:file")
    run_git("config", "--global", "protocol.allow", "never")
    run_git("config", "--global", "protocol.https.allow", "always")
    run_git("config", "--global", f"url.{repo.as_uri()}.insteadOf", remote + ".git")
    run_git("config", "--global", "--add", f"url.{repo.as_uri()}.insteadOf", remote)
    real_run = subprocess.run

    def local_transport(args, **kwargs):
        if "fetch" in args:
            assert kwargs["env"]["GIT_ALLOW_PROTOCOL"] == "https"
            assert remote + ".git" in args
            kwargs["env"] = {**kwargs["env"], "GIT_ALLOW_PROTOCOL": "file"}
        return real_run(args, **kwargs)

    with (
        patch("urllib.request.urlopen", side_effect=lambda url, **_: _http_error(url, 404)),
        patch("subprocess.run", side_effect=local_transport),
    ):
        catalogue = resolve_catalogue("git+" + remote + "@v1")

    assert (catalogue / "catalogue.toml").read_text(encoding="utf-8") == "version = 1\n"
    assert not (catalogue / ".git").exists()


def test_server_failure_does_not_invoke_git() -> None:
    """An archive service outage should keep the existing diagnostic."""
    with (
        patch("urllib.request.urlopen", side_effect=lambda url, **_: _http_error(url, 500)),
        patch("subprocess.run") as git,
        pytest.raises(CatalogueError),
    ):
        resolve_catalogue("git+https://github.com/example/catalogue")
    git.assert_not_called()


def test_denied_git_access_reports_account_or_repository() -> None:
    """An inaccessible ref must not claim the repository exists or disclose Git diagnostics."""
    denied = subprocess.CalledProcessError(128, ["git", "fetch"], stderr=b"private diagnostic")
    with (
        patch("urllib.request.urlopen", side_effect=lambda url, **_: _http_error(url, 404)),
        patch("shutil.which", return_value="git"),
        patch(
            "subprocess.run",
            side_effect=[None, subprocess.CompletedProcess([], 1, stdout=b""), denied],
        ),
        pytest.raises(CatalogueError) as failure,
    ):
        resolve_catalogue("git+https://github.com/example/catalogue")
    assert "repository" in str(failure.value)
    assert "account" in str(failure.value)
    assert "private diagnostic" not in str(failure.value)
