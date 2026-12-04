"""GitHub independent issue and board report observations."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from uuid import uuid4

import pytest

PATH = (
    Path(__file__).resolve().parents[3]
    / ".apm/skills/github-brief-intake/scripts/delivery_observation.py"
)


def load():
    spec = spec_from_file_location("github_delivery_observation_" + uuid4().hex, PATH)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_issue_completion_does_not_follow_worker_pr_or_board_membership():
    rows = load().normalize({
        "repository": "example/repo",
        "acquired_at": "2026-01-10T00:00:00Z",
        "coverage_gaps": ["Project fields unavailable"],
        "issues": [
            {
                "number": 1,
                "node_id": "I_1",
                "state": "open",
                "created_at": "2026-01-01T00:00:00Z",
                "labels": [{"name": "ai-assisted"}],
                "assignees": [{"login": "owner"}],
            }
        ],
        "project_items": [{"content": {"id": "I_1"}}, {"content": {"id": "I_1"}}],
    })
    assert len(rows) == 1
    assert rows[0]["state"] == "open"
    assert rows[0]["completed_at"] is None
    assert rows[0]["board_status"] is None
    assert rows[0]["coverage_gaps"] == ["Project fields unavailable"]
    assert rows[0]["ai_assisted"] is True


def test_blocking_and_unavailable_label_information_remain_unknown():
    row = load().normalize({
        "repository": "example/repo",
        "issues": [
            {"number": 1, "node_id": "I_1", "state": "closed", "state_reason": "not_planned"}
        ],
    })[0]
    assert row["state"] == "unknown"
    assert row["ai_assisted"] is None
    assert row["blocked"] is None


def test_selected_project_permission_gap_needs_explicit_repository_fallback():
    module = load()
    snapshot = {
        "repository": "example/repo",
        "project_id": "PVT_1",
        "coverage_gaps": ["Project fields unavailable"],
        "issues": [{"number": 1, "node_id": "I_1", "state": "open"}],
    }
    assert module.normalize(snapshot, native_scope=True) == []
    assert len(module.normalize(snapshot, native_scope=True, repository_fallback=True)) == 1


def test_provenance_cannot_cross_repository():
    import pytest

    with pytest.raises(ValueError, match="scope differs"):
        load().normalize(
            {"repository": "example/repo", "issues": []},
            provenance={"scope": {"provider": "github", "repository": "other/repo"}, "items": {}},
        )


def test_unknown_origins_require_attestation_and_story_label_is_configured():
    module = load()
    snapshot = {
        "repository": "example/repo",
        "issues": [
            {
                "number": 1,
                "node_id": "I_1",
                "state": "open",
                "labels": [{"name": "story"}, {"name": "ai-assisted"}],
            }
        ],
    }
    assert module.normalize(snapshot)[0]["disposition"] == "unresolved"
    row = module.normalize(snapshot, native_scope=True, fields={"story_label": "story"})[0]
    assert row["item_kind"] == "story"
    assert row["disposition"] == "native"


@pytest.mark.parametrize("project_start", [True, False])
def test_live_project_scope_uses_bounded_read_commands_and_preserves_permissions(
    tmp_path, project_start
):
    """Drive real bounded gh subprocesses and filter before issue enrichment."""
    import json
    import os
    import subprocess
    import sys

    executable = tmp_path / "gh"
    calls = tmp_path / "calls.jsonl"
    project_response = {
        "data": {
            "node": {
                "id": "PVT_1",
                "items": {
                    "nodes": [
                        {
                            "id": "PVTI_1",
                            "content": {"id": "I_1"},
                            "fieldValues": {
                                "nodes": [
                                    {
                                        "text": "2026-01-02T00:00:00Z",
                                        "field": {"name": "Started at"},
                                    }
                                ]
                                if project_start
                                else []
                            },
                        }
                    ],
                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                },
            }
        }
    }
    executable.write_text(
        "#!" + sys.executable + "\n"
        "import json,sys\n"
        f"with open({str(calls)!r},'a') as f: f.write(json.dumps(sys.argv[1:])+'\\n')\n"
        "path=sys.argv[sys.argv.index('--method')+2]\n"
        "if path=='graphql':\n"
        " payload=json.load(sys.stdin)\n"
        " assert payload['query'].startswith('query(')\n"
        f" result=json.loads({json.dumps(project_response)!r})\n"
        "elif path.endswith('/dependencies/blocked_by?per_page=100'):\n"
        " print('HTTP 403: Resource not accessible',file=sys.stderr);sys.exit(1)\n"
        "elif path.endswith('/comments?per_page=100'): result=[[]]\n"
        "elif path.endswith('/timeline?per_page=100'): result=[["
        "{'event':'labeled','created_at':'2026-01-02T00:00:00Z','label':{'name':'committed'}},"
        "{'event':'closed','created_at':'2026-01-04T00:00:00Z'}]]\n"
        "else: result=[[{'number':1,'node_id':'I_1','state':'closed','state_reason':'completed',"
        "'created_at':'2026-01-01T00:00:00Z','closed_at':'2026-01-04T00:00:00Z',"
        "'assignees':[],'labels':[]},{'number':2,'node_id':'I_2','state':'open'}]]\n"
        "print(json.dumps(result))\n"
    )
    executable.chmod(0o700)
    field_config = tmp_path / "fields.json"
    field_config.write_text(json.dumps({"commitment_label": "committed"}))
    result = subprocess.run(
        [
            sys.executable,
            str(PATH.parent / "intake_adapter.py"),
            "delivery-report",
            "--repository",
            "example/repo",
            "--project-id",
            "PVT_1",
            "--fields",
            str(field_config),
            "--native-scope",
            "--from",
            "2026-01-01T00:00:00Z",
            "--to",
            "2026-01-10T00:00:00Z",
        ],
        env={**os.environ, "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"]},
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    report = json.loads(result.stdout)
    rows = report["rows"]
    assert len(rows) == 1 and rows[0]["started_at"] == "2026-01-02T00:00:00Z"
    assert rows[0]["completed_at"] == "2026-01-04T00:00:00Z"
    assert rows[0]["blocked"] is None
    assert report["cycle_days"]["n"] == 1
    assert report["cycle_days"]["range"] == [2.0, 2.0]
    assert "Blocker access unavailable for issue 1" in report["coverage_gaps"]
    requests = [json.loads(line) for line in calls.read_text().splitlines()]
    assert all("/issues/2/" not in str(args) for args in requests)
    assert all(args[args.index("--method") + 1] in {"GET", "POST"} for args in requests)
    # POST carries only a GraphQL query, asserted in the executable itself.


def test_closed_without_explicit_completion_reason_is_unknown():
    row = load().normalize(
        {
            "repository": "example/repo",
            "issues": [{"number": 1, "state": "closed", "closed_at": "2026-01-04T00:00:00Z"}],
        },
        native_scope=True,
    )[0]
    assert row["state"] == "unknown" and row["completed_at"] is None


def test_redacted_membership_and_conflicting_field_keep_known_issue_and_gap():
    snapshot = {
        "repository": "example/repo",
        "project_id": "PVT_1",
        "issues": [{"number": 1, "node_id": "I_1", "state": "open"}],
        "project_items": [{"content": None}]
        + [
            {
                "content": {"id": "I_1"},
                "fieldValues": {"nodes": [{"name": name, "field": {"name": "Status"}}, None]},
            }
            for name in ["A", "B", "A"]
        ],
    }
    row = load().normalize(snapshot, native_scope=True)[0]
    assert row["board_status"] is None
    assert "Some selected Project items are inaccessible" in row["coverage_gaps"]
    assert "Conflicting Project field Status" in row["coverage_gaps"]
