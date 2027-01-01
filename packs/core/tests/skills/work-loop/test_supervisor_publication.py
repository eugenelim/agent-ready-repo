"""Portable completion over real Git publication histories, without a local run store."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest


def _helper() -> ModuleType:
    """Load the shared harness without putting skill scripts on sys.path."""
    name = "core_work_loop_supervisor_harness"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            name, Path(__file__).with_name("supervisor_harness.py"),
        )
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


h = _helper()
pytestmark = h.sup.INTEGRATION
COMPLETION = f"{h.SPEC_DIR}/delivery/completion.jsonl"


@pytest.fixture(scope="module")
def completed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Amortize the real gates and reviews; publication clones have no run store."""
    root = tmp_path_factory.mktemp("publication")
    repo = h.make_repo(root)
    assert h.start(repo)[0] == 0
    assert h.Controller(repo, root / "effects.log").drive().get("terminal")
    return repo


def publish(source: Path, root: Path, *, shallow: bool = False) -> Path:
    """Publish one ordinary feature commit, then clone without checkpoint refs or store."""
    staging = root / "publication"
    h.git(root, "clone", "-q", str(source), str(staging))
    tree = h.git(staging, "rev-parse", "HEAD^{tree}").strip()
    commit = h.git(staging, "commit-tree", tree, "-m", "feat(calc): add calculator").strip()
    h.git(staging, "update-ref", "refs/heads/main", commit)
    repo = root / "checkout"
    args = ["clone", "-q", *(["--depth", "1"] if shallow else []),
            staging.as_uri(), str(repo)]
    h.git(root, *args)
    return repo


def check(repo: Path) -> tuple[int, dict[str, Any]]:
    """Check the published tree, proving status creates no local runtime artifacts."""
    before = h.git(repo, "status", "--porcelain", "--ignored")
    head = h.git(repo, "rev-parse", "HEAD")
    out = h.run_cli(repo, "status", h.SPEC_DIR, "--json", "--check")
    assert h.git(repo, "status", "--porcelain", "--ignored") == before
    assert h.git(repo, "rev-parse", "HEAD") == head
    assert not (repo / ".git" / "agentbundle-supervisor").exists()
    assert not (repo / h.SPEC_DIR / ".supervisor").exists()
    assert not (repo / ".loop-run").exists()
    return out


@pytest.mark.parametrize("shallow", [False, True])
def test_squash_needs_no_supervisor_ancestry(
    completed: Path, tmp_path: Path, shallow: bool,
) -> None:
    """One feature commit preserves completion, including a depth-one clone."""
    repo = publish(completed, tmp_path, shallow=shallow)
    assert h.git(repo, "rev-list", "--count", "HEAD").strip() == "1"
    assert "Supervisor-" not in h.git(repo, "log", "--format=%B")
    code, out = check(repo)
    assert code == 0 and out["terminal"] and out["readiness"]["ready"], out
    assert out["verification"] == "committed-records-only"
    assert out["publication"]["status"] == "current"
    assert out["route"] == h.cli._ROUTE_TERMINAL


@pytest.mark.parametrize("target", [
    "README.md", "calc.py", f"{h.SPEC_DIR}/spec.md", f"{h.SPEC_DIR}/plan.md",
    f"{h.SPEC_DIR}/delivery/evidence.jsonl", "new-feature.txt",
])
def test_changed_content_is_stale_not_a_replayed_run(
    completed: Path, tmp_path: Path, target: str,
) -> None:
    """Later feature work invalidates old completion without blocking soundness checks."""
    repo = publish(completed, tmp_path)
    path = repo / target
    if target.endswith("evidence.jsonl"):
        # Valid framing with different serialization still changes the bound bytes.
        frames = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
        path.write_text("".join(json.dumps(r) + "\n" for r in frames), encoding="utf-8")
    else:
        with path.open("a", encoding="utf-8") as handle:
            handle.write("\nchanged\n")
    h.git(repo, "add", target)
    h.git(repo, "commit", "-qm", "feat(other): change content")
    code, out = check(repo)
    assert code == 0 and not out["terminal"] and not out["readiness"]["ready"], out
    assert out["publication"]["status"] == "stale" and out["request"] is None
    assert out["route"] == h.cli._ROUTE_STALE


