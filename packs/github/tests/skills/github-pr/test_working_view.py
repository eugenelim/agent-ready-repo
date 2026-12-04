"""Exercise approved GitHub working-view effects with an in-memory provider."""

from __future__ import annotations

import asyncio
import copy
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / ".apm/skills/github-refresh/scripts/working_view.py"


def load():
    """Load the installed runtime under its own qualified test identity."""
    spec = importlib.util.spec_from_file_location("github_working_view_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Board:
    """Record exact provider writes and model lost responses."""

    def __init__(self):
        self.issues = {}
        self.items = []
        self.notes = []
        self.calls = []
        self.lose = False

    def actor(self):
        return "U_fixture"

    def search(self):
        return list(self.issues.values())

    def issue(self, number):
        return copy.deepcopy(self.issues[number])

    def project_items(self, project):
        return copy.deepcopy(self.items)

    def claim_comments(self):
        return [{"number": c.get("number", next(iter(self.issues))), "body": c["body"]}
                for c in self.notes]

    def comments(self, number):
        return copy.deepcopy(self.notes)

    async def send(self, operation, payload):
        self.calls.append((operation, copy.deepcopy(payload)))
        if operation == "create":
            number = len(self.issues) + 1
            self.issues[number] = {"number": number, "id": f"I_{number}",
                "title": payload["title"], "body": payload["body"], "updated_at": "r1",
                "creator": "U_fixture"}
            result = self.issue(number)
        elif operation == "project-membership":
            result = {"id": "PVTI_1", "content": {"id": payload["issue_id"]}}
            self.items.append(result)
        elif operation == "update-content":
            result = {"id": str(len(self.notes) + 1), "body": payload["body"],
                      "creator": "U_fixture", "number": payload["number"]}
            self.notes.append(result)
        else:
            raise AssertionError(operation)
        if self.lose:
            raise TimeoutError("synthetic lost reply")
        return result


def test_create_and_project_are_independent_verified_effects():
    """A replay finds both identities and adds no additional object."""
    module = load()
    board = Board()
    state = {}
    item = {"identity": "intent:example", "title": "Export blocked work",
            "body": "Keep snapshots offline.", "parent": None, "source_path": "docs/example.md"}
    first = module.prepare("fixture/repo", item, state, board, "issue")
    assert first["action"] == "create"
    assert set(first["payload"]) == {"title", "body"}
    import asyncio
    created = asyncio.run(module.perform(first, state, board.send, board))
    assert created["issue_id"] == "I_1"
    project = module.prepare("fixture/repo", item, state, board, "project", project_id="PVT_1")
    assert project["action"] == "project-membership"
    assert asyncio.run(module.perform(project, state, board.send, board))["project_item_id"] == "PVTI_1"
    assert module.prepare("fixture/repo", item, state, board, "issue")["action"] == "verified"
    assert module.prepare("fixture/repo", item, state, board, "project", project_id="PVT_1")["action"] == "verified"
    assert len(board.calls) == 2


def item():
    """Return one canonical managed feature."""
    return {"identity": "intent:example", "title": "Export blocked work",
            "body": "Keep snapshots offline.", "parent": None, "source_path": "docs/example.md"}


@pytest.mark.parametrize("operation", ["issue", "project", "content"])
def test_lost_reply_recovers_without_second_effect(operation):
    """A new process's state can reconcile the reserved remote identity."""
    module, board, state = load(), Board(), {}
    value = item()
    first = module.prepare("fixture/repo", value, state, board, "issue")
    asyncio.run(module.perform(first, state, board.send, board))
    if operation == "issue":
        state = {}
        board = Board()
    elif operation == "content":
        value["body"] = "Revised canonical outcome."
    selected = module.prepare("fixture/repo", value, state, board, operation, project_id="PVT_1")
    board.lose = True
    with pytest.raises(TimeoutError):
        asyncio.run(module.perform(selected, state, board.send, board))
    board.lose = False
    recovered = module.prepare("fixture/repo", value, state, board, operation, project_id="PVT_1")
    assert recovered["action"] == "verified"
    assert len(board.calls) == (1 if operation == "issue" else 2)


def test_uncertain_absent_result_never_retries():
    module, board, state = load(), Board(), {}
    preview = module.prepare("fixture/repo", item(), state, board, "issue")

    async def fail(action, payload):
        raise TimeoutError("lost")

    with pytest.raises(TimeoutError):
        asyncio.run(module.perform(preview, state, fail, board))
    with pytest.raises(module.Refusal, match="unknown create"):
        module.prepare("fixture/repo", item(), state, board, "issue")
    assert board.calls == []


def test_explicit_link_preserves_concurrent_authored_body():
    module, board, state = load(), Board(), {}
    board.issues[8] = {"number": 8, "id": "I_8", "title": "Authored title",
                       "body": "Human notes", "updated_at": "r1"}
    preview = module.prepare("fixture/repo", item(), state, board, "issue", link=8, revision="abc")
    assert preview["action"] == "update-content"
    board.issues[8]["body"] += "\nConcurrent edit"
    asyncio.run(module.perform(preview, state, board.send, board))
    assert board.issues[8]["body"] == "Human notes\nConcurrent edit"
    assert board.issues[8]["title"] == "Authored title"
    assert module.prepare("fixture/repo", item(), state, board, "issue",
                          revision="abc")["action"] == "verified"


def test_claim_conflict_names_issue_without_tracker_text():
    module, board, state = load(), Board(), {}
    asyncio.run(module.perform(module.prepare("fixture/repo", item(), state, board, "issue"),
                               state, board.send, board))
    with pytest.raises(module.Refusal, match="unrecorded claim 1"):
        module.prepare("fixture/repo", item(), {}, board, "issue")
    board.issues[2] = {**board.issues[1], "id": "I_2", "number": 2}
    with pytest.raises(module.Refusal, match="duplicate claims 1,2"):
        module.prepare("fixture/repo", item(), state, board, "issue")


def test_known_preflight_refusal_releases_only_reserved_effect():
    module, board, state = load(), Board(), {}
    preview = module.prepare("fixture/repo", item(), state, board, "issue")

    async def refuse(action, payload):
        raise module.NotSent("no confirmation")

    with pytest.raises(module.NotSent):
        asyncio.run(module.perform(preview, state, refuse, board))
    assert state == {}
    assert module.prepare("fixture/repo", item(), state, board, "issue")["action"] == "create"


@pytest.mark.parametrize("effect", ["create", "comment"])
def test_foreign_actor_cannot_claim_a_pending_effect(effect):
    """Remote markers cannot substitute for the reserved authenticated identity."""
    module, board, state, value = load(), Board(), {}, item()
    if effect == "comment":
        asyncio.run(module.perform(module.prepare("fixture/repo", value, state, board, "issue"),
                                   state, board.send, board))
        value["body"] = "Revised"
    board.lose = True
    preview = module.prepare("fixture/repo", value, state, board, "issue")
    with pytest.raises(TimeoutError):
        asyncio.run(module.perform(preview, state, board.send, board))
    if effect == "create":
        board.issues[1]["creator"] = "U_foreign"
    else:
        board.notes[0]["creator"] = "U_foreign"
    with pytest.raises(module.Refusal):
        module.prepare("fixture/repo", value, state, board, "issue")


def test_unreserved_exact_comment_cannot_be_adopted():
    module, board, state = load(), Board(), {}
    board.issues[8] = {"number": 8, "id": "I_8", "title": "Authored",
                       "body": "Human notes", "updated_at": "r1"}
    preview = module.prepare("fixture/repo", item(), state, board, "issue", link=8)
    board.notes.append({"id": "9", "body": preview["payload"]["body"], "creator": "U_fixture"})
    with pytest.raises(module.Refusal, match="unrecorded projected comment"):
        module.prepare("fixture/repo", item(), state, board, "issue")


def test_redirected_issue_is_refused_before_scope_adoption():
    module = load()
    board = module.Github("fixture/repo")
    with pytest.raises(module.Refusal, match="left the selected repository"):
        board._issue({"number": 4, "node_id": "I_4", "title": "Moved", "body": "",
                      "updated_at": "r1", "repository_url": "https://api.github.com/repos/other/repo"})


def test_explicit_link_cannot_replace_a_verified_mapping():
    module, board, state = load(), Board(), {}
    asyncio.run(module.perform(module.prepare("fixture/repo", item(), state, board, "issue"),
                               state, board.send, board))
    board.issues[2] = {**board.issues[1], "number": 2, "id": "I_2", "body": "Other"}
    with pytest.raises(module.Refusal, match="explicit link conflicts"):
        module.prepare("fixture/repo", item(), state, board, "project",
                       link=2, project_id="PVT_1")


@pytest.mark.parametrize("shape", ["capacity", "ancestor-depth", "subtree-depth"])
def test_native_parent_limits_include_existing_remote_relationships(monkeypatch, shape):
    module = load()
    board = module.Github("fixture/repo")

    def raw(n):
        return {"number": n, "node_id": f"I_{n}", "title": "Fixture", "body": "",
                "updated_at": "r1", "repository_url": "https://api.github.com/repos/fixture/repo"}
    if shape == "capacity":
        monkeypatch.setattr(board, "request", lambda *a, **kw: [[raw(n) for n in range(10, 110)]])
        monkeypatch.setattr(board, "parent", lambda n: None)
    elif shape == "ancestor-depth":
        monkeypatch.setattr(board, "request", lambda *a, **kw: [[]])
        monkeypatch.setattr(board, "parent", lambda n: {"number": n + 10, "id": f"I_{n + 10}"})
    else:
        def request(path, **kwargs):
            n = int(path.split("/")[-2])
            return [[]] if n == 1 else [[raw(n + 1)]]
        monkeypatch.setattr(board, "request", request)
        monkeypatch.setattr(board, "parent", lambda n: None)
    with pytest.raises(module.Refusal, match="capacity|depth"):
        board.check_parent(1, 2)


def test_shared_command_boundary_accepts_stdin_and_bounds_response():
    """The transport's production runner limits both process pipes before buffering."""
    module = load()
    intake = module._load(
        ROOT / ".apm/skills/github-brief-intake/scripts/intake_adapter.py"
    )
    result = intake._run_gh_bounded(
        [sys.executable, "-c", "import sys; print(sys.stdin.read())"],
        timeout=5, max_bytes=100, input=b"approved",
    )
    assert result.stdout.strip() == "approved"
    with pytest.raises(intake.IntakePolicyError, match="byte budget"):
        intake._run_gh_bounded(
            [sys.executable, "-c", "import sys; sys.stderr.write('x'*200)"],
            timeout=5, max_bytes=100, input=b"approved",
        )


@pytest.mark.parametrize("diagnostic", [
    "gh: No parent issue found (HTTP 404)\n",
    b"gh: No parent issue found (HTTP 404)\n",
])
def test_parent_absence_accepts_text_or_bytes_from_bounded_runner(monkeypatch, diagnostic):
    """The shared bounded runner raises text stderr, while test runners may return bytes."""
    import subprocess
    from types import SimpleNamespace

    module = load()

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, ["gh"], stderr=diagnostic)

    monkeypatch.setattr(module, "_load", lambda path: SimpleNamespace(_run_gh_bounded=fail))
    assert module.Github("fixture/repo").parent(1) is None


