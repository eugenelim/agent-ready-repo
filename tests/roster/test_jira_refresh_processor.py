"""Jira refresh processor contract tests."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROCESSOR = ROOT / "packs/atlassian/.apm/skills/jira-refresh/scripts/processor.py"
JIRA_ALIGN_PROCESSOR = (
    ROOT / "packs/atlassian/.apm/skills/jira-align-refresh/scripts/processor.py"
)
REFRESH = ROOT / "packs/core/.apm/skills/work-intake/scripts/refresh.py"


def _unreached_acquire(_locator: str, _revision: str) -> dict[str, object]:
    raise AssertionError("acquisition should not run in this test")


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def refresh():
    return _load(REFRESH, "jira_refresh_runtime")


@pytest.fixture()
def processor():
    return _load(PROCESSOR, "jira_refresh_processor")


def test_processors_share_path_keyed_runtime_without_hijacking_receipt_store(
    processor, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Installed Jira processors resolve one runtime module for their shared path."""

    jira_align = _load(JIRA_ALIGN_PROCESSOR, "jira_align_refresh_processor")
    skills = tmp_path / "skills"
    runtime_path = skills / "work-intake/scripts/refresh.py"
    runtime_path.parent.mkdir(parents=True)
    runtime_path.write_text(REFRESH.read_text(encoding="utf-8"), encoding="utf-8")
    jira_script = skills / "jira-refresh/scripts/processor.py"
    jira_align_script = skills / "jira-align-refresh/scripts/processor.py"
    jira_script.parent.mkdir(parents=True)
    jira_align_script.parent.mkdir(parents=True)
    jira_script.touch()
    jira_align_script.touch()
    monkeypatch.setattr(processor, "__file__", str(jira_script))
    monkeypatch.setattr(jira_align, "__file__", str(jira_align_script))
    monkeypatch.setattr(processor, "_REFRESH_RUNTIME", None)
    monkeypatch.setattr(jira_align, "_REFRESH_RUNTIME", None)

    jira_runtime = processor._load_refresh_runtime()
    jira_align_runtime = jira_align._load_refresh_runtime()
    jira_store = object.__new__(jira_runtime.RemoteReceiptStore)
    jira_align_store = object.__new__(jira_align_runtime.RemoteReceiptStore)

    assert jira_runtime is jira_align_runtime
    assert jira_runtime.is_remote_receipt_store(jira_store)
    assert jira_align_runtime.is_remote_receipt_store(jira_align_store)


def _policy(refresh):
    return refresh.RefreshAuthorizationPolicy(
        draft_approver_roles=("product-owner",),
        accepted_approver_roles=("product-owner",),
        remote_mutation_approver_roles=("product-owner",),
    )


def _approver(refresh):
    return refresh.ApproverEvidence(
        identity="approver@example.com",
        role="product-owner",
        confirmed_at="2026-08-17T12:00:00Z",
        authorization_source="current-human-session",
    )


def _confirmation(refresh, *, action: str, target: str, payload: object):
    binding = refresh.ConfirmationBinding(
        artifact_path="docs/specs/example/spec.md",
        source_revision="JIRA-1@7",
        profile_id="jira-default",
        profile_version="1.0",
        destination="https://tracker.example.test",
        action=action,
        target=target,
        payload_digest=refresh.canonical_payload_digest(payload),
    )
    return refresh.RemoteConfirmation.issue(
        confirmation_id=f"confirm-{action}",
        binding=binding,
        approver=_approver(refresh),
        confirmed_at=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )


def _safe_destination_resolver(host: str):
    assert host == "tracker.example.test"
    return ("93.184.216.34",)


def test_destination_comes_only_from_resolved_profile(processor, refresh, tmp_path: Path) -> None:
    profile = json.loads(
        (PROCESSOR.parents[1] / "references" / "refresh-profile.json").read_text(
            encoding="utf-8"
        )
    )
    profile["destination"]["host"] = "configured.example.test"
    profile_path = tmp_path / "resolved-profile.json"
    profile_path.write_text(json.dumps(profile), encoding="utf-8")

    assert processor.validate_destination(
        "https://configured.example.test",
        refresh_runtime=refresh,
        resolver=lambda host: ("93.184.216.34",),
        profile_path=profile_path,
    ).host == "configured.example.test"
    with pytest.raises(refresh.RefreshRefusal, match="destination_not_allowed"):
        processor.validate_destination(
            "https://tracker-supplied.example.test",
            refresh_runtime=refresh,
            resolver=lambda host: ("93.184.216.34",),
            profile_path=profile_path,
        )


def _receipt_store(refresh, tmp_path: Path):
    repo = tmp_path / "repo"
    artifact = repo / "docs/specs/example/spec.md"
    workspace = repo / ".work-intake.toml"
    artifact.parent.mkdir(parents=True)
    artifact.write_text(
        '''# Example

```toml source-authority
contract_version = "source-authority.v1"
mode = "tracker-origin"
source_ref = "jira://issue/PROJ-1"
source_revision = "JIRA-1@7"
tracker_profile = {id = "jira-default", version = "1.0"}

[owned_fields]
Outcome = "local"
```
''',
        encoding="utf-8",
    )
    workspace.write_text(
        '''[authorization.refresh]
contract_version = "refresh-authorization-policy.v1"
draft_approver_roles = ["product-owner"]
accepted_approver_roles = ["product-owner"]
remote_mutation_approver_roles = ["product-owner"]
''',
        encoding="utf-8",
    )
    return refresh.RemoteReceiptStore.open(
        repository_root=repo,
        artifact_path="docs/specs/example/spec.md",
        expected_artifact_digest=refresh.digest_bytes(artifact.read_bytes()),
        expected_policy_digest=refresh.digest_bytes(workspace.read_bytes()),
    )


