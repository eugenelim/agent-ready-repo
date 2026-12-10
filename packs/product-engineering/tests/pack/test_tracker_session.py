"""Synthetic native-host integration; all tracker, disclosure and worker effects are local."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from threading import Lock, Timer

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".apm/skills/intent/scripts/tracker_session.py"
SPEC = importlib.util.spec_from_file_location("product_engineering_intent_tracker_session", SCRIPT)
assert SPEC and SPEC.loader
session = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = session
SPEC.loader.exec_module(session)


class RecordingProvider:
    """Emulate a provider's shared authority, idempotency and visibility store."""

    def __init__(self) -> None:
        """Create a synthetic three-level backlog with no local intent files."""
        self.items = {
            "strategy": {"outcome": "Reduce export cleanup time", "parent": None},
            "capability": {"outcome": "Control retention", "parent": "strategy"},
            "feature": {"outcome": "Set default expiry", "parent": "capability"},
        }
        self.scope = session.Scope(
            "installation",
            "workspace",
            "feature",
            "operator",
            "build",
            "private-worker",
            "app",
            "new-exports",
        )
        self.revision = 1
        self.grants = {}
        self.receipts = {}
        self.sessions: list[str] = []
        self.prompts: list[str] = []
        self.lock = Lock()
        self.visible = True
        self.screened = True
        self.eligible = True
        self.lose_response = False
        self.lookup_unavailable = False
        self.policy_revision = "policy-1"

    def snapshot(self):
        """Fingerprint the current synthetic requirements and all material ancestors."""
        lineage = {}
        item = self.scope.item
        while item is not None:
            if item in lineage or item not in self.items:
                raise session.ChangedIntent("ancestry unavailable")
            lineage[item] = self.items[item]
            item = lineage[item]["parent"]
        digest = hashlib.sha256(json.dumps(lineage, sort_keys=True).encode()).hexdigest()
        return session.Snapshot(self.scope, str(self.revision), digest, self.policy_revision)

    def authorize(self, key: str) -> None:
        """Simulate an authenticated, deliberate launch distinct from ordinary edits."""
        self.grants[key] = self.snapshot()


class Adapter:
    """Fresh client over shared fixture state, modeling an interactive host restart."""

    def __init__(self, provider: RecordingProvider):
        """Open the fixture host; this client holds no persistent claims."""
        self.provider = provider

    def accepted(self, launch_id):
        """Resolve the grant using the trusted provider store."""
        return self.provider.grants[launch_id]

    def current(self, accepted):
        """Deny hidden/secret data or revoked authority before transferring any content."""
        if not (self.provider.visible and self.provider.screened and self.provider.eligible):
            raise PermissionError("cannot disclose or execute")
        return self.provider.snapshot()

    def lookup(self, launch_id):
        """Simulate temporary uncertainty while a host acknowledges a start."""
        if self.provider.lookup_unavailable:
            raise session.UnresolvedStart("lookup unavailable")
        return self.provider.receipts.get(launch_id)

    def start_or_lookup(self, launch_id, accepted):
        """Atomically recheck and register the session under its authorized identity."""
        p = self.provider
        with p.lock:
            current = self.current(accepted)
            if (
                current.material_digest != accepted.material_digest
                or current.policy_revision != accepted.policy_revision
                or current.scope != accepted.scope
            ):
                raise session.ChangedIntent
            if launch_id not in p.receipts:
                key = f"session-{len(p.sessions) + 1}"
                p.sessions.append(key)
                p.receipts[launch_id] = session.Receipt(launch_id, key, accepted, "first")
            if p.lose_response:
                p.lookup_unavailable = True
                raise TimeoutError
            return p.receipts[launch_id]

    def prompt(self, receipt, prompt):
        """Apply an effect only while its worker still holds the active fence."""
        with self.provider.lock:
            current = self.current(receipt.accepted)
            if (current.scope, current.policy_revision, current.material_digest) != (
                receipt.accepted.scope,
                receipt.accepted.policy_revision,
                receipt.accepted.material_digest,
            ):
                raise session.ChangedIntent
            if self.provider.receipts[receipt.launch_id] != receipt:
                raise PermissionError("retired worker")
            self.provider.prompts.append(prompt)


