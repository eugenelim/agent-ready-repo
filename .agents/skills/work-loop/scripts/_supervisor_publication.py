"""Content-bound completion for read-only publication checkouts.

The live supervisor keeps its checkpoint protocol. This module records terminal
content in that same transaction and checks it without replaying Git ancestry.
A committed binding is evidence consistency, not a signature or run authority.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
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


NAME = "completion.jsonl"
_MAX_BYTES = 1024 * 1024
_FIELDS = {"schema_version", "run_id", "terminal_intent", "receipt_id",
           "acceptance_fingerprint", "content_fingerprint"}
_HEX = re.compile(r"[0-9a-f]{64}")


def _refuse(detail: str) -> None:
    """Refuse a damaged binding without falling back to commit trailers."""
    raise _supervisor("_supervisor_admission.py").Refusal(
        "invalid-completion-record", "controller", detail,
    )


def _canonical(ws: Any, name: str, data: bytes) -> str:
    """Use the approval contract's existing progress normalization."""
    guards = _supervisor("_supervisor_loop.py").sibling("_loop_guards.py")
    text = guards.canonical_contract(data.decode("utf-8"), ac_section_only=name == "spec.md")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fingerprint(ws: Any, *, evidence: bytes | None = None) -> str:
    """Bind paths, modes and objects, including the pending terminal evidence append."""
    entries = ws.git.tree_modes()
    entries.pop(f"{ws.git.delivery_rel}/{NAME}", None)
    for name in ("spec.md", "plan.md"):
        path = f"{ws.spec_rel}/{name}"
        mode, _oid = entries[path]
        entries[path] = (mode, _canonical(ws, name, ws.git.show(path)))
    if evidence is not None:
        oid = ws.git.text("hash-object", "--stdin", stdin=evidence).strip()
        entries[f"{ws.git.delivery_rel}/evidence.jsonl"] = ("100644", oid)
    manifest = json.dumps(sorted(entries.items()), separators=(",", ":")).encode()
    return hashlib.sha256(manifest).hexdigest()


def terminal_record(ws: Any, state: Any, receipt: dict[str, Any], evidence: bytes) -> bytes:
    """Create the terminal binding for the final evidence bytes before the atomic commit."""
    acceptance = (_supervisor("_supervisor_readiness.py").delivery_subject(ws, state)[
        "acceptance_fingerprint"] if state.intent == "code" else None)
    record = {
        "schema_version": 1,
        "run_id": state.run_id,
        "terminal_intent": state.intent,
        "receipt_id": receipt["receipt_id"],
        "acceptance_fingerprint": acceptance,
        "content_fingerprint": fingerprint(ws, evidence=ws.evidence_bytes() + evidence),
    }
    encoded = _supervisor("_supervisor_admission.py").canonical_line(record)
    previous = ws.git.show(f"{ws.git.delivery_rel}/{NAME}") or b""
    if len(previous) + len(encoded) > _MAX_BYTES:
        _refuse("completion log would exceed its byte limit")
    return encoded


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject duplicate keys rather than accepting an ambiguous record."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _read(raw: bytes, run_id: str) -> list[dict[str, Any]]:
    """Validate the complete bounded append-only log."""
    if not raw or len(raw) > _MAX_BYTES or not raw.endswith(b"\n"):
        _refuse("completion log is empty, truncated or oversized")
    records: list[dict[str, Any]] = []
    try:
        for line in raw.splitlines():
            record = json.loads(line, object_pairs_hook=_object)
            if (not isinstance(record, dict) or set(record) != _FIELDS
                    or type(record["schema_version"]) is not int or record["schema_version"] != 1
                    or record["run_id"] != run_id
                    or record["terminal_intent"] not in ("code", "spec-plan")
                    or not isinstance(record["receipt_id"], str)
                    or not record["receipt_id"].startswith(f"{run_id}:terminal:")
                    or not isinstance(record["content_fingerprint"], str)
                    or not _HEX.fullmatch(record["content_fingerprint"])):
                raise ValueError("invalid fields")
            acceptance = record["acceptance_fingerprint"]
            if ((record["terminal_intent"] == "code" and
                 (not isinstance(acceptance, str) or not _HEX.fullmatch(acceptance)))
                    or (record["terminal_intent"] == "spec-plan" and acceptance is not None)):
                raise ValueError("invalid acceptance identity")
            records.append(record)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        _refuse("completion log has an invalid schema or record")
    return records