class FakeJiraClient:
    def __init__(
        self,
        *,
        auth_mode: str = "creds",
        fail: bool = False,
        guarded: bool = True,
    ) -> None:
        self._auth_mode = auth_mode
        if guarded:
            self._intake_policy = SimpleNamespace(
                origin="https://tracker.example.test",
            )
        self.fail = fail
        self.calls: list[tuple[str, tuple[object, ...], dict[str, object]]] = []

    async def add_comment(self, *args: object, **kwargs: object) -> None:
        self.calls.append(("add_comment", args, kwargs))
        if self.fail:
            raise RuntimeError("transport failed")

    async def transition_issue(self, *args: object, **kwargs: object) -> None:
        self.calls.append(("transition_issue", args, kwargs))
        if self.fail:
            raise RuntimeError("transport failed")


def test_registers_exact_jira_profile_capabilities(processor, refresh) -> None:
    registry = refresh.RefreshProcessorRegistry()
    processor.register(registry, refresh, acquire=_unreached_acquire)
    registration = registry.resolve("jira-default", "1.0", "comment")
    assert registration.name == "jira-refresh"
    assert registration.revision_field == "updated"
    assert registration.field_mapping == (
        ("Outcome", "summary"),
        ("User stories", "description"),
    )
    with pytest.raises(refresh.RefreshRefusal, match="unsupported_capability"):
        registry.resolve("jira-default", "1.0", "pull-request-link")


def test_skill_metadata_declares_workspace_write_boundary() -> None:
    body = (PROCESSOR.parents[1] / "SKILL.md").read_text(encoding="utf-8")
    assert "- filesystem_write" in body


def test_common_lifecycle_matrix_reuses_shared_authority(processor, refresh) -> None:
    registry = refresh.RefreshProcessorRegistry()
    processor.register(registry, refresh, acquire=_unreached_acquire)
    authority = refresh.SourceAuthority(
        source_ref="JIRA-1",
        source_revision="JIRA-1@6",
        accepted_revision="JIRA-1@5",
        owned_fields={"Outcome": "source"},
        acceptance=refresh.Approval(
            identity="approver@example.com",
            role="product-owner",
            decided_at="2026-08-17T11:00:00Z",
            authorization_source="workspace.authorization.refresh",
        ),
    )
    for lifecycle in ("Draft", "Accepted", "Ready", "Approved"):
        result = refresh.evaluate_refresh(
            comparison=refresh.RefreshComparison(
                artifact_path="docs/specs/example/spec.md",
                artifact_kind="spec",
                lifecycle=lifecycle,
                authority_mode="tracker-origin",
                current_revision="JIRA-1@6",
                compared_revision="JIRA-1@7",
                profile_id="jira-default",
                profile_version="1.0",
                changed_fields=(refresh.ChangedField("Outcome", "old", "new"),),
            ),
            authority=authority,
            policy=_policy(refresh),
            approver=_approver(refresh),
            decisions={"Outcome": "accept-source"},
            now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
        )
        assert result.comparison_status == "completed"

    for lifecycle in ("Implementing", "Executing"):
        result = refresh.evaluate_refresh(
            comparison=refresh.RefreshComparison(
                artifact_path="docs/specs/example/spec.md",
                artifact_kind="spec",
                lifecycle=lifecycle,
                authority_mode="tracker-origin",
                current_revision="JIRA-1@6",
                compared_revision="JIRA-1@7",
                profile_id="jira-default",
                profile_version="1.0",
            ),
            authority=authority,
            policy=_policy(refresh),
            approver=_approver(refresh),
            decisions={},
        )
        assert result.local_mutation == "refused"


def test_jira_sso_write_is_zero_wire(processor, refresh) -> None:
    client = FakeJiraClient(auth_mode="sso-cookie")
    payload = {"issue_key": "PROJ-1", "body": "Linked local trace."}
    result = asyncio.run(
        processor.write_back(
            client=client,
            action="comment",
            target="PROJ-1",
            payload={"body": "Linked local trace."},
            confirmation=_confirmation(
                refresh, action="comment", target="PROJ-1", payload=payload
            ),
            policy=_policy(refresh),
            receipt_store=object(),
            artifact_path="docs/specs/example/spec.md",
            source_revision="JIRA-1@7",
            destination="https://tracker.example.test",
            refresh_runtime=refresh,
            destination_resolver=_safe_destination_resolver,
            now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
        )
    )
    assert result.code == "sso_cookie_write_refused"
    assert client.calls == []


@pytest.mark.parametrize(
    ("action", "payload", "method"),
    [
        ("comment", {"body": "Reviewed trace."}, "add_comment"),
        ("display-status", {"transition": "In Progress"}, "transition_issue"),
        ("closure", {"transition": "Done"}, "transition_issue"),
    ],
)
def test_token_write_uses_exact_allowlisted_payload(
    processor,
    refresh,
    action: str,
    payload: dict[str, str],
    method: str,
    tmp_path: Path,
) -> None:
    target = "PROJ-1"
    expected_payload = (
        {"issue_key": target, "body": payload["body"]}
        if action == "comment"
        else {"issue_key": target, "transition": payload["transition"]}
    )
    client = FakeJiraClient()
    store = _receipt_store(refresh, tmp_path)
    result = asyncio.run(
        processor.write_back(
            client=client,
            action=action,
            target=target,
            payload=payload,
            confirmation=_confirmation(
                refresh, action=action, target=target, payload=expected_payload
            ),
            policy=_policy(refresh),
            receipt_store=store,
            artifact_path="docs/specs/example/spec.md",
            source_revision="JIRA-1@7",
            destination="https://tracker.example.test",
            refresh_runtime=refresh,
            destination_resolver=_safe_destination_resolver,
            now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
        )
    )
    assert result.code == "succeeded"
    assert result.payload_digest == refresh.canonical_payload_digest(expected_payload)
    assert result.receipt.identity == "approver@example.com"
    assert result.receipt.confirmed_at == "2026-08-17T12:00:00Z"
    assert client.calls[0][0] == method
    assert len(client.calls) == 1
    durable = refresh.parse_source_authority(
        (store.repository_root / store.artifact_path).read_text()
    ).remote_actions
    assert durable[0]["status"] == "succeeded"
    assert durable[0]["confirmation_id"] == result.receipt.confirmation_id
    assert durable[0]["profile_version"] == "1.0"


