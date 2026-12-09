"""Prepare a grounded feature handoff and resume its verified repository slices."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


def _load(name: str, path: Path) -> Any:
    """Load a fixed installed sibling while containing its stream setup."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None or path.resolve(strict=True) != path:
        raise ValueError("installed companion unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    with contextlib.redirect_stdout(io.TextIOWrapper(io.BytesIO(), encoding="utf-8")), (
        contextlib.redirect_stderr(io.TextIOWrapper(io.BytesIO(), encoding="utf-8"))
    ):
        spec.loader.exec_module(module)
    return module


SCRIPTS = Path(__file__).resolve().parent
SKILLS = SCRIPTS.parents[1]
SAFETY = _load(
    "atlassian_coordinator_file_safety",
    SKILLS / "ai-adoption-report/scripts/ai_adoption_report/file_safety.py",
)
INTAKE = _load(
    "atlassian_coordinator_jira_intake", SKILLS / "jira-brief-intake/scripts/intake_adapter.py"
)
CONTENT = _load("atlassian_projection_safety", SCRIPTS / "projection_safety.py")
LAUNCH = _load("atlassian_coordinator_launch", SCRIPTS / "launch.py")
MAX_BYTES = 2 * 1024 * 1024
HASH = re.compile(r"[a-f0-9]{64}")
IDENTIFIER = re.compile(r"[a-z][a-z0-9-]{0,63}")


def _git(root: Path, *args: str) -> bytes:
    """Read the selected checkout through fixed Git verbs without host Git overrides."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    result = subprocess.run(
        ["git", "-C", str(root), *args], env=env, capture_output=True, timeout=10, check=False
    )
    if result.returncode or len(result.stdout) > MAX_BYTES:
        raise ValueError("repository revision or artifact unavailable")
    return result.stdout


def _relative(value: Any) -> str:
    """Require a portable, repository-relative path without traversal."""
    if (
        not isinstance(value, str) or not value or len(value) > 500
        or value.startswith("/") or "\\" in value or ":" in value
        or any(part in ("", ".", "..") for part in value.split("/"))
    ):
        raise ValueError("unsafe repository path")
    return value


def _read(root: Path, path: str) -> bytes:
    """Read bounded content with the installed portable confinement helper."""
    return SAFETY.read_confined_regular_file(root, root / _relative(path), max_bytes=MAX_BYTES)


def _pinned(root: Path, revision: str, path: str) -> bytes:
    """Require a tracked regular file whose checkout bytes match the selected revision."""
    raw = _read(root, path)
    entry = _git(root, "ls-tree", revision, "--", path).decode().split()
    if not entry or entry[0] != "100644":
        raise ValueError("context must be a tracked regular file")
    if _git(root, "show", f"{revision}:{path}") != raw:
        raise ValueError("repository context changed since selected revision")
    return raw


def _json(raw: bytes) -> dict:
    """Reject duplicate object keys and non-finite JSON at input boundaries."""
    def pairs(values: list[tuple[str, Any]]) -> dict:
        output: dict = {}
        for key, value in values:
            if key in output:
                raise ValueError("duplicate JSON field")
            output[key] = value
        return output

    def constant(_value: str) -> None:
        raise ValueError("non-finite JSON")

    value = json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def _hash(raw: bytes) -> str:
    """Compute a content identity used by durable loop records."""
    return hashlib.sha256(raw).hexdigest()


def _paths(value: Any) -> list[str]:
    """Validate a bounded set of trusted policy paths."""
    if not isinstance(value, list) or not value or len(value) > 100:
        raise ValueError("expected a nonempty bounded path list")
    paths = [_relative(item) for item in value]
    if len(set(paths)) != len(paths):
        raise ValueError("duplicate policy path")
    return paths


def _inside(path: str, prefixes: list[str]) -> bool:
    """Compare repository components, so similarly named siblings stay distinct."""
    return any(path == prefix or path.startswith(prefix + "/") for prefix in prefixes)


def _policy(root: Path, revision: str, path: str) -> dict:
    """Load repository-owned scope rules separately from authored Jira requirements."""
    data = _json(_pinned(root, revision, path))
    if set(data) != {
        "version", "context_roots", "allowed_paths", "protected_paths", "architecture"
    } or data["version"] != "jira-coordinator-policy.v1":
        raise ValueError("invalid coordinator policy")
    for name in ("context_roots", "allowed_paths", "architecture"):
        data[name] = _paths(data[name])
    if not isinstance(data["protected_paths"], list):
        raise ValueError("invalid protected paths")
    data["protected_paths"] = [_relative(item) for item in data["protected_paths"]]
    return data


def _context(root: Path, revision: str, path: str, role: str, policy: dict) -> dict:
    """Resolve declared context only within the organization's approved documentation roots."""
    _relative(path)
    if not _inside(path, policy["context_roots"]) or _inside(path, policy["protected_paths"]):
        raise ValueError("context pointer is outside approved roots")
    raw = _pinned(root, revision, path)
    return {"role": role, "path": path, "sha256": _hash(raw), "content": raw.decode("utf-8")}


