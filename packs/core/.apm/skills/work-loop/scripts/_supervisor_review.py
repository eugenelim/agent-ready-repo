"""_supervisor_review — reviewer selection, the policy resolver, and review dispositions.

``review-rules.json`` lists every reviewer role with its roster text and its
obligation. The trusted controller answers a selection request with the
conditional roles it selects and the ones it omits, each omission with a reason;
the supervisor commits that answer as one ``delivery/review-selections.jsonl``
line per delivery subject and changed-path digest. The resolver turns the rules
and that record into one ``review-policy``.

A role is mandatory when selected unless ``SKILL.md`` allows a named skip
(``mandatory_when`` is ``always``, ``selected``, or ``never``). Every refusal
names its code and none of them resolves a role as optional: a missing file, a
value outside a closed set, a selection line that does not parse, or a repeated
key without an owner ``reselect-review`` decision leaves the review stage
unsatisfied.

The review stage closes from structured review readiness alone. This module adds
the dispositions that stage owns: ``repair-request`` for a supported material
finding, ``fixed-by`` after a fresh report for the replacement subject no longer
carries it, and ``accept-risk`` only from an admitted ``risk-owner`` decision.
Every record goes through ``_review_disposition.append_finding_disposition`` into
the ``_evidence_store`` evidence log.

Standard library only. Python 3.11+.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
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


_admission = _supervisor("_supervisor_admission.py")
Refusal = _admission.Refusal

__all__ = [
    "RULES_PATH",
    "SELECTIONS_FILE",
    "DECISIONS_FILE",
    "ANCHORS_FILE",
    "anchor_facts",
    "anchor_record",
    "anchor_records",
    "latest_anchor",
    "parse_anchors",
    "SUPERVISOR_ROLE",
    "Selection",
    "accept_risk_evidence",
    "accept_risk_writer",
    "admit_decision",
    "admit_selection",
    "CAP_REASON",
    "CAP_REASONS",
    "STALL_REASON",
    "cap_answers",
    "cap_ref",
    "Protection",
    "check_protection",
    "protection",
    "resolved_roles",
    "glob_match",
    "PROTECTED_CLASSES",
    "candidates",
    "current_policy",
    "load_rules",
    "record_dispositions",
    "resolve_policy",
    "selection_key",
    "selection_status",
]

RULES_PATH = _SCRIPTS_DIR.parent / "review-rules.json"
SELECTIONS_FILE = "review-selections.jsonl"
DECISIONS_FILE = "review-decisions.jsonl"
ANCHORS_FILE = "review-anchors.jsonl"
SUPERVISOR_ROLE = "work-supervisor"
_MAX_BYTES = 4 * 1024 * 1024
_ROLE_RE = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
_KEY_RE = re.compile(r"[0-9a-f]{64}")
MODES = ("light", "full")
ROLE_KINDS = ("always", "conditional")
MANDATORY_WHEN = ("always", "selected", "never")
DECISIONS = ("reselect-review", "accept-risk", "extend-review")
# The decisions each human-decision reason takes; extend-review belongs to review-cap and
# review-stall, which share one answer set.
_REASON_DECISIONS = {
    "review-not-eligible": ("reselect-review", "accept-risk"),
    "review-cap": ("reselect-review", "accept-risk", "extend-review"),
    "review-stall": ("reselect-review", "accept-risk", "extend-review"),
}
CAP_REASON = "review-cap"
STALL_REASON = "review-stall"
# The reasons whose request lists ``cap_ref`` finding references and counts as a cap answer.
CAP_REASONS = (CAP_REASON, STALL_REASON)
# The protected risk classes a selection may declare; each maps to one reviewer.
PROTECTED_CLASSES = (
    "security-boundary",
    "data-durability",
    "migration",
    "public-interface",
    "irreversible-operation",
)
_ALLOWLIST_FIELDS = frozenset({"globs", "instruction_names"})
_ROLE_FIELDS = frozenset({
    "role", "kind", "condition", "mode_limit", "boundary", "fallback", "mandatory_when"
})
_SELECTION_FIELDS = frozenset({
    "run_id", "sequence", "selection_key", "selected", "omitted", "authority_ref", "authorized_by",
    "protected_classes", "review_tier",
})
_ANCHOR_FIELDS = frozenset({
    "run_id", "round", "review_subject_fingerprint", "review_policy_fingerprint",
    "anchor_result", "run_base", "changed_paths", "patch_ids",
})
# `git patch-id --verbatim` first shipped in Git 2.39.
_VERBATIM_GIT = (2, 39)
_DECISION_FIELDS = frozenset({
    "run_id", "request_id", "decision", "authority_ref", "selection_key", "finding_ids"
})


def _reject_constant(name: str) -> None:
    raise ValueError(f"non-finite JSON constant {name}")


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


# ── the rules ───────────────────────────────────────────────────────────────


def _invalid_rules(detail: str) -> Refusal:
    return Refusal("review-rules-invalid", "skill maintainer", detail)


def load_rules(path: Path | None = None) -> dict[str, Any]:
    """Read and validate the review rules; every defect refuses ``review-rules-invalid``."""
    target = path or RULES_PATH
    try:
        info = os.lstat(target)
        if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_BYTES:
            raise _invalid_rules("review-rules.json is not a bounded regular file")
        data = json.loads(target.read_bytes().decode("utf-8"), parse_constant=_reject_constant)
    except (OSError, ValueError, RecursionError) as exc:
        raise _invalid_rules(f"review-rules.json is unreadable: {type(exc).__name__}") from exc
    return validate_rules(data)


def validate_rules(data: object) -> dict[str, Any]:
    """Check the closed shape and value sets of a parsed rules document."""
    if not isinstance(data, dict):
        raise _invalid_rules("review-rules.json is not an object")
    if not _text(data.get("rules_version")):
        raise _invalid_rules("rules_version is missing")
    cap = data.get("max_review_retries")
    if isinstance(cap, bool) or not isinstance(cap, int) or cap < 0:
        raise _invalid_rules("max_review_retries is not a non-negative integer")
    if not isinstance(data.get("high_risk_definition"), str):
        raise _invalid_rules("high_risk_definition is missing")
    roles = data.get("roles")
    if not isinstance(roles, list) or not roles:
        raise _invalid_rules("roles is not a non-empty list")
    seen: set[str] = set()
    for entry in roles:
        if not isinstance(entry, dict) or set(entry) != _ROLE_FIELDS:
            raise _invalid_rules("a role entry does not hold exactly the role fields")
        name = entry["role"]
        if not isinstance(name, str) or not _ROLE_RE.fullmatch(name) or name in seen:
            raise _invalid_rules(f"role name {name!r} is malformed or repeated")
        seen.add(name)
        if entry["kind"] not in ROLE_KINDS:
            raise _invalid_rules(f"{name}: kind {entry['kind']!r} is outside {ROLE_KINDS}")
        if entry["mandatory_when"] not in MANDATORY_WHEN:
            raise _invalid_rules(
                f"{name}: mandatory_when {entry['mandatory_when']!r} is outside {MANDATORY_WHEN}"
            )
        if (entry["kind"] == "always") != (entry["mandatory_when"] == "always"):
            raise _invalid_rules(f"{name}: kind always and mandatory_when always go together")
        limit = entry["mode_limit"]
        if (
            not isinstance(limit, list)
            or not limit
            or len(set(limit)) != len(limit)
            or any(mode not in MODES for mode in limit)
        ):
            raise _invalid_rules(f"{name}: mode_limit is not a non-empty subset of {MODES}")
        for text_field in ("condition", "boundary", "fallback"):
            if not isinstance(entry[text_field], str):
                raise _invalid_rules(f"{name}: {text_field} is not a string")
    if not any(entry["kind"] == "always" for entry in roles):
        raise _invalid_rules("no role is always selected")
    _validate_tier_rules(data, seen)
    return data


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _text_list(value: object) -> bool:
    return isinstance(value, list) and bool(value) and all(_text(item) for item in value)


def glob_match(pattern: str, path: str) -> bool:
    """Match a POSIX path against a glob whose ``*`` never crosses ``/``.

    A ``**`` segment matches zero or more whole segments; every other segment
    matches one path segment with ``fnmatch`` rules, case-sensitively.
    """
    return bool(_supervisor("_review_tiers.py").glob_match(pattern, path))


def _validate_tier_rules(data: dict[str, Any], roles: set[str]) -> None:
    """Check the review-tier keys: the round cap, the minor-fix limit, the allowlist, the map."""
    for key in ("code_review_round_cap", "minor_fix_max_lines"):
        if not _positive_int(data.get(key)):
            raise _invalid_rules(f"{key} is not a positive integer")
    if not isinstance(data.get("wording_only_enabled"), bool):
        raise _invalid_rules("wording_only_enabled is not a boolean")
    allowlist = data.get("prose_allowlist")
    if (
        not isinstance(allowlist, dict)
        or set(allowlist) != _ALLOWLIST_FIELDS
        or not all(_text_list(allowlist[field]) for field in _ALLOWLIST_FIELDS)
    ):
        raise _invalid_rules("prose_allowlist does not hold non-empty globs and instruction_names")
    mapping = data.get("protected_class_reviewers")
    if not isinstance(mapping, dict) or set(mapping) != set(PROTECTED_CLASSES):
        raise _invalid_rules("protected_class_reviewers does not map exactly the five classes")
    for name, role in mapping.items():
        if role not in roles:
            raise _invalid_rules(f"protected class {name} maps to unknown role {role!r}")


def _in_full_mode(entry: dict[str, Any]) -> bool:
    return "full" in entry["mode_limit"]


def candidates(rules: dict[str, Any]) -> list[str]:
    """The conditional roles the controller selects or omits in full mode, in rules order."""
    return [
        e["role"] for e in rules["roles"] if e["kind"] == "conditional" and _in_full_mode(e)
    ]


# ── the selection record ────────────────────────────────────────────────────


def selection_key(subject_fp: str, changed_paths: list[str]) -> str:
    """The delivery subject plus a digest of the sorted changed paths, as one sha256."""
    paths = hashlib.sha256("\0".join(sorted(changed_paths)).encode("utf-8")).hexdigest()
    return hashlib.sha256(f"{subject_fp}\0{paths}".encode()).hexdigest()


def _invalid_selection(detail: str) -> Refusal:
    return Refusal("review-selection-invalid", "controller", detail)


def check_selection(
    rules: dict[str, Any], selection: object
) -> tuple[list[str], list[dict[str, str]]]:
    """Validate a selection against the rules; return its ``(selected, omitted)`` in rules order.

    Every candidate role is either selected or omitted with a reason. A role the
    rules do not list, an always-selected role, a role the full mode does not
    allow, and a role named twice are all refused.
    """
    if not isinstance(selection, dict):
        raise _invalid_selection("the selection is not an object")
    selected, omitted = selection.get("selected"), selection.get("omitted")
    if not isinstance(selected, list) or not isinstance(omitted, list):
        raise _invalid_selection("selected and omitted must be lists")
    known = {e["role"] for e in rules["roles"]}
    allowed = set(candidates(rules))
    chosen: set[str] = set()
    for role in selected:
        if not isinstance(role, str) or role not in known:
            raise _invalid_selection(f"{role!r} is not a role in review-rules.json")
        if role not in allowed:
            raise _invalid_selection(f"{role} is not a conditional role the full mode selects")
        if role in chosen:
            raise _invalid_selection(f"{role} is selected twice")
        chosen.add(role)
    reasons: dict[str, str] = {}
    for item in omitted:
        if not isinstance(item, dict) or set(item) != {"role", "reason"}:
            raise _invalid_selection("an omission holds exactly a role and a reason")
        role = item["role"]
        if not isinstance(role, str) or role not in known:
            raise _invalid_selection(f"{role!r} is not a role in review-rules.json")
        if role not in allowed:
            raise _invalid_selection(f"{role} is not a conditional role the full mode selects")
        if not _text(item["reason"]):
            raise _invalid_selection(f"the omission of {role} carries no reason")
        if role in chosen or role in reasons:
            raise _invalid_selection(f"{role} is named twice")
        reasons[role] = item["reason"]
    missing = sorted(allowed - chosen - set(reasons))
    if missing:
        raise _invalid_selection("omitted without a reason: " + ", ".join(missing))
    order = candidates(rules)
    return (
        [r for r in order if r in chosen],
        [{"role": r, "reason": reasons[r]} for r in order if r in reasons],
    )


@dataclass(frozen=True)
class Protection:
    """What one selection declares about protected risk.

    ``classes`` is ``None`` for a record written before the field existed:
    protection unknown, which classifies every subject ``full`` and is never capped.
    """

    classes: tuple[str, ...] | None
    roles: frozenset[str]

    @property
    def unknown(self) -> bool:
        """True for a pre-release record that declares nothing."""
        return self.classes is None

    @property
    def protected(self) -> bool:
        """True when the unit is protected: a declared class, or protection unknown."""
        return self.classes is None or bool(self.classes)


def resolved_roles(rules: dict[str, Any], selected: list[str]) -> set[str]:
    """The always-selected full-mode roles plus the selected ones."""
    chosen = set(selected)
    return {
        e["role"]
        for e in rules["roles"]
        if _in_full_mode(e) and (e["kind"] == "always" or e["role"] in chosen)
    }


def check_protection(
    rules: dict[str, Any], selection: dict[str, Any], selected: list[str], *, required: bool
) -> tuple[str, ...] | None:
    """Validate ``protected_classes`` and ``review_tier``; return the sorted classes.

    A controller's answer must declare ``protected_classes`` (``required``); a
    stored line may omit it, which returns ``None``. Every declared class must map
    to a reviewer in the resolved policy, and selecting ``security-reviewer``
    requires ``security-boundary``.
    """
    tier = selection.get("review_tier", "full")
    if tier != "full":
        raise _invalid_selection("review_tier accepts only full")
    if "protected_classes" not in selection:
        if required:
            raise _invalid_selection("the selection declares no protected_classes")
        return None
    classes = selection["protected_classes"]
    if (
        not isinstance(classes, list)
        or len(set(classes)) != len(classes)
        or any(c not in PROTECTED_CLASSES for c in classes)
    ):
        raise _invalid_selection("protected_classes holds a token outside the five classes")
    roles = resolved_roles(rules, selected)
    mapping = rules["protected_class_reviewers"]
    for name in classes:
        if mapping[name] not in roles:
            raise _invalid_selection(
                f"protected class {name} needs {mapping[name]}, "
                "which the selection does not resolve"
            )
    if "security-reviewer" in selected and "security-boundary" not in classes:
        raise _invalid_selection("security-reviewer is selected without security-boundary")
    return tuple(sorted(classes))


def protection(rules: dict[str, Any], record: dict[str, Any]) -> Protection:
    """The protection a stored selection record declares."""
    selected, _omitted = check_selection(rules, record)
    classes = check_protection(rules, record, selected, required=False)
    mapping = rules["protected_class_reviewers"]
    return Protection(classes, frozenset(mapping[c] for c in classes or ()))


def resolve_policy(rules: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    """The ``review-policy`` for the rules and one selection record.

    Every always role comes from the rules, then each selected role; a role is
    ``mandatory`` when ``mandatory_when`` is ``always`` or ``selected`` and
    ``optional`` only when the rules allow a named skip (``never``).
    """
    selected, _omitted = check_selection(rules, record)
    chosen = set(selected)
    roles = [
        {
            "role": e["role"],
            "kind": "optional" if e["mandatory_when"] == "never" else "mandatory",
        }
        for e in rules["roles"]
        if _in_full_mode(e) and (e["kind"] == "always" or e["role"] in chosen)
    ]
    ordered = [[r["role"], r["kind"]] for r in roles]
    body: dict[str, Any] = {"rules_version": rules["rules_version"], "roles": ordered}
    # A record written before protected classes existed keeps its fingerprint.
    if "protected_classes" in record:
        found = protection(rules, record)
        body["protected_classes"] = sorted(found.classes or ())
        body["protected_roles"] = sorted(found.roles)
    identity = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return {
        "policy_id": "work-supervisor-review-rules",
        "policy_version": rules["rules_version"],
        "review_policy_fingerprint": "review-policy-sha256:"
        + hashlib.sha256(identity.encode("utf-8")).hexdigest(),
        "selector": "work-supervisor-review-rules",
        "roles": roles,
        "waivers": [],
    }


def _lines(
    raw: bytes, name: str, fields: frozenset[str], required: frozenset[str], code: str
) -> list[dict[str, Any]]:
    """Parse a committed ``delivery/`` jsonl file into closed-shape records."""
    if raw and not raw.endswith(b"\n"):
        raise Refusal(code, "controller", f"{name} ends in a truncated line")
    records = []
    for number, text in enumerate(raw.splitlines(), 1):
        if not text.strip():
            continue
        try:
            line = json.loads(text)
        except ValueError:
            line = None
        if not isinstance(line, dict) or not required <= set(line) <= fields:
            raise Refusal(code, "controller", f"{name} line {number} is malformed")
        records.append(line)
    return records


def parse_selections(raw: bytes) -> list[dict[str, Any]]:
    """The records in ``delivery/review-selections.jsonl``; a bad line refuses."""
    records = _lines(
        raw,
        SELECTIONS_FILE,
        _SELECTION_FIELDS,
        frozenset({"selection_key", "selected", "omitted", "authority_ref"}),
        "review-selection-invalid",
    )
    for number, line in enumerate(records, 1):
        if (
            not isinstance(line["selection_key"], str)
            or not _KEY_RE.fullmatch(line["selection_key"])
            or not isinstance(line["selected"], list)
            or not isinstance(line["omitted"], list)
            or not _text(line["authority_ref"])
        ):
            raise _invalid_selection(f"{SELECTIONS_FILE} line {number} is malformed")
    return records


def parse_decisions(raw: bytes) -> list[dict[str, Any]]:
    """The records in ``delivery/review-decisions.jsonl``; a bad line refuses."""
    records = _lines(
        raw,
        DECISIONS_FILE,
        _DECISION_FIELDS,
        frozenset({"request_id", "decision", "authority_ref"}),
        "review-decision-invalid",
    )
    for number, line in enumerate(records, 1):
        if line["decision"] not in DECISIONS or not _text(line["authority_ref"]):
            raise Refusal(
                "review-decision-invalid",
                "controller",
                f"{DECISIONS_FILE} line {number} is malformed",
            )
    return records


def _invalid_anchor(detail: str) -> Refusal:
    return Refusal("review-anchor-invalid", "controller", detail)


def parse_anchors(raw: bytes) -> list[dict[str, Any]]:
    """The records in ``delivery/review-anchors.jsonl``; a bad line refuses."""
    records = _lines(
        raw, ANCHORS_FILE, _ANCHOR_FIELDS, _ANCHOR_FIELDS, "review-anchor-invalid"
    )
    for number, line in enumerate(records, 1):
        paths, ids, base = line["changed_paths"], line["patch_ids"], line["run_base"]
        ok = (
            _text(line["run_id"])
            and type(line["round"]) is int
            and line["round"] >= 1
            and _text(line["review_subject_fingerprint"])
            and _text(line["review_policy_fingerprint"])
            and _text(line["anchor_result"])
            and (base is None or _text(base))
            and isinstance(paths, list)
            and all(_text(p) for p in paths)
            and paths == sorted(set(paths))
            and (
                ids is None
                or (
                    isinstance(ids, dict)
                    and set(ids) == set(paths)
                    and all(v == "" or _text(v) for v in ids.values())
                )
            )
        )
        if not ok:
            raise _invalid_anchor(f"{ANCHORS_FILE} line {number} is malformed")
    return records


def anchor_record(
    git: Any,
    *,
    run_id: str,
    round_number: int,
    review_subject_fingerprint: str,
    review_policy_fingerprint: str,
    anchor_result: str,
    run_base: str | None,
    changed_paths: list[str],
) -> dict[str, Any]:
    """The anchor-facts line for one anchor round.

    ``patch_ids`` is ``None`` when *run_base* is unknown or Git predates
    ``patch-id --verbatim``, so a later classifier cannot call a rebase from it.
    A path whose diff from *run_base* is empty (touched, then restored) is recorded
    with the empty string, which ``parse_anchors`` accepts as "no change".
    """
    paths = sorted(set(changed_paths))
    patch_ids: dict[str, str] | None = None
    if run_base is not None and tuple(git.git_version()) >= _VERBATIM_GIT:
        patch_ids = {path: git.patch_id(run_base, anchor_result, path) for path in paths}
    return {
        "run_id": run_id,
        "round": round_number,
        "review_subject_fingerprint": review_subject_fingerprint,
        "review_policy_fingerprint": review_policy_fingerprint,
        "anchor_result": anchor_result,
        "run_base": run_base,
        "changed_paths": paths,
        "patch_ids": patch_ids,
    }


def anchor_records(ws: Any) -> list[dict[str, Any]]:
    """Every anchor-facts line recorded for the run, oldest first."""
    return parse_anchors(_delivery_bytes(ws, ANCHORS_FILE))


def anchor_facts(line: dict[str, Any]) -> Any:
    """The classifier's anchor facts for one parsed anchor line."""
    return _supervisor("_review_tiers.py").AnchorFacts(
        line["anchor_result"],
        line["run_base"],
        frozenset(line["changed_paths"]),
        line["patch_ids"],
    )


