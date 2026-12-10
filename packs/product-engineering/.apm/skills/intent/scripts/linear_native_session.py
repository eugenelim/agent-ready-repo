"""Bind a signed Linear agent event to its provider-created issue session."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sys
import time
from collections.abc import Mapping

BODY_LIMIT = 1_048_576


def bind_event(
    body: bytes, signature: str, secret: bytes, policy: Mapping[str, str], now_ms: int
) -> dict[str, str]:
    """Verify the signed envelope and return only identifiers needed for routing."""
    if (
        not secret
        or not 0 < len(body) <= BODY_LIMIT
        or not re.fullmatch("[0-9a-f]{64}", signature)
    ):
        raise ValueError
    if not hmac.compare_digest(hmac.new(secret, body, hashlib.sha256).hexdigest(), signature):
        raise ValueError
    event = json.loads(body)
    if not isinstance(event, dict) or event.get("type") != "AgentSessionEvent":
        raise ValueError
    stamp = event.get("webhookTimestamp")
    if type(stamp) is not int or abs(now_ms - stamp) > 60_000:
        raise ValueError
    session = event["agentSession"]
    action = event["action"]
    if action not in ("created", "prompted") or action != policy["ACTION"]:
        raise ValueError
    for field, key in (
        ("organizationId", "ORG"),
        ("oauthClientId", "CLIENT"),
        ("appUserId", "APP_USER"),
    ):
        if not policy[key] or event[field] != policy[key]:
            raise ValueError
    if any(session[k] != event[k] for k in ("organizationId", "appUserId")):
        raise ValueError
    sid, issue = session["id"], session["issueId"]
    for value in (sid, issue):
        if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value):
            raise ValueError
    if issue != policy["ISSUE"] or session.get("archivedAt") or session.get("endedAt"):
        raise ValueError
    actor = session["creatorId"] if action == "created" else event["agentActivity"]["userId"]
    if not policy["ACTOR"] or actor != policy["ACTOR"]:
        raise ValueError
    if action == "prompted" and (
        sid != policy["SESSION"] or event["agentActivity"]["agentSessionId"] != sid
    ):
        raise ValueError
    return {"action": action, "session_id": sid, "issue_id": issue}


def main() -> int:
    """Read the exact webhook bytes from stdin under a trusted receiver's environment."""
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        policy = {
            k: os.environ.get("LINEAR_EXPECT_" + k, "")
            for k in ("ACTION", "ORG", "CLIENT", "APP_USER", "ISSUE", "ACTOR", "SESSION")
        }
        result = bind_event(
            sys.stdin.buffer.read(BODY_LIMIT + 1),
            os.environ["LINEAR_SIGNATURE"],
            # credentialed-primitive: reads-creds-directly
            os.environ["LINEAR_WEBHOOK_SECRET"].encode(),
            policy,
            time.time_ns() // 1_000_000,
        )
    except (ValueError, TypeError, KeyError, RecursionError, AttributeError):
        print("Linear event refused", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