def _receipts(ws: Any) -> list[dict[str, Any]]:
    """Read complete, schema-valid evidence without repairing or dropping a torn tail."""
    loop = _supervisor("_supervisor_loop.py")
    raw = ws.evidence_bytes()
    if raw and not raw.endswith(b"\n"):
        raise loop.Refusal("malformed-record", "controller", "published evidence is truncated")
    records = loop._evidence_receipts(ws)
    validator = loop.sibling("_evidence_store.py").validate_receipt_dict
    if any(not validator(record)[0] for record in records):
        raise loop.Refusal("malformed-record", "controller", "published receipt is malformed")
    return records


def _check_links(records: list[dict[str, Any]], receipts: list[dict[str, Any]],
                 run_id: str) -> dict[str, Any]:
    """Validate every completion link independently of whether its content is current."""
    loop = _supervisor("_supervisor_loop.py")
    terminals = {r["receipt_id"]: r for r in receipts
                 if r["observation"]["type"] == "terminal"
                 and r["producer"]["identity"] == run_id}
    for record in records:
        terminal = terminals.get(record["receipt_id"])
        if (terminal is None or terminal["outcome"] != "terminal"
                or terminal["producer"]["class"] != loop.PRODUCER_CLASS
                or terminal["lineage"]["criterion_ref"] != "run:terminal"
                or terminal["selector"]["term"] != "terminal"
                or (record["terminal_intent"] == "code" and
                    f":acceptance:{record['acceptance_fingerprint']}"
                    not in record["receipt_id"])):
            _refuse("completion does not match its terminal evidence")
    if not terminals or records[-1]["receipt_id"] != next(reversed(terminals)):
        _refuse("completion does not name the latest terminal evidence")
    return terminals[records[-1]["receipt_id"]]


def _working_matches(ws: Any) -> bool:
    """Allow only canonical progress edits among tracked working-tree changes."""
    paths = ws.git.run("diff", "--name-only", "-z", "HEAD", "--").split(b"\0")
    for raw in filter(None, paths):
        path = raw.decode("utf-8", "surrogateescape")
        if path not in (f"{ws.spec_rel}/spec.md", f"{ws.spec_rel}/plan.md"):
            return False
        name = path.rsplit("/", 1)[1]
        data = ws.git.read_working(path)
        if data is None or _canonical(ws, name, data) != _canonical(ws, name, ws.git.show(path)):
            return False
        # Content normalization never hides a file-type or executable-bit change.
        if ws.git.run("diff", "--summary", "HEAD", "--", path):
            return False
    return True


def status(ws: Any) -> dict[str, Any] | None:
    """Read portable completion only when there is no local run store; never recover."""
    approvals = ws.approvals()
    if not approvals or not ws.attempts._store_absent(approvals[0]["run_id"]):
        return None
    run_id = approvals[0]["run_id"]
    if any("completion_protocol" in approval and
           (type(approval["completion_protocol"]) is not int or
            approval["completion_protocol"] != 1) for approval in approvals):
        _refuse("approval names an unsupported completion protocol")
    path = f"{ws.git.delivery_rel}/{NAME}"
    entry = ws.git.tree_modes().get(path)
    if entry is None:
        if any(a.get("completion_protocol") == 1 for a in approvals) and any(
            r["observation"]["type"] == "terminal" for r in _receipts(ws)
        ):
            _refuse("terminal run is missing its completion log")
        return None
    if entry[0] != "100644":
        _refuse("completion log must be a non-executable regular file")
    if int(ws.git.text("cat-file", "-s", entry[1])) > _MAX_BYTES:
        _refuse("completion log exceeds its byte limit")
    raw = ws.git.show(path)
    records = _read(raw, run_id)
    record = records[-1]
    if record["terminal_intent"] != approvals[-1]["terminal_intent"]:
        _refuse("completion intent differs from its approval")
    receipts = _receipts(ws)
    terminal = _check_links(records, receipts, run_id)
    try:
        current = record["content_fingerprint"] == fingerprint(ws) and _working_matches(ws)
    except (KeyError, UnicodeError):
        current = False
    if current and terminal["acceptance_fingerprint"] != ws.git.product_tree():
        _refuse("completion does not match its terminal product")
    return {
        "run": {"run_id": run_id, "active": False, "stage": "terminal" if current else "gating",
                "gate_pending": False, "gate_question": "", "refusal": {},
                "review_budget": None},
        "terminal": current,
        "publication": {"status": "current" if current else "stale", "resumable": False,
                        "review_accounting": "unavailable"},
        "readiness": {"ready": current,
                      "acceptance_fingerprint": record["acceptance_fingerprint"]},
        "retry_count": sum(r["observation"]["type"] == "task-gate" and r["outcome"] == "fail"
                           and r["producer"]["identity"] == run_id for r in receipts),
        "retry_cap": int(ws.policy["implementation_retry_cap"]),
        "request": None, "refusal": {}, "recovery_decisions": [], "recovery_leftovers": [],
    }