def latest_anchor(ws: Any) -> Any:
    """The classifier's anchor facts from the last recorded line, or ``None``.

    The classifier reads only this line, never the run's rewritten history.
    """
    records = parse_anchors(_delivery_bytes(ws, ANCHORS_FILE))
    return anchor_facts(records[-1]) if records else None


@dataclass
class Selection:
    """Where one selection key stands: its records, authorized repeats, and what is needed."""

    key: str
    records: list[dict[str, Any]] = field(default_factory=list)
    authorizing: list[str] = field(default_factory=list)
    unit: list[dict[str, Any]] = field(default_factory=list)

    @property
    def authorized(self) -> int:
        """How many owner ``reselect-review`` decisions name the key."""
        return len(self.authorizing)

    @property
    def required(self) -> bool:
        """True while the key has no record, or an owner reselection awaits its record."""
        return len(self.records) < 1 + self.authorized

    @property
    def sequence(self) -> int:
        """The ``n`` of the next selection request for the key."""
        return len(self.records) + 1

    @property
    def latest(self) -> dict[str, Any]:
        """The most recent selection record for this key."""
        return self.records[-1]


def _delivery_bytes(ws: Any, name: str) -> bytes:
    return ws.git.show(f"{ws.git.delivery_rel}/{name}") or b""


