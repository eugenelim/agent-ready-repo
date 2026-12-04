"""Exercise the independently executable review with synthetic local records."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PACK = Path(__file__).resolve().parents[2]
SCRIPT = PACK / ".apm/skills/strategic-progress-review/scripts/progress_review.py"
NOW = "2026-06-30T12:00:00+00:00"
DECLARED = "\n- Input — fewer waits\n- Outcome — adoption ≥ 30% <baseline>\n- Guardrail — errors stay flat\n\n"


@pytest.fixture
def project(tmp_path):
    """A configured product tree carries complete, malformed and missing members."""
    (tmp_path / "agentbundle-layout.toml").write_text('[product]\noutput_dir="product"\n')
    intents = tmp_path / "product/intents"
    intents.mkdir(parents=True)
    (intents / "FEAT-0001-first.md").write_text(
        "# First\n\n- **Slug:** `first`\n\n## Outcome\n" + DECLARED + "## Boundary\nEnd\n"
    )
    (intents / "second.md").write_text(
        "# Second\n\n- **Slug:** `second`\n\n## Scope\nNo outcome\n"
    )
    return tmp_path


def payload():
    """Return explicit scope with an independently sourced observation."""
    return {
        "version": 1,
        "intent_slugs": ["first", "second", "missing"],
        "delivery_scope": {
            "target_id": "work-12",
            "scope": {
                "provider": "jira",
                "site": "https://tracker.example",
                "project": "DEMO",
                "effective_scope": "project",
            },
        },
        "fixed_business_date": "2026-07-12",
        "risks": ["Dependent approval <pending>"],
        "observations": {
            "first": {
                "measure": "Weekly adoption",
                "baseline": "20%",
                "observed_value": "20%",
                "source": "https://evidence.example/read-only",
                "observed_at": "2026-06-29T12:00:00Z",
                "owner": "Product team",
            }
        },
    }


def invoke(root, data, *extra):
    """Use the same script and flags as an independently installed skill."""
    input_file = root / "review.json"
    input_file.write_text(data if isinstance(data, str) else json.dumps(data))
    env = os.environ.copy()
    env["HOME"] = str(root / "isolated-home")
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--repo-root",
            str(root),
            "--input-root",
            str(root),
            "--input",
            str(input_file),
            "--now",
            NOW,
            *extra,
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_closed_scope_and_exact_declarations(project):
    result = invoke(project, payload())
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert [item["slug"] for item in report["outcomes"]] == ["first", "second", "missing"]
    assert report["outcomes"][0]["declared_outcome"] == DECLARED
    assert report["outcomes"][0]["observation"] == payload()["observations"]["first"]
    assert report["outcomes"][1]["declaration_error"] == "Outcome section unavailable"
    assert report["outcomes"][2]["declaration_error"] == "Intent unavailable"
    assert report["delivery"]["reason"] == "No delivery forecast supplied"
    assert report["generated_at"] == NOW


def test_html_keeps_missing_evidence_and_escapes_text(project):
    data = payload()
    result = invoke(project, data, "--format", "html")
    assert result.returncode == 0, result.stderr
    html = result.stdout
    assert "<h2>Delivery</h2>" in html and "<h2>Outcomes</h2>" in html
    assert html.count("No outcome observation supplied") == 2
    assert "adoption ≥ 30% &lt;baseline&gt;" in html
    assert "&lt;pending&gt;" in html and "<pending>" not in html
    assert "Fixed business date" in html and "2026-07-12" in html
    assert "<script" not in html and "<link" not in html


@pytest.mark.parametrize(
    "change",
    [
        {"version": 2},
        {"intent_slugs": ["first", "first"]},
        {"intent_slugs": ["../first"]},
        {"extra": True},
        {"observations": {"outside": payload()["observations"]["first"]}},
        {"observations": {"first": {"measure": "only one field"}}},
        {
            "observations": {
                "first": dict(
                    payload()["observations"]["first"], observed_at="2030-01-01T00:00:00Z"
                )
            }
        },
        {
            "observations": {
                "first": dict(payload()["observations"]["first"], observed_at="2026-06-29")
            }
        },
        {"fixed_business_date": "tomorrow"},
    ],
)
def test_invalid_review_input_fails_before_output(project, change):
    result = invoke(project, dict(payload(), **change))
    assert result.returncode == 2
    assert result.stdout == "" and "Traceback" not in result.stderr
    assert "open file" not in result.stderr


def test_duplicate_json_keys_fail(project):
    result = invoke(project, '{"version":1,"version":1}')
    assert result.returncode == 2 and "duplicate" in result.stderr


def test_config_and_file_boundaries(project):
    (project / "agentbundle-layout.toml").unlink()
    result = invoke(project, payload())
    assert result.returncode == 2 and "product" in result.stderr
    (project / "agentbundle-layout.toml").write_text('[product]\noutput_dir="product"\n')
    (project / "product/intents/second.md").unlink()
    (project / "product/intents/second.md").symlink_to(
        project / "product/intents/FEAT-0001-first.md"
    )
    result = invoke(project, payload())
    assert result.returncode == 2 and "Traceback" not in result.stderr


def forecast(provider="jira"):
    """An explicit portable result uses eleven distinct synthetic accepted units."""
    scope = payload()["delivery_scope"]["scope"]
    if provider == "github":
        scope = {
            "provider": "github",
            "repository": "demo/delivery",
            "project_id": None,
            "effective_scope": "repository",
        }
    return {
        "envelope_version": 1,
        "status": "available",
        "target_id": "work-12",
        "scope": scope,
        "value_team": "Services",
        "team": "East",
        "item_kind": "feature",
        "request_kind": "as_of_start",
        "acquired_at": "2026-06-30T00:00:00Z",
        "window_start": "2026-05-01T00:00:00Z",
        "window_end": "2026-06-01T00:00:00Z",
        "rendered_at": NOW,
        "intent_only": False,
        "included_ids": [f"work-{n}" for n in range(11)],
        "excluded": [],
        "n": 11,
        "required_n": 11,
        "comparison_class": "Comparable features",
        "assumptions": ["Same team and comparable work"],
        "coverage_gaps": [],
        "active_start_at": "2026-06-01T00:00:00Z",
        "p50_days": 6,
        "p75_days": 9,
        "earlier_at": "2026-06-07T00:00:00Z",
        "later_at": "2026-06-10T00:00:00Z",
        "method": "single-unit-empirical-nearest-rank-p50-p75",
    }


@pytest.mark.parametrize("provider", ["jira", "github"])
def test_portable_forecast_round_trip(project, provider):
    data = payload()
    data["forecast"] = forecast(provider)
    data["delivery_scope"]["scope"] = data["forecast"]["scope"]
    result = invoke(project, data)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["delivery"] == data["forecast"]
    html = invoke(project, data, "--format", "html").stdout
    for key in ("earlier_at", "later_at", "acquired_at", "method", "comparison_class"):
        assert data["forecast"][key] in html
    assert "Forecast range" in html


@pytest.mark.parametrize(
    "change",
    [
        {"envelope_version": 2},
        {"target_id": "other"},
        {"scope": {"provider": "github"}},
        {"request_kind": "invented"},
        {"earlier_at": "2026-06-08T00:00:00Z"},
        {"p50_days": -1},
        {"n": 10},
        {"included_ids": ["same"] * 11},
        {"status": "unavailable", "reason": "insufficient_sample", "remedy": "More history"},
    ],
)
def test_rejected_forecast_preserves_outcomes(project, change):
    data = payload()
    data["forecast"] = dict(forecast(), **change)
    data["forecast"]["fixed_business_date"] = "2030-01-01"
    result = invoke(project, data)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["delivery"]["status"] == "unavailable"
    assert report["fixed_business_date"] == "2026-07-12"
    assert len(report["outcomes"]) == 3


def test_valid_forecast_deadline_conflict_and_refusal(project):
    data = payload()
    data["forecast"] = dict(forecast(), fixed_business_date="2030-01-01")
    result = invoke(project, data)
    assert result.returncode == 2 and "conflicting" in result.stderr
    for key in ("earlier_at", "later_at", "p50_days", "p75_days", "method", "active_start_at"):
        data["forecast"].pop(key)
    data["forecast"].update(
        status="unavailable",
        reason="incompatible_history",
        remedy="Supply comparable history",
        fixed_business_date="2026-07-12",
    )
    result = invoke(project, data)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["delivery"] == data["forecast"]


def test_nonfinite_and_malformed_layout_are_controlled(project):
    result = invoke(project, json.dumps(dict(payload(), risks=[float("nan")])))
    assert result.returncode == 2 and "non-finite" in result.stderr
    (project / "agentbundle-layout.toml").write_text('product="invalid"')
    result = invoke(project, payload())
    assert result.returncode == 2 and "layout" in result.stderr
    assert "Traceback" not in result.stderr


def test_fenced_headings_leave_declaration_whole(project):
    declared = "\nGoal\n\n```markdown\n## Evidence example\n```\nActual reading\n\n"
    p = project / "product/intents/FEAT-0001-first.md"
    p.write_text("- **Slug:** `first`\n\n## Outcome\n" + declared + "## Boundary\nOther\n")
    result = invoke(project, payload())
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["outcomes"][0]["declared_outcome"] == declared


def test_absolute_product_path_and_refused_links(project):
    config = project / "agentbundle-layout.toml"
    config.write_text("[product]\noutput_dir=" + json.dumps(str(project / "product")))
    result = invoke(project, payload())
    assert result.returncode == 0, result.stderr
    intent = project / "product/intents/second.md"
    intent.unlink()
    os.link(project / "product/intents/FEAT-0001-first.md", intent)
    result = invoke(project, payload())
    assert result.returncode == 2 and "Traceback" not in result.stderr


def test_external_user_layout_requires_explicit_tree(project):
    (project / "agentbundle-layout.toml").unlink()
    profile = project / "isolated-home/.agentbundle"
    profile.mkdir(parents=True)
    vault = project.parent / (project.name + "-vault")
    (vault / "intents").mkdir(parents=True)
    (vault / "intents/first.md").write_text(
        "- **Slug:** `first`\n\n## Outcome\nExisting reading\n"
    )
    (profile / "agentbundle-layout.toml").write_text(
        "[product]\noutput_dir=" + json.dumps(str(vault))
    )
    result = invoke(project, payload())
    assert result.returncode == 2 and "--product-root" in result.stderr
    result = invoke(project, payload(), "--product-root", str(vault))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["outcomes"][0]["declared_outcome"] == "Existing reading\n"


def test_helper_parity_and_input_byte_limit(project):
    helper = SCRIPT.with_name("file_safety.py")
    assert helper.read_bytes() == (PACK / ".apm/skills/intent/scripts/file_safety.py").read_bytes()
    result = invoke(project, " " * (4 * 1024 * 1024 + 1))
    assert result.returncode == 2 and "Traceback" not in result.stderr


@pytest.mark.parametrize("change", [{"status": []}, {"status": {}}, {"request_kind": []}])
def test_malformed_forecast_values_keep_outcomes(project, change):
    data = payload()
    data["forecast"] = dict(forecast(), **change)
    result = invoke(project, data)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["delivery"]["status"] == "unavailable"
    assert len(report["outcomes"]) == 3


def test_timestamp_overflow_is_controlled(project):
    data = payload()
    data["observations"]["first"]["observed_at"] = "0001-01-01T00:00:00+23:00"
    result = invoke(project, data)
    assert result.returncode == 2 and "Traceback" not in result.stderr
    assert "supported range" in result.stderr


def test_slug_headers_inside_outcome_code_cannot_change_identity(project):
    intent = project / "product/intents/FEAT-0001-first.md"
    declared = "\nA declared outcome\n\n```markdown\n- **Slug:** `first`\n```\n"
    intent.write_text("- **Slug:** `first`\n\n## Outcome\n" + declared)
    result = invoke(project, payload())
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["outcomes"][0]["declared_outcome"] == declared
