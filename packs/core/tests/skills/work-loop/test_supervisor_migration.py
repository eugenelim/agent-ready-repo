"""Owner-invoked migration preserves an adopter run without pack source."""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import py_compile
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[2] / ".apm" / "skills" / "work-loop" / "scripts"


def _load(path: Path, label: str) -> ModuleType:
    """Load this pack's helper under a path-specific qualified module name."""
    name = (
        "core_work_loop_migration_" + label + hashlib.sha256(str(path).encode()).hexdigest()[:12]
    )
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


h = _load(HERE / "supervisor_harness.py", "harness")
pytestmark = h.sup.INTEGRATION


def test_migration_cli_has_a_separate_preview_interface() -> None:
    """The upgrade surface is available without adding a normal-supervisor bypass."""
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "migrate-supervisor.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "preview" in result.stdout and "apply" in result.stdout


def _run(module: ModuleType, repo: Path, *args: str) -> tuple[int, dict[str, Any]]:
    """Drive a CLI in-process without hiding its return code."""
    output = io.StringIO()
    with h.git_identity(), contextlib.redirect_stdout(output):
        code = module.main(list(args), cwd=repo)
    return code, json.loads(output.getvalue())


def _adopter(
    tmp_path: Path, *, open_attempt: bool = False, gate_records: bool = False
) -> tuple[Path, Path, ModuleType, str]:
    """Start with the old installed surface, then commit a replacement without pack source."""
    plan = h.sup.plan(h.sup.task("T1", "Release note", mode="goal-based", tests="no stub"))
    repo = h.make_repo(tmp_path, plan=plan)
    skill = repo / ".agents" / "skills" / "work-loop"
    shutil.copytree(SCRIPTS.parent, skill, ignore=shutil.ignore_patterns("__pycache__"))
    (skill / "scripts" / "migrate-supervisor.py").unlink()
    h.git(repo, "add", ".agents")
    h.git(repo, "commit", "-qm", "install original tools")
    old = _load(skill / "scripts" / "work-supervisor.py", "old")
    with patch.object(h, "cli", old):
        if gate_records:
            spec_path = repo / h.SPEC_DIR / "spec.md"
            approved = spec_path.read_bytes()
            spec_path.write_bytes(approved.replace(b"**Status:** Approved", b"**Status:** Draft"))
            h.git(repo, "add", h.SPEC_DIR)
            h.git(repo, "commit", "-qm", "draft for owner gate")
            code, result = h.run_cli(
                repo, "park", h.SPEC_DIR, "--gate", "spec-approved",
                "--intent", "code", "--code-trust", "trusted",
            )
            assert code == 0 and result["status"] == "parked", result
            spec_path.write_bytes(approved)
            h.git(repo, "add", h.SPEC_DIR)
            h.git(repo, "commit", "-qm", "approve parked spec")
        code, result = h.start(repo)
        assert code == 0, result
        request = h.run_cli(repo, "next", h.SPEC_DIR)[1]["request"]
        run_id = request["run_id"]
        if not open_attempt:
            report = {
                "schema_version": 1,
                "request_id": request["request_id"],
                "run_id": run_id,
                "kind": "implement-task",
                "gate": {"passed": False},
            }
            path = tmp_path / "failed.json"
            path.write_text(json.dumps(report))
            code, result = h.run_cli(repo, "report", h.SPEC_DIR, str(path))
            assert code == 0, result
    shutil.copyfile(SCRIPTS / "migrate-supervisor.py", skill / "scripts" / "migrate-supervisor.py")
    h.git(repo, "add", ".agents")
    h.git(repo, "commit", "-qm", "install reviewed replacement")
    (repo / "plans").mkdir()
    (repo / "plans" / "unrelated.md").write_text("preserve me\n")
    module = _load(skill / "scripts" / "migrate-supervisor.py", "migration")
    return repo, skill, module, run_id


def _store(repo: Path, run_id: str) -> Path:
    return repo / ".git" / "agentbundle-supervisor" / run_id


