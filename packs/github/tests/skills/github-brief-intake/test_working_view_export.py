"""Exercise the installed exporter against pinned synthetic repositories."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[3]
    / ".apm/skills/github-refresh/scripts/export_working_view.py"
)


def module():
    """Load the public entry point without requiring an editable install."""
    spec = importlib.util.spec_from_file_location("export_working_view", SCRIPT)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def git(root: Path, *args: str) -> None:
    """Use a local-only fixture identity."""
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.test",
            *args,
        ],
        check=True,
        capture_output=True,
    )


def checkout(root: Path, name: str, records: dict[str, str]) -> Path:
    """Commit one checkout of canonical records."""
    root.mkdir()
    git(root, "init")
    git(root, "remote", "add", "origin", "https://github.com/example/" + name)
    for path, text in records.items():
        dest = root / "docs/product" / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text)
    git(root, "add", ".")
    git(root, "commit", "-m", "synthetic fixture")
    return root


def record(slug: str, level: str, parent: str) -> str:
    """Create a minimal repository artifact with stable identity and outcome."""
    return (
        f"# {slug}\n- **Slug:** {slug}\n- **Level:** {level}\n"
        f"- **Parent intent:** {parent}\n\n## Outcome\nSee {slug} succeed.\n"
    )


def test_export_selects_floor_by_owning_origin(tmp_path):
    """A local brief stays local, while a receiving repository owns one carrier."""
    src = checkout(
        tmp_path / "src",
        "source",
        {
            "intents/F.md": record("feature", "feature", "capability:base"),
            "intents/C.md": record("base", "capability", "none"),
            "briefs/local.md": record("local", "brief", "intent:feature"),
        },
    )
    dst = checkout(
        tmp_path / "dst",
        "component",
        {
            "briefs/work.md": record("work", "brief", "intent:feature"),
        },
    )
    exported = module().export(src, ["docs/product/briefs/local.md"])
    assert [item["identity"] for item in exported["items"]] == ["intent:feature"]
    assert "intent:base" in exported["items"][0]["body"]
    remote = module().export(dst, ["docs/product/briefs/work.md"], [src])
    assert remote["repository"] == "example/component"
    assert [item["identity"] for item in remote["items"]] == ["brief:work"]


def test_capacity_and_depth_are_distinct():
    """The first excess nested edge collapses, whereas excess fan-out refuses."""
    render = module()
    limits = {"nested_levels": 2, "children_per_parent": 2}
    parents = {"a": None, "b": "a", "c": "b", "d": "c"}
    result = render.bounded_parents(parents, limits)
    assert result == {"a": None, "b": "a", "c": "b", "d": None}
    with pytest.raises(ValueError, match="fan-out"):
        render.bounded_parents({"a": None, "b": "a", "c": "a", "d": "a"}, limits)


def test_fresh_coordinators_receive_equivalent_worker_contracts(tmp_path):
    """Exercise inline and linked issue pickup and an unacknowledged handoff via the CLI."""
    import json
    import sys

    worker = (
        "## Outcome\nExport a snapshot.\n## Inputs\nJSON array of strings.\n"
        "## Outputs\nUTF-8 CSV.\n## Targets\n- src/export.py\n## Non-Goals\n"
        "No network access.\n## Acceptance Criteria\n- GIVEN [] WHEN exported THEN header only."
    )
    root = checkout(
        tmp_path / "repo",
        "adopter",
        {
            "intents/F.md": record("feature", "feature", "none"),
            "briefs/B.md": record("brief", "brief", "intent:feature"),
            "../architecture.md": "Use offline snapshots.",
            "../specs/export/spec.md": worker,
        },
    )
    rev = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    cli = SCRIPT.parents[2] / "github-brief-intake/scripts/feature_handoff.py"
    contracts = []
    for evidence in ([], ["intent: docs/product/intents/F.md", "brief: docs/product/briefs/B.md"]):
        content = {
            "outcomes": ["Export a snapshot."],
            "assumptions": [],
            "constraints": [],
            "behaviors": [],
            "evidence": evidence,
            "named_gaps": [],
        }
        source = {
            "mode": "tracker-origin",
            "locator": "gh://items/8",
            "revision": "v1",
            "object_type": "Issue",
            "tracker_profile": {"id": "github-default", "version": "1.0"},
        }
        envelope = {
            "contract_version": "normalized-intake.v1",
            "action": "start",
            "content": content,
            "source": source,
            "constraints": {},
            "proposed_authority": "tracker-origin",
        }
        acquired = {
            "number": 8,
            "type": "Issue",
            "url": "https://github.com/example/adopter/issues/8",
            "updatedAt": "v1",
            "body": "Export a snapshot.\n" + "\n".join(evidence),
        }
        args = [
            sys.executable,
            str(cli),
            "--repository",
            str(root),
            "--issue",
            "8",
            "--revision",
            rev,
            "--architecture",
            "docs/architecture.md",
            "--worker-spec",
            "docs/specs/export/spec.md",
        ]
        run = subprocess.run(
            args,
            input=json.dumps({"acquired": acquired, "envelope": envelope}),
            capture_output=True,
            text=True,
            check=True,
        )
        output = json.loads(run.stdout)
        assert output["next_skill"] == "github-pr coordinate"
        assert not output["dispatch_authorized"]
        contracts.append(output["worker_contract"])
        acquired["url"] = "https://github.com/example/other/issues/8"
        refused = subprocess.run(
            args,
            input=json.dumps({"acquired": acquired, "envelope": envelope}),
            capture_output=True,
            text=True,
        )
        assert refused.returncode == 2 and not refused.stdout
    assert contracts[0] == contracts[1]