def selection_status(ws: Any, rules: dict[str, Any], key: str) -> Selection:
    """Read the committed selection and decision records for *key*.

    Refuses ``review-selection-invalid`` on a bad line or a record that does not
    resolve against the rules, and ``review-selection-exists`` when the key
    repeats without an owner ``reselect-review`` decision for each repeat.
    """
    records = parse_selections(_delivery_bytes(ws, SELECTIONS_FILE))
    owner = ws.policy["authority_roles"]["reselect_review"]
    decisions = parse_decisions(_delivery_bytes(ws, DECISIONS_FILE))
    seen: dict[str, int] = {}
    for record in records:
        count = seen.get(record["selection_key"], 0) + 1
        seen[record["selection_key"]] = count
        if count > 1 + len(_authorizing(decisions, record["selection_key"], owner)):
            raise Refusal(
                "review-selection-exists",
                "owner",
                f"review-selections.jsonl repeats key {record['selection_key'][:12]} "
                "without an owner reselect-review decision",
            )
    mine = [r for r in records if r["selection_key"] == key]
    for record in mine:
        selected, _omitted = check_selection(rules, record)
        check_protection(rules, record, selected, required=False)
    return Selection(key, mine, _authorizing(decisions, key, owner), records)


def _authorizing(decisions: list[dict[str, Any]], key: str, owner: str) -> list[str]:
    """Request ids of the owner ``reselect-review`` decisions that name *key*."""
    return [
        d["request_id"]
        for d in decisions
        if d["decision"] == "reselect-review"
        and d.get("selection_key") == key
        and _admission.check_authority_ref(d["authority_ref"], owner)
    ]