def test_parent_permission_failure_remains_a_refusal(monkeypatch):
    import subprocess

    module = load()
    board = module.Github("fixture/repo")

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, ["gh"], stderr="gh: Forbidden (HTTP 403)")

    monkeypatch.setattr(board, "request", fail)
    with pytest.raises(subprocess.CalledProcessError):
        board.parent(1)


def test_lost_mapping_finds_comment_carrier_on_differently_titled_issue():
    """An adopted issue's comment remains a claim when local metadata is unavailable."""
    module, board, state = load(), Board(), {}
    board.issues[8] = {"number": 8, "id": "I_8", "title": "Team-authored title",
                       "body": "Keep these notes", "updated_at": "r1"}
    preview = module.prepare("fixture/repo", item(), state, board, "issue", link=8)
    asyncio.run(module.perform(preview, state, board.send, board))
    with pytest.raises(module.Refusal, match="unrecorded claim 8"):
        module.prepare("fixture/repo", item(), {}, board, "issue")
    assert len(board.calls) == 1


@pytest.mark.parametrize("diagnostic", [
    "fan-out exceeds 100 children per parent",
    "unmapped canonical level: intermediate",
])
def test_public_cli_preserves_named_exporter_refusals(tmp_path, monkeypatch, capsys, diagnostic):
    """A safe typed vendor or classification error reaches the command's output."""
    import json
    from types import SimpleNamespace

    module = load()

    class ExportRefusal(ValueError):
        pass

    def refuse(*args):
        raise ExportRefusal(diagnostic)

    exporter = SimpleNamespace(export=refuse, ProjectionRefusal=ExportRefusal)
    monkeypatch.setattr(module, "_load", lambda path: exporter)
    monkeypatch.setattr(module, "_git", lambda *args: str(tmp_path))
    assert module.main(["preview", "--repository", str(tmp_path), "--source", "docs/feature.md",
                        "--item", "intent:feature"]) == 2
    assert json.loads(capsys.readouterr().out)["reason"] == diagnostic


