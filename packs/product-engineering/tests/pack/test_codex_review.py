"""Exercise the installed discovery review contract at its protocol boundary."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / ".apm/skills/discovery-loop/scripts"
CLEAN = (
    "## Verdict\nSHIP IT\n\n## Summary\nThe recovery design is complete.\n\n## Findings\nNo gaps."
)


def load(name: str, path: Path):
    """Load a standalone pack module under its pack-specific identity."""
    spec = importlib.util.spec_from_file_location("product_engineering_discovery_" + name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


with patch.dict(sys.modules, file_safety=load("file_safety", SCRIPTS / "file_safety.py")):
    bridge = load("codex_review", SCRIPTS / "codex_review.py")


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "Reviewer failed to output a response.",
        "No issues found.",
        "## Verdict\nSHIP IT\n## Summary\n\n## Findings\n",
        "Overall effect unknown.\nReview comment:\n- [P1] No body.",
    ],
)
def test_invalid_verdict_keeps_gate_open(raw):
    with pytest.raises(bridge.ReviewUnavailable):
        bridge.normalize_findings(raw)


def test_canonical_result():
    assert bridge.normalize_findings(CLEAN) == CLEAN
    wrong = CLEAN.replace("SHIP IT", "\nWRONG ARTIFACT")
    assert bridge.normalize_findings(wrong).splitlines()[1] == "WRONG ARTIFACT"


def test_clean_explanation_cannot_override_native_findings():
    text = CLEAN + "\n\nReview comment:\n\n- [P1] Concurrent writes — /design:1-2\n  Lost updates."
    with pytest.raises(bridge.ReviewUnavailable, match="conflicts"):
        bridge.normalize_findings(text)


@pytest.mark.parametrize(
    ("header", "level", "expected"),
    [
        ("Review comment", "1", "SHIP WITH CHANGES"),
        ("Full review comments", "0", "MAJOR REWRITE"),
    ],
)
def test_native_findings_preserve_outcome(header, level, expected):
    comment = (
        f"- [P{level}] Duplicate bookings — /blueprint:1-2\n  Atomic slot exclusion is missing."
    )
    normalized = bridge.normalize_findings(f"No retry safety.\n{header}:\n\n{comment}")
    assert normalized.splitlines()[1] == expected
    assert normalized.endswith(comment)


class Host:
    """Fixture records what is actually sent to the host before each refusal."""

    def __init__(self, bad: str = ""):
        self.bad = bad
        self.sent = []
        self.pending = deque()

    def request(self, method, params):
        self.sent.append((method, params))
        if method == "config/read":
            return {"config": {"web_search": "live" if self.bad == "web" else "disabled"}}
        if method == "experimentalFeature/list":
            return {
                "data": [{"name": name, "enabled": name == self.bad} for name in bridge.DISABLED]
            }
        if method == "thread/start":
            assert params["environments"] == params["selectedCapabilityRoots"] == []
            assert params["dynamicTools"] == [] and params["ephemeral"]
            return {
                "thread": {"id": "test"},
                "approvalPolicy": "on-request",
                "modelProvider": "openai",
                "sandbox": {
                    "type": "readOnly",
                    "networkAccess": self.bad == "network",
                },
            }
        if method == "mcpServerStatus/list":
            assert params["threadId"] == "test"
            return {"data": ["one"] if self.bad == "mcp" else []}
        if method == "review/start":
            assert params["threadId"] == "test" and params["target"]["type"] == "custom"
            self.pending.extend([
                {
                    "method": "item/completed",
                    "params": {
                        "threadId": "test",
                        "turnId": "turn",
                        "item": {"type": "exitedReviewMode", "review": CLEAN},
                    },
                },
                {
                    "method": "turn/completed",
                    "params": {"threadId": "test", "turn": {"id": "turn", "status": "completed"}},
                },
            ])
            return {"reviewThreadId": "test", "turn": {"id": "turn"}}
        assert method == "initialize"
        return {}

    def send(self, message):
        assert message == {"method": "initialized"}


def test_only_native_review_receives_evidence():
    host = Host()
    assert bridge.review(host, "/temporary", "role", "packet") == CLEAN
    assert [method for method, params in host.sent if "packet" in str(params)] == ["review/start"]


@pytest.mark.parametrize(
    "bad", ["web", "network", "mcp", "shell_tool", "hooks", "guardian_conversation_history_tools"]
)
def test_unmet_authority_prevents_sending_evidence(bad):
    host = Host(bad)
    with pytest.raises(bridge.ReviewUnavailable):
        bridge.review(host, "/temporary", "role", "packet")
    assert all("packet" not in str(params) for _, params in host.sent)


def test_early_notifications_survive_request_response():
    event = {"method": "turn/completed", "params": {"turn": {"id": "early"}}}
    data = b"\n".join(json.dumps(x).encode() for x in (event, {"id": 1, "result": {}})) + b"\n"
    session = bridge.Session(SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(data)))
    session.request("review/start", {})
    assert session.pending.popleft() == event


def test_server_cannot_gain_permission_via_client():
    data = b'{"id":1,"method":"item/permissions/requestApproval","params":{}}\n'
    session = bridge.Session(SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(data)))
    with pytest.raises(bridge.ReviewUnavailable):
        session.receive()
    assert not session.process.stdin.getvalue()


def installed_helper(tmp_path, monkeypatch):
    """Create a resolvable installed-role boundary with the matching native agent."""
    package = tmp_path / "product-engineering"
    script = package / "skills/discovery-loop/scripts/codex_review.py"
    script.parent.mkdir(parents=True)
    role = package / "com.github.copilot/agents/discovery-reliability-reviewer.agent.md"
    role.parent.mkdir(parents=True)
    role.write_text("Review the design independently.", encoding="utf-8")
    monkeypatch.setattr(bridge, "__file__", str(script))
    return role


def test_unsupported_cli_cannot_launch_or_receive_evidence(tmp_path, monkeypatch):
    installed_helper(tmp_path, monkeypatch)
    monkeypatch.setattr(bridge.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=b"0.0"))
    monkeypatch.setattr(bridge.subprocess, "Popen", lambda *a, **kw: pytest.fail("spawned"))
    with pytest.raises(bridge.ReviewUnavailable, match="verified with"):
        bridge.run(bridge.ROLES[0], "private evidence")


def test_confined_role_source_refuses_hardlinks(tmp_path, monkeypatch):
    role = installed_helper(tmp_path, monkeypatch)
    (tmp_path / "alias.md").hardlink_to(role)
    with pytest.raises(ValueError):
        bridge.run(bridge.ROLES[0], "evidence")


def test_deadline_kills_dedicated_process_and_cleans_workspace(tmp_path, monkeypatch):
    installed_helper(tmp_path, monkeypatch)
    monkeypatch.setattr(
        bridge.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(stdout=bridge.CLI_VERSION.encode()),
    )
    from contextlib import nullcontext

    process = SimpleNamespace(killed=False)
    process.poll = lambda: -9 if process.killed else None
    process.kill = lambda: setattr(process, "killed", True)
    monkeypatch.setattr(bridge.subprocess, "Popen", lambda *a, **kw: nullcontext(process))
    monkeypatch.setattr(
        bridge.threading,
        "Timer",
        lambda timeout, kill: SimpleNamespace(start=kill, cancel=lambda: None),
    )
    roots = []

    def read_after_timeout(session, cwd, procedure, packet):
        roots.append(Path(cwd))
        assert session.process.killed
        raise bridge.ReviewUnavailable("timeout")

    monkeypatch.setattr(bridge, "review", read_after_timeout)
    with pytest.raises(bridge.ReviewUnavailable, match="timeout"):
        bridge.run(bridge.ROLES[0], "evidence")
    assert roots and not roots[0].exists()


@pytest.mark.parametrize(
    ("content", "result", "expected"),
    [
        (b"real evidence", CLEAN, 0),
        (b"real evidence", CLEAN.replace("SHIP IT", "WRONG ARTIFACT"), 1),
        (b"x" * (bridge.MAX_PACKET + 1), "", 1),
    ],
)
def test_command_receipt_and_wrong_artifact_exit(monkeypatch, content, result, expected):
    monkeypatch.setattr(sys, "argv", ["review", bridge.ROLES[0]])
    stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    stderr = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    monkeypatch.setattr(sys, "stdout", stdout)
    monkeypatch.setattr(sys, "stderr", stderr)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(content)))

    def reviewed(role, evidence):
        assert evidence == "real evidence"
        return result

    monkeypatch.setattr(bridge, "run", reviewed)
    assert bridge.main() == expected
    stdout.flush()
    if result:
        assert result in stdout.buffer.getvalue().decode()
    else:
        assert stdout.buffer.getvalue() == b""