def current_policy(ws: Any, state: Any, key: str | None = None) -> dict[str, Any]:
    """The review-policy for the run's current selection record.

    Raises ``review-rules-invalid``, ``review-selection-invalid``,
    ``review-selection-exists``, or ``review-selection-missing``; it never
    returns a policy that defaulted a role.
    """
    rules = load_rules()
    if key is None:
        readiness = _supervisor("_supervisor_readiness.py")
        key = readiness.current_selection_key(ws, state)
    status = selection_status(ws, rules, key)
    if status.required:
        raise Refusal(
            "review-selection-missing",
            "controller",
            "no review selection record exists for the current subject and changed paths",
        )
    return resolve_policy(rules, status.latest)


def admit_selection(
    rules: dict[str, Any], status: Selection, selection: object
) -> dict[str, Any]:
    """The ``review-selections.jsonl`` record for a controller's selection, or a refusal.

    Refuses an unknown role, an omission without a reason, and a second record
    for a key unless an owner ``reselect-review`` decision for that key exists.
    """
    if not status.required:
        raise Refusal(
            "review-selection-exists",
            "owner",
            "this subject and changed-path digest already has a selection record; "
            "only an owner reselect-review decision allows another",
        )
    selected, omitted = check_selection(rules, selection)
    assert isinstance(selection, dict)
    classes = check_protection(rules, selection, selected, required=True)
    assert classes is not None
    if not status.authorizing:
        _check_protection_grows(rules, status.unit, classes)
    authority = selection.get("authority_ref")
    if not isinstance(authority, str) or not _admission._AUTHORITY_RE.fullmatch(authority):
        raise _invalid_selection("authority_ref is not an authority reference")
    record: dict[str, Any] = {
        "selection_key": status.key,
        "sequence": status.sequence,
        "selected": selected,
        "omitted": omitted,
        "authority_ref": authority,
        "protected_classes": list(classes),
    }
    if "review_tier" in selection:
        record["review_tier"] = "full"
    # The first record for a key stands alone; each later one cites the owner
    # decision that allowed it.
    if status.records:
        record["authorized_by"] = status.authorizing[len(status.records) - 1]
    if selection.get("authorized_by", record.get("authorized_by")) != record.get("authorized_by"):
        raise _invalid_selection("authorized_by does not name the authorizing decision")
    return record