def test_executable_bit_is_part_of_completion(completed: Path, tmp_path: Path) -> None:
    """A mode-only change cannot reuse evidence for the old delivered tree."""
    repo = publish(completed, tmp_path)
    h.git(repo, "update-index", "--chmod=+x", "calc.py")
    h.git(repo, "commit", "-qm", "fix(calc): change mode")
    if os.name != "nt":
        (repo / "calc.py").chmod(0o755)
    code, out = check(repo)
    assert code == 0 and not out["terminal"], out


def test_progress_marks_preserve_completion(completed: Path, tmp_path: Path) -> None:
    """Normal closeout status and checkbox edits do not change the delivered contract."""
    repo = publish(completed, tmp_path)
    for name, status in (("spec.md", "Shipped"), ("plan.md", "Done")):
        path = repo / h.SPEC_DIR / name
        text = path.read_text("utf-8").replace("**Status:** Approved", f"**Status:** {status}")
        text = text.replace("- [ ] **AC-", "- [x] **AC-")
        path.write_text(text, encoding="utf-8")
    h.git(repo, "add", "-A")
    h.git(repo, "commit", "-qm", "docs(calc): mark delivered")
    code, out = check(repo)
    assert code == 0 and out["terminal"], out


@pytest.mark.parametrize("damage", [
    "missing", "truncated", "version", "duplicate", "type", "receipt", "receipt-stale",
    "old-receipt", "mode", "oversized",
])
def test_malformed_completion_never_falls_back(
    completed: Path, tmp_path: Path, damage: str,
) -> None:
    """Protocol-bound missing or malformed publication evidence refuses."""
    repo = publish(completed, tmp_path)
    path = repo / COMPLETION
    if damage == "missing":
        path.unlink()
    elif damage == "truncated":
        path.write_text('{"schema_version":', encoding="utf-8")
    elif damage == "duplicate":
        record = json.loads(path.read_text("utf-8"))
        path.write_text('{"schema_version":1,' + json.dumps(record)[1:] + "\n",
                        encoding="utf-8")
    elif damage in ("receipt", "receipt-stale", "old-receipt"):
        record = json.loads(path.read_text("utf-8"))
        unchanged = json.dumps(record) + "\n"
        record["receipt_id"] += ":forged"
        path.write_text(json.dumps(record) + "\n" +
                        (unchanged if damage == "old-receipt" else ""), encoding="utf-8")
        if damage == "receipt-stale":
            (repo / "README.md").write_text("later feature", encoding="utf-8")
    elif damage == "mode":
        h.git(repo, "update-index", "--chmod=+x", COMPLETION)
        if os.name != "nt":
            path.chmod(0o755)
    elif damage == "oversized":
        path.write_bytes(b" " * (1024 * 1024 + 1) + b"\n")
    else:
        record = json.loads(path.read_text("utf-8"))
        record["schema_version"] = 99 if damage == "version" else True
        path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    if damage != "mode":
        h.git(repo, "add", "-A")
    h.git(repo, "commit", "-qm", "test: damage completion")
    code, out = check(repo)
    assert code == 1 and out["refusal"]["code"] == "invalid-completion-record", out


@pytest.mark.parametrize("protocol", [99, True, None])
def test_unknown_protocol_cannot_fall_back_to_legacy(
    completed: Path, tmp_path: Path, protocol: Any,
) -> None:
    """A present invalid version cannot select legacy status by losing the completion log."""
    repo = publish(completed, tmp_path)
    (repo / COMPLETION).unlink()
    path = repo / h.SPEC_DIR / "delivery/approvals.jsonl"
    approvals = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    approvals[0]["completion_protocol"] = protocol
    path.write_text("".join(json.dumps(r) + "\n" for r in approvals), encoding="utf-8")
    h.git(repo, "add", "-A")
    h.git(repo, "commit", "-qm", "test: invalid protocol")
    code, out = check(repo)
    assert code == 1 and out["refusal"]["code"] == "invalid-completion-record", out