def test_tracker_first_lifecycle(tmp_path, monkeypatch) -> None:
    """Drive start, replay, steering and rerun without a repository artifact."""
    monkeypatch.chdir(tmp_path)
    provider = RecordingProvider()
    provider.items["feature"]["criteria"] = (
        "New exports receive a default; existing exports keep expiry"
    )
    provider.items["sibling"] = {"outcome": "Review existing exports", "parent": "capability"}
    provider.authorize("first")
    with ThreadPoolExecutor(8) as workers:
        receipts = list(
            workers.map(lambda _: session.start_session(Adapter(provider), "first"), range(16))
        )
    assert len(set(receipts)) == len(provider.sessions) == 1
    assert session.start_session(Adapter(provider), "first") == receipts[0]
    provider.revision += 1  # Display rename or bot progress.
    session.follow_up(Adapter(provider), "first", "Summarize the acceptance evidence")
    assert len(provider.prompts) == 1
    provider.authorize("rerun")
    assert session.start_session(Adapter(provider), "rerun").session_id != receipts[0].session_id
    assert len(provider.sessions) == 2
    provider.items["sibling"]["outcome"] = "Prioritize existing exports after pilot"
    session.follow_up(Adapter(provider), "first", "Where is the pilot evidence?")
    provider.eligible = False
    with pytest.raises(PermissionError):
        session.follow_up(Adapter(provider), "first", "continue")
    assert list(tmp_path.iterdir()) == []


def test_uncertain_start_and_fencing() -> None:
    """Recover a lost acknowledgment through lookup; stale workers cannot steer."""
    p = RecordingProvider()
    p.authorize("start")
    p.lose_response = True
    with pytest.raises(session.UnresolvedStart):
        session.start_session(Adapter(p), "start")
    assert len(p.sessions) == 1
    with pytest.raises(session.UnresolvedStart):
        session.start_session(Adapter(p), "start")
    assert len(p.sessions) == 1
    p.lookup_unavailable = False
    receipt = session.start_session(Adapter(p), "start")
    assert len(p.sessions) == 1
    p.receipts["start"] = replace(receipt, fence="next")
    with pytest.raises(PermissionError):
        Adapter(p).prompt(receipt, "stale")


@pytest.mark.parametrize(
    "field", ["criteria", "outcome", "parent", "ancestor", "target", "policy"]
)
def test_material_change_pauses(field: str) -> None:
    """Require review of material scope changes before steering the old session."""
    p = RecordingProvider()
    p.authorize("id")
    session.start_session(Adapter(p), "id")
    if field == "ancestor":
        p.items["strategy"]["outcome"] = "Different strategy"
    elif field == "target":
        p.scope = replace(p.scope, repository="different-app")
    elif field == "policy":
        p.policy_revision = "policy-2"
    else:
        p.items["feature"][field] = "different"
    with pytest.raises(session.ChangedIntent):
        session.follow_up(Adapter(p), "id", "continue")
    assert p.prompts == []


@pytest.mark.parametrize("flag", ["visible", "screened", "eligible"])
def test_disclosure_and_authority(flag: str) -> None:
    """An unreadable ancestor, failed content screen or revocation prevents a launch."""
    p = RecordingProvider()
    p.authorize("start")
    setattr(p, flag, False)
    with pytest.raises(PermissionError):
        session.start_session(Adapter(p), "start")
    assert p.sessions == []


def test_routing_and_receipt_scope() -> None:
    """Research may begin before repository selection; build and scope mismatch refuse."""
    p = RecordingProvider()
    p.scope = replace(p.scope, repository=None)
    p.authorize("build")
    with pytest.raises(ValueError, match="delivery slice"):
        session.start_session(Adapter(p), "build")
    p.scope = replace(p.scope, action="research", item="strategy")
    p.authorize("research")
    receipt = session.start_session(Adapter(p), "research")
    p.receipts["research"] = replace(receipt, launch_id="different-workspace")
    with pytest.raises(session.ChangedIntent):
        session.start_session(Adapter(p), "research")


@pytest.mark.parametrize(
    ("visible", "level", "root", "expected"),
    [
        (True, None, True, "root"),
        (True, None, False, "missing"),
        (False, None, False, "unavailable"),
        (True, "strategy", False, "unexpected-level"),
        (True, "capability", False, "valid"),
    ],
)
def test_parent_view(visible: bool, level: str | None, root: bool, expected: str) -> None:
    """Use actual relationship visibility and allowed parent levels."""
    assert (
        session.classify_parent(
            visible=visible,
            parent_level=level,
            allowed_levels=frozenset({"capability"}),
            root_allowed=root,
        )
        == expected
    )


def test_reconciliation_and_partial_write() -> None:
    """Apply disjoint changes, retain conflicts, and reject stale or partial acknowledgments."""
    base = dict.fromkeys(("priority", "evidence", "scope", "locked", "owner"), "base")
    repo = dict(base, evidence="doc", scope="A", locked="edit", owner="local override")
    tracker = dict(base, priority="P1", scope="B")
    owners = dict(dict.fromkeys(base, "both"), owner="tracker")
    decisions = session.compare_fields(base, repo, tracker, owners, frozenset({"locked"}))
    assert [v.decision for v in decisions.values()] == [
        "use-tracker",
        "use-repo",
        "conflict",
        "locked",
        "conflict",
    ]
    expected = ("g2", "i2")
    with pytest.raises(session.ChangedIntent, match="partial"):
        session.confirmed_baseline(expected, expected, decisions, repo, tracker)
    repo["priority"] = tracker["priority"]
    tracker["evidence"] = repo["evidence"]
    with pytest.raises(session.ChangedIntent, match="changed"):
        session.confirmed_baseline(expected, ("g3", "i2"), decisions, repo, tracker)
    assert session.confirmed_baseline(expected, expected, decisions, repo, tracker) == dict(
        base, evidence="doc", priority="P1"
    )
    with pytest.raises(ValueError):
        session.compare_fields(base, {}, tracker, owners)