def _check_protection_grows(
    rules: dict[str, Any], earlier: list[dict[str, Any]], classes: tuple[str, ...]
) -> None:
    """Refuse a selection that declares less protection than the unit already did."""
    mapping = rules["protected_class_reviewers"]
    roles = {mapping[c] for c in classes}
    for record in earlier:
        before = protection(rules, record)
        if before.unknown:
            continue
        if not set(before.classes or ()) <= set(classes) or not before.roles <= roles:
            raise _invalid_selection(
                "the selection drops a protected class or role the unit declared; "
                "only an owner reselect-review decision allows that"
            )


def cap_ref(report_id: str, finding_id: str) -> str:
    """The supervisor's reference to one finding: ``cap-finding:`` and a sha256 hex.

    The digest covers the canonical JSON array ``[report id, finding id]``, so two ids
    that differ in any character, a NUL included, never share a reference, and the
    reviewer-supplied strings never appear in a request.
    """
    body = json.dumps([report_id, finding_id], ensure_ascii=True, separators=(",", ":"))
    return "cap-finding:" + hashlib.sha256(body.encode("ascii")).hexdigest()


def cap_answers(ws: Any) -> list[dict[str, Any]]:
    """The admitted decisions that answered a ``review-cap`` or ``review-stall`` request."""
    prefixes = tuple(f"decide:{reason}:" for reason in CAP_REASONS)
    records = parse_decisions(_delivery_bytes(ws, DECISIONS_FILE))
    return [d for d in records if str(d["request_id"]).startswith(prefixes)]


