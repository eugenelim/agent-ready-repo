"""Construction tests for GitHub refresh and coordination write-back."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import types
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACK_ROOT = ROOT / "packs" / "github"
GITHUB_REFRESH_SCRIPT = (
    PACK_ROOT / ".apm" / "skills" / "github-refresh" / "scripts" / "processor.py"
)
REFRESH_SCRIPT = (
    PACK_ROOT.parent
    / "core"
    / ".apm"
    / "skills"
    / "work-intake"
    / "scripts"
    / "refresh.py"
)
SKILL_ROOT = PACK_ROOT / ".apm" / "skills" / "github-refresh"


def _unreached_acquire(_locator: str, _revision: str) -> dict[str, object]:
    raise AssertionError("acquisition should not run in this test")


@pytest.fixture(scope="module")
def github_mod() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location("github_refresh_processor", GITHUB_REFRESH_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def refresh_mod() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location("work_intake_refresh", REFRESH_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _policy(refresh_mod: types.ModuleType):
    return refresh_mod.RefreshAuthorizationPolicy(
        draft_approver_roles=("product",),
        accepted_approver_roles=("product",),
        remote_mutation_approver_roles=("product",),
    )


def _approver(refresh_mod: types.ModuleType, *, role: str = "product"):
    return refresh_mod.ApproverEvidence(
        identity="approver@example.com",
        role=role,
        confirmed_at="2026-08-17T12:00:00Z",
        authorization_source="current-human-session",
    )


def _destination() -> str:
    return "gh://github.com/example-org/example-repo"


def _confirmation(
    refresh_mod: types.ModuleType,
    *,
    action: str = "comment",
    target: str = "101",
    payload: dict[str, object] | None = None,
    confirmation_id: str = "confirm-1",
    role: str = "product",
):
    payload = payload or {"issue_number": target, "body": "Looks good"}
    binding = refresh_mod.ConfirmationBinding(
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        profile_id="github-default",
        profile_version="1.0",
        destination=_destination(),
        action=action,
        target=target,
        payload_digest=refresh_mod.canonical_payload_digest(payload),
    )
    return refresh_mod.RemoteConfirmation.issue(
        confirmation_id=confirmation_id,
        binding=binding,
        approver=_approver(refresh_mod, role=role),
        confirmed_at=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )


def _receipt_store(refresh_mod: types.ModuleType, tmp_path: Path):
    repo = tmp_path / "repo"
    artifact = repo / "docs/product/briefs/example.md"
    workspace = repo / ".work-intake.toml"
    artifact.parent.mkdir(parents=True)
    artifact.write_text(
        '''# Example

```toml source-authority
contract_version = "source-authority.v1"
mode = "tracker-origin"
source_ref = "github://issue/101"
source_revision = "remote-rev-2"

[owned_fields]
Outcome = "local"
```
''',
        encoding="utf-8",
    )
    workspace.write_text(
        '''[authorization.refresh]
contract_version = "refresh-authorization-policy.v1"
draft_approver_roles = ["product"]
accepted_approver_roles = ["product"]
remote_mutation_approver_roles = ["product"]
''',
        encoding="utf-8",
    )
    return refresh_mod.RemoteReceiptStore.open(
        repository_root=repo,
        artifact_path="docs/product/briefs/example.md",
        expected_artifact_digest=refresh_mod.digest_bytes(artifact.read_bytes()),
        expected_policy_digest=refresh_mod.digest_bytes(workspace.read_bytes()),
    )


def _processor(
    github_mod: types.ModuleType,
    refresh_mod: types.ModuleType,
    tmp_path: Path,
    *,
    calls: list[dict[str, object]] | None = None,
    receipts: list[dict[str, object]] | None = None,
):
    calls = calls if calls is not None else []
    receipts = receipts if receipts is not None else []
    store = _receipt_store(refresh_mod, tmp_path)

    def runner(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        durable = refresh_mod.parse_source_authority(
            (store.repository_root / store.artifact_path).read_text()
        ).remote_actions
        receipts.append(dict(durable[-1]))
        calls.append({"argv": argv, **kwargs})
        return subprocess.CompletedProcess(argv, 0, "", "")

    return github_mod.GithubRefreshProcessor(
        configured_host="github.com",
        repository="example-org/example-repo",
        refresh_runtime=refresh_mod,
        receipt_store=store,
        runner=runner,
    )


def test_github_rejects_tracker_selected_host(
    github_mod: types.ModuleType, refresh_mod: types.ModuleType, tmp_path: Path
) -> None:
    calls: list[dict[str, object]] = []
    processor = _processor(github_mod, refresh_mod, tmp_path, calls=calls)

    result = processor.write(
        action="comment",
        target="101",
        body="Looks good",
        tracker_host="attacker.invalid",
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        policy=_policy(refresh_mod),
        confirmation=_confirmation(refresh_mod),
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )

    assert result.code == "untrusted_github_host"
    assert result.command_calls == 0
    assert calls == []


def test_github_content_cannot_add_argv(
    github_mod: types.ModuleType, refresh_mod: types.ModuleType, tmp_path: Path
) -> None:
    calls: list[dict[str, object]] = []
    processor = _processor(github_mod, refresh_mod, tmp_path, calls=calls)
    body = "--hostname attacker.invalid"
    confirmation = _confirmation(
        refresh_mod,
        payload={"issue_number": "101", "body": body},
    )

    result = processor.write(
        action="comment",
        target="101",
        body=body,
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        policy=_policy(refresh_mod),
        confirmation=confirmation,
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )

    assert result.code == "remote_action_succeeded"
    assert result.argv.count("--hostname") == 1
    assert calls[0]["shell"] is False
    assert calls[0]["input"] == body.encode("utf-8")


@pytest.mark.parametrize(
    ("action", "kwargs", "payload", "expected_argv_tail", "expected_stdin"),
    [
        (
            "comment",
            {"body": "Reviewed."},
            {"issue_number": "101", "body": "Reviewed."},
            ["comment", "101", "--hostname", "github.com", "--repo", "example-org/example-repo", "--body-file", "-"],
            "Reviewed.",
        ),
        (
            "trace-link",
            {"url": "https://github.com/example-org/example-repo/issues/101"},
            {"issue_number": "101", "body": "Trace link: https://github.com/example-org/example-repo/issues/101"},
            ["comment", "101", "--hostname", "github.com", "--repo", "example-org/example-repo", "--body-file", "-"],
            "Trace link: https://github.com/example-org/example-repo/issues/101",
        ),
        (
            "pull-request-link",
            {"url": "https://github.com/example-org/example-repo/pull/5"},
            {"issue_number": "101", "body": "Pull request: https://github.com/example-org/example-repo/pull/5"},
            ["comment", "101", "--hostname", "github.com", "--repo", "example-org/example-repo", "--body-file", "-"],
            "Pull request: https://github.com/example-org/example-repo/pull/5",
        ),
        (
            "display-status",
            {"status": "status/ready"},
            {"issue_number": "101", "label": "status/ready"},
            ["edit", "101", "--hostname", "github.com", "--repo", "example-org/example-repo", "--add-label", "status/ready"],
            None,
        ),
        (
            "closure",
            {"body": "Done."},
            {"issue_number": "101", "state": "closed"},
            ["close", "101", "--hostname", "github.com", "--repo", "example-org/example-repo"],
            None,
        ),
    ],
)
def test_github_actions_are_confirmed_target_pinned_and_receipted(
    github_mod: types.ModuleType,
    refresh_mod: types.ModuleType,
    action: str,
    kwargs: dict[str, str],
    payload: dict[str, object],
    expected_argv_tail: list[str],
    expected_stdin: str | None,
    tmp_path: Path,
) -> None:
    calls: list[dict[str, object]] = []
    receipts: list[dict[str, object]] = []
    processor = _processor(
        github_mod, refresh_mod, tmp_path, calls=calls, receipts=receipts
    )
    confirmation = _confirmation(
        refresh_mod,
        action=action,
        payload=payload,
        confirmation_id=f"confirm-{action}",
    )

    result = processor.write(
        action=action,
        target="101",
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        policy=_policy(refresh_mod),
        confirmation=confirmation,
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
        **kwargs,
    )

    assert result.code == "remote_action_succeeded"
    assert result.argv == ["gh", "issue", *expected_argv_tail]
    assert result.payload_digest == refresh_mod.canonical_payload_digest(payload)
    assert calls == [
        {
            "argv": ["gh", "issue", *expected_argv_tail],
            "input": expected_stdin.encode("utf-8") if expected_stdin else None,
            "check": True,
            "capture_output": True,
            "text": False,
            "shell": False,
            "timeout": 30,
        }
    ]
    assert receipts[0]["status"] == "pending"
    assert receipts[0]["identity"] == "approver@example.com"
    assert receipts[0]["role"] == "product"
    store = processor._receipt_store
    durable = refresh_mod.parse_source_authority(
        (store.repository_root / store.artifact_path).read_text()
    ).remote_actions
    assert durable[-1]["status"] == "succeeded"


def test_successful_gh_action_reports_terminal_receipt_update_failure(
    github_mod: types.ModuleType,
    refresh_mod: types.ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []
    processor = _processor(github_mod, refresh_mod, tmp_path, calls=calls)
    original_record = refresh_mod.RemoteReceiptStore.record

    def fail_terminal_record(self: object, receipt: object) -> None:
        if getattr(receipt, "status", None) == "succeeded":
            raise OSError("concurrent artifact update")
        original_record(self, receipt)

    monkeypatch.setattr(refresh_mod.RemoteReceiptStore, "record", fail_terminal_record)
    result = processor.write(
        action="comment",
        target="101",
        body="Looks good",
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        policy=_policy(refresh_mod),
        confirmation=_confirmation(refresh_mod),
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )

    assert result.code == "receipt_update_failed"
    assert result.command_calls == 1
    assert len(calls) == 1
    durable = refresh_mod.parse_source_authority(
        (
            processor._receipt_store.repository_root
            / processor._receipt_store.artifact_path
        ).read_text()
    ).remote_actions
    assert durable[-1]["status"] == "pending"


def test_reused_or_unauthorized_confirmation_runs_no_command(
    github_mod: types.ModuleType, refresh_mod: types.ModuleType, tmp_path: Path
) -> None:
    calls: list[dict[str, object]] = []
    processor = _processor(github_mod, refresh_mod, tmp_path, calls=calls)
    confirmation = _confirmation(refresh_mod)
    kwargs = {
        "action": "comment",
        "target": "101",
        "body": "Looks good",
        "artifact_path": "docs/product/briefs/example.md",
        "source_revision": "remote-rev-2",
        "policy": _policy(refresh_mod),
        "confirmation": confirmation,
        "now": datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    }

    assert processor.write(**kwargs).code == "remote_action_succeeded"
    replay = processor.write(**kwargs)

    assert replay.code == "confirmation_reused"
    assert replay.command_calls == 0
    assert len(calls) == 1

    unauthorized = _confirmation(refresh_mod, confirmation_id="confirm-unauth", role="guest")
    result = processor.write(**{**kwargs, "confirmation": unauthorized})
    assert result.code == "unauthorized_remote_mutation"
    assert len(calls) == 1


def test_durable_confirmation_ledger_is_required_across_processor_instances(
    github_mod: types.ModuleType, refresh_mod: types.ModuleType, tmp_path: Path
) -> None:
    calls: list[dict[str, object]] = []
    confirmation = _confirmation(refresh_mod)
    kwargs = {
        "action": "comment",
        "target": "101",
        "body": "Looks good",
        "artifact_path": "docs/product/briefs/example.md",
        "source_revision": "remote-rev-2",
        "policy": _policy(refresh_mod),
        "confirmation": confirmation,
        "now": datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    }
    without_ledger = github_mod.GithubRefreshProcessor(
        configured_host="github.com",
        repository="example-org/example-repo",
        refresh_runtime=refresh_mod,
        runner=lambda argv, **values: calls.append({"argv": argv, **values}),
    )
    store = _receipt_store(refresh_mod, tmp_path)
    durable_receipt = refresh_mod.consume_remote_confirmation(
        confirmation=confirmation,
        expected_binding=confirmation.binding,
        policy=_policy(refresh_mod),
        receipt_store=store,
        used_confirmation_ids=set(),
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )
    store.record(durable_receipt)
    seeded_from_artifact = github_mod.GithubRefreshProcessor(
        configured_host="github.com",
        repository="example-org/example-repo",
        refresh_runtime=refresh_mod,
        receipt_store=store,
        runner=lambda argv, **values: calls.append({"argv": argv, **values}),
    )

    assert without_ledger.write(**kwargs).code == "receipt_store_required"
    assert seeded_from_artifact.write(**kwargs).code == "confirmation_reused"
    assert calls == []


def test_unsupported_requirement_body_and_bad_target_run_no_command(
    github_mod: types.ModuleType, refresh_mod: types.ModuleType, tmp_path: Path
) -> None:
    calls: list[dict[str, object]] = []
    processor = _processor(github_mod, refresh_mod, tmp_path, calls=calls)

    unsupported = processor.write(
        action="requirement_body",
        target="101",
        body="Change the requirement",
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        policy=_policy(refresh_mod),
        confirmation=_confirmation(refresh_mod, action="requirement_body"),
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )
    bad_target = processor.write(
        action="comment",
        target="https://github.com/example-org/example-repo/issues/101",
        body="Looks good",
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        policy=_policy(refresh_mod),
        confirmation=None,
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )

    assert unsupported.code == "unsupported_capability"
    assert bad_target.code == "invalid_remote_payload"
    assert calls == []


@pytest.mark.parametrize(
    ("action", "url"),
    [
        ("trace-link", "https://github.com/example-org/example-repo/issues/1\nInjected"),
        ("trace-link", "https://user@github.com/example-org/example-repo/issues/1"),
        ("trace-link", "https://example.invalid/example-org/example-repo/issues/1"),
        ("trace-link", "https://github.com/other-org/other-repo/issues/1"),
        ("trace-link", "https://github.com:443/example-org/example-repo/issues/1"),
        ("pull-request-link", "https://github.com/example-org/example-repo/issues/1"),
        ("pull-request-link", "https://github.com/example-org/example-repo/pull/0"),
    ],
)
def test_link_actions_reject_untrusted_or_injectable_urls_before_gh(
    github_mod: types.ModuleType,
    refresh_mod: types.ModuleType,
    action: str,
    url: str,
    tmp_path: Path,
) -> None:
    calls: list[dict[str, object]] = []
    processor = _processor(github_mod, refresh_mod, tmp_path, calls=calls)

    result = processor.write(
        action=action,
        target="101",
        url=url,
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        policy=_policy(refresh_mod),
        confirmation=None,
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )

    assert result.code == "invalid_remote_payload"
    assert result.command_calls == 0
    assert calls == []


def test_pending_receipt_precedes_gh_and_failed_command_is_retry_safe(
    github_mod: types.ModuleType, refresh_mod: types.ModuleType, tmp_path: Path
) -> None:
    events: list[object] = []
    store = _receipt_store(refresh_mod, tmp_path)

    def runner(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        durable = refresh_mod.parse_source_authority(
            (store.repository_root / store.artifact_path).read_text()
        ).remote_actions
        events.append(("receipt", durable[-1]["status"]))
        events.append(("gh", argv, kwargs["input"]))
        if len([event for event in events if event[0] == "gh"]) == 1:
            raise subprocess.CalledProcessError(1, argv)
        return subprocess.CompletedProcess(argv, 0)

    processor = github_mod.GithubRefreshProcessor(
        configured_host="github.com",
        repository="example-org/example-repo",
        refresh_runtime=refresh_mod,
        receipt_store=store,
        runner=runner,
    )

    result = processor.write(
        action="comment",
        target="101",
        body="Looks good",
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        policy=_policy(refresh_mod),
        confirmation=_confirmation(refresh_mod),
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )

    assert result.code == "remote_action_failed"
    assert result.receipt["status"] == "failed"
    assert result.receipt["profile_version"] == "1.0"
    assert events[0] == ("receipt", "pending")
    assert cast(tuple[object, ...], events[1])[0] == "gh"
    durable = refresh_mod.parse_source_authority(
        (store.repository_root / store.artifact_path).read_text()
    ).remote_actions
    assert durable[-1]["status"] == "failed"

    retry = processor.write(
        action="comment",
        target="101",
        body="Looks good",
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        policy=_policy(refresh_mod),
        confirmation=_confirmation(refresh_mod, confirmation_id="confirm-2"),
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )

    assert retry.code == "remote_action_succeeded"
    assert retry.command_calls == 1


def test_succeeded_mutation_refuses_fresh_confirmation_without_command(
    github_mod: types.ModuleType, refresh_mod: types.ModuleType, tmp_path: Path
) -> None:
    calls: list[dict[str, object]] = []
    store = _receipt_store(refresh_mod, tmp_path)
    processor = github_mod.GithubRefreshProcessor(
        configured_host="github.com",
        repository="example-org/example-repo",
        refresh_runtime=refresh_mod,
        receipt_store=store,
        runner=lambda argv, **kwargs: calls.append({"argv": argv, **kwargs})
        or subprocess.CompletedProcess(argv, 0),
    )
    kwargs = {
        "action": "comment",
        "target": "101",
        "body": "Looks good",
        "artifact_path": "docs/product/briefs/example.md",
        "source_revision": "remote-rev-2",
        "policy": _policy(refresh_mod),
        "now": datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    }

    succeeded = processor.write(
        **kwargs, confirmation=_confirmation(refresh_mod, confirmation_id="confirm-1")
    )
    replay = processor.write(
        **kwargs, confirmation=_confirmation(refresh_mod, confirmation_id="confirm-2")
    )

    assert succeeded.code == "remote_action_succeeded"
    assert replay.code == "pending_receipt_failed"
    assert replay.command_calls == 0
    assert len(calls) == 1


def test_pending_receipt_failure_runs_no_command(
    github_mod: types.ModuleType, refresh_mod: types.ModuleType, tmp_path: Path
) -> None:
    calls: list[dict[str, object]] = []
    store = _receipt_store(refresh_mod, tmp_path)
    artifact = store.repository_root / store.artifact_path
    artifact.write_text(artifact.read_text() + "\n# concurrent change\n")

    processor = github_mod.GithubRefreshProcessor(
        configured_host="github.com",
        repository="example-org/example-repo",
        refresh_runtime=refresh_mod,
        receipt_store=store,
        runner=lambda argv, **kwargs: calls.append({"argv": argv, **kwargs}),
    )
    result = processor.write(
        action="comment",
        target="101",
        body="Looks good",
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        policy=_policy(refresh_mod),
        confirmation=_confirmation(refresh_mod),
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )
    assert result.code == "fingerprint_mismatch"
    assert result.command_calls == 0
    assert calls == []


def test_fabricated_remote_policy_is_refused_before_command(
    github_mod: types.ModuleType, refresh_mod: types.ModuleType, tmp_path: Path
) -> None:
    calls: list[dict[str, object]] = []
    processor = github_mod.GithubRefreshProcessor(
        configured_host="github.com",
        repository="example-org/example-repo",
        refresh_runtime=refresh_mod,
        receipt_store=_receipt_store(refresh_mod, tmp_path),
        runner=lambda argv, **kwargs: calls.append({"argv": argv, **kwargs}),
    )

    result = processor.write(
        action="comment",
        target="101",
        body="Looks good",
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        policy=types.SimpleNamespace(remote_mutation_approver_roles=("outsider",)),
        confirmation=_confirmation(refresh_mod),
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )

    assert result.code == "invalid_refresh_policy"
    assert result.command_calls == 0
    assert calls == []


def test_github_refresh_registration_and_common_lifecycle_matrix(
    github_mod: types.ModuleType, refresh_mod: types.ModuleType
) -> None:
    registration = github_mod.github_refresh_registration(
        refresh_mod, acquire=_unreached_acquire
    )
    registry = refresh_mod.RefreshProcessorRegistry()
    registry.register(registration)

    assert registry.resolve("github-default", "1.0", "comment").name == "github-refresh"
    assert registration.revision_field == "updatedAt"
    assert registration.field_mapping == (
        ("Outcome", "title"),
        ("User stories", "body"),
    )
    assert registration.capabilities == frozenset({
        "acquire",
        "trace-link",
        "display-status",
        "comment",
        "pull-request-link",
        "closure",
    })

    policy = _policy(refresh_mod)
    approver = _approver(refresh_mod)
    now = datetime(2026, 8, 17, 12, 0, tzinfo=UTC)
    for lifecycle in ("Draft", "Accepted", "Ready", "Approved"):
        authority = refresh_mod.SourceAuthority(
            source_ref="gh://items/101",
            source_revision="remote-rev-1",
            accepted_revision="remote-rev-1",
            owned_fields={
                "requirement": "source" if lifecycle == "Draft" else "local"
            },
            acceptance=refresh_mod.Approval(
                identity="approver@example.com",
                role="product",
                decided_at="2026-08-17T12:00:00Z",
                authorization_source="current-human-session",
            ),
        )
        comparison = refresh_mod.RefreshComparison(
            artifact_path="docs/product/briefs/example.md",
            artifact_kind="brief",
            lifecycle=lifecycle,
            authority_mode="tracker-origin",
            current_revision="remote-rev-1",
            compared_revision="remote-rev-2",
            profile_id="github-default",
            profile_version="1.0",
            changed_fields=(refresh_mod.ChangedField("requirement", "local", "source"),),
        )
        result = refresh_mod.evaluate_refresh(
            comparison=comparison,
            authority=authority,
            policy=policy,
            approver=approver,
            decisions={"requirement": "accept-source"},
            now=now,
        )
        assert result.local_mutation == "pending"
        assert result.compared_revision == "remote-rev-2"

    for lifecycle in ("Implementing", "Executing", "Shipped"):
        comparison = refresh_mod.RefreshComparison(
            artifact_path="docs/product/briefs/example.md",
            artifact_kind="brief",
            lifecycle=lifecycle,
            authority_mode="tracker-origin",
            current_revision="remote-rev-1",
            compared_revision="remote-rev-2",
            profile_id="github-default",
            profile_version="1.0",
        )
        result = refresh_mod.evaluate_refresh(
            comparison=comparison,
            authority=authority,
            policy=policy,
            approver=approver,
            decisions={},
            now=now,
        )
        assert result.local_mutation == "refused"


def test_github_metadata_is_least_privilege() -> None:
    body = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    frontmatter = body.split("---", 2)[1]
    allowed_tools = re.search(r"^allowed-tools:\s*(.+)$", frontmatter, re.MULTILINE)

    assert allowed_tools is not None
    assert allowed_tools.group(1) == "Read Bash"
    assert set(re.findall(r"^    - (.+)$", frontmatter, re.MULTILINE)) == {
        "network_fetch",
        "filesystem_read_untrusted",
        "filesystem_write",
    }
    assert "credentialed: true" in body
    assert "primitive-class: credentialed-cli" in body
    assert "auth: cli" in body
    assert "primitive-class: approved-cli" not in body
    assert "auth: gh" not in body
    assert "namespace:" not in body
    assert "keys:" not in body


# STUB: AC19
def test_github_profile_is_in_the_integrated_routing_matrix() -> None:
    matrix = json.loads(
        (ROOT / "packs/core/.apm/skills/work-intake/evals/files/routing/matrix.json").read_text(
            encoding="utf-8"
        )
    )
    assert any(case.get("profile_id") == "github-default" for case in matrix["cases"])


_PRESERVE_WRITE_CAPABILITIES = {
    "comment",
    "trace-link",
    "pull-request-link",
    "display-status",
    "closure",
}


def test_github_profile_write_capabilities_stay_closed() -> None:
    """AC48: declared write capabilities, leaving out `acquire`, are exactly five."""
    profile = json.loads(
        (SKILL_ROOT / "references" / "refresh-profile.json").read_text(encoding="utf-8")
    )

    assert set(profile["capabilities"]) - {"acquire"} == _PRESERVE_WRITE_CAPABILITIES


def test_github_allowed_writes_never_target_title_or_body(
    github_mod: types.ModuleType, refresh_mod: types.ModuleType, tmp_path: Path
) -> None:
    """AC49: recorded gh argv holds only comment, add-label edit, and close."""
    base = "https://github.com/example-org/example-repo"
    cases: dict[str, dict[str, str]] = {
        "comment": {"body": "Reviewed."},
        "trace-link": {"url": f"{base}/issues/101"},
        "pull-request-link": {"url": f"{base}/pull/5"},
        "display-status": {"status": "status/ready"},
        "closure": {},
    }
    assert set(cases) == _PRESERVE_WRITE_CAPABILITIES
    calls: list[dict[str, object]] = []
    for action, extra in cases.items():
        processor = _processor(github_mod, refresh_mod, tmp_path / action, calls=calls)
        payload = processor._payload_for_action(
            action=action,
            target="101",
            body=extra.get("body"),
            url=extra.get("url"),
            status=extra.get("status"),
        )
        assert payload is not None

        result = processor.write(
            action=action,
            target="101",
            artifact_path="docs/product/briefs/example.md",
            source_revision="remote-rev-2",
            policy=_policy(refresh_mod),
            confirmation=_confirmation(refresh_mod, action=action, payload=payload),
            now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
            **extra,
        )

        assert result.code == "remote_action_succeeded", action

    assert len(calls) == len(cases)
    for call in calls:
        argv = cast(list[str], call["argv"])
        assert argv[:2] == ["gh", "issue"]
        verb = argv[2]
        assert verb in {"comment", "edit", "close"}
        assert "--title" not in argv
        assert "-t" not in argv
        if verb == "edit":
            assert "--body" not in argv and "-b" not in argv
            assert "--body-file" not in argv and "-F" not in argv
            assert "--add-label" in argv
        if verb == "comment":
            # A comment body goes on stdin to `gh issue comment`, never an edit.
            assert argv[-2:] == ["--body-file", "-"]
        if verb == "close":
            assert "--body-file" not in argv and "--body" not in argv


@pytest.mark.parametrize("action", ("issue_body", "body", "title", "edit"))
def test_github_refuses_body_rewrite_with_no_recorded_effect(
    github_mod: types.ModuleType,
    refresh_mod: types.ModuleType,
    tmp_path: Path,
    action: str,
) -> None:
    """AC49: an unsupported content-rewrite action is refused before any gh call."""
    calls: list[dict[str, object]] = []
    processor = _processor(github_mod, refresh_mod, tmp_path, calls=calls)

    result = processor.write(
        action=action,
        target="101",
        body="Rewritten body",
        artifact_path="docs/product/briefs/example.md",
        source_revision="remote-rev-2",
        policy=_policy(refresh_mod),
        confirmation=_confirmation(refresh_mod, action=action),
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )

    assert result.code == "unsupported_capability"
    assert result.command_calls == 0
    assert calls == []


@pytest.mark.parametrize("existing,stale,lost", [
    (False, False, False), (True, False, False), (True, True, False), (True, False, True),
])
def test_normal_cli_uses_core_grant_then_readback(
    tmp_path, monkeypatch, capsys, existing, stale, lost,
):
    """Drive source export, exact approval, core receipt, gh transport and replay."""
    import json
    import os
    import subprocess
    from datetime import UTC, datetime

    provider_path = ROOT / "packs/github/.apm/skills/github-refresh/scripts/working_view.py"
    spec = importlib.util.spec_from_file_location("github_working_view_cli", provider_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    env = dict(os.environ, GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.test",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.test")

    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args],
                                       env=env, text=True).strip()

    git("init", "-q")
    git("remote", "add", "origin", "https://github.com/fixture/repo.git")
    source = tmp_path / "docs/product/intents/example.md"
    source.parent.mkdir(parents=True)
    source.write_text("# Export stories\n- **Slug:** example\n- **Level:** feature\n"
                      "- **Parent intent:** none\n\n## Outcome\nExport blocked keys.\n")
    git("add", ".")
    git("commit", "-qm", "fixture")
    revision = git("rev-parse", "HEAD")
    core_path = ROOT / "packs/core/.apm/skills/work-intake/scripts/refresh.py"
    core = module._load(core_path)
    monkeypatch.setattr(module, "core_runtime", lambda *_args: core)
    policy = tmp_path / ".work-intake.toml"
    policy.write_text('[authorization.refresh]\n'
                      'contract_version="refresh-authorization-policy.v1"\n'
                      'draft_approver_roles=["product"]\n'
                      'accepted_approver_roles=["product"]\n'
                      'remote_mutation_approver_roles=["product"]\n')
    authority = tmp_path / "ledger.md"
    fence = chr(96) * 3
    authority.write_text('# Receipt ledger\n' + fence + 'toml source-authority\n'
                         'contract_version="source-authority.v1"\nmode="repo-origin"\n'
                         'source_ref="docs/product/intents/example.md"\n'
                         f'source_revision="{revision}"\n'
                         'tracker_profile={id="github-default",version="1.0"}\n'
                         '[owned_fields]\n' + fence + '\n')
    issues, calls, comments, memberships = [], [], [], []
    if existing:
        issues.append({"number": 1, "node_id": "I_1", "title": "Authored",
                       "body": "Human notes", "updated_at": "r1",
                       "user": {"node_id": "U_human"},
                       "repository_url": "https://api.github.com/repos/fixture/repo"})

    lose_response = lost

    def runner(argv, **kwargs):
        nonlocal lose_response
        path = argv[argv.index("--method") + 2]
        method = argv[argv.index("--method") + 1]
        payload = json.loads(kwargs["input"]) if kwargs.get("input") else None
        calls.append((method, path, payload))
        if path == "user":
            response = {"node_id": "U_fixture"}
        elif path == "graphql":
            if payload["query"].startswith("mutation"):
                memberships.append({"id": "PVTI_1", "content": {"id": "I_1"}})
                response = {"data": {"addProjectV2ItemById": {"item": memberships[0]}}}
            else:
                response = {"data": {"node": {"id": "PVT_1", "items": {
                    "nodes": memberships,
                    "pageInfo": {"hasNextPage": False, "endCursor": None}}}}}
        elif method == "POST" and path.endswith("/comments"):
            comments.append({"id": 12, "body": payload["body"], "user": {"node_id": "U_fixture"},
                             "issue_url": "https://api.github.com/repos/fixture/repo/issues/1",
                           "repository_url": "https://api.github.com/repos/fixture/repo"})
            response = comments[0]
            if lose_response:
                lose_response = False
                raise subprocess.TimeoutExpired(argv, 30)
        elif "comments?" in path:
            response = [comments]
        elif method == "POST":
            assert payload and set(payload) == {"title", "body"}
            issues.append({"number": 1, "node_id": "I_1", **payload, "updated_at": "r1",
                           "user": {"node_id": "U_fixture"},
                           "repository_url": "https://api.github.com/repos/fixture/repo"})
            response = issues[0]
        elif "?" in path:
            response = [issues]
        else:
            response = issues[0]
        return subprocess.CompletedProcess(argv, 0, json.dumps(response).encode(), b"")

    base = ["--repository", str(tmp_path), "--source", source.relative_to(tmp_path).as_posix(),
            "--item", "intent:example"]
    if existing:
        base.extend(["--link", "1"])
    assert module.main(["preview", *base], runner=runner) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["action"] == ("update-content" if existing else "create")
    assert not (tmp_path / ".git/github-working-view.json").exists()
    now = datetime.now(UTC).isoformat()
    approval = {"confirmation_id": "fixture-create", "confirmed_at": now,
                "approver": {"identity": "fixture-owner", "role": "product",
                             "confirmed_at": now, "authorization_source": "current-human-session"},
                "binding": {"artifact_path": "ledger.md", "source_revision": revision,
                            "profile_id": "github-default", "profile_version": "1.0",
                            "destination": "gh://github.com/fixture/repo", "action": preview["action"],
                            "target": preview["target"], "payload_digest": preview["digest"]}}
    (tmp_path / "approval.json").write_text(json.dumps(approval))
    apply = ["apply", *base, "--authority", "ledger.md", "--confirmation", "approval.json",
             "--approved-digest", preview["digest"]]
    if stale:
        original_send = module.Github.send
        raced = False

        async def race(self, action, payload):
            nonlocal raced
            if action == "update-content" and not raced:
                issues[0]["updated_at"] = "r2"
                raced = True
            return await original_send(self, action, payload)

        monkeypatch.setattr(module.Github, "send", race)
        assert module.main(apply, runner=runner) == 2
        capsys.readouterr()
        assert comments == []
        assert 'status = "failed"' in authority.read_text()
        assert module.main(apply, runner=runner) == 2
        capsys.readouterr()
        assert module.main(["preview", *base], runner=runner) == 0
        preview = json.loads(capsys.readouterr().out)
        approval["binding"]["payload_digest"] = preview["digest"]
        (tmp_path / "approval.json").write_text(json.dumps(approval))
        apply[-1] = preview["digest"]
        assert module.main(apply, runner=runner) == 2
        capsys.readouterr()
        assert comments == []
        approval["confirmation_id"] = "fixture-after-stale"
        (tmp_path / "approval.json").write_text(json.dumps(approval))
    if lost:
        assert module.main(apply, runner=runner) == 2
        capsys.readouterr()
        assert len(comments) == 1
        assert 'status = "pending"' in authority.read_text()
    assert module.main(apply, runner=runner) == 0, capsys.readouterr().out
    assert json.loads(capsys.readouterr().out)["issue_id"] == "I_1"
    assert module.main(apply, runner=runner) == 0
    assert len([c for c in calls if c[0] == "POST"]) == 1
    expected_receipt = 'status = "pending"' if lost else 'status = "succeeded"'
    assert expected_receipt in authority.read_text()

    if existing:
        assert issues[0]["body"] == "Human notes"
    project_args = [*base, "--operation", "project", "--project-id", "PVT_1"]
    capsys.readouterr()
    assert module.main(["preview", *project_args], runner=runner) == 0
    membership = json.loads(capsys.readouterr().out)
    approval["confirmation_id"] = "fixture-membership"
    approval["binding"].update(action="project-membership", target="PVT_1",
                               payload_digest=membership["digest"])
    (tmp_path / "approval.json").write_text(json.dumps(approval))
    assert module.main(["apply", *project_args, "--authority", "ledger.md",
                        "--confirmation", "approval.json",
                        "--approved-digest", membership["digest"]], runner=runner) == 0
    capsys.readouterr()
    assert module.main(["apply", *project_args], runner=runner) == 0
    assert len(memberships) == 1 and len(issues) == 1
    capsys.readouterr()
    assert module.main(["report-evidence", *base], runner=runner) == 0
    evidence = json.loads(capsys.readouterr().out)
    assert evidence["items"]["github:fixture/repo#1"] == {
        "canonical_id": "intent:example", "issue_id": "I_1",
        "intent_backed": True, "disposition": "at-or-above",
    }
