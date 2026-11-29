"""_supervisor_admission — the run's workspace, approval pair, and ``start``.

``start`` imports the current approved spec policy through the shared policy
import port and commits exactly one ``delivery/approvals.jsonl`` line holding
one ``approval-record.v1`` and one ``initial-plan-review.v1``, bound to the
reviewed-envelope fingerprint, terminal intent, code-trust classification, run
id, and both authority references. A later ``start`` after an amendment appends
a new pair under the same run id.

It reads no state file an earlier release left in the spec directory.

Standard library only. Python 3.11+.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
import tempfile
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent


def _supervisor(filename: str) -> ModuleType:
    """Load a supervisor module once per process, shared by every supervisor module.

    Registered under a name unique to this scripts directory, so two installed
    copies of the skill never share an instance.
    """
    tag = hashlib.sha256(str(_SCRIPTS_DIR).encode("utf-8")).hexdigest()[:12]
    alias = f"_work_supervisor_{tag}_" + filename.removesuffix(".py").strip("_").replace("-", "_")
    module = sys.modules.get(alias)
    if module is not None:
        return module
    path = _SCRIPTS_DIR / filename
    if not stat.S_ISREG(os.lstat(path).st_mode):
        raise ImportError(f"{path.name} is not a regular file")
    spec = importlib.util.spec_from_file_location(alias, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.modules[alias] = module
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(alias, None)
        raise
    finally:
        sys.dont_write_bytecode = previous
    return module


_commit = _supervisor("_supervisor_commit.py")
_git = _supervisor("_supervisor_git.py")
_journal = _supervisor("_supervisor_journal.py")
_projector = _supervisor("_supervisor_projector.py")
_attempt = _supervisor("_supervisor_attempt.py")
sibling = _commit.sibling

__all__ = [
    "Refusal",
    "Workspace",
    "check_authority_ref",
    "check_git_config",
    "committed_code_trust",
    "refuse_unsupported_ref_storage",
    "refuse_untrusted_on_unsafe_host",
    "Prechecked",
    "artifact_bytes",
    "digest_refusal",
    "start",
]

_POLICY_PATH = _SCRIPTS_DIR.parent / "supervisor-policy.json"
_MAX_TEXT_BYTES = 4 * 1024 * 1024
_AUTHORITY_RE = re.compile(r"(?P<role>[a-z][a-z-]{0,62})(?::[0-9a-f]{12,64})?")
_SPEC_STATUSES = ("Approved", "Implementing")
_PLAN_STATUSES = ("Approved", "Executing")
SCHEMA_VERSION = 1
_LOCK_MARGIN_SECONDS = 300.0
_APPROVAL_FIELDS = frozenset({
    "run_id",
    "sequence",
    "base",
    "code_trust",
    "terminal_intent",
    "authority_ref",
    "review_authority_ref",
    "envelope",
    "approval",
    "initial_plan_review",
})
_RECORD_FIELDS = {
    "effect-resolutions.jsonl": frozenset({"entry", "operation_key", "run_id", "effect", "scope"}),
}
RESULT_AUTHORITIES = ("legacy-worktree", "protected-product-ref")
CONCURRENCY_MODES = ("sequential", "enforced-allowlist", "complete-trace")
# Each integer policy key and its inclusive range.
_POLICY_RANGES = {
    "max_concurrent_attempts": (2, 8),
    "reprojection_bound": (0, 8),
    "attempt_timeout_seconds": (60, 86400),
}
# The brief-level runner's lease policy: the keys it must carry, the agent kinds a
# stuck-after runtime is set for, and the retry budget the runner applies.
LEASE_KEYS = frozenset({"heartbeat_seconds", "max_slices_in_flight", "retry_budget",
                        "stuck_after_seconds"})
LEASE_AGENT_KINDS = frozenset({"implementer", "reviewer", "slice-session"})
LEASE_RETRY_BUDGET = 2
INTENTS = ("code", "spec-plan")
CODE_TRUST = ("trusted", "untrusted")


class Refusal(Exception):
    """A refused operation: a stable code and the owner who can resolve it."""

    def __init__(self, code: str, owner: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code
        self.owner = owner
        self.detail = detail or code

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "owner": self.owner, "detail": self.detail}


def utc_now() -> str:
    """The current UTC instant, RFC 3339, second precision."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# The clock every workspace reads unless one is passed; tests pin it here.
