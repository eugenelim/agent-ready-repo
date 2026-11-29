"""Task gates and completion preserve unrelated pre-existing working changes."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest


def _harness() -> ModuleType:
    """Load the shared fixture under its pack-qualified name."""
    name = "core_work_loop_candidate_harness"
    if name not in sys.modules:
        path = Path(__file__).with_name("supervisor_harness.py")
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec is not None and spec.loader is not None
        sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[name])
    return sys.modules[name]


h = _harness()
pytestmark = h.sup.INTEGRATION


def _repo(tmp_path: Path, *, writes: str | None = None, tdd: bool = False) -> Path:
    """Create unrelated tracked and untracked work before the first issuance."""
    plan = h.sup.PLAN if tdd else h.sup.plan(h.sup.task(
        "T1", "Release note is written", mode="goal-based", tests="no stub", writes=writes,
    ))
    repo = h.make_repo(tmp_path, plan=plan)
    (repo / "deleted.txt").write_text("keep committed\n")
    h.git(repo, "add", "deleted.txt")
    h.git(repo, "commit", "-qm", "fixture tracked deletion")
    (repo / "deleted.txt").unlink()
    (repo / "README.md").write_text("unrelated tracked edit\n")
    (repo / "plans").mkdir()
    (repo / "plans/local.md").write_text("unrelated plan\n")
    assert h.start(repo)[0] == 0
    return repo


@pytest.mark.parametrize("writes", [None, "release.txt"])
def test_task_and_final_gates_preserve_unrelated_changes(tmp_path: Path, writes: str | None) -> None:
    """A complete real run admits the task but leaves all ambient work untouched."""
    repo = _repo(tmp_path, writes=writes)
    controller = h.Controller(repo, tmp_path / "effects.log")
    result = controller.drive()
    assert result.get("terminal"), result
    assert h.git(repo, "show", "HEAD:release.txt") == "ready\n"
    assert "plans/local.md" not in h.workspace(repo).git.tree_modes()
    assert h.git(repo, "show", "HEAD:deleted.txt") == "keep committed\n"
    assert (repo / "README.md").read_text() == "unrelated tracked edit\n"
    assert (repo / "plans/local.md").read_text() == "unrelated plan\n"
    assert not (repo / "deleted.txt").exists()
    assert h.git(repo, "diff", "--cached", "--name-only") == ""


def test_failed_task_retry_keeps_its_edits(tmp_path: Path) -> None:
    """A new request after failure still owns the prior attempt's task edits."""
    repo = _repo(tmp_path)
    controller = h.Controller(repo, tmp_path / "effects.log")
    request = h.run_cli(repo, "next", h.SPEC_DIR)[1]["request"]
    result = controller.work(request)
    result["gate"] = {"passed": False}
    code, out = controller.report(result)
    assert code == 0, out
    result = controller.drive()
    assert result.get("terminal"), result
    assert h.git(repo, "show", "HEAD:release.txt") == "ready\n"
    assert "plans/local.md" not in h.workspace(repo).git.tree_modes()


@pytest.mark.parametrize("writes", [None, "release.txt"])
def test_legacy_boolean_report_preserves_unrelated_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, writes: str | None,
) -> None:
    """A retained boolean run admits only owned files without executing gates."""
    attempts = h.cli._supervisor("_supervisor_attempt.py").Attempts
    original = attempts._pin_body

    def legacy_pin(self: Any, run_id: str, digests: dict[str, str]) -> bytes:
        """Model the old release's serializer without rewriting retained state."""
        body = json.loads(original(self, run_id, digests))
        body.pop("gate_execution_protocol", None)
        return json.dumps(body).encode()

    with monkeypatch.context() as old:
        old.setattr(attempts, "_pin_body", legacy_pin)
        repo = _repo(tmp_path, writes=writes)
    h.git(repo, "add", "README.md")
    staged = h.git(repo, "ls-files", "--stage", "README.md")
    request = h.run_cli(repo, "next", h.SPEC_DIR)[1]["request"]
    (repo / "release.txt").write_text("ready\n")
    report = tmp_path / "boolean-result.json"
    report.write_text(json.dumps({
        "schema_version": 1, "run_id": request["run_id"],
        "request_id": request["request_id"], "kind": "implement-task",
        "gate": {"passed": True},
    }))
    code, out = h.run_cli(repo, "report", h.SPEC_DIR, str(report))
    assert code == 0 and out["admitted"] == "implement", out
    assert h.git(repo, "show", "HEAD:release.txt") == "ready\n"
    assert "plans/local.md" not in h.workspace(repo).git.tree_modes()
    assert (repo / "plans/local.md").read_bytes() == b"unrelated plan\n"
    assert (repo / "README.md").read_bytes() == b"unrelated tracked edit\n"
    assert h.git(repo, "ls-files", "--stage", "README.md") == staged
    assert h.git(repo, "show", "HEAD:deleted.txt") == "keep committed\n"
    assert not (repo / "deleted.txt").exists()
    store = h.workspace(repo).git.ensure_store(request["run_id"])
    assert not list(store.glob("exec-*.json"))