def test_later_protocol_declaration_requires_completion(completed: Path, tmp_path: Path) -> None:
    """A later approval's protocol declaration cannot be ignored by a legacy first row."""
    repo = publish(completed, tmp_path)
    (repo / COMPLETION).unlink()
    path = repo / h.SPEC_DIR / "delivery/approvals.jsonl"
    approvals = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    approvals.append(dict(approvals[-1], completion_protocol=1))
    approvals[0].pop("completion_protocol")
    path.write_text("".join(json.dumps(r) + "\n" for r in approvals), encoding="utf-8")
    h.git(repo, "add", "-A")
    h.git(repo, "commit", "-qm", "test: missing later protocol completion")
    code, out = check(repo)
    assert code == 1 and out["refusal"]["code"] == "invalid-completion-record", out


def test_corrupt_evidence_cannot_hide_behind_staleness(completed: Path, tmp_path: Path) -> None:
    """Unreadable terminal evidence refuses, even after subsequent product changes."""
    repo = publish(completed, tmp_path)
    path = repo / h.SPEC_DIR / "delivery/evidence.jsonl"
    path.write_text(path.read_text("utf-8") + "invalid frame\n", encoding="utf-8")
    (repo / "README.md").write_text("later feature", encoding="utf-8")
    h.git(repo, "add", "-A")
    h.git(repo, "commit", "-qm", "test: corrupt evidence")
    code, out = check(repo)
    assert code == 1 and out["refusal"]["code"] == "malformed-record", out


def test_portable_record_cannot_resume(completed: Path, tmp_path: Path) -> None:
    """Publication evidence never grants the missing run's execution authority."""
    repo = publish(completed, tmp_path)
    for verb in ("next", "execute-gates"):
        args = [verb, h.SPEC_DIR, *(["--request", "run:gates"] if verb == "execute-gates" else [])]
        code, out = h.run_cli(repo, *args)
        assert code == 1 and out["refusal"]["code"] == "supervisor-changed", out
    assert not (repo / ".git" / "agentbundle-supervisor").exists()


def test_working_contract_drift_is_not_current(completed: Path, tmp_path: Path) -> None:
    """Committed proof does not bless an edited contract in the current checkout."""
    repo = publish(completed, tmp_path)
    path = repo / h.SPEC_DIR / "spec.md"
    path.write_text(path.read_text("utf-8") + "\nNew requirement.\n", encoding="utf-8")
    code, out = check(repo)
    assert code == 0 and not out["terminal"], out


