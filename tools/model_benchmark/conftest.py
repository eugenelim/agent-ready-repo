"""Shared test helpers for the model benchmark suites."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent.parent / "packages" / "agentbundle"))

import verifier  # noqa: E402

TASKS = HERE / "tasks"

# Task fixtures carry their own hidden tests; they run only inside the verifier container.
collect_ignore_glob = ["tasks/*", "fixtures/*"]


@pytest.fixture(scope="session")
def docker() -> bool:
    """Require Docker: skip locally without it, fail under CI."""
    if verifier.docker_available():
        image = verifier.resolve_image()
        present = subprocess.run(
            ["docker", "image", "inspect", image], capture_output=True, check=False
        )
        if present.returncode != 0:
            pulled = subprocess.run(
                ["docker", "pull", image], capture_output=True, text=True, check=False
            )
            if pulled.returncode != 0:
                pytest.fail(
                    f"cannot pull the verifier image {image}: {pulled.stderr.strip()[-300:]}"
                )
        return True
    if os.environ.get("CI"):
        pytest.fail("Docker is required under CI for the verifier suites")
    pytest.skip("Docker is not available")


@pytest.fixture
def work_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A work directory under the repository, so Docker VMs that share only $HOME can mount it."""
    base = HERE.parent.parent / ".context" / "model-bench-tests"
    base.mkdir(parents=True, exist_ok=True)
    path = Path(tmp_path_factory.mktemp("w", numbered=True))
    target = base / path.name
    if target.exists():
        shutil.rmtree(target)
    target.mkdir()
    yield target
    shutil.rmtree(target, ignore_errors=True)


@pytest.fixture
def task_copy(tmp_path: Path):
    """Copy a starter task into a temp dir so a test can break it."""

    def make(task_id: str) -> Path:
        dest = tmp_path / "tasks" / task_id
        shutil.copytree(TASKS / task_id, dest)
        return dest

    return make