def test_successful_jira_write_reports_terminal_receipt_update_failure(
    processor, refresh, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = FakeJiraClient()
    store = _receipt_store(refresh, tmp_path)
    payload = {"body": "Reviewed trace."}
    expected_payload = {"issue_key": "PROJ-1", **payload}
    original_record = refresh.RemoteReceiptStore.record

    def fail_terminal_record(self: object, receipt: object) -> None:
        if getattr(receipt, "status", None) == "succeeded":
            raise OSError("concurrent artifact update")
        original_record(self, receipt)

    monkeypatch.setattr(refresh.RemoteReceiptStore, "record", fail_terminal_record)
    result = asyncio.run(
        processor.write_back(
            client=client,
            action="comment",
            target="PROJ-1",
            payload=payload,
            confirmation=_confirmation(
                refresh,
                action="comment",
                target="PROJ-1",
                payload=expected_payload,
            ),
            policy=_policy(refresh),
            receipt_store=store,
            artifact_path="docs/specs/example/spec.md",
            source_revision="JIRA-1@7",
            destination="https://tracker.example.test",
            refresh_runtime=refresh,
            destination_resolver=_safe_destination_resolver,
            now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
        )
    )

    assert result.code == "receipt_update_failed"
    assert len(client.calls) == 1
    assert result.receipt.status == "pending"
    durable = refresh.parse_source_authority(
        (store.repository_root / store.artifact_path).read_text()
    ).remote_actions
    assert durable[-1]["status"] == "pending"


def test_durable_receipt_store_preserves_confirmed_comment_payload(
    processor, refresh, tmp_path: Path
) -> None:
    target = "PROJ-1"
    original_payload = {"body": "Reviewed trace."}
    confirmed_payload = {
        "issue_key": target,
        "body": original_payload["body"],
    }
    client = FakeJiraClient()

    store = _receipt_store(refresh, tmp_path)
    result = asyncio.run(
        processor.write_back(
            client=client,
            action="comment",
            target=target,
            payload=original_payload,
            confirmation=_confirmation(
                refresh,
                action="comment",
                target=target,
                payload=confirmed_payload,
            ),
            policy=_policy(refresh),
            receipt_store=store,
            artifact_path="docs/specs/example/spec.md",
            source_revision="JIRA-1@7",
            destination="https://tracker.example.test",
            refresh_runtime=refresh,
            destination_resolver=_safe_destination_resolver,
            now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
        )
    )

    assert result.code == "succeeded"
    assert len(client.calls) == 1
    method, args, kwargs = client.calls[0]
    receipt = kwargs["guarded_write"]
    assert (method, args) == ("add_comment", (target, "Reviewed trace."))
    assert receipt.status == "pending"
    assert (receipt.action, receipt.target) == ("comment", target)


def test_subclassed_receipt_store_is_refused_before_adapter_call(
    processor, refresh, tmp_path: Path
) -> None:
    class UnsafeStore(refresh.RemoteReceiptStore):
        pass

    client = FakeJiraClient()
    store = _receipt_store(refresh, tmp_path)
    unsafe = UnsafeStore(
        store.repository_root,
        store.artifact_path,
        store.artifact_digest,
        store.policy_digest,
    )
    result = asyncio.run(
        processor.write_back(
            client=client,
            action="comment",
            target="PROJ-1",
            payload={"body": "Reviewed trace."},
            confirmation=_confirmation(
                refresh,
                action="comment",
                target="PROJ-1",
                payload={"issue_key": "PROJ-1", "body": "Reviewed trace."},
            ),
            policy=_policy(refresh),
            receipt_store=unsafe,
            artifact_path="docs/specs/example/spec.md",
            source_revision="JIRA-1@7",
            destination="https://tracker.example.test",
            refresh_runtime=refresh,
            destination_resolver=_safe_destination_resolver,
            now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
        )
    )
    assert result.code == "receipt_store_required"
    assert client.calls == []


def test_reused_or_unauthorized_confirmation_records_zero_requests(
    processor, refresh, tmp_path: Path
) -> None:
    client = FakeJiraClient()
    payload = {"issue_key": "PROJ-1", "body": "Reviewed trace."}
    confirmation = _confirmation(
        refresh, action="comment", target="PROJ-1", payload=payload
    )
    store = _receipt_store(refresh, tmp_path)
    receipt = refresh.consume_remote_confirmation(
        confirmation=confirmation,
        expected_binding=confirmation.binding,
        policy=_policy(refresh),
        receipt_store=store,
        used_confirmation_ids=set(),
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    )
    store.record(receipt)
    result = asyncio.run(
        processor.write_back(
            client=client,
            action="comment",
            target="PROJ-1",
            payload={"body": "Reviewed trace."},
            confirmation=confirmation,
            policy=_policy(refresh),
            receipt_store=store,
            artifact_path="docs/specs/example/spec.md",
            source_revision="JIRA-1@7",
            destination="https://tracker.example.test",
            refresh_runtime=refresh,
            destination_resolver=_safe_destination_resolver,
            now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
        )
    )
    assert result.code == "confirmation_reused"
    assert client.calls == []


def test_unknown_auth_mode_is_refused_before_receipt_or_transport(processor, refresh) -> None:
    client = SimpleNamespace(_auth_mode="unexpected")

    result = asyncio.run(
        processor.write_back(
            client=client,
            action="comment",
            target="PROJ-1",
            payload={"body": "Reviewed trace."},
            confirmation=object(),
            policy=_policy(refresh),
            receipt_store=object(),
            artifact_path="docs/specs/example/spec.md",
            source_revision="JIRA-1@7",
            destination="https://tracker.example.test",
            refresh_runtime=refresh,
        )
    )

    assert result.code == "unsupported_auth_mode"


def test_token_write_requires_matching_guarded_client_policy(processor, refresh) -> None:
    client = FakeJiraClient(guarded=False)
    result = asyncio.run(
        processor.write_back(
            client=client,
            action="comment",
            target="PROJ-1",
            payload={"body": "Reviewed trace."},
            confirmation=object(),
            policy=_policy(refresh),
            receipt_store=object(),
            artifact_path="docs/specs/example/spec.md",
            source_revision="JIRA-1@7",
            destination="https://tracker.example.test",
            refresh_runtime=refresh,
            destination_resolver=_safe_destination_resolver,
        )
    )
    assert result.code == "guarded_write_client_required"
    assert client.calls == []


def test_unsupported_fields_and_remote_failure_are_fail_closed(
    processor, refresh, tmp_path: Path
) -> None:
    refused = asyncio.run(
        processor.write_back(
            client=FakeJiraClient(),
            action="pull-request-link",
            target="PROJ-1",
            payload={"url": "https://example.test/pr/1"},
            confirmation=object(),
            policy=_policy(refresh),
            receipt_store=object(),
            artifact_path="docs/specs/example/spec.md",
            source_revision="JIRA-1@7",
            destination="https://tracker.example.test",
            refresh_runtime=refresh,
        )
    )
    assert refused.code == "unsupported_capability"
    assert refused.payload_digest is None

    client = FakeJiraClient(fail=True)
    store = _receipt_store(refresh, tmp_path)
    payload = {"issue_key": "PROJ-1", "body": "Reviewed trace."}
    failed = asyncio.run(
        processor.write_back(
            client=client,
            action="comment",
            target="PROJ-1",
            payload={"body": "Reviewed trace."},
            confirmation=_confirmation(
                refresh, action="comment", target="PROJ-1", payload=payload
            ),
            policy=_policy(refresh),
            receipt_store=store,
            artifact_path="docs/specs/example/spec.md",
            source_revision="JIRA-1@7",
            destination="https://tracker.example.test",
            refresh_runtime=refresh,
            destination_resolver=_safe_destination_resolver,
            now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
        )
    )
    assert failed.code == "remote_action_failed"
    assert failed.receipt.status == "failed"
    assert len(client.calls) == 1
    durable = refresh.parse_source_authority(
        (store.repository_root / store.artifact_path).read_text()
    ).remote_actions
    assert durable[0]["status"] == "failed"


def test_destination_guard_runs_before_request(processor, refresh) -> None:
    def public_resolver(host: str):
        assert host == "tracker.example.test"
        return ("93.184.216.34",)

    pinned = processor.validate_destination(
        "https://tracker.example.test",
        refresh_runtime=refresh,
        resolver=public_resolver,
    )
    assert pinned.host == "tracker.example.test"
    with pytest.raises(refresh.RefreshRefusal, match="destination_not_allowed"):
        processor.validate_destination(
            "https://attacker.example.test",
            refresh_runtime=refresh,
            resolver=lambda _host: ("93.184.216.34",),
        )
    with pytest.raises(refresh.RefreshRefusal, match="destination_forbidden"):
        processor.validate_destination(
            "https://tracker.example.test",
            refresh_runtime=refresh,
            resolver=lambda _host: ("127.0.0.1",),
        )


def test_skill_metadata_is_least_privilege() -> None:
    body = (ROOT / "packs/atlassian/.apm/skills/jira-refresh/SKILL.md").read_text(
        encoding="utf-8"
    )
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
    assert "auth: sso-cookie" in body
    assert "auth-fallback: creds" in body
    assert "namespace: jira" in body


def test_refresh_profile_matches_production_registration(processor, refresh) -> None:
    profile = json.loads(
        (
            ROOT
            / "packs/atlassian/.apm/skills/jira-refresh/references/refresh-profile.json"
        ).read_text(encoding="utf-8")
    )
    registry = refresh.RefreshProcessorRegistry()
    processor.register(registry, refresh, acquire=_unreached_acquire)
    registration = registry.resolve(profile["id"], profile["version"], "acquire")
    assert profile["revision_field"] == registration.revision_field
    assert tuple(profile["field_mapping"].items()) == registration.field_mapping
    assert frozenset(profile["capabilities"]) == registration.capabilities
    assert profile["destination"]["redirects"] is False
    assert profile["destination"]["dns_policy"] == "pinned-address"


# STUB: AC19
def test_jira_profile_is_in_the_integrated_routing_matrix() -> None:
    matrix = json.loads(
        (ROOT / "packs/core/.apm/skills/work-intake/evals/files/routing/matrix.json").read_text(
            encoding="utf-8"
        )
    )
    assert any(case.get("profile_id") == "jira-default" for case in matrix["cases"])


@pytest.mark.parametrize("lost_response", [False, True])
def test_delivery_comment_replay_preserves_the_original_effect(
    processor, refresh, tmp_path: Path, lost_response: bool
) -> None:
    """A repeated milestone cannot POST again after success or uncertain readback."""

    class MilestoneClient(FakeJiraClient):
        async def add_verified_comment(self, *args: object, **kwargs: object) -> None:
            """Model either verified readback or a reply lost after posting."""
            self.calls.append(("add_verified_comment", args, kwargs))
            if lost_response:
                raise RuntimeError("readback unavailable")

    store = _receipt_store(refresh, tmp_path)
    target = "PROJ-1"
    payload = {"issue_key": target, "body": "Review ready."}
    client = MilestoneClient()
    args = {
        "client": client, "action": "comment", "target": target, "payload": payload,
        "verify_comment": True,
        "confirmation": _confirmation(refresh, action="comment", target=target, payload=payload),
        "policy": _policy(refresh), "receipt_store": store,
        "artifact_path": store.artifact_path, "source_revision": "JIRA-1@7",
        "destination": "https://tracker.example.test", "refresh_runtime": refresh,
        "destination_resolver": _safe_destination_resolver,
        "now": datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    }
    first = asyncio.run(processor.write_back(**args))
    assert first.code == ("remote_effect_unknown" if lost_response else "succeeded")
    assert first.receipt.status == ("pending" if lost_response else "succeeded")
    args["receipt_store"] = refresh.RemoteReceiptStore.open(
        repository_root=store.repository_root, artifact_path=store.artifact_path,
        expected_artifact_digest=store.artifact_digest, expected_policy_digest=store.policy_digest,
    )
    assert asyncio.run(processor.write_back(**args)).code == "confirmation_reused"
    assert len(client.calls) == 1

    # A later source refresh and fresh confirmation must still see the original milestone.
    artifact = store.repository_root / store.artifact_path
    artifact.write_text(artifact.read_text().replace('source_revision = "JIRA-1@7"',
                                                      'source_revision = "JIRA-1@8"'))
    args["receipt_store"] = refresh.RemoteReceiptStore.open(
        repository_root=store.repository_root, artifact_path=store.artifact_path,
        expected_artifact_digest=refresh.digest_bytes(artifact.read_bytes()),
        expected_policy_digest=store.policy_digest,
    )
    confirmation = args["confirmation"]
    args["source_revision"] = "JIRA-1@8"
    args["confirmation"] = replace(
        confirmation, confirmation_id="confirm-again",
        binding=replace(confirmation.binding, source_revision="JIRA-1@8"),
    )
    result = asyncio.run(processor.write_back(**args))
    assert result.code == ("remote_effect_unknown" if lost_response else "milestone_already_recorded")
    assert len(client.calls) == 1


@pytest.mark.parametrize(("original", "replacement"), [
    ("jira://issue/PROJ-1", "jira://issue/PROJ-2"),
    ('id = "jira-default"', 'id = "other-profile"'),
    ('source_revision = "JIRA-1@7"', 'source_revision = "JIRA-1@8"'),
])
def test_delivery_mirror_requires_the_exact_durable_jira_source(
    processor, refresh, tmp_path: Path, original: str, replacement: str
) -> None:
    """A valid confirmation for a different issue, profile or revision sends nothing."""

    store = _receipt_store(refresh, tmp_path)
    artifact = store.repository_root / store.artifact_path
    artifact.write_text(artifact.read_text().replace(original, replacement))
    store = refresh.RemoteReceiptStore.open(
        repository_root=store.repository_root, artifact_path=store.artifact_path,
        expected_artifact_digest=refresh.digest_bytes(artifact.read_bytes()),
        expected_policy_digest=store.policy_digest,
    )
    client = FakeJiraClient()
    target = "PROJ-1"
    payload = {"issue_key": target, "body": "Review ready."}
    result = asyncio.run(processor.write_back(
        client=client, action="comment", target=target, payload=payload, verify_comment=True,
        confirmation=_confirmation(refresh, action="comment", target=target, payload=payload),
        policy=_policy(refresh), receipt_store=store, artifact_path=store.artifact_path,
        source_revision="JIRA-1@7", destination="https://tracker.example.test",
        refresh_runtime=refresh, destination_resolver=_safe_destination_resolver,
        now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
    ))
    assert result.code == "milestone_source_mismatch"
    assert store.confirmation_ids() == set()
    assert not client.calls


def test_ticket_to_session_delivery_contract(
    processor, refresh, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """Drive a verified edit, interrupted host launch, milestone and dependent release."""
    import os
    import subprocess
    from types import ModuleType
    from uuid import uuid4

    import httpx

    if os.name != "posix":
        pytest.skip("foreground launch requires POSIX claim storage")

    skills = PROCESSOR.parents[2]
    scripts = skills / "jira/scripts"
    package = ModuleType("roster_delivery_jira")
    package.__path__ = [str(scripts)]
    monkeypatch.setitem(sys.modules, package.__name__, package)
    jira = _load(scripts / "jira.py", f"{package.__name__}.jira")
    client_module = sys.modules[f"{package.__name__}._client"]
    launch = _load(skills / "jira-delivery/scripts/launch.py", "roster_delivery_launch")
    release = _load(skills / "jira-delivery/scripts/frontier.py", "roster_delivery_frontier")
    store = _receipt_store(refresh, tmp_path)
    repo = store.repository_root
    subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=10)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    origin = "https://tracker.example.test"
    target = "PROJ-1"
    fields = {"summary": "Original title", "description": "Keep the human notes."}
    comments: dict[str, str] = {}
    methods = []

    def route(request: httpx.Request) -> httpx.Response:
        """Model one ticket and its comments without network access."""
        assert request.url.host == "tracker.example.test"
        path = request.url.path
        methods.append(request.method)
        if path == "/rest/api/2/issue/PROJ-1":
            if request.method == "PUT":
                fields.update(json.loads(request.content)["fields"])
                return httpx.Response(204)
            assert request.method == "GET"
            return httpx.Response(200, json={"id": "101", "key": target, "fields": fields})
        if path.endswith("/comment") and request.method == "POST":
            identifier = str(len(comments) + 1)
            comments[identifier] = json.loads(request.content)["body"]
            return httpx.Response(201, json={"id": identifier})
        assert path.endswith("/comment/1") and request.method == "GET"
        return httpx.Response(200, json={"id": "1", "body": comments["1"]})

    credentials = client_module.Credentials(base_url=origin, token="fixture", flavor="server", email=None)
    http_client = httpx.AsyncClient
    transport = httpx.MockTransport(route)
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: http_client(**(kw | {"transport": transport}))
    )
    monkeypatch.setattr(jira, "_select_auth_path", lambda: ("token", None))
    monkeypatch.setattr(jira, "load_credentials", lambda: credentials)
    assert (
        jira.main([
            "plan-update",
            target,
            "--field",
            "summary=Ready for review",
            "--disposition",
            "summary=replace",
        ])
        == 0
    )
    preview = capsys.readouterr().out
    plan = re.search(r"^plan_file: (.+)$", preview, re.M)
    digest = re.search(r"^digest: ([0-9a-f]{64})$", preview, re.M)
    assert plan and digest
    assert (
        jira.main(["update-issue", target, "--plan", plan[1], "--approved-digest", digest[1]]) == 0
    )
    assert methods == ["GET", "GET", "PUT", "GET"]
    assert fields == {"summary": "Ready for review", "description": "Keep the human notes."}

    request_id = str(uuid4())
    binding = {
        "request": request_id,
        "site": "tracker.example.test",
        "issue_id": "101",
        "revision": "JIRA-1@7",
        "host": "fixture-host",
        "repository": repo,
        "workspace": repo,
        "admitted": True,
        "writer_available": True,
    }
    assert launch.prepare(**(binding | {"admitted": False}))["action"] == "manual"
    assert launch.prepare(**binding)["action"] == "dispatch"
    # The host starts the worker, but the reply is lost before a local acknowledgment.
    sessions = {request_id: "session-1"}
    assert launch.prepare(**binding)["action"] == "lookup"
    session = sessions[request_id]
    assert launch.observe("acknowledge", request_id, repo, session)["action"] == "acknowledged"
    assert launch.prepare(**binding)["session"] == session

    policy = client_module.IntakeRequestPolicy.from_profile(
        skills / "jira-brief-intake/references/intake-profile.json",
        origin,
        resolver=lambda *_a, **_kw: [(None, None, None, None, ("93.184.216.34", 443))],
    )
    payload = {"issue_key": target, "body": f"{session} is ready for review."}

    async def mirror() -> object:
        """Call the actual destination-bound Jira client through the receipt processor."""
        async with jira.JiraClient(credentials, intake_policy=policy) as client:
            return await processor.write_back(
                client=client,
                action="comment",
                target=target,
                payload=payload,
                verify_comment=True,
                receipt_store=store,
                artifact_path=store.artifact_path,
                confirmation=_confirmation(
                    refresh, action="comment", target=target, payload=payload
                ),
                policy=_policy(refresh),
                source_revision=binding["revision"],
                destination=origin,
                refresh_runtime=refresh,
                destination_resolver=_safe_destination_resolver,
                now=datetime(2026, 8, 17, 12, 0, tzinfo=UTC),
            )

    assert asyncio.run(mirror()).code == "succeeded"
    assert asyncio.run(mirror()).code == "confirmation_reused"
    assert list(comments.values()) == [payload["body"]]
    assert methods[-2:] == ["POST", "GET"]
    assert launch.observe("finish", request_id, repo, session)["action"] == "finished"
    foundation = {
        "id": "101",
        "revision": "commit-1",
        "owner": None,
        "hold": False,
        "accepted_revision": None,
        "proof": None,
        "depends_on": [],
    }
    dependent = foundation | {"id": "102", "depends_on": ["101"]}
    independent = foundation | {"id": "103"}
    assert [r["state"] for r in release.frontier([foundation, dependent, independent])] == [
        "ready",
        "blocked",
        "ready",
    ]
    foundation.update(accepted_revision="commit-1", proof="review-1")
    assert release.frontier([foundation, dependent])[1]["state"] == "ready"
    assert release.frontier([foundation | {"hold": True}, dependent])[1]["state"] == "blocked"


