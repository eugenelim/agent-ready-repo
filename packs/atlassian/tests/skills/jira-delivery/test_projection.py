"""Exercise feature projection and unknown effects through the normal command entry."""

from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / ".apm/skills/jira-delivery/scripts/projection.py"


@pytest.fixture
def module() -> Any:
    """Load this standalone skill under its own module identity."""
    spec = importlib.util.spec_from_file_location("atlassian_jira_working_view", SCRIPT)
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


@pytest.fixture
def plan() -> dict:
    """A feature floor with collapsed upper rungs and a hidden same-repository brief."""
    return {
        "site": "https://tracker.example.test",
        "project": "EX",
        "issue_type": "5",
        "repository": "https://code.example.test/team/product",
        "revision": "a" * 40,
        "actor": "service-1",
        "nodes": [
            {
                "id": "vision",
                "level": "product-vision",
                "parent": None,
                "repository": "https://code.example.test/team/product",
                "path": "vision.md",
                "summary": "Faster service",
                "description": "Service outcome",
            },
            {
                "id": "feature",
                "level": "feature",
                "parent": "vision",
                "repository": "https://code.example.test/team/product",
                "path": "intent.md",
                "summary": "Export blockers",
                "description": "A lead exports blockers",
            },
            {
                "id": "brief",
                "level": "delivery-brief",
                "parent": "feature",
                "repository": "https://code.example.test/team/product",
                "path": "brief.md",
                "summary": "Feature brief",
                "description": "Slices",
            },
            {
                "id": "spec",
                "level": "spec",
                "parent": "brief",
                "repository": "https://code.example.test/team/product",
                "path": "spec.md",
                "summary": "CSV",
                "description": "Schema",
            },
        ],
    }


class Board:
    """Recording Jira boundary with a lost-response seam."""

    def __init__(self) -> None:
        self.issues: dict[str, dict] = {}
        self.creates = 0
        self.lost = False

    async def search(self, project: str) -> list[dict]:
        return copy.deepcopy(list(self.issues.values()))

    async def create(self, target: str, payload: dict) -> dict:
        self.creates += 1
        key = f"EX-{self.creates}"
        self.issues[key] = {
            "id": str(self.creates),
            "key": key,
            "fields": copy.deepcopy(payload["fields"]) | {"creator": {"accountId": "service-1"}},
        }
        if self.lost:
            raise TimeoutError
        return self.issues[key]

    async def get(self, key: str) -> dict:
        return copy.deepcopy(self.issues[key])


def invoke(module: Any, tmp_path: Path, plan: dict, board: Board, *extra: str) -> dict:
    """Drive JSON input and normal CLI dispatch with the synthetic transport."""
    import io
    from contextlib import redirect_stdout

    text = io.StringIO()
    with redirect_stdout(text):
        code = module.main(
            [
                "apply",
                "--repository",
                str(tmp_path),
                "--item",
                "feature",
                "--approved-digest",
                module.preview(plan)["digest"],
                *extra,
            ],
            plan=plan,
            backend=board,
        )
    return {"code": code, **json.loads(text.getvalue())}


def test_projection_floor_rollup_and_idempotency(module: Any, tmp_path: Path, plan: dict) -> None:
    """The feature carries its ancestry and trace without managed wave or spec objects."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    view = module.preview(plan)
    assert len(view["items"]) == 1
    row = view["items"][0]
    assert row["id"] == "feature"
    assert row["rollup"] == ["vision", "feature"]
    assert "brief.md" not in row["fields"]["description"]
    assert "spec.md" in row["fields"]["description"]
    board = Board()
    first = invoke(module, tmp_path, plan, board)
    assert first["code"] == 0 and first["key"] == "EX-1"
    assert invoke(module, tmp_path, plan, board)["code"] == 0
    assert board.creates == 1


def test_lost_response_requires_local_reservation(module: Any, tmp_path: Path, plan: dict) -> None:
    """A pending claim can adopt the matching effect and never blindly create again."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    board = Board()
    board.lost = True
    assert invoke(module, tmp_path, plan, board)["code"] == 2
    board.lost = False
    assert invoke(module, tmp_path, plan, board)["code"] == 0
    assert board.creates == 1


