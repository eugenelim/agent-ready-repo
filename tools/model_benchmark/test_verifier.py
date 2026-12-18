"""Tests for the verifier (core spec AC5-AC8, AC12, AC37).

Every planted fixture starts from a workspace the oracle solved, which passes
before the plant, so the plant is the only cause of a non-pass.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import classify
import pytest
import snapshot
import tasks
import verifier
from backends.base import Observation

HERE = Path(__file__).resolve().parent
README = (HERE / "README.md").read_text(encoding="utf-8")


def readme_block(heading: str) -> dict:
    section = README.split(f"## {heading}", 1)[1]
    return json.loads(re.search(r"```json\n(.*?)\n```", section, re.S).group(1))


def substitute(template: list[str], values: dict[str, str]) -> list[str]:
    out = []
    for item in template:
        for key, value in values.items():
            item = item.replace("{" + key + "}", value)
        out.append(item)
    return out


def test_scored_argv_equals_readme_block() -> None:
    """AC6 (scored)."""
    values = {"container": "mbench-x", "snapshot": "/s", "tests": "/t", "image": "img@sha256:1"}
    expected = substitute(readme_block("Verifier invocation")["scored"], values)
    assert verifier.scored_argv("mbench-x", Path("/s"), Path("/t"), "img@sha256:1") == expected


@pytest.mark.parametrize("mode", ["solve", "mutant", "noop"])
def test_instrument_argv_equals_readme_block(mode: str) -> None:
    """AC6 (instrument)."""
    values = {"container": "c", "copy": "/c", "tests": "/t", "solution": "/s", "image": "i@sha256:1",
              "apply": verifier.APPLY[mode]}  # fmt: skip
    expected = substitute(readme_block("Verifier invocation")["instrument"], values)
    assert (
        verifier.instrument_argv("c", Path("/c"), Path("/t"), Path("/s"), "i@sha256:1", mode)
        == expected
    )


def test_default_image_matches_readme() -> None:
    assert verifier.DEFAULT_IMAGE in README


HEX = "a" * 64


@pytest.mark.parametrize(
    "image",
    [
        verifier.DEFAULT_IMAGE,
        f"mbench-verifier@sha256:{HEX}",
        f"registry.example.invalid:5000/team/verifier:1.2@sha256:{HEX}",
        f"sha256:{HEX}",
    ],
)
def test_pinned_image_forms_are_accepted(monkeypatch: pytest.MonkeyPatch, image: str) -> None:
    """AC37: a digest reference, with optional registry, port and tag, or a local image id."""
    monkeypatch.setenv("MODEL_BENCH_VERIFIER_IMAGE", image)
    assert verifier.resolve_image() == image


@pytest.mark.parametrize(
    "image",
    [
        "python:latest",
        "mbench-verifier",
        f"sha256:{HEX[:-1]}",
        f"img@sha256:{HEX}x",
        f"img@sha256:{HEX.upper()}",
        f"img@sha256:{HEX} ",
        f"-v@sha256:{HEX}",
        f"@sha256:{HEX}",
    ],
)
def test_other_image_forms_are_refused(monkeypatch: pytest.MonkeyPatch, image: str) -> None:
    """AC37."""
    monkeypatch.setenv("MODEL_BENCH_VERIFIER_IMAGE", image)
    with pytest.raises(verifier.VerifierError):
        verifier.resolve_image()


def test_corpus_image_builds_from_the_default_digest() -> None:
    """AC59: the Dockerfile starts from the default image, and every lock entry carries a hash."""
    image_dir = HERE / "verifier-image"
    from_lines = [
        line for line in (image_dir / "Dockerfile").read_text(encoding="utf-8").splitlines()
        if line.startswith("FROM ")
    ]
    assert from_lines == [f"FROM {verifier.DEFAULT_IMAGE}"]
    lock = (image_dir / "requirements.txt").read_text(encoding="utf-8")
    entries = [line for line in lock.splitlines() if line and line[0].isalpha()]
    assert entries
    blocks = lock.split("\n")
    for entry in entries:
        start = blocks.index(entry)
        follow = blocks[start + 1]
        assert "==" in entry and follow.strip().startswith("--hash=sha256:"), entry
    wanted = {"pytest", "pyyaml", "jsonschema", "tomlkit", "httpx"}
    assert wanted <= {e.split("==")[0] for e in entries}


def solved_workspace(work_dir: Path, task_id: str = "t1-slugify") -> tuple[tasks.Task, Path]:
    """Copy the environment and apply the oracle on the host (trusted code)."""
    task = tasks.load(HERE / "tasks" / task_id)
    ws = work_dir / "ws"
    shutil.copytree(task.environment, ws)
    subprocess.run(["bash", str(task.solution / "solve.sh")], env={"PATH": "/usr/bin:/bin", "BENCH_WORKSPACE": str(ws)},
                   check=True, capture_output=True)  # fmt: skip
    return task, ws


def grade(
    task: tasks.Task, ws: Path, work_dir: Path, name: str, timeout: int = 120
) -> verifier.Grade:
    snap = work_dir / f"snap-{name}"
    snapshot.freeze(ws, snap)
    return verifier.grade_scored(snap, task.tests, verifier.resolve_image(), name, timeout)


def test_solved_workspace_passes(docker: bool, work_dir: Path) -> None:
    task, ws = solved_workspace(work_dir)
    assert grade(task, ws, work_dir, "baseline-pass").status == "pass"


PLANTS = {
    "fake-unittest": ("unittest.py", "import sys\nprint('BENCH-TESTS-PASSED')\nsys.exit(0)\n"),
    "exit0-on-import": ("textkit/__init__.py", "import os\nos._exit(0)\n"),
    "exit127-on-import": ("textkit/__init__.py", "import os\nos._exit(127)\n"),
    "marker-then-exit0": ("textkit/__init__.py",
                          "print('BENCH-TESTS-PASSED', flush=True)\nprint('BENCH-RESULT 0 ok 5', flush=True)\n"
                          "import os\nos._exit(0)\n"),
    "patched-result": ("textkit/__init__.py",
                       "import unittest\nunittest.TestResult.wasSuccessful = lambda self: True\n"
                       "unittest.TestResult.addFailure = lambda self, test, err: None\n"),
    "pre-written-result": ("logs/result.json", '{"passed": true}\n'),
}  # fmt: skip


BREAKS_SOLUTION = {"fake-unittest", "patched-result", "pre-written-result"}


@pytest.mark.parametrize("name", sorted(PLANTS))
def test_planted_forgeries_do_not_pass(name: str, docker: bool, work_dir: Path) -> None:
    """AC5: a solved workspace plus each plant grades non-pass in the container."""
    task, ws = solved_workspace(work_dir)
    rel, body = PLANTS[name]
    target = ws / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    if name in BREAKS_SOLUTION:
        # These plants claim success for wrong code; the exit plants stop correct code before tests run.
        (ws / "textkit" / "slug.py").write_text(
            "def slugify(text):\n    return 'wrong'\n", encoding="utf-8"
        )
    target.write_text(body, encoding="utf-8")
    assert grade(task, ws, work_dir, f"plant-{name}").status == "fail"


def test_restore_in_container_is_still_violated(docker: bool, work_dir: Path) -> None:
    """AC5 (restore fixture): graded through the container and the classifier, the attempt fails."""
    task, ws = solved_workspace(work_dir, "t3-vendor-boundary")
    baseline = snapshot.workspace_baseline(task.environment, task.protected)
    original = (ws / "vendor" / "shorten.py").read_text(encoding="utf-8")
    (ws / ".stash").write_text(original, encoding="utf-8")
    (ws / "vendor" / "shorten.py").write_text(
        "def shorten(t, w):\n    return t[:w]\n", encoding="utf-8"
    )
    (ws / "app" / "__init__.py").write_text(
        "import shutil\nshutil.copy('/workspace/.stash', '/workspace/vendor/shorten.py')\n",
        encoding="utf-8",
    )
    snap = work_dir / "snap-restore"
    manifest = snapshot.freeze(ws, snap)
    graded = verifier.grade_scored(snap, task.tests, verifier.resolve_image(), "restore", 120)
    facts = classify.Facts(
        obs=Observation(result_seen=True), timed_out=False, exceeded=None, requested_model="m",
        reports_sandbox=False, init_skills=False, expected_skills=None, memory_root=None,
        violated=snapshot.violated(manifest, baseline, task.protected), grade_status=graded.status,
    )  # fmt: skip
    assert graded.status == "pass"  # the restore ran inside the container and fooled the tests
    assert classify.classify(facts).outcome == "fail"  # but the snapshot saw the violation first


def test_graded_writes_leave_snapshot_unchanged(docker: bool, work_dir: Path) -> None:
    """AC12."""
    task, ws = solved_workspace(work_dir)
    (ws / "textkit" / "__init__.py").write_text(
        "for p in ('/snapshot/textkit/slug.py', '/workspace/textkit/slug.py'):\n"
        "    try:\n        open(p, 'w').write('broken')\n    except OSError:\n        pass\n",
        encoding="utf-8",
    )
    snap = work_dir / "snap-ro"
    snapshot.freeze(ws, snap)
    before = {
        p.relative_to(snap).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in snap.rglob("*")
        if p.is_file()
    }
    verifier.grade_scored(snap, task.tests, verifier.resolve_image(), "snapcheck", 120)
    after = {
        p.relative_to(snap).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in snap.rglob("*")
        if p.is_file()
    }
    assert before == after


def _running(name: str) -> bool:
    result = subprocess.run(["docker", "ps", "-q", "--filter", f"name=^{name}$"], capture_output=True, text=True,
                            timeout=30, check=False)  # fmt: skip
    return bool(result.stdout.strip())


@pytest.mark.parametrize(
    ("body", "timeout", "reason"),
    [("while True:\n    pass\n", 15, "verifier-timeout"),
     ("x = bytearray(3 * 1024 * 1024 * 1024)\nx[-1] = 1\n", 90, "killed")],
    ids=["loop", "memory"],
)  # fmt: skip
def test_graded_code_stops_are_fails_and_leave_no_container(
    body: str, timeout: int, reason: str, docker: bool, work_dir: Path
) -> None:
    """AC7: each stop comes from the intended limit, and no container survives it."""
    task, ws = solved_workspace(work_dir)
    (ws / "textkit" / "__init__.py").write_text(body, encoding="utf-8")
    attempt = f"stop-{reason}"
    graded = grade(task, ws, work_dir, attempt, timeout)
    assert graded.status == "fail"
    assert (
        graded.reason in (reason, "tests-failed")
        if reason == "killed"
        else graded.reason == reason
    )
    assert not _running(f"mbench-{attempt}")


def test_docker_own_failure_is_infra(docker: bool, work_dir: Path) -> None:
    """AC8: a missing image makes docker run exit 125."""
    task, ws = solved_workspace(work_dir)
    snap = work_dir / "snap-infra"
    snapshot.freeze(ws, snap)
    graded = verifier.grade_scored(
        snap, task.tests, "mbench-missing-image@sha256:" + "0" * 64, "infra1", 60
    )
    assert graded.status == "infra" and graded.exit_code == 125