def _files(root: Path) -> dict[str, bytes]:
    """An independent before/after oracle for all retained state bytes."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _preview(module: ModuleType, repo: Path) -> dict[str, Any]:
    code, result = _run(module, repo, "preview", h.SPEC_DIR)
    assert code == 0, result
    return result


def _apply(module: ModuleType, repo: Path, digest: str) -> tuple[int, dict[str, Any]]:
    return _run(
        module,
        repo,
        "apply",
        h.SPEC_DIR,
        "--digest",
        digest,
        "--authority-ref",
        "owner:0123456789ab",
    )


def test_migration_preserves_genuine_gate_records(tmp_path: Path) -> None:
    """A parked gate beside an idle run survives preview, apply, and exact retry."""
    repo, _, module, run_id = _adopter(tmp_path, gate_records=True)
    gates = _store(repo, run_id).parent / "gates"
    before = _files(gates)
    assert before
    preview = _preview(module, repo)
    assert _files(gates) == before
    for name, data in before.items():
        assert preview["preview"]["history"]["gates/" + name] == hashlib.sha256(data).hexdigest()
    for _ in range(2):
        code, result = _apply(module, repo, preview["digest"])
        assert code == 0 and result["migrated"] == run_id, result
        assert _files(gates) == before


def test_changed_gate_record_invalidates_preview(tmp_path: Path) -> None:
    """Gate metadata participates in approval even though it is not a run."""
    repo, _, module, run_id = _adopter(tmp_path, gate_records=True)
    preview = _preview(module, repo)
    store = _store(repo, run_id)
    before = _files(store)
    record = next((store.parent / "gates").glob("*.json"))
    record.write_bytes(record.read_bytes() + b"\n")
    code, result = _apply(module, repo, preview["digest"])
    assert code == 1 and "preview is stale" in result["refusal"]["detail"], result
    assert _files(store) == before


@pytest.mark.parametrize("fault", ["unknown", "gate-link", "run-link", "nested-link", "gate-file"])
def test_store_metadata_refuses_unsafe_entries(tmp_path: Path, fault: str) -> None:
    """Reserved metadata cannot hide unknown children or unsafe directory links."""
    repo, _, module, run_id = _adopter(tmp_path)
    store = _store(repo, run_id)
    base = store.parent
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "sentinel").write_bytes(b"untouched\n")
    if fault == "unknown":
        (base / "unknown").mkdir()
    elif fault == "gate-link":
        (base / "gates").symlink_to(outside, target_is_directory=True)
    elif fault == "run-link":
        (base / "run-1234567890abcdef").symlink_to(store, target_is_directory=True)
    elif fault == "nested-link":
        (base / "gates").mkdir()
        (base / "gates" / "linked").symlink_to(outside, target_is_directory=True)
    else:
        (base / "gates").write_bytes(b"not a directory")
    before = _files(store)
    code, result = _run(module, repo, "preview", h.SPEC_DIR)
    assert code == 1 and result["refusal"]["code"] == "migration-refused", result
    assert _files(store) == before
    assert _files(outside) == {"sentinel": b"untouched\n"}


def test_reserved_metadata_counts_toward_store_entry_limit(tmp_path: Path) -> None:
    """The existing 1,000-child budget includes reserved metadata."""
    module = _load(SCRIPTS / "migrate-supervisor.py", "bounds")
    base = tmp_path / "agentbundle-supervisor"
    (base / "gates").mkdir(parents=True)
    expected = {}
    for index in range(999):
        name = f"run-{index:016x}"
        (base / name).mkdir()
        (base / name / "spec").write_text(h.SPEC_DIR)
        expected[name] = h.SPEC_DIR
    ws = SimpleNamespace(git=SimpleNamespace(hardened=SimpleNamespace(
        pins=SimpleNamespace(git_dir=tmp_path),
    )))
    with patch.object(module, "_cli", return_value=h.cli):
        assert module._runs(ws) == expected
        extra = base / "run-ffffffffffffffff"
        extra.mkdir()
        (extra / "spec").write_text(h.SPEC_DIR)
        with pytest.raises(module.MigrationRefused, match="oversized"):
            module._runs(ws)


def test_adopter_migrates_only_pins_and_keeps_history_adoption(tmp_path: Path) -> None:
    """The real installed CLI reaches the existing owner decision without resetting the run."""
    repo, skill, module, run_id = _adopter(tmp_path)
    store = _store(repo, run_id)
    staged_plan = repo / "plans" / "staged.md"
    staged_plan.write_bytes(b"staged unrelated plan\n")
    h.git(repo, "add", "plans/staged.md")
    staged_plan.write_bytes(b"unstaged revision of unrelated plan\n")

    def working_bytes() -> dict[str, bytes]:
        """Capture exact public bytes without mutable Git internals or Python caches."""
        return {
            path.relative_to(repo).as_posix(): path.read_bytes()
            for path in repo.rglob("*")
            if path.is_file()
            and not {".git", "__pycache__"}.intersection(path.relative_to(repo).parts)
        }

    ambient = working_bytes()
    index = h.git(repo, "ls-files", "--stage", "-z")

    def assert_public_unchanged() -> None:
        """Each public operation preserves both working bytes and staged entries."""
        assert working_bytes() == ambient
        assert h.git(repo, "ls-files", "--stage", "-z") == index
    before = _files(store)
    public = h.git(repo, "status", "--porcelain")
    history = h.git(repo, "log", "--format=%H")
    old_pins = json.loads(before["pins.json"])
    preview = _preview(module, repo)
    assert _files(store) == before
    assert_public_unchanged()
    code, result = _apply(module, repo, preview["digest"])
    assert code == 0, result
    assert_public_unchanged()
    after = _files(store)
    assert {
        k: v for k, v in after.items() if not k.startswith("migration-") and k != "pins.json"
    } == {k: v for k, v in before.items() if k != "pins.json"}
    new_pins = json.loads(after["pins.json"])
    assert {k: v for k, v in new_pins.items() if k != "digests"} == {
        k: v for k, v in old_pins.items() if k != "digests"
    }
    assert new_pins["digests"] == preview["preview"]["target"]
    assert h.git(repo, "status", "--porcelain") == public
    assert h.git(repo, "log", "--format=%H") == history
    assert _apply(module, repo, preview["digest"])[0] == 0
    assert _files(store) == after
    assert_public_unchanged()
    script = skill / "scripts" / "work-supervisor.py"
    completed = subprocess.run(
        [sys.executable, str(script), "next", h.SPEC_DIR],
        cwd=repo,
        env={**os.environ, **h.GIT_ENV},
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    request = json.loads(completed.stdout)["request"]
    assert request["kind"] == "human-decision"
    assert request["reason"] == "history-adoption"


@pytest.mark.parametrize("change", ["head", "store", "target", "policy"])
def test_changed_preview_refuses_without_pin_write(tmp_path: Path, change: str) -> None:
    repo, skill, module, run_id = _adopter(tmp_path)
    preview = _preview(module, repo)
    pins = _store(repo, run_id) / "pins.json"
    before = pins.read_bytes()
    if change == "head":
        h.git(repo, "commit", "--allow-empty", "-qm", "new history")
    elif change == "store":
        (_store(repo, run_id) / "new-evidence").write_text("changed")
    else:
        target = skill / ("supervisor-policy.json" if change == "policy" else "SKILL.md")
        target.write_text(target.read_text() + "\n")
        h.git(repo, "add", ".agents")
        h.git(repo, "commit", "-qm", "different replacement")
    code, result = _apply(module, repo, preview["digest"])
    assert code == 1 and result["refusal"]["code"] == "migration-refused", result
    assert pins.read_bytes() == before
    assert not list(_store(repo, run_id).glob("migration-*.json"))


def test_open_attempt_refuses_without_mutation(tmp_path: Path) -> None:
    repo, _, module, run_id = _adopter(tmp_path, open_attempt=True)
    before = _files(_store(repo, run_id))
    code, result = _run(module, repo, "preview", h.SPEC_DIR)
    assert code == 1 and "open or uncleared" in result["refusal"]["detail"], result
    assert _files(_store(repo, run_id)) == before


@pytest.mark.parametrize("stage", ["receipt-written", "pins-replaced"])
def test_exact_retry_finishes_interrupted_transition(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stage: str,
) -> None:
    repo, _, module, run_id = _adopter(tmp_path)
    preview = _preview(module, repo)
    before = _files(_store(repo, run_id))

    def crash(point: str) -> None:
        if point == stage:
            raise KeyboardInterrupt

    monkeypatch.setattr(module, "_checkpoint", crash)
    with pytest.raises(KeyboardInterrupt):
        _apply(module, repo, preview["digest"])
    monkeypatch.setattr(module, "_checkpoint", lambda _: None)
    code, result = _apply(module, repo, preview["digest"])
    assert code == 0, result
    after = _files(_store(repo, run_id))
    assert {
        k: v for k, v in after.items() if not k.startswith("migration-") and k != "pins.json"
    } == {k: v for k, v in before.items() if k != "pins.json"}


@pytest.mark.parametrize(
    "fault",
    [
        "missing-pins",
        "malformed-pins",
        "hardlink",
        "symlink",
        "pending-regeneration",
        "unfinished-gate",
        "held-result",
        "orphan-marker",
        "nonfinite-pins",
    ],
)
def test_unsafe_or_unsettled_store_refuses(tmp_path: Path, fault: str) -> None:
    """A preview never repairs ambiguous execution or trust state."""
    repo, _, module, run_id = _adopter(tmp_path)
    store = _store(repo, run_id)
    pins = store / "pins.json"
    if fault == "missing-pins":
        pins.unlink()
    elif fault == "malformed-pins":
        pins.write_text('{"schema_version": 1}')
    elif fault == "nonfinite-pins":
        record = json.loads(pins.read_text())
        record["invalid"] = float("nan")
        pins.write_text(json.dumps(record))
    elif fault == "orphan-marker":
        (store / "attempts" / "999999.reported").write_bytes(b"")
    elif fault == "hardlink":
        os.link(pins, store / "linked-pins")
    elif fault == "symlink":
        (store / "linked-pins").symlink_to(pins)
    elif fault == "pending-regeneration":
        (store / "regenerate.json").write_text("{}")
    elif fault == "unfinished-gate":
        record = {
            "schema_version": 1,
            "type": "gate-execution.v1",
            "execution_id": "exec-unfinished",
            "run_id": run_id,
            "request_id": "request",
            "issuance_id": run_id + ":000001",
            "task_revision": "a" * 64,
            "candidate_tree_digest": "b" * 64,
            "gate_declaration_digest": "c" * 64,
            "commands": [],
            "outcome": "started",
        }
        (store / "exec-unfinished.started.json").write_text(json.dumps(record))
    else:
        (store / "held").mkdir()
        (store / "held" / "result.json").write_text("{}")
    before = _files(store)
    code, result = _run(module, repo, "preview", h.SPEC_DIR)
    assert code == 1 and result["refusal"]["code"] == "migration-refused", result
    assert _files(store) == before


def test_other_spec_open_attempt_blocks_migration(tmp_path: Path) -> None:
    """An idle selected run cannot migrate while another spec is executing."""
    repo, _, module, run_id = _adopter(tmp_path)
    other_id = "run-1234567890abcdef"
    other_spec = "docs/specs/other"
    store = _store(repo, other_id)
    shutil.copytree(_store(repo, run_id), store)
    (repo / other_spec / ".supervisor").mkdir(parents=True)
    (store / "spec").write_text(other_spec)
    pins = json.loads((store / "pins.json").read_text())
    pins.update(run_id=other_id, spec=other_spec)
    (store / "pins.json").write_text(json.dumps(pins))
    attempts = store / "attempts"
    record_path = next(attempts.glob("[0-9]*.json"))
    record = json.loads(record_path.read_text())
    record.update(run_id=other_id, spec=other_spec)
    record_path.write_text(json.dumps(record))
    record_path.with_suffix(".reported").unlink()
    before = _files(_store(repo, run_id))
    code, result = _run(module, repo, "preview", h.SPEC_DIR)
    assert code == 1 and "open or uncleared" in result["refusal"]["detail"], result
    assert _files(_store(repo, run_id)) == before


def test_changed_state_after_receipt_does_not_replace_pins(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The final compare catches a change after receipt creation too."""
    repo, _, module, run_id = _adopter(tmp_path)
    preview = _preview(module, repo)
    store = _store(repo, run_id)
    before = (store / "pins.json").read_bytes()

    def change(point: str) -> None:
        if point == "receipt-written":
            (store / "new-state").write_text("concurrent change")

    monkeypatch.setattr(module, "_checkpoint", change)
    code, result = _apply(module, repo, preview["digest"])
    assert code == 1 and "changed before pin" in result["refusal"]["detail"], result
    assert (store / "pins.json").read_bytes() == before