def test_unreserved_remote_claim_and_collision_refused(
    module: Any, tmp_path: Path, plan: dict
) -> None:
    """Remote provenance cannot redirect an unreserved projection."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    board = Board()
    row = module.preview(plan)["items"][0]
    board.issues["EX-9"] = {"id": "9", "key": "EX-9", "fields": copy.deepcopy(row["fields"])}
    result = invoke(module, tmp_path, plan, board)
    assert result["code"] == 2
    assert result["reason"] == "unreserved_projection_claim"
    assert result["issues"] == ["EX-9"]
    assert board.creates == 0


def test_cross_repository_brief_is_managed(module: Any, plan: dict) -> None:
    """A component brief is counted once only at the target repository."""
    plan["nodes"][2]["repository"] = "https://code.example.test/team/component"
    plan["repository"] = "https://code.example.test/team/component"
    assert [row["id"] for row in module.preview(plan)["items"]] == ["brief"]


@pytest.mark.parametrize("field", ["assignee", "priority", "status", "labels", "customfield_1"])
def test_unmapped_create_fields_refused(module: Any, plan: dict, field: str) -> None:
    """Ticket text cannot add arbitrary Jira fields to a create."""
    plan[field] = "unsafe"
    with pytest.raises(ValueError):
        module.preview(plan)


def test_rename_updates_owned_region_and_preserves_human_notes(
    module: Any, tmp_path: Path, plan: dict
) -> None:
    """A rename previews two owned fields while preserving every surrounding human note."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    board = Board()
    assert invoke(module, tmp_path, plan, board)["code"] == 0
    board.issues["EX-1"]["fields"]["description"] = (
        module._plain(board.issues["EX-1"]["fields"]["description"]) + "\n\nHuman note"
    )
    plan["nodes"][1]["summary"] = "Export blocked work"
    plan["nodes"][1]["description"] = "A lead exports all blockers"
    result = invoke(module, tmp_path, plan, board)
    assert result["action"] == "update-preview"
    assert set(result["fields"]) == {"summary", "description"}
    assert result["fields"]["description"].endswith("Human note")
    board.issues["EX-1"]["fields"].update(result["fields"])
    assert invoke(module, tmp_path, plan, board)["action"] == "verified"
    assert board.creates == 1


