"""Host integration for interactive tracker-first shaping, delegation and reconciliation."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from io import TextIOWrapper
from typing import BinaryIO, Literal, Protocol, cast

Owner = Literal["repo", "tracker", "both"]
Action = Literal["research", "design", "build"]


class UnresolvedStart(RuntimeError):
    """The provider could not confirm whether the accepted action started."""


class ChangedIntent(ValueError):
    """A material input, permission or policy changed after acceptance."""


@dataclass(frozen=True)
class Scope:
    """Opaque provider IDs and destination fixed by the authorized launch action."""

    installation: str
    workspace: str
    item: str
    actor: str
    action: Action
    recipient: str
    repository: str | None
    delivery_slice: str | None


@dataclass(frozen=True)
class Snapshot:
    """Host-issued opaque references; only the host retains approved content."""

    scope: Scope
    revision: str
    material_digest: str  # Includes scope, criteria and visible material ancestry.
    policy_revision: str


@dataclass(frozen=True)
class Receipt:
    """Scoped host acknowledgment with a fencing token for subsequent effects."""

    launch_id: str
    session_id: str
    accepted: Snapshot
    fence: str


class NativeHost(Protocol):
    """Trusted authenticated adapter, selected from configured installation policy.

    A host lacking a guarantee below must refuse that operation. Never implement
    these methods by evaluating issue text. The trusted host owns its durable
    claims, retention, snapshot access, and enforcement inside the worker.
    """

    def accepted(self, launch_id: str) -> Snapshot:
        """Resolve an authorized action and its pinned snapshot from trusted state."""
        ...

    def current(self, accepted: Snapshot) -> Snapshot:
        """Read as the current actor and enforce eligibility and recipient visibility.

        Deny incomplete or redacted required data. Minimize and screen allowed
        fields before capture or transfer, including ancestor data; expire stored
        content under recipient-scoped retention. Never return raw content here.
        """
        ...

    def lookup(self, launch_id: str) -> Receipt | None:
        """Return None only for a verified absence; raise UnresolvedStart if unknown."""
        ...

    def start_or_lookup(self, launch_id: str, accepted: Snapshot) -> Receipt:
        """Atomically claim/start once, checking current authority and material data.

        Atomically bind the launch ID and accepted snapshot. Resolve ambiguous
        delivery durably or raise UnresolvedStart; never blindly retry a launch.
        Every worker effect must enforce eligibility, disclosure, current scope
        and fencing even after this process disconnects.
        """
        ...

    def prompt(self, receipt: Receipt, prompt: str) -> None:
        """Steer an existing session, screening input and atomically fencing the effect."""
        ...


def _check(host: NativeHost, launch_id: str) -> Snapshot:
    """Check the launch binding and distinguish cosmetic from material changes."""
    if not launch_id:
        raise ValueError("missing authorized launch identity")
    accepted = host.accepted(launch_id)
    scope = accepted.scope
    if not all((
        scope.installation,
        scope.workspace,
        scope.item,
        scope.actor,
        scope.recipient,
        accepted.revision,
        accepted.material_digest,
        accepted.policy_revision,
    )):
        raise ValueError("incomplete accepted context")
    if scope.action not in ("research", "design", "build"):
        raise ValueError("unsupported action")
    if scope.action == "build" and not (scope.repository and scope.delivery_slice):
        raise ValueError("build needs one repository and one accepted delivery slice")
    current = host.current(accepted)
    if (accepted.scope, accepted.material_digest, accepted.policy_revision) != (
        current.scope,
        current.material_digest,
        current.policy_revision,
    ):
        raise ChangedIntent("review the changed intent or policy before continuing")
    return accepted


def _receipt(result: Receipt | None, launch_id: str, accepted: Snapshot) -> Receipt:
    """Reject unknown outcomes or references outside the accepted launch."""
    if result is None:
        raise UnresolvedStart("look up the existing launch before retry")
    if (result.launch_id, result.accepted) != (launch_id, accepted) or not (
        result.session_id and result.fence
    ):
        raise ChangedIntent("session receipt does not match the authorized launch")
    return result


def start_session(host: NativeHost, launch_id: str) -> Receipt:
    """Start a tracker-owned session or recover its receipt without any file writes."""
    accepted = _check(host, launch_id)
    receipt = host.lookup(launch_id)
    if receipt is None:
        try:
            receipt = host.start_or_lookup(launch_id, accepted)
        except (UnresolvedStart, TimeoutError):
            receipt = host.lookup(launch_id)
    return _receipt(receipt, launch_id, accepted)


def follow_up(host: NativeHost, launch_id: str, prompt: str) -> None:
    """Route an authorized follow-up to the current worker for this launch."""
    accepted = _check(host, launch_id)
    receipt = _receipt(host.lookup(launch_id), launch_id, accepted)
    host.prompt(receipt, prompt)


def classify_parent(
    *, visible: bool, parent_level: str | None, allowed_levels: frozenset[str], root_allowed: bool
) -> str:
    """Classify a verified edge; an unknown edge or parent level is unavailable."""
    if not visible:
        return "unavailable"
    if parent_level is None:
        return "root" if root_allowed else "missing"
    return "valid" if parent_level in allowed_levels else "unexpected-level"


@dataclass(frozen=True)
class FieldChange:
    """The base and both observed values; None is an explicitly empty field."""

    base: str | None
    repo: str | None
    tracker: str | None
    decision: Literal["agreed", "use-repo", "use-tracker", "conflict", "locked"]


def compare_fields(
    base: Mapping[str, str | None],
    repo: Mapping[str, str | None],
    tracker: Mapping[str, str | None],
    owners: Mapping[str, Owner],
    locked: frozenset[str] = frozenset(),
) -> dict[str, FieldChange]:
    """Compare complete, readable, mapped fields; never select an unauthorized winner."""
    changes = {}
    for key, owner in owners.items():
        if owner not in ("repo", "tracker", "both") or any(
            key not in surface for surface in (base, repo, tracker)
        ):
            raise ValueError("incomplete field mapping or observation")
        old, local, remote = base[key], repo[key], tracker[key]
        decision: Literal["agreed", "use-repo", "use-tracker", "conflict", "locked"]
        if key in locked and (local != old or remote != old):
            decision = "locked"
        elif local == remote:
            decision = "agreed"
        elif old == local and owner in ("tracker", "both"):
            decision = "use-tracker"
        elif old == remote and owner in ("repo", "both"):
            decision = "use-repo"
        else:
            decision = "conflict"
        changes[key] = FieldChange(old, local, remote, decision)
    return changes


def confirmed_baseline(
    expected_versions: tuple[str, str],
    observed_versions: tuple[str, str],
    changes: Mapping[str, FieldChange],
    repo: Mapping[str, str | None],
    tracker: Mapping[str, str | None],
) -> dict[str, str | None]:
    """Return agreed fields after rereading both sides at acknowledged post-write versions.

    The caller atomically saves the returned baseline against its original
    generation. A partial write or a revision race retains the prior baseline.
    """
    if not all(expected_versions) or expected_versions != observed_versions:
        raise ChangedIntent("surface changed during reconciliation")
    result = {}
    for key, change in changes.items():
        if change.decision in ("conflict", "locked"):
            result[key] = change.base
            continue
        expected = change.tracker if change.decision == "use-tracker" else change.repo
        if (
            key not in repo
            or key not in tracker
            or repo[key] != expected
            or tracker[key] != expected
        ):
            raise ChangedIntent("partial or unexpected write; reread both surfaces")
        result[key] = expected
    return result


_FRAME_BYTES = 65536
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,255}\Z")


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Reject ambiguous duplicate members at any nesting level."""
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate member")
    return result