def test_uncommitted_install_and_missing_owner_refuse(tmp_path: Path) -> None:
    repo, skill, module, run_id = _adopter(tmp_path)
    preview = _preview(module, repo)
    before = _files(_store(repo, run_id))
    code, result = _run(
        module,
        repo,
        "apply",
        h.SPEC_DIR,
        "--digest",
        preview["digest"],
        "--authority-ref",
        "controller:0123456789ab",
    )
    assert code == 1 and "owner authority" in result["refusal"]["detail"], result
    (skill / "SKILL.md").write_text("uncommitted replacement")
    code, result = _run(module, repo, "preview", h.SPEC_DIR)
    assert code == 1 and "committed tree" in result["refusal"]["detail"], result
    assert _files(_store(repo, run_id)) == before


def test_empty_other_run_directory_is_not_hidden(tmp_path: Path) -> None:
    repo, _, module, run_id = _adopter(tmp_path)
    _store(repo, "run-1234567890abcdef").mkdir()
    before = _files(_store(repo, run_id))
    code, result = _run(module, repo, "preview", h.SPEC_DIR)
    assert code == 1 and result["refusal"]["code"] == "migration-refused", result
    assert _files(_store(repo, run_id)) == before


def test_bootstrap_ignores_planted_valid_bytecode(tmp_path: Path) -> None:
    """The migration bootstrap loads committed source even with a valid timestamp cache."""
    repo, skill, module, _ = _adopter(tmp_path)
    target = skill / "scripts" / "work-supervisor.py"
    source = target.read_bytes()
    stamp = target.stat().st_mtime_ns
    attack = b"raise RuntimeError('planted bytecode executed')\n"
    target.write_bytes(attack + b"#" * (len(source) - len(attack)))
    os.utime(target, ns=(stamp, stamp))
    py_compile.compile(str(target), doraise=True)
    target.write_bytes(source)
    os.utime(target, ns=(stamp, stamp))
    assert _preview(module, repo)["digest"]