def test_link_preserves_authored_source_and_protected_fields(
    module: Any, tmp_path: Path, plan: dict
) -> None:
    """An explicitly selected existing issue retains its author and delivery fields."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    board = Board()
    board.issues["EX-8"] = {
        "id": "8",
        "key": "EX-8",
        "fields": {
            "project": {"key": "EX"},
            "summary": "Existing team feature",
            "description": "Authored source",
            "status": "Doing",
            "labels": ["human"],
            "assignee": {"accountId": "person-1"},
        },
    }
    result = invoke(module, tmp_path, plan, board, "--link-key", "EX-8")
    assert result["action"] == "update-preview"
    assert set(result["fields"]) == {"description"}
    assert result["fields"]["description"].startswith("Authored source\n\n")
    board.issues["EX-8"]["fields"].update(result["fields"])
    assert invoke(module, tmp_path, plan, board)["action"] == "verified"
    assert invoke(module, tmp_path, plan, board)["action"] == "verified"
    assert board.issues["EX-8"]["fields"]["labels"] == ["human"]
    assert board.creates == 0


def test_adf_notes_survive_projection_update(module: Any) -> None:
    """Rich human notes stay byte-equivalent around the replaceable region."""
    region = "<!-- agent-projection:marker -->\nOld\n<!-- /agent-projection -->"
    note = {
        "type": "paragraph",
        "content": [{"type": "text", "text": "Human note", "marks": [{"type": "strong"}]}],
    }
    value = {
        "type": "doc",
        "version": 1,
        "content": [
            copy.deepcopy(note),
            {"type": "paragraph", "content": [{"type": "text", "text": region}]},
        ],
    }
    updated = module._replace_document(value, "marker", region.replace("Old", "New"))
    assert updated["content"][0] == note
    assert value["content"][1]["content"][0]["text"] == region


@pytest.mark.parametrize(
    "content",
    [
        "token=fixture-secret",
        "Bearer abcdefghijk",
        "person@example.test",
        "client_secret=fixture-private",
        "-----BEGIN PRIVATE KEY-----",
        "Cookie: session=fixture",
    ],
)
def test_preview_rejects_restricted_content(module: Any, plan: dict, content: str) -> None:
    """Rejected data never appears in a preview or persisted projection payload."""
    plan["nodes"][1]["description"] = content
    with pytest.raises(ValueError, match="restricted"):
        module.preview(plan)


@pytest.mark.parametrize("race", [False, True])
def test_live_cli_link_guarded_update_and_replay(
    module: Any,
    tmp_path: Path,
    plan: dict,
    monkeypatch: pytest.MonkeyPatch,
    capsys: Any,
    race: bool,
) -> None:
    """The public command reaches the existing Jira write guard and preserves ADF notes."""
    import httpx

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "remote", "add", "origin", plan["repository"]], check=True
    )
    sources = {
        "docs/product/intents/vision.md": "# Faster service\n\n- **Slug:** vision\n- **Level:** product-vision\n\n## Outcome\n\nFaster service.",
        "docs/product/intents/feature.md": "# Export blockers\n\n- **Slug:** feature\n- **Level:** feature\n- **Parent intent:** intent:vision\n\n## Outcome\n\nA lead exports blockers.",
        "docs/product/briefs/feature.md": "# Feature brief\n\n- **Slug:** feature\n- **Parent intent:** intent:feature\n\n## Outcome\n\nDeliver the CSV slice.",
    }
    unrelated = tmp_path / "docs/product/briefs/unrelated.md"
    unrelated.parent.mkdir(parents=True)
    unrelated.write_text(
        "# Legacy\n\n- **Slug:** unrelated\n- **Parent intent:** invalid legacy parent\n"
    )
    for path, content in sources.items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(tmp_path),
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.test",
            "commit",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    plan = module.export_tree(
        tmp_path, list(sources), site=plan["site"], project="EX", issue_type="5", actor="service-1"
    )
    assert [row["id"] for row in module.preview(plan)["items"]] == ["intent:feature"]
    monkeypatch.setenv("HOME", str(tmp_path))
    publish = module._load(
        "atlassian_projection_publish_live_test", SCRIPT.with_name("publish.py")
    )
    jira = publish.jira
    monkeypatch.setattr(jira, "_select_auth_path", lambda: ("token", None))
    monkeypatch.setattr(
        jira,
        "load_credentials",
        lambda: sys.modules[jira.JiraClient.__module__].Credentials(
            base_url=plan["site"], token="fixture", flavor="cloud", email="fixture@example.test"
        ),
    )
    note = {
        "type": "doc",
        "version": 1,
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "Authored source", "marks": [{"type": "strong"}]}
                ],
            }
        ],
    }
    fields = {
        "project": {"key": "EX"},
        "issuetype": {"id": "5"},
        "summary": "Existing feature",
        "description": copy.deepcopy(note),
        "labels": ["human"],
        "assignee": {"accountId": "owner"},
        "status": {"name": "Doing"},
    }
    writes = []
    issue_reads = 0

    def handle(request: Any) -> Any:
        nonlocal issue_reads
        if request.url.path.endswith("/myself"):
            return httpx.Response(200, json={"accountId": plan["actor"]})
        if request.url.path.endswith("/search/jql"):
            return httpx.Response(
                200,
                json={
                    "issues": [{"id": "8", "key": "EX-8", "fields": copy.deepcopy(fields)}],
                    "isLast": True,
                },
            )
        if request.method == "PUT":
            payload = json.loads(request.content)
            writes.append(payload)
            fields.update(payload["fields"])
            return httpx.Response(204)
        issue_reads += 1
        if race and issue_reads == 2:
            fields["description"]["content"].append({
                "type": "paragraph",
                "content": [{"type": "text", "text": "Concurrent human note"}],
            })
        return httpx.Response(
            200, json={"id": "8", "key": "EX-8", "fields": copy.deepcopy(fields)}
        )

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **k: real(*a, **{**k, "transport": httpx.MockTransport(handle)}),
    )
    loader = module._load
    monkeypatch.setattr(
        module,
        "_load",
        lambda name, path: (
            publish if name == "atlassian_projection_publish" else loader(name, path)
        ),
    )
    args = [
        "apply",
        "--repository",
        str(tmp_path),
        "--item",
        "intent:feature",
        "--approved-digest",
        module.preview(plan)["digest"],
    ]
    code = module.main([*args, "--link-key", "EX-8"], plan=plan)
    result = json.loads(capsys.readouterr().out)
    if race:
        assert code == 2 and writes == []
        assert module._plain(fields["description"]).endswith("Concurrent human note")
        return
    assert code == 0
    assert result["action"] == "update-preview"
    assert (
        module.main(
            [
                *args,
                "--write-plan",
                result["write_plan"],
                "--write-digest",
                result["write_digest"],
            ],
            plan=plan,
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["action"] == "verified"
    assert module.main(args, plan=plan) == 0
    assert json.loads(capsys.readouterr().out)["action"] == "verified"
    assert len(writes) == 1 and set(writes[0]["fields"]) == {"description"}
    assert fields["description"]["content"][0] == note["content"][0]
    assert fields["labels"] == ["human"] and fields["summary"] == "Existing feature"
    selection = ["report-evidence", "--repository", str(tmp_path), "--site", plan["site"],
                 "--project", "EX", "--actor", "service-1", "--issue-type", "5"]
    for path in sources:
        selection.extend(["--source", path])
    assert module.main(selection) == 0
    evidence = json.loads(capsys.readouterr().out)
    assert evidence["items"]["EX-8"]["canonical_id"] == "intent:feature"
    assert evidence["items"]["EX-8"]["disposition"] == "at-or-above"


def test_client_create_binds_adf_and_never_retries(
    module: Any, plan: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A client create reaches the wire once with the exact reviewed document payload."""
    import asyncio
    import hashlib
    from types import SimpleNamespace

    import httpx

    publish = module._load("atlassian_projection_create_test", SCRIPT.with_name("publish.py"))
    jira = publish.jira
    payload = module.preview(plan)["items"][0]["payload"]
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    receipt = SimpleNamespace(
        action="create", status="pending", target="EX", payload_digest=digest
    )
    posts = []

    def handle(request: Any) -> Any:
        if request.method == "POST":
            posts.append(json.loads(request.content))
            return httpx.Response(201, json={"id": "1", "key": "EX-1"})
        return httpx.Response(200, json={"id": "1", "key": "EX-1", "fields": payload["fields"]})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **k: real(*a, **{**k, "transport": httpx.MockTransport(handle)}),
    )

    async def exercise() -> None:
        async with jira.JiraClient(
            sys.modules[jira.JiraClient.__module__].Credentials(
                base_url=plan["site"],
                token="fixture",
                flavor="cloud",
                email="fixture@example.test",
            )
        ) as client:
            assert (await client.create_projection_issue("EX", payload, guarded_write=receipt))[
                "id"
            ] == "1"
            receipt.payload_digest = "0" * 64
            with pytest.raises(jira.JiraError):
                await client.create_projection_issue("EX", payload, guarded_write=receipt)

    asyncio.run(exercise())
    assert posts == [payload]