def _section(text: str, heading: str) -> str:
    """Require a nonempty contract section with a stable heading."""
    match = re.search(
        rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL
    )
    if match is None or not match[1].strip():
        raise ValueError(f"slice spec missing {heading}")
    return match[1].strip()


def _contract(root: Path, revision: str, row: dict, policy: dict) -> dict:
    """Resolve a worker contract and check its explicit file and behavior boundaries."""
    if row["spec"] is None and row["plan"] is None:
        return {"stage": "shaping"}
    spec_raw = _pinned(root, revision, _relative(row["spec"]))
    plan_raw = _pinned(root, revision, _relative(row["plan"]))
    text = spec_raw.decode("utf-8")
    fields = {
        name: _section(text, name)
        for name in ("Outcome", "Inputs", "Outputs", "Targets", "Non-Goals", "Acceptance Criteria")
    }
    targets = [line[2:].strip().strip("`") for line in fields["Targets"].splitlines()
               if line.startswith("- ")]
    if not targets:
        raise ValueError("slice has no target files")
    prohibited = [
        line[2:].strip().strip("`") for line in fields["Non-Goals"].splitlines()
        if line.startswith("- ") and re.fullmatch(r"[A-Za-z0-9._/-]+", line[2:].strip().strip("`"))
    ]
    for target in targets:
        _relative(target)
        if not _inside(target, policy["allowed_paths"]) or _inside(
            target, policy["protected_paths"] + prohibited
        ):
            raise ValueError("slice target is outside approved scope")
        current = root / target
        while not current.exists() and not current.is_symlink():
            current = current.parent
        if current.is_dir():
            SAFETY.validate_confined_directory(root, current)
        else:
            _read(root, current.relative_to(root).as_posix())
    criteria = [
        " ".join(item.split()) for item in re.findall(
            r"(?ms)^- (.*?)(?=^- |\Z)", fields["Acceptance Criteria"]
        )
    ]
    if not criteria or any(not re.search(r"\bGIVEN\b.+\bWHEN\b.+\bTHEN\b", line)
                           for line in criteria):
        raise ValueError("slice criteria require GIVEN/WHEN/THEN")
    return {
        "stage": "implementation", "spec": row["spec"], "plan": row["plan"],
        "spec_sha256": _hash(spec_raw), "plan_sha256": _hash(plan_raw),
        "targets": targets, "contract": fields,
    }


def _progress(
    root: Path, revision: str, path: str, source: dict, source_hash: str, policy: dict
) -> tuple[list[dict], list[str]]:
    """Recover generated slices and validate recorded completion evidence before advancing."""
    data = _json(_pinned(root, revision, path))
    if set(data) != {"version", "source", "source_sha256", "slices", "receipts"} or (
        data["version"] != "jira-coordinator-progress.v1"
        or data["source"] != source or data["source_sha256"] != source_hash
    ):
        raise ValueError("progress belongs to another ticket or source revision")
    rows, receipts = data["slices"], data["receipts"]
    if not isinstance(rows, list) or not rows or len(rows) > 100:
        raise ValueError("invalid slice list")
    if not isinstance(receipts, list) or len(receipts) > len(rows):
        raise ValueError("invalid receipt list")
    slices: dict[str, dict] = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"id", "depends_on", "spec", "plan"}:
            raise ValueError("invalid slice")
        identity = row["id"]
        if (
            not isinstance(identity, str)
            or not IDENTIFIER.fullmatch(identity)
            or identity in slices
        ):
            raise ValueError("invalid or duplicate slice identity")
        edges = row["depends_on"]
        if not isinstance(edges, list) or any(not isinstance(edge, str) for edge in edges):
            raise ValueError("invalid slice dependencies")
        slices[identity] = dict(row) | _contract(root, revision, row, policy)
    remaining = set(slices)
    while remaining:
        eligible = {identity for identity in remaining
                    if set(slices[identity]["depends_on"]).issubset(set(slices) - remaining)}
        if not eligible:
            raise ValueError("missing dependency or cycle in slice graph")
        remaining -= eligible
    completed: list[str] = []
    target_revisions: dict[str, str] = {}
    for receipt in receipts:
        if not isinstance(receipt, dict) or set(receipt) != {
            "slice", "verdict", "review", "spec_sha256", "plan_sha256", "evidence",
            "implementation_revision"
        }:
            raise ValueError("invalid completion receipt")
        identity = receipt["slice"]
        if not isinstance(identity, str) or identity not in slices or identity in completed:
            raise ValueError("unknown or duplicate completed slice")
        row = slices[identity]
        if row["stage"] != "implementation" or any(
            receipt[name] != row[name] for name in ("spec_sha256", "plan_sha256")
        ) or receipt["verdict"] != "passed" or receipt["review"] != "clean":
            raise ValueError("slice completion is stale or unverified")
        implementation_revision = receipt["implementation_revision"]
        if not isinstance(implementation_revision, str) or not re.fullmatch(
            r"[a-f0-9]{40}|[a-f0-9]{64}", implementation_revision
        ):
            raise ValueError("completion needs a recorded implementation revision")
        _git(root, "merge-base", "--is-ancestor", implementation_revision, revision)
        for target in row["targets"]:
            previous = target_revisions.get(target)
            if previous:
                # A later verified dependent can legitimately change the same file.
                try:
                    _git(root, "merge-base", "--is-ancestor", previous, implementation_revision)
                except ValueError:
                    _git(root, "merge-base", "--is-ancestor", implementation_revision, previous)
                    continue
            target_revisions[target] = implementation_revision
        evidence = receipt["evidence"]
        if not isinstance(evidence, list) or not evidence or len(evidence) > 50:
            raise ValueError("completion needs recorded test and review evidence")
        for item in evidence:
            if not isinstance(item, dict) or set(item) != {"path", "sha256"} or (
                not isinstance(item["sha256"], str) or not HASH.fullmatch(item["sha256"])
            ):
                raise ValueError("invalid completion evidence")
            if _hash(_pinned(root, revision, _relative(item["path"]))) != item["sha256"]:
                raise ValueError("completion evidence changed")
        completed.append(identity)
    if any(not set(slices[identity]["depends_on"]).issubset(completed) for identity in completed):
        raise ValueError("completed slice has unfinished dependencies")
    for target, implemented_at in target_revisions.items():
        _pinned(root, implemented_at, target)
    ready = [
        row for identity, row in slices.items()
        if identity not in completed and set(row["depends_on"]).issubset(completed)
    ]
    return ready, completed