def test_stub_admission_ignores_preserved_files(tmp_path: Path) -> None:
    """The exact-stub guard sees the task delta, not pre-existing user files."""
    repo = _repo(tmp_path, tdd=True)
    request = h.run_cli(repo, "next", h.SPEC_DIR)[1]["request"]
    assert request["kind"] == "write-stub"
    controller = h.Controller(repo, tmp_path / "effects.log")
    code, out = controller.report(controller.work(request))
    assert code == 0, out
    assert out["admitted"] == "stub"
    assert "plans/local.md" not in h.workspace(repo).git.tree_modes()


@pytest.mark.parametrize("writes", [None, "release.txt/"])
def test_ambiguous_baseline_or_invalid_scope_refuses(tmp_path: Path, writes: str | None) -> None:
    """Neither overlapping user edits nor malformed scope silently widen a candidate."""
    repo = _repo(tmp_path, writes=writes)
    request = h.run_cli(repo, "next", h.SPEC_DIR)[1]["request"]
    (repo / "README.md").write_text("modified again during task\n")
    head = h.git(repo, "rev-parse", "HEAD")
    code, out = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 1, out
    assert h.git(repo, "rev-parse", "HEAD") == head


def test_legacy_attempt_without_baseline_refuses(tmp_path: Path) -> None:
    """A missing old snapshot cannot be reconstructed from today's dirty tree."""
    repo = _repo(tmp_path)
    request = h.run_cli(repo, "next", h.SPEC_DIR)[1]["request"]
    store = h.workspace(repo).git.ensure_store(request["run_id"])
    (store / "working-baseline.json").unlink(missing_ok=True)
    code, out = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 1, out
    assert "baseline" in json.dumps(out)


def test_declared_subtree_and_deletion_preserve_staged_work(tmp_path: Path) -> None:
    """Exact and subtree scope retain deletion/modes but never consume another index entry."""
    repo = _repo(tmp_path, writes="src/**, deleted.txt")
    h.git(repo, "add", "plans/local.md")
    staged = h.git(repo, "ls-files", "--stage", "plans/local.md")
    request = h.run_cli(repo, "next", h.SPEC_DIR)[1]["request"]
    (repo / "src").mkdir()
    (repo / "src/new.py").write_text("print('owned')\n")
    (repo / "src/new.py").chmod(0o755)
    (repo / "src-other.py").write_text("unrelated new change\n")
    code, out = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 0, out
    controller = h.Controller(repo, tmp_path / "effects.log")
    code, out = controller.report({
        "schema_version": 1, "run_id": request["run_id"], "request_id": request["request_id"],
        "kind": "implement-task", "gate": {"passed": True},
    })
    assert code == 0, out
    tree = h.workspace(repo).git.tree_modes()
    assert tree["src/new.py"][0] == "100755"
    assert "deleted.txt" not in tree
    assert "plans/local.md" not in tree
    assert "src-other.py" not in tree
    assert h.git(repo, "ls-files", "--stage", "plans/local.md") == staged
    out = h.run_cli(repo, "next", h.SPEC_DIR)[1]
    assert out["request"]["reason"] == "uncommitted-changes", out


def test_large_preexisting_plan_set_is_not_materialized(tmp_path: Path) -> None:
    """The real incident's file count does not enter the gate's candidate tree."""
    repo = _repo(tmp_path, writes="release.txt")
    for index in range(6471):
        (repo / "plans" / f"plan-{index:04d}.md").write_text("local\n")
    request = h.run_cli(repo, "next", h.SPEC_DIR)[1]["request"]
    (repo / "release.txt").write_text("ready\n")
    code, out = h.run_cli(repo, "execute-gates", h.SPEC_DIR, "--request", request["request_id"])
    assert code == 0, out
    ws = h.workspace(repo)
    store = ws.git.ensure_store(request["run_id"])
    manifest = json.loads((store / (
        "candidate-" + out["execution"]["execution_id"] + ".json"
    )).read_text())
    assert not any(path.startswith("plans/") for path in ws.git.tree_modes(manifest["tree"]))
    assert len(list((repo / "plans").iterdir())) == 6472


@pytest.mark.parametrize("committed", [True, False])
def test_preexisting_stub_keeps_task_ownership(tmp_path: Path, committed: bool) -> None:
    """Automatic red proof and explicitly owned pre-existing stubs both progress."""
    plan = h.sup.plan(h.sup.TASKS["calc"](
        **({} if committed else {"writes": "test_calc.py, calc.py"}),
    ))
    repo = h.make_repo(tmp_path, plan=plan)
    (repo / "test_calc.py").write_text(h.sup.STUB)
    if committed:
        h.git(repo, "add", "test_calc.py")
        h.git(repo, "commit", "-qm", "fixture preexisting stub")
    (repo / "unrelated.md").write_text("keep\n")
    assert h.start(repo)[0] == 0
    request = h.run_cli(repo, "next", h.SPEC_DIR)[1]["request"]
    controller = h.Controller(repo, tmp_path / "effects.log")
    result = controller.work(request)
    code, out = controller.report(result)
    assert code == 0, out
    assert "unrelated.md" not in h.workspace(repo).git.tree_modes()