def test_preflight_refusal_allows_fresh_approval(module: Any, tmp_path: Path, plan: dict) -> None:
    """A proved pre-dispatch refusal can release its local claim without masking a lost POST."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    board = Board()
    original = board.create

    async def refuse(target: str, payload: dict) -> dict:
        raise module.CreateNotSent("approval expired")

    board.create = refuse
    assert invoke(module, tmp_path, plan, board)["action"] == "approval-required"
    board.create = original
    assert invoke(module, tmp_path, plan, board)["action"] == "verified"
    assert board.creates == 1


def test_canonical_export_derives_cross_repository_floor(module: Any, tmp_path: Path) -> None:
    """The owning checkouts determine scope and edits to exported meaning are rejected."""
    roots = []
    for name, records in [
        (
            "solution",
            {
                "docs/product/intents/feature.md": "# Feature\n\n- **Slug:** feature\n- **Level:** feature\n\n## Outcome\n\nA lead exports blockers."
            },
        ),
        (
            "component",
            {
                "docs/product/briefs/component.md": "# Component slice\n\n- **Slug:** component\n- **Parent intent:** intent:feature\n\n## Outcome\n\nDeliver the component."
            },
        ),
    ]:
        root = tmp_path / name
        root.mkdir()
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "remote",
                "add",
                "origin",
                "https://code.example.test/team/" + name,
            ],
            check=True,
        )
        for path, content in records.items():
            target = root / path
            target.parent.mkdir(parents=True)
            target.write_text(content)
        subprocess.run(["git", "-C", str(root), "add", "."], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.test",
                "commit",
                "-qm",
                "fixture",
            ],
            check=True,
        )
        roots.append(root)
    solution, component = roots
    selection = {
        "site": "https://tracker.example.test",
        "project": "EX",
        "issue_type": "5",
        "actor": "service-1",
    }
    tree = module.export_tree(
        component,
        ["docs/product/briefs/component.md"],
        source_repositories=[solution],
        **selection,
    )
    assert [row["id"] for row in module.preview(tree)["items"]] == ["brief:component"]
    module._ground_repository(tree, component, [solution])
    tree["nodes"][0]["description"] = "An invented outcome"
    with pytest.raises(ValueError, match="canonical"):
        module._ground_repository(tree, component, [solution])


def test_duplicate_remote_claim_names_safe_keys(module: Any, tmp_path: Path, plan: dict) -> None:
    """Two matching claims are named for reconciliation without returning their content."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    board = Board()
    row = module.preview(plan)["items"][0]
    for number in (8, 9):
        board.issues[f"EX-{number}"] = {
            "id": str(number),
            "key": f"EX-{number}",
            "fields": copy.deepcopy(row["fields"]),
        }
    result = invoke(module, tmp_path, plan, board)
    assert result == {
        "action": "refused",
        "code": 2,
        "reason": "duplicate_projection_claim",
        "issues": ["EX-8", "EX-9"],
    }
    assert board.creates == 0