def admit_decision(
    ws: Any, state: Any, request: dict[str, Any], result: dict[str, Any]
) -> dict[str, Any]:
    """The ``review-decisions.jsonl`` record for a ``human-decision`` result, or a refusal.

    The ``review-not-eligible``, ``review-cap`` and ``review-stall`` requests take one.
    ``reselect-review`` needs an owner authority reference naming the request's
    selection key; ``accept-risk`` needs a ``risk-owner`` reference and the finding
    ids it accepts (the cap finding references, for ``review-cap`` and ``review-stall``,
    every one of which must name a finding the request lists), and ``accept_risk_evidence``
    then checks those findings against the evidence log before anything commits.
    ``extend-review`` needs an owner reference and takes ``review-cap`` and
    ``review-stall``. Every other decision, role, or reason refuses ``authority-refused``.
    """
    reason = request.get("reason")
    if reason not in _REASON_DECISIONS:
        raise Refusal(
            "authority-refused",
            "controller",
            "only a review-not-eligible, review-cap or review-stall request takes one",
        )
    decision = result.get("decision")
    if not isinstance(decision, dict):
        raise Refusal("invalid-result", "controller", "a human-decision result needs decision")
    kind, ref = decision.get("decision"), decision.get("authority_ref")
    roles = ws.policy["authority_roles"]
    if kind not in _REASON_DECISIONS[reason]:
        raise Refusal("authority-refused", "controller", f"decision {kind!r} is not admitted here")
    if kind == "accept-risk" and request.get("budget_reason") == "review-budget-exhausted":
        raise Refusal(
            "authority-refused", "owner", "review-budget-exhausted cannot accept open findings",
        )
    if kind == "accept-risk":
        if not _admission.check_authority_ref(ref, roles["risk_decision"]):
            raise Refusal(
                "authority-refused",
                roles["risk_decision"],
                f"accept-risk needs a {roles['risk_decision']} authority reference",
            )
        ids = decision.get("finding_ids")
        if (
            not isinstance(ids, list)
            or not ids
            or len(set(ids)) != len(ids)
            or not all(_text(i) for i in ids)
            or "selection_key" in decision
        ):
            raise Refusal(
                "invalid-result", "controller", "accept-risk names its finding_ids and no key"
            )
        if reason in CAP_REASONS:
            listed = {f["cap_ref"] for f in request.get("open_findings", [])}
            if not set(ids) <= listed:
                raise Refusal(
                    "invalid-result",
                    "controller",
                    "the answer names a finding reference the request does not list",
                )
        return {
            "run_id": state.run_id,
            "request_id": request["request_id"],
            "decision": kind,
            "authority_ref": ref,
            "finding_ids": ids,
        }
    if kind == "extend-review":
        if not _admission.check_authority_ref(ref, roles["reselect_review"]):
            raise Refusal(
                "authority-refused",
                "owner",
                f"extend-review needs a {roles['reselect_review']} authority reference",
            )
        if set(decision) != {"decision", "authority_ref"}:
            raise Refusal("invalid-result", "controller", "extend-review names no other field")
        return {
            "run_id": state.run_id,
            "request_id": request["request_id"],
            "decision": kind,
            "authority_ref": ref,
        }
    if not _admission.check_authority_ref(ref, roles["reselect_review"]):
        raise Refusal(
            "authority-refused",
            "owner",
            f"reselect-review needs a {roles['reselect_review']} authority reference",
        )
    if decision.get("selection_key") != request.get("selection_key") or "finding_ids" in decision:
        raise Refusal(
            "invalid-result", "controller", "the decision names another selection key"
        )
    return {
        "run_id": state.run_id,
        "request_id": request["request_id"],
        "decision": kind,
        "authority_ref": ref,
        "selection_key": decision["selection_key"],
    }


