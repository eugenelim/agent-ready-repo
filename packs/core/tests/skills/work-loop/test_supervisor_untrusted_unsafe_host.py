"""Every verb refuses untrusted or undetermined code on a host without race-free writes.

The host query is patched false on the module the supervisor loads, so a real
descriptor-walk host drives the refusal paths, and a refusal writes nothing.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

_HELPER_PATHS = {
    "supervisor_harness": Path(__file__).resolve().parent / "supervisor_harness.py",
    "supervisor_support": Path(__file__).resolve().parent / "supervisor_support.py",
}


def _helper(name: str) -> ModuleType:
    """Load a shared supervisor test helper by path under a pack- and skill-qualified name."""
    alias = f"core_work_loop_{name}"
    if alias not in sys.modules:
        spec = importlib.util.spec_from_file_location(alias, _HELPER_PATHS[name])
        assert spec is not None and spec.loader is not None
        sys.modules[alias] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[alias])
    return sys.modules[alias]


h = _helper("supervisor_harness")
sup = _helper("supervisor_support")

pytestmark = sup.INTEGRATION

OWNER = "owner:0123456789ab"
REVIEWER = "plan-reviewer:0123456789ab"
CODE = "untrusted-unsafe-host"


def _verbs() -> list[str]:
    parser = h.cli._parser()
    (action,) = [a for a in parser._actions if getattr(a, "choices", None)]
    return sorted(action.choices)


# `park` is judged as trusted: it writes one supervisor-derived file. `gates` and `gate-output`
# write nothing and skip the check. The walks leave all three out.
_JUDGED_AS_TRUSTED = {"park", "gates", "gate-output"}


# Flags that combine two verbs; the parser lists the base verbs, so name the forms here.
_COMBINED = ("report --next", "execute-gates --report")


def _walked() -> list[str]:
    return [verb for verb in _verbs() if verb not in _JUDGED_AS_TRUSTED] + list(_COMBINED)


def _argv(repo: Path, verb: str, tmp_path: Path, trust: str = "untrusted") -> list[str]:
    """Build valid CLI arguments so every verb reaches the host trust check."""
    spec = h.SPEC_DIR
    if verb == "start":
        return ["start", spec, "--intent", "code", "--code-trust", trust,
                "--authority-ref", OWNER, "--review-authority-ref", REVIEWER,
                *h.digest_args(repo)]
    if verb == "park":
        return ["park", spec, "--gate", "spec-approved", "--intent", "code",
                "--code-trust", trust]
    if verb == "gates":
        return ["gates"]
    if verb == "gate-output":
        return ["gate-output", spec, "--execution", "exec-" + "0" * 32, "--command", "1",
                "--stream", "stdout"]
    if verb in ("report", "report --next", "execute-gates --report"):
        result = tmp_path / "result.json"
        result.write_text("{}", encoding="utf-8")
        if verb == "report --next":
            return ["report", spec, str(result), "--next"]
        if verb == "execute-gates --report":
            return ["execute-gates", spec, "--request", "req-0123456789abcdef",
                    "--report", str(result)]
        return ["report", spec, str(result)]
    if verb == "resolve-effect":
        return ["resolve-effect", spec, "--operation", "op", "--decision", "approve",
                "--authority-ref", OWNER]
    if verb in ("run-concurrent", "execute-gates"):
        return [verb, spec, "--request", "req-0123456789abcdef"]
    if verb == "commit-record":
        manifest = tmp_path / "manifest.json"
        manifest.write_text("{}", encoding="utf-8")
        return [verb, spec, "--manifest", str(manifest)]
    if verb == "correct-task":
        return [verb, spec, "--task", "T1", "--reason", "fixture correction"]
    return [verb, spec]


def _snapshot(repo: Path) -> dict[str, tuple[int, str]]:
    found: dict[str, tuple[int, str]] = {}
    for path in sorted(repo.rglob("*")):
        if path.is_file() and not path.is_symlink():
            data = path.read_bytes()
            found[path.relative_to(repo).as_posix()] = (len(data), hashlib.sha256(data).hexdigest())
    return found


@pytest.fixture
def query() -> object:
    """The module the supervisor reads the host query from."""
    return h.commit_module.sibling("_confined_mutation.py")


def _race_free(monkeypatch: pytest.MonkeyPatch, query: object, value: bool) -> None:
    monkeypatch.setattr(query, "race_free_mutation", lambda: value)


def _refused(repo: Path, argv: list[str]) -> None:
    before = _snapshot(repo)
    code, out = h.run_cli(repo, *argv)
    assert code == 1, out
    assert out["refusal"]["code"] == CODE, out
    assert _snapshot(repo) == before


def _admit(repo: Path, tmp_path: Path, trust: str) -> dict:
    code, out = h.run_cli(repo, *_argv(repo, "start", tmp_path, trust))
    assert code == 0, out
    return out


def _commit_approvals(repo: Path, text: str) -> None:
    target = repo / h.SPEC_DIR / "delivery"
    target.mkdir(parents=True, exist_ok=True)
    (target / "approvals.jsonl").write_text(text, encoding="utf-8")
    h.git(repo, "add", "-A")
    h.git(repo, "commit", "-q", "-m", "approvals")


def test_verb_list_is_read_from_the_parser() -> None:
    assert {"start", "next", "report", "status", "resolve-effect", "park", "gates"} <= set(_verbs())


def test_t2_park_is_judged_as_trusted_on_an_unsafe_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _admit(repo, tmp_path, "untrusted")
    for name, old, new in (
        ("spec.md", "**Status:** Approved", "**Status:** Draft"),
        ("plan.md", "**Status:** Approved", "**Status:** Drafting"),
    ):
        path = repo / h.SPEC_DIR / name
        path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    h.git(repo, "add", "-A")
    h.git(repo, "commit", "-q", "-m", "back to draft")
    _race_free(monkeypatch, query, False)
    _refused(repo, _argv(repo, "next", tmp_path))  # the untrusted pair at HEAD is in force
    code, out = h.run_cli(repo, *_argv(repo, "park", tmp_path, "trusted"))
    assert code == 0 and out["status"] == "parked", out


def test_t3_gates_runs_on_an_unsafe_host_with_an_untrusted_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _admit(repo, tmp_path, "untrusted")
    _race_free(monkeypatch, query, False)
    _refused(repo, _argv(repo, "next", tmp_path))  # the untrusted pair at HEAD is in force
    before = _snapshot(repo)
    code, out = h.run_cli(repo, *_argv(repo, "gates", tmp_path))
    assert code == 0 and out == {"gates": []}, out
    assert _snapshot(repo) == before


def test_gate_output_reads_on_an_unsafe_host_with_an_untrusted_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _admit(repo, tmp_path, "untrusted")
    _race_free(monkeypatch, query, False)
    _refused(repo, _argv(repo, "next", tmp_path))  # the untrusted pair at HEAD is in force
    before = _snapshot(repo)
    code, out = h.run_cli(repo, *_argv(repo, "gate-output", tmp_path))
    assert code == 1 and out["refusal"]["code"] == "gate-output-refused", out
    assert _snapshot(repo) == before


def test_start_untrusted_refuses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object) -> None:
    repo = h.make_repo(tmp_path)
    _race_free(monkeypatch, query, False)
    _refused(repo, _argv(repo, "start", tmp_path, "untrusted"))


def test_every_verb_refuses_a_resumed_untrusted_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _admit(repo, tmp_path, "untrusted")
    _race_free(monkeypatch, query, False)
    for verb in _walked():
        _refused(repo, _argv(repo, verb, tmp_path))


def test_malformed_approvals_at_head_refuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _commit_approvals(repo, "{not json\n")
    _race_free(monkeypatch, query, False)
    for verb in _walked():
        if verb != "start":
            _refused(repo, _argv(repo, verb, tmp_path))


def test_working_copy_saying_trusted_does_not_override_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _admit(repo, tmp_path, "untrusted")
    path = repo / h.SPEC_DIR / "delivery" / "approvals.jsonl"
    path.write_text(path.read_text(encoding="utf-8").replace('"untrusted"', '"trusted"'),
                    encoding="utf-8")
    _race_free(monkeypatch, query, False)
    for verb in _walked():
        if verb != "start":
            _refused(repo, _argv(repo, verb, tmp_path))


def test_reapproval_to_untrusted_over_trusted_head_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _admit(repo, tmp_path, "trusted")
    _race_free(monkeypatch, query, False)
    _refused(repo, _argv(repo, "start", tmp_path, "untrusted"))


def test_reapproval_to_trusted_over_untrusted_head_proceeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _admit(repo, tmp_path, "untrusted")
    _race_free(monkeypatch, query, False)
    code, out = h.run_cli(repo, *_argv(repo, "start", tmp_path, "trusted"))
    assert code == 0 and out["status"] == "admitted" and out["sequence"] == 2, out


def test_next_without_approvals_at_head_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _race_free(monkeypatch, query, False)
    _refused(repo, _argv(repo, "next", tmp_path))


def test_trusted_run_proceeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object) -> None:
    repo = h.make_repo(tmp_path)
    _race_free(monkeypatch, query, False)
    out = _admit(repo, tmp_path, "trusted")
    assert out["status"] == "admitted"
    code, payload = h.run_cli(repo, "next", h.SPEC_DIR)
    assert payload.get("refusal", {}).get("code") != CODE
    code, status = h.run_cli(repo, "status", h.SPEC_DIR)
    assert code == 0 and status["refusal"] in ({}, None)


def test_untrusted_run_proceeds_when_the_host_is_race_free(tmp_path: Path) -> None:
    repo = h.make_repo(tmp_path)
    assert _admit(repo, tmp_path, "untrusted")["status"] == "admitted"


# ── the refusal says why ─────────────────────────────────────────────────────


def _detail(repo: Path, argv: list[str]) -> str:
    code, out = h.run_cli(repo, *argv)
    assert code == 1 and out["refusal"]["code"] == CODE, out
    return out["refusal"]["detail"]


def test_detail_names_untrusted_when_head_says_untrusted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _admit(repo, tmp_path, "untrusted")
    _race_free(monkeypatch, query, False)
    detail = _detail(repo, _argv(repo, "next", tmp_path))
    assert '"untrusted"' in detail and "undetermined" not in detail


def test_detail_names_untrusted_for_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _race_free(monkeypatch, query, False)
    assert '"untrusted"' in _detail(repo, _argv(repo, "start", tmp_path, "untrusted"))


def test_detail_names_absent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object) -> None:
    repo = h.make_repo(tmp_path)
    _race_free(monkeypatch, query, False)
    detail = _detail(repo, _argv(repo, "next", tmp_path))
    assert '"undetermined"' in detail and "absent" in detail


def test_detail_names_malformed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _commit_approvals(repo, "{not json\n")
    _race_free(monkeypatch, query, False)
    detail = _detail(repo, _argv(repo, "next", tmp_path))
    assert '"undetermined"' in detail and "malformed" in detail


def test_detail_names_unknown_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _admit(repo, tmp_path, "trusted")
    path = repo / h.SPEC_DIR / "delivery" / "approvals.jsonl"
    path.write_text(path.read_text(encoding="utf-8").replace('"trusted"', '"bogus"'),
                    encoding="utf-8")
    h.git(repo, "add", "-A")
    h.git(repo, "commit", "-q", "-m", "tamper")
    _race_free(monkeypatch, query, False)
    detail = _detail(repo, _argv(repo, "next", tmp_path))
    assert '"undetermined"' in detail and "unknown value" in detail


def test_git_error_is_named_in_the_refusal_and_nothing_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: object
) -> None:
    repo = h.make_repo(tmp_path)
    _admit(repo, tmp_path, "untrusted")
    _race_free(monkeypatch, query, False)
    git_error = h.commit_module.SupervisorGitError

    def broken(self: object, *a: object, **k: object) -> bytes:
        raise git_error("denied-git-control-state", "control state changed", unverifiable=True)

    monkeypatch.setattr(h.commit_module.GitPort, "show", broken)
    before = _snapshot(repo)
    detail = _detail(repo, _argv(repo, "next", tmp_path))
    assert '"undetermined"' in detail and "denied-git-control-state" in detail
    assert _snapshot(repo) == before