def test_checkout_cannot_supply_core_runtime(
    module: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An arbitrary target repository cannot provide code for the trusted dispatcher."""
    import importlib.metadata

    candidate = tmp_path / ".agents/skills/work-intake/scripts/refresh.py"
    candidate.parent.mkdir(parents=True)
    candidate.write_text('raise RuntimeError("untrusted checkout executed")')
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))

    def unavailable(name: str) -> Any:
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(module.safety.importlib.metadata, "distribution", unavailable)
    with pytest.raises(ValueError, match="trusted core"):
        module.safety.trusted_core_runtime(tmp_path)


def test_null_descriptions_do_not_block_projection_or_link(
    module: Any, tmp_path: Path, plan: dict
) -> None:
    """Jira's nullable description supports unrelated issues and an explicitly linked issue."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    board = Board()
    board.issues["EX-8"] = {
        "id": "8",
        "key": "EX-8",
        "fields": {"project": {"key": "EX"}, "summary": "Other feature", "description": None},
    }
    result = invoke(module, tmp_path, plan, board, "--link-key", "EX-8")
    assert result["action"] == "update-preview"
    assert result["prior_fields"] == {"description": None}
    assert result["fields"]["description"].startswith("<!-- agent-projection:")
    board.issues["EX-8"]["fields"].update(result["fields"])
    assert invoke(module, tmp_path, plan, board)["action"] == "verified"
    assert board.creates == 0


def test_missing_live_grant_does_not_strand_local_reservation(
    module: Any, tmp_path: Path, plan: dict
) -> None:
    """Missing operator flags fail before dispatch and a later valid grant can create once."""
    import argparse

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    board = Board()
    transport = module.JiraProjection(
        None, None, argparse.Namespace(authority=None, confirmation=None), plan
    )
    board.create = transport.create
    first = invoke(module, tmp_path, plan, board)
    assert first["action"] == "approval-required"
    board.create = Board.create.__get__(board)
    assert invoke(module, tmp_path, plan, board)["action"] == "verified"
    assert board.creates == 1


@pytest.mark.parametrize("retired", [True, False])
def test_reissued_identity_ignores_tombstone_and_refuses_live_duplicate(
    module: Any, tmp_path: Path, retired: bool
) -> None:
    """A retired filename cannot compete with its reissue, while two live owners refuse."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(tmp_path),
            "remote",
            "add",
            "origin",
            "https://code.example.test/team/product",
        ],
        check=True,
    )
    folder = tmp_path / "docs/product/intents"
    folder.mkdir(parents=True)
    canonical = "# Export blockers\n\n- **Slug:** export-blockers\n- **Level:** feature\n\n## Outcome\n\nA lead exports blockers."
    (folder / "FEAT-0001-export-blockers.md").write_text(canonical)
    old = (
        "- **Slug:** export-blockers\n- **Tombstone:** 2026-01-01\n- **Reissued as:** docs/product/intents/FEAT-0001-export-blockers.md\n"
        if retired
        else canonical
    )
    (folder / "export-blockers.md").write_text(old)
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(tmp_path),
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.test",
            "commit",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    selection = {
        "site": "https://tracker.example.test",
        "project": "EX",
        "issue_type": "5",
        "actor": "service-1",
    }
    sources = ["docs/product/intents/FEAT-0001-export-blockers.md"]
    if retired:
        result = module.export_tree(tmp_path, sources, **selection)
        assert len(result["nodes"]) == 1
        assert result["nodes"][0]["path"] == sources[0]
    else:
        with pytest.raises(ValueError, match="ambiguous"):
            module.export_tree(tmp_path, sources, **selection)