def test_old_pending_comment_recovers_before_a_new_source_version():
    """Resolve the original exact effect before previewing newer canonical meaning."""
    module, board, state, value = load(), Board(), {}, item()
    board.issues[8] = {"number": 8, "id": "I_8", "title": "Authored",
                       "body": "Human notes", "updated_at": "r1"}
    original = module.prepare("fixture/repo", value, state, board, "issue", link=8, revision="old")
    board.lose = True
    with pytest.raises(TimeoutError):
        asyncio.run(module.perform(original, state, board.send, board))
    board.lose = False
    value["body"] = "Newly reviewed requirements"
    latest = module.prepare("fixture/repo", value, state, board, "content", revision="new")
    assert latest["action"] == "update-content"
    record = state[module.marker("fixture/repo", value["identity"])]
    prior = record["comments"][original["payload"]["version"]]
    assert prior["creator"] == "U_fixture"
    assert prior["body_digest"] == module.digest(original["payload"]["body"])
    asyncio.run(module.perform(latest, state, board.send, board))
    assert len(board.notes) == 2
    assert module.prepare("fixture/repo", value, state, board, "content",
                          revision="new")["action"] == "verified"


def test_advancing_source_cannot_clear_an_unresolved_old_comment():
    """A missing original readback retains the exact quarantined payload."""
    module, board, state, value = load(), Board(), {}, item()
    board.issues[8] = {"number": 8, "id": "I_8", "title": "Authored",
                       "body": "Human notes", "updated_at": "r1"}
    original = module.prepare("fixture/repo", value, state, board, "issue", link=8, revision="old")
    board.lose = True
    with pytest.raises(TimeoutError):
        asyncio.run(module.perform(original, state, board.send, board))
    board.notes.clear()
    value["body"] = "Newly reviewed requirements"
    with pytest.raises(module.Refusal, match="original content"):
        module.prepare("fixture/repo", value, state, board, "content", revision="new")
    pending = state[module.marker("fixture/repo", value["identity"])]["pending_content"]
    assert pending["payload"] == original["payload"]
    assert pending["creator"] == "U_fixture"
    assert len(board.calls) == 1