def _drive_bridge(script: Path, cwd: Path, operation: str, launch: dict, adapter: Adapter):
    """Act as a native parent on real pipes; each call starts an isolated process."""
    calls = []
    with subprocess.Popen(
        [sys.executable, "-I", "-B", str(script), operation],
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
    ) as child:
        assert child.stdin and child.stdout and child.stderr
        watchdog = Timer(10, child.kill)
        watchdog.start()
        try:
            child.stdin.write(json.dumps(launch) + "\n")
            child.stdin.flush()
            while True:
                frame = json.loads(child.stdout.readline())
                if "rpc" not in frame:
                    break
                method, args = frame["rpc"], frame["args"]
                calls.append(method)
                try:
                    if method == "accepted":
                        value = asdict(adapter.accepted(args["launch_id"]))
                    elif method == "current":
                        value = asdict(adapter.current(session._snapshot(args["accepted"])))
                    elif method == "lookup":
                        receipt = adapter.lookup(args["launch_id"])
                        value = None if receipt is None else asdict(receipt)
                    elif method == "start_or_lookup":
                        receipt = adapter.start_or_lookup(
                            args["launch_id"], session._snapshot(args["accepted"])
                        )
                        value = asdict(receipt)
                    else:
                        assert method == "prompt"
                        value = adapter.prompt(session._ack(args["receipt"]), args["prompt"])
                    reply = {"id": frame["id"], "result": value}
                except (TimeoutError, session.UnresolvedStart):
                    reply = {"id": frame["id"], "error": "unresolved"}
                child.stdin.write(json.dumps(reply) + "\n")
                child.stdin.flush()
            assert child.wait(timeout=5) == int("failed" in frame)
            assert child.stderr.read() == ""
        finally:
            watchdog.cancel()
    return frame, calls


def test_installed_bridge_native_parent(tmp_path) -> None:
    """Exercise a real installed-layout helper restart after ambiguous native acceptance."""
    script = tmp_path / "skills" / "intent" / "scripts" / SCRIPT.name
    script.parent.mkdir(parents=True)
    shutil.copyfile(SCRIPT, script)
    work = tmp_path / "workspace"
    work.mkdir()
    p = RecordingProvider()
    p.authorize("launch-1")
    p.lose_response = True
    request = {"launch_id": "launch-1"}
    frame, calls = _drive_bridge(script, work, "start", request, Adapter(p))
    assert frame == {"failed": "unresolved"}
    assert calls == ["accepted", "current", "lookup", "start_or_lookup", "lookup"]
    p.lookup_unavailable = False
    frame, calls = _drive_bridge(script, work, "start", request, Adapter(p))
    assert frame == {"done": "started-or-recovered", "session_id": "session-1"}
    assert calls == ["accepted", "current", "lookup"]
    frame, calls = _drive_bridge(
        script, work, "follow-up", dict(request, prompt="Check scope"), Adapter(p)
    )
    assert frame == {"done": "follow-up-delivered"}
    assert calls[-1] == "prompt"
    assert p.sessions == ["session-1"] and p.prompts == ["Check scope"]
    assert list(work.iterdir()) == []


@pytest.mark.parametrize(
    "payload",
    [
        '{"launch_id":"first","launch_id":"second"}\n',
        '{"launch_id":"invalid/target"}\n',
        '{"launch_id":"ok"}\n{"id":true,"result":null}\n',
        '{"launch_id":"ok"}\n{"id":1,"result":{"extra":"sensitive-canary"}}\n',
        "x" * 65536 + "\n",
    ],
)
def test_bridge_rejects_invalid_frames(payload: str, tmp_path) -> None:
    """Malformed, oversized or cross-request data cannot authorize any native effect."""
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(SCRIPT), "start"],
        cwd=tmp_path,
        input=payload,
        encoding="utf-8",
        capture_output=True,
        timeout=5,
    )
    assert result.returncode == 1
    assert json.loads(result.stdout.splitlines()[-1]) == {"failed": "invalid-frame"}
    assert "start_or_lookup" not in result.stdout and "sensitive-canary" not in result.stdout
    assert result.stderr == ""