def test_stale_publication_does_not_reopen_a_retry_cap(
    completed: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Past retry counters cannot turn later unrelated feature work into a live refusal."""
    repo = publish(completed, tmp_path)
    (repo / "later.txt").write_text("later feature", encoding="utf-8")
    h.git(repo, "add", "later.txt")
    h.git(repo, "commit", "-qm", "feat(later): add feature")
    original = h.admission.Workspace

    def lower_cap(*args: Any, **kwargs: Any) -> Any:
        """Use a future reader whose cap is below this completed run's historical retries."""
        ws = original(*args, **kwargs)
        ws.policy["implementation_retry_cap"] = 1
        return ws

    monkeypatch.setattr(h.admission, "Workspace", lower_cap)
    code, checked = check(repo)
    assert code == 0 and checked["publication"]["status"] == "stale", checked
    assert checked["retry_count"] >= checked["retry_cap"], checked
    assert checked["run"]["review_budget"] is None, checked
    assert checked["publication"]["review_accounting"] == "unavailable", checked


def test_legacy_record_reader_stays_available(completed: Path, tmp_path: Path) -> None:
    """A pre-protocol run with checkpoint ancestry still uses the legacy status reader."""
    repo = tmp_path / "legacy"
    h.git(tmp_path, "clone", "-q", str(completed), str(repo))
    (repo / COMPLETION).unlink()
    approvals = repo / h.SPEC_DIR / "delivery/approvals.jsonl"
    records = [json.loads(line) for line in approvals.read_text("utf-8").splitlines()]
    for record in records:
        record.pop("completion_protocol")
    approvals.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    h.git(repo, "add", "-A")
    h.git(repo, "commit", "-qm", "test: represent legacy records")
    code, out = check(repo)
    assert code == 0 and out["terminal"] and "publication" not in out, out


def test_correction_publishes_but_live_guards_remain(
    completed: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A corrected run retains portable proof without hiding a pending live correction."""
    repo = tmp_path / "live"
    shutil.copytree(completed, repo)
    ctl = h.Controller(repo, tmp_path / "effects.log")
    task = h.loop.derive(h.workspace(repo)).tasks[0]
    code, out = h.run_cli(repo, "correct-task", h.SPEC_DIR, "--task", task["task_id"],
                          "--reason", "Correct the admitted calculator task.")
    assert code == 0, out
    request = out["request"]
    code, pending = h.run_cli(repo, "status", h.SPEC_DIR, "--json")
    assert code == 0 and not pending["terminal"] and "publication" not in pending, pending
    result = {"schema_version": 1, "run_id": request["run_id"],
              "request_id": request["request_id"], "kind": "human-decision",
              "decision": {"decision": "correct-task", "authority_ref": "owner:0123456789ab",
                           "commit": request["target_commit"]}}
    assert ctl.report(result)[0] == 0
    work = ctl.work

    def corrected(request: dict[str, Any]) -> dict[str, Any]:
        """Give the corrected subject distinct clean reviewer reports."""
        response = work(request)
        if "report" in response:
            response["report"]["report_id"] += "-corrected"
            response["report"]["terminal_status"] = "clean"
            response["report"]["findings"] = []
        return response

    monkeypatch.setattr(ctl, "work", corrected)
    assert ctl.drive().get("terminal")
    assert len((repo / COMPLETION).read_text("utf-8").splitlines()) == 2
    head = h.git(repo, "rev-parse", "HEAD")
    assert h.run_cli(repo, "next", h.SPEC_DIR)[1]["terminal"]
    assert h.git(repo, "rev-parse", "HEAD") == head
    published = publish(repo, tmp_path)
    code, checked = check(published)
    assert code == 0 and checked["terminal"], checked


@pytest.mark.parametrize("point", ["commit-built", "refs-moved", "made-recorded", "synced"])
def test_terminal_binding_and_evidence_land_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, point: str,
) -> None:
    """Every terminal transaction kill point exposes both records or neither."""
    repo = h.make_repo(tmp_path, spec=h.sup.SPEC.replace("`code`", "`spec-plan`"))
    commit_terminal = h.loop.commit_terminal

    def crash(name: str) -> None:
        """Kill only the terminal commit, after admission has succeeded."""
        if name == point:
            raise h.Crash(name)

    def terminal(ws: Any, run_id: str) -> None:
        """Scope the kill hook to the terminal transaction."""
        h.commit_module.set_kill_hook(crash)
        try:
            commit_terminal(ws, run_id)
        finally:
            h.commit_module.set_kill_hook(None)

    monkeypatch.setattr(h.loop, "commit_terminal", terminal)
    with pytest.raises(h.Crash):
        h.start(repo, "spec-plan")
    ws = h.workspace(repo)
    binding = ws.git.show(COMPLETION)
    terminal_receipts = [r for r in h.loop._evidence_receipts(ws)
                         if r["observation"]["type"] == "terminal"]
    assert bool(binding) == bool(terminal_receipts) == (point != "commit-built")
    if binding:
        published = publish(repo, tmp_path)
        code, checked = check(published)
        assert code == 0 and checked["terminal"], checked