# ── assessments and dispositions ────────────────────────────────────────────


def _review_grant(issuer: Any) -> Any:
    """A grant over the ``review`` write scope, from the issuer the evidence write holds.

    Dispositions need ``review/disposition``; the receipts grant covers only
    ``evidence``, so this one is issued for the disposition alone.
    """
    return issuer.issue_root_grant(
        roots=["delivery"],
        operations=["append"],
        trust_class="trusted",
        writes_allowed_roots=["review"],
        control_denies=[],
    )


def _write_disposition(
    ws: Any,
    store: Any,
    issuer: Any,
    sink: Any,
    *,
    kind: str,
    report: dict[str, Any],
    finding_id: str,
    assessment_id: str,
    subject: dict[str, Any],
    identity: str,
    role: str,
    step: str,
    replacement_report_id: str | None = None,
) -> str:
    """Append one ``finding-disposition.v1`` through the evidence store's write port.

    The disposition belongs to *subject*; the approval is bound to that subject
    and its policy. Returns the disposition id.
    """
    key = f"{report['report_id']}:{finding_id}"
    approval_id = f"approval:{kind}:{key}"
    disposition_id = f"disposition:{kind}:{key}"
    approval = {
        "schema_version": 1,
        "approval_id": approval_id,
        "authority": {"identity": identity, "role": role},
        "decision_scope": "review-disposition",
        "base": {"manifest_ref": subject["review_subject_fingerprint"]},
        "lineage": {"spec_ref": f"{ws.spec_rel}/spec.md"},
        "spec_policy_fingerprint": subject["review_policy_fingerprint"],
        "decision": "approved",
        "timestamp": ws.clock(),
    }
    disposition: dict[str, Any] = {
        "schema_version": 1,
        "disposition_id": disposition_id,
        "finding_id": finding_id,
        "assessment_id": assessment_id,
        "review_subject_fingerprint": subject["review_subject_fingerprint"],
        "disposition": kind,
        "decision_maker": {"identity": identity, "role": role},
        "lineage": {"authority_ref": approval_id, "source_event_id": step},
    }
    if replacement_report_id is not None:
        disposition["replacement_report_id"] = replacement_report_id
    _admission.sibling("_review_disposition.py").append_finding_disposition(
        store,
        disposition,
        approval_record=approval,
        current_subject=subject,
        transaction_id=f"tx:{step}:{kind}:{key}",
        acceptance_fingerprint=subject["delivery_subject_ref"]["acceptance_fingerprint"],
        issuer=issuer,
        grant=_review_grant(issuer),
        audit_sink=sink,
    )
    return disposition_id


def _finding_of(report: dict[str, Any] | None, finding_id: str) -> dict[str, Any] | None:
    if report is None:
        return None
    return next((f for f in report["findings"] if f["finding_id"] == finding_id), None)


def record_dispositions(
    ws: Any,
    state: Any,
    store: Any,
    issuer: Any,
    sink: Any,
    *,
    subject: dict[str, Any],
    step: str,
) -> None:
    """Record the dispositions the supervisor owns after a report or assessment lands.

    A current supported material finding with no disposition gets a
    ``repair-request``: the finding stays open and readiness projects repair
    work. An earlier subject's ``repair-request`` gets ``fixed-by`` only when
    the current subject's report for the same role is the tip, does not carry
    the finding (same id or same actual failure), and every one of its findings
    has a current non-indeterminate assessment, so the store's own closure check
    agrees. ``fixed-by`` is never recorded any other way, and ``accept-risk``
    never comes from here.
    """
    current_fp = subject["review_subject_fingerprint"]
    reports = {r["report_id"]: r for r in store.get_semantic_records("review-report.v1")}
    assessments = {
        a["assessment_id"]: a for a in store.get_semantic_records("finding-assessment.v1")
    }
    dispositions = store.get_semantic_records("finding-disposition.v1")
    disposed = {d["assessment_id"] for d in dispositions}
    current = store.current_finding_assessments(current_fp)
    for (report_id, finding_id), entry in sorted(current.items()):
        assessment = entry["assessment"]
        finding = _finding_of(reports.get(report_id), finding_id)
        if (
            assessment["assessment"] != "supported"
            or finding is None
            or not finding.get("material", False)
            or assessment["assessment_id"] in disposed
        ):
            continue
        _write_disposition(
            ws,
            store,
            issuer,
            sink,
            kind="repair-request",
            report=reports[report_id],
            finding_id=finding_id,
            assessment_id=assessment["assessment_id"],
            subject=subject,
            identity=state.run_id,
            role=SUPERVISOR_ROLE,
            step=step,
        )
        disposed.add(assessment["assessment_id"])
    closed = {
        d["assessment_id"] for d in dispositions if d["disposition"] in ("fixed-by", "accept-risk")
    }
    for repair in dispositions:
        assessment = assessments.get(repair["assessment_id"])
        if (
            repair["disposition"] != "repair-request"
            or repair["review_subject_fingerprint"] == current_fp
            or repair["assessment_id"] in closed
            or assessment is None
        ):
            continue
        original = reports.get(assessment["report_id"])
        old = _finding_of(original, repair["finding_id"])
        if original is None or old is None:
            continue
        persistence = _admission.sibling("_review_persistence.py")
        replacement, _code = persistence.select_current_review_report(
            store,
            role=original["role"],
            expected_subject=subject,
            review_policy_fingerprint=subject["review_policy_fingerprint"],
        )
        if replacement is None or (
            replacement["subject"]["delivery_subject_ref"]["subject_id"]
            != original["subject"]["delivery_subject_ref"]["subject_id"]
        ):
            continue
        settled = True
        for found in replacement["findings"]:
            carried = (
                found["finding_id"] == repair["finding_id"]
                or found["actual_failure"] == old["actual_failure"]
            )
            seen = current.get((replacement["report_id"], found["finding_id"]))
            if carried or seen is None or seen["assessment"]["assessment"] == "indeterminate":
                settled = False
        if not settled:
            continue
        disposition_id = _write_disposition(
            ws,
            store,
            issuer,
            sink,
            kind="fixed-by",
            report=original,
            finding_id=repair["finding_id"],
            assessment_id=repair["assessment_id"],
            subject=original["subject"],
            identity=state.run_id,
            role=SUPERVISOR_ROLE,
            step=step,
            replacement_report_id=replacement["report_id"],
        )
        if not store.disposition_closes(disposition_id, original["subject"]):
            raise Refusal(
                "review-record-refused",
                "skill maintainer",
                "a fixed-by disposition the supervisor wrote does not close its finding",
            )