def test_foreground_delivery_without_posix_locking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """An unsupported host receives a manual handoff instead of a dispatch permit."""
    script = PROCESSOR.parents[2] / "jira-delivery/scripts/launch.py"
    launch = _load(script, "roster_delivery_nonposix_launch")
    monkeypatch.setattr(launch, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(launch, "_worktree", lambda _root: (tmp_path, tmp_path))
    rc = launch.main([
        "prepare", "--request", "a97ba869-3962-42d4-b414-6e6324c58b82",
        "--site", "tracker.example.test", "--issue-id", "101", "--revision", "r1",
        "--host", "fixture-host", "--repository", str(tmp_path), "--workspace", str(tmp_path),
        "--admitted", "--writer-available",
    ])
    out = capsys.readouterr()
    assert rc == 1 and not out.out
    refusal = json.loads(out.err)
    assert refusal["action"] == "refused" and "manual handoff" in refusal["reason"]


def test_cluster_delivery_benchmark(
    processor, refresh, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Time four assigned issues and a worker milestone using a deterministic Jira transport."""
    import os
    import subprocess
    from datetime import timedelta
    from types import ModuleType

    import httpx

    if os.name != "posix":
        pytest.skip("cluster claim storage requires POSIX")
    fixture = json.loads(
        (ROOT / "docs/specs/jira-ticket-session-delivery/notes/cluster-benchmark.json").read_text()
    )
    plan = fixture["plan"]
    delays = fixture["milliseconds"]
    handoffs = fixture["completed_handoffs"]
    research = handoffs[plan["research"]]
    design = handoffs[plan["design"]]
    assert research["kind"] == "desk-research" and research["finding"]
    assert design["kind"] == "architect-design" and design["decision"]
    handoff = max(datetime.fromisoformat(item["completed_at"]) for item in (research, design))
    assert handoff == datetime.fromisoformat(plan["handoff_at"])
    elapsed = delays["prepare_and_authorize"]
    issues = {}
    comments = {}
    verified_at = []
    comment_verified_at = []
    skills = PROCESSOR.parents[2]
    scripts = skills / "jira/scripts"
    package = ModuleType("roster_cluster_jira")
    package.__path__ = [str(scripts)]
    monkeypatch.setitem(sys.modules, package.__name__, package)
    jira = _load(scripts / "jira.py", f"{package.__name__}.jira")
    clients = sys.modules[f"{package.__name__}._client"]
    publish = _load(skills / "jira-delivery/scripts/publish.py", "roster_cluster_publish")
    cluster = _load(skills / "jira-delivery/scripts/cluster.py", "roster_cluster_workflow")
    launch = _load(skills / "jira-delivery/scripts/launch.py", "roster_cluster_launch")
    store = _receipt_store(refresh, tmp_path)
    repo = store.repository_root
    subprocess.run(["git", "init", "-q", str(repo)], check=True, timeout=10)

    def now() -> datetime:
        """Read the synthetic event clock without waiting or sampling wall time."""
        return handoff + timedelta(milliseconds=elapsed)

    def transport(request: httpx.Request) -> httpx.Response:
        """Model account, issue and comment endpoints; fail on every other request."""
        nonlocal elapsed
        assert request.url.host == "tracker.example.test"
        resource = request.url.path.removeprefix("/rest/api/3/")
        if resource == "myself" and request.method == "GET":
            elapsed += delays["get_actor"]
            return httpx.Response(200, json={"accountId": plan["actor"]})
        if resource == "issue" and request.method == "POST":
            elapsed += delays["create_issue"]
            number = len(issues) + 1
            key = f"PROJ-{number}"
            fields = json.loads(request.content)["fields"]
            issue = {"id": str(1000 + number), "key": key, "fields": fields}
            issues[key] = issue
            return httpx.Response(201, json={"id": issue["id"], "key": key})
        parts = resource.split("/")
        assert parts[0] == "issue" and parts[1] in issues
        key = parts[1]
        if len(parts) == 2 and request.method == "GET":
            elapsed += delays["get_issue"]
            verified_at.append(elapsed)
            return httpx.Response(200, json=issues[key])
        if parts[2:] == ["comment"] and request.method == "POST":
            elapsed += delays["post_comment"]
            comment = {"id": "1", "body": json.loads(request.content)["body"]}
            assert key not in comments
            comments[key] = comment
            return httpx.Response(201, json=comment)
        assert parts[2:] == ["comment", "1"] and request.method == "GET"
        elapsed += delays["get_comment"]
        comment_verified_at.append(elapsed)
        return httpx.Response(200, json=comments[key])

    mock = httpx.MockTransport(transport)
    async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: async_client(**(kw | {"transport": mock})))
    credentials = clients.Credentials(
        base_url=plan["site"], email="service@example.test", token="fixture", flavor="cloud"
    )
    digest = cluster.process("preview", plan)["digest"]
    emitted = []
    writer = SimpleNamespace(emit_single=emitted.append)

    async def create_backlog() -> None:
        """Run the same create/assignee/readback flow that the installed CLI invokes."""
        async with jira.JiraClient(credentials) as client:
            for ticket in plan["tickets"]:
                args = SimpleNamespace(
                    repository=repo, approved_digest=digest, item=ticket["id"], reconcile_key=None
                )
                assert await publish.run_cluster_ticket(
                    client, args, writer, plan=plan, clock=now
                ) == jira.EXIT_OK

    asyncio.run(create_backlog())
    assert len(verified_at) == len(issues) == 4
    assert [receipt["key"] for receipt in emitted] == list(issues)
    assert all(receipt["action"] == "verified" for receipt in emitted)
    owners = {key: issue["fields"]["assignee"]["accountId"] for key, issue in issues.items()}
    assert list(owners.values()) == ["fixture-owner-a"] * 2 + ["fixture-owner-b"] * 2
    status = cluster.process("status", plan, repository=repo, now=now())
    assert status["first_verified_ms"] == verified_at[0] == 2560
    assert status["fully_assigned_ms"] == verified_at[-1] == 4840

    # The first created issue is the authority-bound source of the synthetic session.
    target = "PROJ-1"
    request_id = "67fa9037-ac63-4479-902a-e63983222537"
    session = "fixture-session-1"
    permit = launch.prepare(
        request=request_id, site="tracker.example.test", issue_id=issues[target]["id"],
        revision="JIRA-1@7", host="fixture-host", repository=repo, workspace=repo,
        admitted=True, writer_available=True,
    )
    assert permit["action"] == "dispatch"
    assert launch.observe("acknowledge", request_id, repo, session)["action"] == "acknowledged"
    elapsed += delays["worker_until_milestone"]
    event_at = elapsed
    elapsed += delays["deliver_session_event"]
    payload = {"issue_key": target, "body": f"{session} completed the catalogue import."}
    intake = clients.IntakeRequestPolicy.from_profile(
        skills / "jira-brief-intake/references/intake-profile.json", plan["site"],
        resolver=lambda *_a, **_kw: [(None, None, None, None, ("93.184.216.34", 443))],
    )

    async def post_progress() -> object:
        """Send one authorized observed milestone and read back its returned identity and body."""
        async with jira.JiraClient(credentials, intake_policy=intake) as client:
            return await processor.write_back(
                client=client, action="comment", target=target, payload=payload, verify_comment=True,
                receipt_store=store, artifact_path=store.artifact_path, policy=_policy(refresh),
                confirmation=_confirmation(refresh, action="comment", target=target, payload=payload),
                source_revision="JIRA-1@7", destination=plan["site"], refresh_runtime=refresh,
                destination_resolver=_safe_destination_resolver, now=now(),
            )

    assert asyncio.run(post_progress()).code == "succeeded"
    assert comment_verified_at == [event_at + 680]
    assert set(comments) == {target}
    assert {key: issue["fields"]["assignee"]["accountId"] for key, issue in issues.items()} == owners


@pytest.mark.parametrize("mode", ["tracker-origin", "repo-origin"])
def test_bounded_create_requires_capability_and_consumes_one_grant(refresh, tmp_path, mode):
    """Both origins authorize the exact displayed create once, with a durable receipt."""
    store = _receipt_store(refresh, tmp_path)
    if mode == "repo-origin":
        path = store.repository_root / store.artifact_path
        ledger = path.read_text().replace('mode = "tracker-origin"', 'mode = "repo-origin"')
        ledger = ledger.replace('Outcome = "local"', "")
        path.write_text(ledger)
        with pytest.raises(refresh.RefreshRefusal):
            refresh.parse_source_authority(ledger)
        store = refresh.RemoteReceiptStore.open(
            repository_root=store.repository_root, artifact_path=store.artifact_path,
            expected_artifact_digest=refresh.digest_bytes(path.read_bytes()),
            expected_policy_digest=store.policy_digest,
        )
    seen = []

    async def create(target, payload, pending):
        assert pending.status == "pending"
        assert pending.confirmation_id in store.confirmation_ids()
        seen.append((target, payload))
        return {"id": "10001"}

    payload = {"fields": {"summary": "Publish the approved outcome"}}
    confirmation = _confirmation(refresh, action="create", target="PROJ", payload=payload)
    binding = confirmation.binding
    registry = refresh.RefreshProcessorRegistry()
    registration = refresh.ProcessorRegistration("test", "jira-default", "1.0", frozenset())
    registry.register(registration)
    with pytest.raises(refresh.RefreshRefusal, match="unsupported_capability"):
        refresh.preview_remote_create(registry, binding, payload)
    registry = refresh.RefreshProcessorRegistry()
    registry.register(replace(registration, capabilities=frozenset({"create"}), create=create))
    for unsafe in (
        {"description": "Cookie: session=fixture"},
        {"description": "Set-Cookie: session=fixture; Secure"},
        {"description": "-----BEGIN PRIVATE KEY-----"},
        {"nested": [{"client_secret": "fixture"}]},
    ):
        unsafe_binding = replace(binding, payload_digest=refresh.canonical_payload_digest(unsafe))
        with pytest.raises(refresh.RefreshRefusal, match="invalid_remote_payload"):
            refresh.preview_remote_create(registry, unsafe_binding, unsafe)
    assert refresh.preview_remote_create(registry, binding, payload) == payload
    with pytest.raises(refresh.RefreshRefusal, match="confirmation_binding_mismatch"):
        refresh.preview_remote_create(registry, binding, {"fields": {}})
    with pytest.raises(refresh.RefreshRefusal, match="unsupported_capability"):
        refresh.consume_remote_confirmation(
            confirmation=confirmation, expected_binding=binding, policy=_policy(refresh),
            receipt_store=store, used_confirmation_ids=set(), now=confirmation.confirmed_at,
        )

    def dispatch():
        return asyncio.run(refresh.dispatch_remote_create(
            registry, binding, payload, confirmation, _policy(refresh), store,
            confirmation.confirmed_at,
        ))

    assert dispatch() == {"id": "10001"}
    with pytest.raises(refresh.RefreshRefusal, match="confirmation_reused"):
        dispatch()
    assert seen == [("PROJ", payload)]


def test_create_unknown_effect_retains_reservation(refresh, tmp_path):
    """A fresh approval cannot repeat a dispatch whose reply was lost."""
    store = _receipt_store(refresh, tmp_path)
    calls = []

    async def lose_reply(target, payload, receipt):
        calls.append(target)
        raise TimeoutError("synthetic transport timeout")

    registry = refresh.RefreshProcessorRegistry()
    registry.register(refresh.ProcessorRegistration(
        "test", "jira-default", "1.0", frozenset({"create"}), create=lose_reply,
    ))
    payload = {"fields": {"summary": "Verify receipt recovery"}}
    approval = _confirmation(refresh, action="create", target="PROJ", payload=payload)

    def dispatch(grant, now):
        return asyncio.run(refresh.dispatch_remote_create(
            registry, grant.binding, payload, grant, _policy(refresh), store, now,
        ))

    with pytest.raises(refresh.RefreshRefusal, match="confirmation_stale"):
        dispatch(approval, approval.confirmed_at + timedelta(minutes=6))
    assert calls == []
    with pytest.raises(refresh.RefreshRefusal, match="remote_effect_unknown"):
        dispatch(approval, approval.confirmed_at)
    assert approval.confirmation_id in store.confirmation_ids()
    second = replace(approval, confirmation_id="second-create")
    with pytest.raises(refresh.RefreshRefusal, match="confirmation_reused"):
        dispatch(second, second.confirmed_at)
    assert calls == ["PROJ"]


@pytest.mark.parametrize("action", ["parent-link", "project-membership", "update-content"])
def test_projection_dispatch_is_bound_to_exact_action(refresh, tmp_path, action):
    """Each projection effect has its own capability, grant and durable receipt."""
    store = _receipt_store(refresh, tmp_path)
    observed = []

    async def handler(target, payload, receipt):
        observed.append((target, payload, receipt.action))
        return "verified"

    registry = refresh.RefreshProcessorRegistry()
    registry.register(refresh.ProcessorRegistration(
        "fixture", "jira-default", "1.0", frozenset({action}),
        projection_handlers={action: handler},
    ))
    payload = {"issue": "I_fixture", "value": "selected"}
    grant = _confirmation(refresh, action=action, target="fixture", payload=payload)
    with pytest.raises(refresh.RefreshRefusal, match="unsupported_capability"):
        refresh.preview_remote_create(registry, grant.binding, payload)
    with pytest.raises(refresh.RefreshRefusal, match="unsupported_capability"):
        refresh.consume_remote_confirmation(
            confirmation=grant, expected_binding=grant.binding, policy=_policy(refresh),
            receipt_store=store, used_confirmation_ids=set(), now=grant.confirmed_at,
        )

    def dispatch():
        return asyncio.run(refresh.dispatch_remote_action(
            registry, grant.binding, payload, grant, _policy(refresh), store, grant.confirmed_at,
        ))
    assert dispatch() == "verified"
    with pytest.raises(refresh.RefreshRefusal, match="confirmation_reused"):
        dispatch()
    assert observed == [("fixture", payload, action)]