CLOCK: list[Callable[[], str]] = [utc_now]


def check_authority_ref(value: object, role: str) -> bool:
    """True when *value* is an authority reference for exactly *role*."""
    if not isinstance(value, str):
        return False
    m = _AUTHORITY_RE.fullmatch(value)
    return bool(m) and m.group("role") == role


def load_policy() -> dict[str, Any]:
    """Read the skill's supervisor policy data."""
    data = json.loads(_POLICY_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise Refusal("invalid-policy", "skill maintainer", "supervisor-policy.json is malformed")
    # The run lock's own rule: a contender's wait < the longest hold < the stale
    # window. Red proof is the longest hold, so its budget plus a margin for the
    # git work around it must end before the lock can be judged stale.
    if data.get("result_authority") not in RESULT_AUTHORITIES:
        raise Refusal(
            "invalid-policy",
            "skill maintainer",
            "result_authority must be legacy-worktree or protected-product-ref",
        )
    if data.get("concurrency") not in CONCURRENCY_MODES:
        raise Refusal(
            "invalid-policy",
            "skill maintainer",
            "concurrency must be sequential, enforced-allowlist, or complete-trace",
        )
    for key, (low, high) in _POLICY_RANGES.items():
        value = data.get(key)
        if type(value) is not int or not low <= value <= high:
            raise Refusal(
                "invalid-policy", "skill maintainer", f"{key} must be an integer {low} to {high}"
            )
    _check_lease(data.get("lease"))
    wait = float(data["run_lock_timeout_seconds"])
    hold = float(data["red_proof_budget_seconds"]) + _LOCK_MARGIN_SECONDS
    if not wait < hold < float(data["run_lock_stale_seconds"]):
        raise Refusal(
            "invalid-policy",
            "skill maintainer",
            "run_lock_timeout_seconds < red_proof_budget_seconds + "
            f"{_LOCK_MARGIN_SECONDS:g} < run_lock_stale_seconds must hold",
        )
    return data


def _positive_int(value: object) -> bool:
    """True for an integer of at least 1; a bool is not an integer here."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _check_lease(lease: object) -> None:
    """Refuse a lease table that is missing, has a missing or extra key, or a bad value."""
    stuck = lease.get("stuck_after_seconds") if isinstance(lease, dict) else None
    if (
        not isinstance(lease, dict)
        or set(lease) != LEASE_KEYS
        or not all(_positive_int(lease[key]) for key in LEASE_KEYS - {"stuck_after_seconds"})
        or lease["retry_budget"] != LEASE_RETRY_BUDGET
        or not isinstance(stuck, dict)
        or set(stuck) != LEASE_AGENT_KINDS
        or not all(_positive_int(value) for value in stuck.values())
    ):
        raise Refusal(
            "invalid-policy",
            "skill maintainer",
            "lease must hold positive integers heartbeat_seconds, max_slices_in_flight, "
            f"retry_budget ({LEASE_RETRY_BUDGET}) and stuck_after_seconds for exactly "
            "implementer, reviewer and slice-session",
        )


def canonical_line(record: dict[str, Any]) -> bytes:
    return (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


@dataclass
class Workspace:
    """One spec directory inside one repository, with its ports."""

    root: Path
    spec_rel: str
    clock: Callable[[], str] | None = None
    policy: dict[str, Any] = field(default_factory=lambda: load_policy())
    # Set by ``reconcile`` for one verb: history only the owner can admit, or ``None``.
    divergence: Any = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.clock is None:
            self.clock = CLOCK[0]
        self.git = _commit.GitPort(self.root, self.spec_rel, clock=self.clock)
        self.attempts = _attempt.Attempts(self)
        self.local = _journal.LocalState(self.root, self.spec_rel, clock=self.clock)
        self.spec_path = self.root / self.spec_rel / "spec.md"
        self.plan_path = self.root / self.spec_rel / "plan.md"

    # ── confined reads ──────────────────────────────────────────────────────

    def read_text(self, rel: str) -> str:
        """Read a repository file through the confined, bounded reader."""
        fs = sibling("_file_safety.py")
        try:
            data = fs.read_confined_regular_file(
                self.root, self.root / rel, max_bytes=_MAX_TEXT_BYTES
            )
        except FileNotFoundError as exc:
            raise OSError(f"{rel} is missing") from exc
        except fs.UnsafeContentError as exc:
            raise OSError(f"{rel}: {exc}") from exc
        return bytes(data).decode("utf-8")

    def list_dir(self, rel: str) -> list[str]:
        directory = self.root / rel
        if not directory.is_dir() or directory.is_symlink():
            return []
        return sorted(entry.name for entry in directory.iterdir())

    def spec_text(self) -> str:
        return self.read_text(f"{self.spec_rel}/spec.md")

    def plan_text(self) -> str:
        return self.read_text(f"{self.spec_rel}/plan.md")

    def envelope(self, spec_text: str) -> tuple[dict[str, str], tuple[str, ...]]:
        """The working spec's six references and the cited record paths."""
        try:
            projection = _projector.envelope_references(
                spec_text, read_record=self.read_text, list_dir=self.list_dir
            )
        except _projector.ProjectionRefused as exc:
            raise Refusal(exc.code, exc.owner, exc.detail) from exc
        return projection.refs, projection.cited_paths

    # ── committed records ───────────────────────────────────────────────────

    def _lines(self, name: str, rev: str, required: frozenset[str]) -> list[dict[str, Any]]:
        """Parse a committed ``delivery/`` file, refusing a line this supervisor did not write."""
        raw = self.git.show(f"{self.git.delivery_rel}/{name}", rev) or b""
        lines = []
        for number, text in enumerate(raw.splitlines(), 1):
            if not text.strip():
                continue
            try:
                line = json.loads(text)
            except ValueError:
                line = None
            if not isinstance(line, dict) or not required <= set(line):
                raise Refusal(
                    "malformed-record",
                    "controller",
                    f"{self.git.delivery_rel}/{name} line {number} is malformed",
                )
            lines.append(line)
        return lines

    def approvals(self, rev: str = "HEAD") -> list[dict[str, Any]]:
        lines = self._lines("approvals.jsonl", rev, _APPROVAL_FIELDS)
        for number, line in enumerate(lines, 1):
            envelope = line["envelope"]
            if (
                not isinstance(envelope, dict)
                or not isinstance(envelope.get("refs"), dict)
                or not isinstance(line["approval"], dict)
            ):
                raise Refusal(
                    "malformed-record", "controller", f"approvals.jsonl line {number} is malformed"
                )
        return lines

    def records(self, name: str) -> list[dict[str, Any]]:
        return self._lines(name, "HEAD", _RECORD_FIELDS.get(name, frozenset()))

    def evidence_bytes(self) -> bytes:
        return self.git.show(f"{self.git.delivery_rel}/evidence.jsonl") or b""

    # ── the shared write ports ──────────────────────────────────────────────

    def grant(self, scopes: list[str]) -> tuple[object, object]:
        """An in-process issuer and a writer grant over *scopes*."""
        sc = sibling("_security_capability.py")
        issuer = sc.CapabilityIssuer()
        grant = issuer.issue_root_grant(
            roots=["delivery"],
            operations=["append"],
            trust_class="trusted",
            writes_allowed_roots=scopes,
            control_denies=[],
        )
        return issuer, grant

    def evidence_append(
        self,
        receipts: list[dict[str, Any]] = (),  # type: ignore[assignment]
        writer: Callable[[object, object, object, Callable[[object], None]], None] | None = None,
    ) -> bytes:
        """Frames the evidence store appends after HEAD's ``evidence.jsonl``.

        The store runs on a private copy of the committed log, so the bytes it
        writes become part of a supervisor commit, never a working-tree edit.
        """
        es = sibling("_evidence_store.py")
        head = self.evidence_bytes()
        sink = self.local.security_sink()
        issuer, grant = self.grant(["evidence"])
        with tempfile.TemporaryDirectory(prefix="work-supervisor-evidence-") as scratch:
            log = Path(scratch).resolve() / "evidence.jsonl"
            log.write_bytes(head)
            store = es.EvidenceStore(log)
            store.open(audit_sink=sink)
            for receipt in receipts:
                store.append_receipt(
                    receipt,
                    transaction_id=f"tx:{receipt['receipt_id']}",
                    issuer=issuer,
                    grant=grant,
                    audit_sink=sink,
                )
            if writer is not None:
                writer(store, issuer, grant, sink)
            after = log.read_bytes()
        if not after.startswith(head):
            raise Refusal(
                "evidence-rewritten", "skill maintainer", "the evidence log was rewritten"
            )
        return after[len(head) :]

    def open_evidence(self) -> object:
        """A read-only evidence store over HEAD's committed log."""
        es = sibling("_evidence_store.py")
        head = self.evidence_bytes()
        with tempfile.TemporaryDirectory(prefix="work-supervisor-read-") as scratch:
            log = Path(scratch).resolve() / "evidence.jsonl"
            log.write_bytes(head)
            store = es.EvidenceStore(log)
            store.open()  # replays the whole log into memory; the copy is not needed after
        return store

    def run_lock(self) -> Any:
        """The exclusive run lock under ``.supervisor/``.

        Its stale window exceeds the red-proof budget, the longest work done
        while holding it, so a live holder is never judged dead.
        """
        _supervisor("_supervisor_execution.py").recover(self)
        self.local.ensure()
        return sibling("_statelock.py").exclusive(
            self.local.lock_target,
            timeout=float(self.policy["run_lock_timeout_seconds"]),
            stale_after=float(self.policy["run_lock_stale_seconds"]),
        )


def _setting(key: str) -> str:
    """A config key as one printable token; a value is never named."""
    return re.sub(r"[^\x21-\x7e]", "?", key)[:200]


def check_git_config(ws: Workspace) -> None:
    """Refuse a Git setting that would run code (a merge driver included), or a filter in use.

    Names the setting's key and scope, never its value.
    """
    entries = ws.git.hardened.config_entries()
    for entry in _git.code_running_keys(entries):
        raise Refusal(
            "unsupported-git-config",
            "owner",
            f"{_setting(entry.key)} is set in {entry.scope} config and runs code; remove it",
        )
    for entry in _git.merge_driver_keys(entries):
        raise Refusal(
            "unsupported-git-config",
            "owner",
            f"{_setting(entry.key)} is set in {entry.scope} config and runs a merge program; "
            "remove it",
        )
    defined = _git.defined_filters(entries)
    for name, label in sorted(_git.attribute_filters(ws.git.hardened.pins).items()):
        if name in defined:
            entry = defined[name]
            raise Refusal(
                "unsupported-git-config",
                "owner",
                f"filter.{_setting(name)} is defined in {entry.scope} config and {label} "
                f"uses filter={_setting(name)}; remove the definition or the attribute",
            )


def refuse_unsupported_ref_storage(ws: Workspace) -> None:
    """Refuse a repository whose ref storage is not Git's files backend.

    Read from the effective config, before any ref is read or written, because the
    product ref's direct file reads and its transaction assume loose and packed refs.
    """
    config = {e.key: e.value for e in ws.git.hardened.config_entries()}
    storage = config.get("extensions.refstorage")
    if storage is not None and storage.strip().lower() != "files":
        raise Refusal(
            "unsupported-ref-storage",
            "owner",
            "this repository does not use Git's files ref storage, which the supervisor "
            "needs to keep its product ref; use a repository with files ref storage",
        )


def _status_refusals(ws: Workspace, spec_text: str, plan_text: str, intent: str) -> None:
    spec_status = _projector.spec_status(spec_text)
    if spec_status not in _SPEC_STATUSES:
        raise Refusal("spec-not-approved", "owner", f"spec status is {spec_status or 'missing'}")
    plan_status = _projector.plan_status(plan_text)
    if plan_status not in _PLAN_STATUSES:
        raise Refusal("plan-not-approved", "owner", f"plan status is {plan_status or 'missing'}")
    try:
        declared = _projector.terminal_intent(spec_text)
    except _projector.ProjectionRefused as exc:
        raise Refusal(exc.code, exc.owner, exc.detail) from exc
    if declared is not None and declared != intent:
        raise Refusal(
            "intent-mismatch",
            "owner",
            f"--intent {intent} differs from the spec's Terminal Intent {declared}",
        )


def committed_code_trust(ws: Workspace) -> tuple[str | None, str]:
    """``(trust, cause)``: the ``code_trust`` of the latest approval pair at ``HEAD``.

    Read through the hardened Git helper, so the working copy never counts. When
    the trust cannot be determined, *trust* is ``None`` and *cause* names why:
    the file is absent, malformed, or unreadable, the value is unknown, or Git
    failed. Nothing is written, so a refusal built from it writes nothing. A determined
    trust has an empty *cause*.
    """
    try:
        approvals = ws.approvals()
    except _git.SupervisorGitError as exc:
        return None, f"a Git error ({exc.code})"
    except Refusal:
        return None, "approvals.jsonl is malformed"
    except Exception:  # noqa: BLE001 - any other failure to read the record leaves it undetermined
        return None, "approvals.jsonl is unreadable"
    if not approvals:
        return None, "approvals.jsonl is absent at HEAD"
    trust = approvals[-1].get("code_trust")
    if trust not in CODE_TRUST:
        return None, "the latest approval carries an unknown value"
    return trust, ""


def refuse_untrusted_on_unsafe_host(code_trust: str | None, cause: str = "") -> None:
    """Refuse untrusted or undetermined code on a host whose writes can race."""
    if code_trust == "trusted" or sibling("_confined_mutation.py").race_free_mutation():
        return
    why = (
        'the code trust is "untrusted"'
        if code_trust == "untrusted"
        else f'the code trust is "undetermined": {cause or "no cause recorded"}'
    )
    raise Refusal(
        "untrusted-unsafe-host",
        "owner",
        f"{why}; this host cannot make confined writes race-free, so only a run "
        "approved as trusted may proceed on it",
    )


def _identified(
    record: dict[str, Any],
    key: str,
    value: str,
    when: str,
    validate: Callable[[dict[str, Any]], tuple[bool, str]],
) -> dict[str, Any]:
    """Give an imported record a deterministic id and the run's clock, revalidated."""
    out = dict(record, **{key: value, "timestamp": when})
    ok, code = validate(out)
    if not ok:
        raise Refusal("invalid-approval-record", "skill maintainer", code)
    return out


def artifact_bytes(ws: Workspace, name: str) -> bytes | None:
    """The working-tree bytes of the spec's *name* through the confined reader, or ``None``."""
    fs = sibling("_file_safety.py")
    try:
        return bytes(
            fs.read_confined_regular_file(
                ws.root, ws.root / ws.spec_rel / name, max_bytes=_MAX_TEXT_BYTES
            )
        )
    except (OSError, fs.UnsafeContentError):
        return None


@dataclass(frozen=True)
class Prechecked:
    """What ``start``'s read-only digest check saw before any write.

    *spec_bytes* and *plan_bytes* are set only when the check found that ``start``
    would record an approval pair and verified the digests against exactly them.
    """

    fingerprint: str
    intent: str
    code_trust: str
    spec_bytes: bytes | None = None
    plan_bytes: bytes | None = None


def _read_launcher(ws: Workspace, launcher_path: str | None) -> bytes | None:
    """The launcher file's bytes when it is a plain file outside the work tree.

    A file carrying the fixture marker refuses unless the test corpus allowed it in process.
    """
    if launcher_path is None:
        return None
    launcher = _supervisor("_supervisor_launcher.py")
    data = launcher.read_candidate(launcher_path, ws.root)
    if (
        data is not None
        and launcher.carries_fixture_marker(data)
        and not launcher.ALLOW_FIXTURE_LAUNCHER
    ):
        raise Refusal(
            "launcher-fixture-refused", "owner", "that launcher is a test fixture, not a host"
        )
    return data  # type: ignore[no-any-return]


def _pin_launcher(
    ws: Workspace, run_id: str, sha256: str | None, data: bytes | None
) -> None:
    """Copy the launcher into the run store when it hashes to the named digest; never refuse."""
    if sha256 is None:
        return
    launcher = _supervisor("_supervisor_launcher.py")
    if data is not None and hashlib.sha256(data).hexdigest() == sha256:
        store = ws.git.ensure_store(run_id)
        with contextlib.suppress(OSError):
            launcher.install(store, data)
        if launcher.copy_matches(store, sha256) is not None:
            return
    ws.attempts.log_denial("launcher-pin-unmatched", "supervisor-launcher-pin")


def digest_refusal(code: str, detail: str) -> Refusal:
    """An approval-digest refusal for the given *code*, owned by ``owner``."""
    return Refusal(code, "owner", detail)


def _checkout_path(ws: Workspace) -> Path:
    """One reservation per pinned working-tree Git directory, shared across specs."""
    pins = ws.git.hardened.pins
    identity = hashlib.sha256(os.fsencode(pins.git_dir)).hexdigest()
    return pins.common_dir / f"agentbundle-checkout-{identity}.json"


def _checkout_record(ws: Workspace, path: Path) -> dict[str, Any] | None:
    """Read a bounded reservation; absent and released reservations are free."""
    fs = sibling("_file_safety.py")
    try:
        os.lstat(path)
    except FileNotFoundError:
        return None
    try:
        raw = fs.read_confined_regular_file(path.parent, path, max_bytes=16384)
        record = json.loads(raw)
        if record is None:
            return None
        if (not isinstance(record, dict)
                or set(record) != {"schema_version", "run_id", "spec_rel"}
                or type(record["schema_version"]) is not int or record["schema_version"] != 1
                or not isinstance(record["run_id"], str)
                or not isinstance(record["spec_rel"], str)):
            raise ValueError("invalid reservation")
        ws.git._store_rel(record["run_id"])
        parts = record["spec_rel"].split("/")
        if (any(part in ("", ".", "..") for part in parts)
                or "\\" in record["spec_rel"] or ":" in record["spec_rel"]):
            raise ValueError("invalid spec path")
        return record
    except (ValueError, TypeError, OSError, fs.UnsafeContentError) as exc:
        raise Refusal(
            "checkout-reserved", "controller", "checkout reservation is unreadable",
        ) from exc


def _write_checkout(path: Path, record: dict[str, Any] | None) -> None:
    """Replace the reservation through the confined mutation port under its lock."""
    cm = sibling("_confined_mutation.py")
    data = canonical_line(record) if record is not None else b"null\n"
    if os.path.lexists(path):
        cm.confined_atomic_replace(path.parent, path, data)
    else:
        cm.confined_create(path.parent, path, data)


@contextlib.contextmanager
def checkout_admission(
    ws: Workspace, *, allow_primary_checkout: bool, reserve: bool = True,
) -> Generator[None, None, None]:
    """Serialize the whole start transition across specs before reading checkout state."""
    pins = ws.git.hardened.pins
    if pins.git_dir == pins.common_dir and not allow_primary_checkout:
        raise Refusal(
            "checkout-not-isolated", "controller",
            "start requires a linked worktree; --allow-primary-checkout overrides this check",
        )
    path = _checkout_path(ws)
    with sibling("_statelock.py").exclusive(
        path, timeout=float(ws.policy["run_lock_timeout_seconds"]),
        stale_after=float(ws.policy["run_lock_stale_seconds"]),
    ):
        ws.git.hardened.verify_control_state()
        record = _checkout_record(ws, path)
        # A different spec may have advanced HEAD while this process waited.
        ws.git.fresh_head()
        approvals = ws.approvals()
        run_id = approvals[0]["run_id"] if approvals else "run-" + hashlib.sha256(
            f"{ws.spec_rel}\0{ws.git.head()}".encode()
        ).hexdigest()[:16]
        if record is not None:
            store = ws.git._store_dir(record["run_id"])
            try:
                os.lstat(store)
            except FileNotFoundError:
                record = None
            else:
                sibling("_file_safety.py").validate_confined_directory(pins.git_dir, store)
        if record is not None and (
            record["run_id"] != run_id or record["spec_rel"] != ws.spec_rel
        ):
            sibling("_file_safety.py").validate_confined_directory(
                ws.root, ws.root / record["spec_rel"],
            )
            owner = Workspace(ws.root, record["spec_rel"])
            loop = _supervisor("_supervisor_loop.py")
            state = loop.derive(owner)
            if state.refusal is not None or not loop.is_terminal(owner, state):
                raise Refusal(
                    "checkout-reserved", "controller",
                    f"checkout is reserved by {record['run_id']} ({record['spec_rel']})",
                )
        if reserve:
            _write_checkout(path, {"schema_version": 1, "run_id": run_id, "spec_rel": ws.spec_rel})
        yield


def release_checkout(ws: Workspace, run_id: str) -> None:
    """Release only this run's reservation when its CLI transition reaches terminal."""
    path = _checkout_path(ws)
    if not os.path.lexists(path):
        return  # Runs admitted by older scripts have no reservation.
    with sibling("_statelock.py").exclusive(
        path, timeout=float(ws.policy["run_lock_timeout_seconds"]),
        stale_after=float(ws.policy["run_lock_stale_seconds"]),
    ):
        ws.git.hardened.verify_control_state()
        record = _checkout_record(ws, path)
        if record is not None and record["run_id"] == run_id and record["spec_rel"] == ws.spec_rel:
            with ws.run_lock():
                ws.git.fresh_head()
                loop = _supervisor("_supervisor_loop.py")
                state = loop.derive(ws)
                if (state.run_id == run_id and state.refusal is None
                        and loop.is_terminal(ws, state)):
                    _write_checkout(path, None)


def start(
    ws: Workspace,
    *,
    intent: str,
    code_trust: str,
    authority_ref: str,
    review_authority_ref: str,
    review_budget: dict[str, Any] | None = None,
    allow_primary_checkout: bool = False,
    prechecked: Prechecked | None = None,
    launcher_sha256: str | None = None,
    launcher_path: str | None = None,
) -> dict[str, Any]:
    """Admit the approved pair; under ``spec-plan`` also commit the terminal step.

    A pair is recorded only from the bytes *prechecked* verified against the approved
    digests; the ``current`` answer needs and compares no digest.

    *launcher_sha256* is the digest the owner's own approval answer names for the run's
    launcher, recorded in the approval line. The first admission copies the file at
    *launcher_path* into the run store when its bytes hash to that digest; a named digest
    with no matching file pins nothing and records a security event, and never refuses. A
    launcher file that carries the test fixture's marker refuses ``launcher-fixture-refused``.
    """
    ws.attempts.guard("start")
    _supervisor("_supervisor_concurrent.py").recover(ws)
    roles = ws.policy["authority_roles"]
    if not check_authority_ref(authority_ref, roles["start_authority_ref"]):
        raise Refusal(
            "invalid-authority-ref",
            "owner",
            f"--authority-ref must be {roles['start_authority_ref']}[:<hex>]",
        )
    if not check_authority_ref(review_authority_ref, roles["start_review_authority_ref"]):
        raise Refusal(
            "invalid-authority-ref",
            "owner",
            f"--review-authority-ref must be {roles['start_review_authority_ref']}[:<hex>]",
        )
    if intent not in INTENTS or code_trust not in CODE_TRUST:
        raise Refusal("invalid-argument", "owner", "unknown intent or code-trust value")
    refuse_untrusted_on_unsafe_host(code_trust)
    check_git_config(ws)
    launcher_data = _read_launcher(ws, launcher_path)
    spec_text, plan_text = ws.spec_text(), ws.plan_text()
    _status_refusals(ws, spec_text, plan_text, intent)
    refs, _cited = ws.envelope(spec_text)
    acceptance = sibling("_acceptance.py")
    envelope = acceptance.derive_envelope(refs)
    approvals = ws.approvals()
    head = ws.git.head()
    product_ref: str | None = None
    if approvals:
        run_id = approvals[0]["run_id"]
        base = approvals[0]["base"]
        latest = approvals[-1]
        _supervisor("_supervisor_recovery.py").reconcile(ws)
        commits = ws.git.supervisor_commits(run_id)
        # While history awaits the owner, nothing is written to the working tree: a lag
        # sync to a commit the run may be told to discard would strand its delivery copies.
        if ws.divergence is not None and ws.divergence.step is not None:
            # An unrecorded commit on the recorded value: like every verb but status, refuse.
            raise _supervisor("_supervisor_recovery.py").unadopted(ws)
        foreign = (
            ws.git.sync(commits[-1].sha if commits else None) if ws.divergence is None else []
        )
        if foreign:
            raise Refusal("foreign-delivery-edit", "controller", ", ".join(foreign))
        if (
            latest["envelope"]["envelope_fingerprint"] == envelope["envelope_fingerprint"]
            and latest["terminal_intent"] == intent
            and latest["code_trust"] == code_trust
        ):
            if intent == "spec-plan":
                if ws.divergence is not None:
                    raise _supervisor("_supervisor_recovery.py").unadopted(ws)
                _supervisor("_supervisor_loop.py").commit_terminal(ws, run_id)
            return {"status": "current", "run_id": run_id, "sequence": latest["sequence"]}
    else:
        run_id = "run-" + hashlib.sha256(f"{ws.spec_rel}\0{head}".encode()).hexdigest()[:16]
        base = head
        product_ref = ws.git.new_product_name(run_id)
    if approvals and ws.divergence is not None:
        raise _supervisor("_supervisor_recovery.py").unadopted(ws)
    if (
        prechecked is None
        or prechecked.spec_bytes is None
        or prechecked.plan_bytes is None
        or prechecked.fingerprint != envelope["envelope_fingerprint"]
        or prechecked.intent != intent
        or prechecked.code_trust != code_trust
    ):
        raise digest_refusal(
            "approval-digest-required",
            "the approved digests were not checked against the state this start would record; "
            "run start again with --approved-spec-digest and --approved-plan-digest",
        )
    sequence = len(approvals) + 1
    pi = sibling("_policy_import.py")
    guards = pi._guards()
    try:
        spec_digest = guards._sha256_canonical_text(
            prechecked.spec_bytes.decode("utf-8"), artifact_name="spec.md"
        )
        plan_digest = guards._sha256_canonical_text(
            prechecked.plan_bytes.decode("utf-8"), artifact_name="plan.md"
        )
    except (ValueError, ImportError) as exc:
        raise Refusal("invalid-approval-record", "skill maintainer", "digest failed") from exc
    issuer, grant = ws.grant(["delivery/policy-import"])
    try:
        approval, review = pi.import_policy(
            spec_path=ws.spec_path,
            plan_path=ws.plan_path,
            refs=refs,
            terminal_intent=intent,
            writer_grant=grant,
            issuer=issuer,
            audit_sink=ws.local.security_sink(),
            store=pi.ImportStore(),
            approval_identity=authority_ref,
            approval_role=roles["start_authority_ref"],
            reviewer_identity=review_authority_ref,
            reviewer_role=roles["start_review_authority_ref"],
            approved_spec_digest=spec_digest,
            approved_plan_digest=plan_digest,
            approved_envelope_fingerprint=envelope["envelope_fingerprint"],
        )
    except pi.PolicyImportRefused as exc:
        if exc.denial_code in ("denied-spec-digest-mismatch", "denied-plan-digest-mismatch"):
            raise digest_refusal(
                "approval-digest-mismatch", "an artifact changed after its digest was checked"
            ) from exc
        raise Refusal(exc.denial_code, "owner", "policy import refused") from exc
    when = ws.clock()
    seed = hashlib.sha256(f"{run_id}:{sequence}".encode()).hexdigest()
    if not approvals and review_budget is None:
        review_budget = _supervisor("_supervisor_loop.py").prepare_review_budget(ws, None)
    line = {
        "run_id": run_id,
        "sequence": sequence,
        "base": base,
        "code_trust": code_trust,
        "terminal_intent": intent,
        "authority_ref": authority_ref,
        "review_authority_ref": review_authority_ref,
        "allow_primary_checkout": allow_primary_checkout,
        "completion_protocol": 1,
        **({"review_budget": review_budget} if not approvals else {}),
        **({"launcher_sha256": launcher_sha256} if launcher_sha256 else {}),
        "envelope": envelope,
        "approval": _identified(
            approval, "approval_id", f"appr-{seed[:24]}", when, pi.validate_approval_dict
        ),
        "initial_plan_review": _identified(
            review, "review_id", f"rev-{seed[24:48]}", when, pi.validate_initial_review_dict
        ),
    }
    # The last read before the commit: the recorded digests describe these bytes only.
    if (
        artifact_bytes(ws, "spec.md") != prechecked.spec_bytes
        or artifact_bytes(ws, "plan.md") != prechecked.plan_bytes
    ):
        raise digest_refusal(
            "approval-digest-mismatch", "spec.md or plan.md changed after its digest was checked"
        )
    ws.git.build_commit(
        run_id=run_id,
        step=f"approval:{sequence}",
        operation="approval",
        trailers={"Supervisor-Product-Ref": product_ref} if product_ref else None,
        appends={"approvals.jsonl": canonical_line(line)},
        summary=f"admit approval pair {sequence}",
        create_ref=product_ref,
    )
    if not approvals:
        loop = _supervisor("_supervisor_loop.py")
        loop.save_review_budget(ws, loop.State(run_id=run_id, review_budget=review_budget))
        # Only an admitted start records the installed supervisor's digests, once.
        ws.attempts.pin(run_id)
        _pin_launcher(ws, run_id, launcher_sha256, launcher_data)
    result = {"status": "admitted", "run_id": run_id, "sequence": sequence}
    if intent == "spec-plan":
        loop = _supervisor("_supervisor_loop.py")
        loop.commit_terminal(ws, run_id)
        result["status"] = "terminal"
    return result