def test_concurrent_history_requires_a_valid_settled_record(tmp_path: Path) -> None:
    """Closed concurrent history is retained; unknown, active and malformed state refuses."""
    repo, _, module, run_id = _adopter(tmp_path)
    folder = _store(repo, run_id) / "consumed"
    folder.mkdir()
    path = folder / "example.json"
    record = {
        "schema_version": 1,
        "run_id": run_id,
        "request_id": "request",
        "task_id": "task",
        "revision": "a" * 64,
        "state": "landed",
    }
    for state in ("landed", "floor", "discarded", "cancelled", "conflict"):
        path.write_text(json.dumps({**record, "state": state}))
        _preview(module, repo)
    for state in ("running", "consumed", "held", "residue", "unknown"):
        path.write_text(json.dumps({**record, "state": state}))
        before = _files(_store(repo, run_id))
        code, result = _run(module, repo, "preview", h.SPEC_DIR)
        assert code == 1 and "unresolved concurrent" in result["refusal"]["detail"], result
        assert _files(_store(repo, run_id)) == before
    path.write_text('{"state":"landed"}')
    code, result = _run(module, repo, "preview", h.SPEC_DIR)
    assert code == 1 and "malformed" in result["refusal"]["detail"], result


@pytest.mark.parametrize("name", ["work-supervisor.py", "_supervisor_admission.py"])
def test_migration_refuses_modified_code_before_import(tmp_path: Path, name: str) -> None:
    """Uncommitted replacement code is data until the entire install is verified."""
    repo, skill, migration, _ = _adopter(tmp_path)
    marker = tmp_path / "executed"
    source = skill / "scripts" / name
    source.write_text(
        source.read_text()
        + f"\nfrom pathlib import Path\nPath({str(marker)!r}).write_text('executed')\n"
    )
    with h.git_identity():
        result = subprocess.run(
            [
                sys.executable,
                str(skill / "scripts" / "migrate-supervisor.py"),
                "preview",
                h.SPEC_DIR,
            ],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )
    assert result.returncode == 1, result.stderr
    assert "committed tree" in json.loads(result.stdout)["refusal"]["detail"]
    assert not marker.exists()