def accept_risk_writer(
    ws: Any,
    *,
    subject: dict[str, Any],
    open_findings: list[dict[str, Any]],
    record: dict[str, Any],
    role: str,
    pairs: dict[str, tuple[str, str]] | None = None,
) -> Callable[[Any, Any, Any, Any], None]:
    """The evidence write that records ``accept-risk`` for the decision's findings.

    Each named id must be exactly one of *open_findings* (supported, material,
    and without a closing disposition on *subject*); any other id refuses before
    that finding or a later one is written, and a refusal discards the whole
    write. The decision's authority reference is the decision maker.

    With *pairs* (a ``review-cap`` answer), each named id is a cap finding reference
    that maps to one ``(report id, finding id)`` pair; the finding is matched by that
    pair, so two roles that share a finding id are accepted one at a time. Without it
    the id alone names the finding, as a ``review-not-eligible`` answer does.
    """
    open_keys = {(f["role"], f["finding_id"]) for f in open_findings}

    def write(store: Any, issuer: Any, _grant: Any, sink: Any) -> None:
        reports = {r["report_id"]: r for r in store.get_semantic_records("review-report.v1")}
        current = store.current_finding_assessments(subject["review_subject_fingerprint"])
        for named in record["finding_ids"]:
            if pairs is None:
                finding_id = named
                matches = [
                    (report_id, entry["assessment"])
                    for (report_id, found_id), entry in sorted(current.items())
                    if found_id == finding_id
                    and entry["assessment"]["assessment"] == "supported"
                    and report_id in reports
                    and (reports[report_id]["role"], finding_id) in open_keys
                ]
            else:
                pair = pairs.get(named)
                entry = current.get(pair) if pair is not None else None
                matches = []
                if pair is not None and entry is not None:
                    report_id, finding_id = pair
                    if (
                        entry["assessment"]["assessment"] == "supported"
                        and report_id in reports
                        and (reports[report_id]["role"], finding_id) in open_keys
                    ):
                        matches = [(report_id, entry["assessment"])]
            if len(matches) != 1:
                raise Refusal(
                    "invalid-result",
                    "controller",
                    "a named finding is not exactly one open supported material finding",
                )
            report_id, assessment = matches[0]
            _write_disposition(
                ws,
                store,
                issuer,
                sink,
                kind="accept-risk",
                report=reports[report_id],
                finding_id=finding_id,
                assessment_id=assessment["assessment_id"],
                subject=subject,
                identity=record["authority_ref"],
                role=role,
                step=record["request_id"],
            )

    return write


def accept_risk_evidence(ws: Any, state: Any, record: dict[str, Any]) -> bytes:
    """The evidence-log bytes that record ``accept-risk`` for an admitted decision.

    A ``review-cap`` answer names cap finding references; each is mapped back to its
    ``(report id, finding id)`` pair from the evidence log, so a reference the log
    cannot map refuses.
    """
    readiness = _supervisor("_supervisor_readiness.py")
    view = readiness.readiness(ws, state)
    subject = view["review_subject"]
    if subject is None:
        raise Refusal("invalid-result", "controller", "no current review subject exists")
    pairs: dict[str, tuple[str, str]] | None = None
    if str(record["request_id"]).startswith(tuple(f"decide:{r}:" for r in CAP_REASONS)):
        pairs = {
            cap_ref(f["report_id"], f["finding_id"]): (f["report_id"], f["finding_id"])
            for f in readiness.open_finding_pairs(ws, view)
        }
    write = accept_risk_writer(
        ws,
        subject=subject,
        open_findings=view["review"]["open_findings"],
        record=record,
        role=ws.policy["authority_roles"]["risk_decision"],
        pairs=pairs,
    )
    try:
        return bytes(ws.evidence_append(writer=write))
    except Refusal:
        raise
    except Exception as exc:  # noqa: BLE001 - every disposition refusal names its own code
        code = getattr(exc, "denial_code", None) or type(exc).__name__
        raise Refusal("review-record-refused", "controller", str(code)) from exc