def pickup(
    repository: Path, revision: str, policy_path: str, input_path: str,
    progress_path: str | None = None,
) -> dict:
    """Build an attributed feature prompt without dispatching workers or invoking a remote API."""
    root, _common = LAUNCH._worktree(repository)
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", revision):
        raise ValueError("select a full repository commit identity")
    if _git(root, "rev-parse", "HEAD").decode().strip() != revision:
        raise ValueError("checkout revision differs from selected revision")
    policy = _policy(root, revision, policy_path)
    raw = _read(root, input_path)
    record = INTAKE.normalize_record(_json(raw), INTAKE.load_profile())
    CONTENT.reject_sensitive(record)
    source = record["source"]
    if source["mode"] != "tracker-origin" or record["action"] != "start":
        raise ValueError("expected an admitted Jira start record")
    profile = INTAKE.load_profile()
    from urllib.parse import urlsplit

    origin = urlsplit(source["locator"])
    if (
        origin.scheme != "https" or origin.username or origin.password or origin.port
        or origin.query or origin.fragment
        or origin.hostname not in profile["destination"]["allowed_hosts"]
        or not re.fullmatch(r"/browse/[A-Z][A-Z0-9_]*-[1-9][0-9]*", origin.path)
    ):
        raise ValueError("Jira source is outside the selected intake profile")
    context = [
        _context(root, revision, path, "architecture", policy) for path in policy["architecture"]
    ]
    pointers: dict[str, str] = {}
    for item in record["content"]["evidence"]:
        match = re.fullmatch(r"(intent|brief): (.+)", item)
        if match:
            if match[1] in pointers:
                raise ValueError("duplicate feature context pointer")
            pointers[match[1]] = match[2]
    if pointers and set(pointers) != {"intent", "brief"}:
        raise ValueError("repository-backed features require both intent and brief pointers")
    context.extend(_context(root, revision, path, role, policy) for role, path in pointers.items())
    if not record["content"]["outcomes"]:
        raise ValueError("feature has no behavioral outcome")
    ready: list[dict] = []
    completed: list[str] = []
    if progress_path:
        ready, completed = _progress(
            root, revision, progress_path, source, _hash(raw), policy
        )
    gaps = record["content"]["named_gaps"]
    if gaps:
        ready = []
    if gaps or not progress_path:
        next_skill = "author-delivery-brief" if pointers and not gaps else "work-intake"
    elif ready:
        next_skill = "new-spec" if ready[0]["stage"] == "shaping" else "work-loop"
    else:
        next_skill = "close-work"
    result = {
        "contract_version": "jira-coordinator-handoff.v1", "source": source,
        "source_sha256": _hash(raw), "repository_revision": revision,
        "requirements": record["content"], "context": context,
        "requirements_authority": "attributed input for the existing intake and shaping loops",
        "scope": policy, "ready": ready, "completed": completed,
        "blocked": gaps, "next_skill": next_skill, "dispatch_authorized": False,
    }
    CONTENT.reject_sensitive(result)
    return result


def main(argv: list[str] | None = None) -> int:
    """Print the next coordinator handoff as JSON, or a bounded local refusal."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--policy", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--progress")
    args = parser.parse_args(argv)
    try:
        result = pickup(args.repository, args.revision, args.policy, args.input, args.progress)
    except (OSError, ValueError, KeyError, TypeError, SAFETY.UnsafeContentError) as exc:
        print(
            "coordinator_refused: " + str(exc).encode("unicode_escape").decode("ascii")[:300],
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