def test_bootstrap_reader_without_posix_open_flags(tmp_path: Path, monkeypatch: Any) -> None:
    """Portable platforms retain plain-file checks without optional open flags."""
    module = _load(SCRIPTS / "migrate-supervisor.py", "portable")
    source = tmp_path / "source.py"
    source.write_bytes(b"verified source")
    monkeypatch.delattr(os, "O_NOFOLLOW", raising=False)
    monkeypatch.delattr(os, "O_NONBLOCK", raising=False)
    assert module._bootstrap_read(tmp_path, source) == b"verified source"
    linked = tmp_path / "linked.py"
    linked.symlink_to(source)
    with pytest.raises(module.MigrationRefused):
        module._bootstrap_read(tmp_path, linked)


def test_retained_gate_output_is_never_read_or_fingerprinted(tmp_path: Path) -> None:
    """gate-output.json is listed but never read, at the run-store and store-base roots."""
    repo, _skill, module, run_id = _adopter(tmp_path)
    retained = _store(repo, run_id) / "gate-output.json"
    retained.write_bytes(b'{"executions": []}')
    real_read = module._read
    roots: list[Path] = []

    def guarded(ws: Any, root: Path, path: Path, limit: int = module.MAX_RECORD) -> bytes:
        assert path.name != "gate-output.json", f"read {path}"
        roots.append(root)
        return real_read(ws, root, path, limit)

    with patch.object(module, "_read", guarded):
        preview = _preview(module, repo)
        retained.write_bytes(b'{"executions": ["changed after the preview"]}')
        code, result = _apply(module, repo, preview["digest"])
    assert code == 0, result
    store = _store(repo, run_id)
    assert store in roots and store.parent in roots  # both fingerprint roots were walked
