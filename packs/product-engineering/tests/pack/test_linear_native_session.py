"""Exercise the installed entry path with synthetic signed provider deliveries."""

import hashlib
import hmac
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

SOURCE = (
    Path(__file__).resolve().parents[2] / ".apm/skills/intent/scripts/linear_native_session.py"
)


@pytest.mark.parametrize("action", ["created", "prompted"])
def test_native_session_binding(action: str, tmp_path: Path) -> None:
    """Repeated deliveries bind one existing session and refuse stale or misrouted work."""
    script = tmp_path / "installed-intent/scripts/linear_native_session.py"
    script.parent.mkdir(parents=True)
    shutil.copyfile(SOURCE, script)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    secret = secrets.token_hex(24)
    event = {
        "type": "AgentSessionEvent",
        "action": action,
        "organizationId": "org",
        "oauthClientId": "client",
        "appUserId": "app",
        "promptContext": "private marker",
        "webhookTimestamp": time.time_ns() // 1_000_000,
        "agentSession": {
            "id": "session",
            "issueId": "item",
            "appUserId": "app",
            "organizationId": "org",
            "creatorId": "actor",
        },
        "agentActivity": {"userId": "actor", "agentSessionId": "session"},
    }
    env = dict(
        os.environ,
        LINEAR_EXPECT_ACTION=action,
        LINEAR_EXPECT_ORG="org",
        LINEAR_EXPECT_CLIENT="client",
        LINEAR_EXPECT_APP_USER="app",
        LINEAR_EXPECT_ACTOR="actor",
        LINEAR_EXPECT_ISSUE="item",
        LINEAR_EXPECT_SESSION="session",
        LINEAR_WEBHOOK_SECRET=secret,
    )

    def run(*, corrupt: bool = False) -> subprocess.CompletedProcess:
        """Supply raw bytes and a real HMAC through the receiver's interface."""
        body = json.dumps(event).encode()
        signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return subprocess.run(
            [sys.executable, "-I", str(script)],
            input=body,
            cwd=workspace,
            capture_output=True,
            timeout=5,
            check=False,
            env=dict(env, LINEAR_SIGNATURE="0" * 64 if corrupt else signature),
        )

    for _ in range(2):
        result = run()
        assert result.returncode == 0
        assert json.loads(result.stdout) == {
            "session_id": "session",
            "issue_id": "item",
            "action": action,
        }
    assert list(workspace.iterdir()) == []
    assert run(corrupt=True).returncode == 1
    env["LINEAR_EXPECT_ACTOR"] = "other"
    assert run().returncode == 1
    env["LINEAR_EXPECT_ACTOR"] = "actor"
    if action == "prompted":
        env["LINEAR_EXPECT_SESSION"] = "other"
        assert run().returncode == 1
        env["LINEAR_EXPECT_SESSION"] = "session"
    event["webhookTimestamp"] = 0
    result = run()
    assert (result.returncode, result.stdout, result.stderr) == (1, b"", b"Linear event refused\n")