def _read(stream: BinaryIO) -> dict[str, object]:
    """Read one bounded UTF-8 frame from the private host pipe."""
    line = stream.readline(_FRAME_BYTES + 1)
    if len(line) > _FRAME_BYTES or not line.endswith(b"\n"):
        raise ValueError("incomplete frame")
    frame = json.loads(line.decode("utf-8"), object_pairs_hook=_object)
    if not isinstance(frame, dict):
        raise ValueError("invalid frame")
    return frame


def _send(stream: BinaryIO, frame: dict[str, object]) -> None:
    """Send one framed response or request; no prompt or receipt is logged."""
    payload = json.dumps(frame, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
    if len(payload) > _FRAME_BYTES:
        raise ValueError("oversize frame")
    stream.write(payload)
    stream.flush()


def _members(value: object, *names: str) -> dict[str, object]:
    """Require an exact JSON object shape."""
    if not isinstance(value, dict) or set(value) != set(names):
        raise ValueError("unexpected members")
    return value


def _token(value: object) -> str:
    """Accept bounded opaque identifiers; addresses, paths and commands are not identifiers."""
    if not isinstance(value, str) or not _TOKEN.fullmatch(value):
        raise ValueError("invalid identifier")
    return value


def _snapshot(value: object) -> Snapshot:
    """Decode an opaque snapshot and strictly validate its authority binding."""
    fields = _members(value, "scope", "revision", "material_digest", "policy_revision")
    scope = _members(
        fields["scope"],
        "installation",
        "workspace",
        "item",
        "actor",
        "action",
        "recipient",
        "repository",
        "delivery_slice",
    )
    action = scope["action"]
    if action not in ("research", "design", "build"):
        raise ValueError("unknown action")
    binding = Scope(
        _token(scope["installation"]),
        _token(scope["workspace"]),
        _token(scope["item"]),
        _token(scope["actor"]),
        cast("Action", action),
        _token(scope["recipient"]),
        None if scope["repository"] is None else _token(scope["repository"]),
        None if scope["delivery_slice"] is None else _token(scope["delivery_slice"]),
    )
    return Snapshot(
        binding,
        _token(fields["revision"]),
        _token(fields["material_digest"]),
        _token(fields["policy_revision"]),
    )


def _ack(value: object) -> Receipt:
    """Decode a host session acknowledgment without interpreting raw tracker content."""
    fields = _members(value, "launch_id", "session_id", "accepted", "fence")
    return Receipt(
        _token(fields["launch_id"]),
        _token(fields["session_id"]),
        _snapshot(fields["accepted"]),
        _token(fields["fence"]),
    )


class PipeHost:
    """Serial native-host adapter over private pipes inherited from the configured host."""

    def __init__(self, source: BinaryIO, sink: BinaryIO):
        """Bind one interaction to its parent process."""
        self.source, self.sink = source, sink
        self.sequence = 0

    def _call(self, name: str, **args: object) -> object:
        """Correlate each reply and expose only enumerated host errors."""
        self.sequence += 1
        _send(self.sink, {"rpc": name, "id": self.sequence, "args": args})
        reply = _read(self.source)
        if type(reply.get("id")) is not int or reply["id"] != self.sequence:
            raise ValueError("unexpected response")
        if "error" in reply:
            error = _members(reply, "id", "error")["error"]
            if error == "unresolved":
                raise UnresolvedStart
            if error == "denied":
                raise PermissionError
            if error == "changed":
                raise ChangedIntent
            raise ValueError("unknown host error")
        return _members(reply, "id", "result")["result"]

    def accepted(self, launch_id: str) -> Snapshot:
        """Resolve the authenticated host's accepted launch."""
        return _snapshot(self._call("accepted", launch_id=launch_id))

    def current(self, accepted: Snapshot) -> Snapshot:
        """Request the currently disclosable, eligible snapshot."""
        return _snapshot(self._call("current", accepted=asdict(accepted)))

    def lookup(self, launch_id: str) -> Receipt | None:
        """Find an existing receipt; null requires verified absence."""
        value = self._call("lookup", launch_id=launch_id)
        return None if value is None else _ack(value)

    def start_or_lookup(self, launch_id: str, accepted: Snapshot) -> Receipt:
        """Delegate an atomic idempotent native start to the configured host."""
        return _ack(self._call("start_or_lookup", launch_id=launch_id, accepted=asdict(accepted)))

    def prompt(self, receipt: Receipt, prompt: str) -> None:
        """Send a follow-up only to the session accepted by the host."""
        if self._call("prompt", receipt=asdict(receipt), prompt=prompt) is not None:
            raise ValueError("unexpected follow-up acknowledgment")


def bridge(operation: str, source: BinaryIO, sink: BinaryIO) -> int:
    """Drive one synchronous interaction and return a bounded, content-free error on refusal."""
    try:
        request = _read(source)
        host = PipeHost(source, sink)
        if operation == "start":
            grant = _token(_members(request, "launch_id")["launch_id"])
            result = start_session(host, grant)
            _send(sink, {"done": "started-or-recovered", "session_id": result.session_id})
        elif operation == "follow-up":
            fields = _members(request, "launch_id", "prompt")
            text = fields["prompt"]
            if not isinstance(text, str) or not text.strip() or len(text.encode()) > 8192:
                raise ValueError("invalid follow-up")
            follow_up(host, _token(fields["launch_id"]), text)
            _send(sink, {"done": "follow-up-delivered"})
        else:
            raise ValueError("unknown operation")
    except (UnresolvedStart, PermissionError, ChangedIntent, ValueError, RecursionError) as exc:
        errors = {
            UnresolvedStart: "unresolved",
            PermissionError: "denied",
            ChangedIntent: "changed",
        }
        _send(sink, {"failed": errors.get(type(exc), "invalid-frame")})
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2 or sys.argv[1] not in ("start", "follow-up"):
        raise SystemExit(2)
    try:
        raise SystemExit(bridge(sys.argv[1], sys.stdin.buffer, sys.stdout.buffer))
    except OSError:
        raise SystemExit(1) from None
