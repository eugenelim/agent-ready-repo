"""Prepare a read-only GitHub feature handoff from an acquired issue and pinned context."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

# Only the fixed installed pack supplies code. Checkout paths supply data.
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import intake_adapter as intake


def companion(filename: str):
    """Load an installed companion by fixed name from the same provider pack."""
    path = Path(__file__).resolve().parents[2] / "github-refresh/scripts" / filename
    if path.resolve(strict=True) != path:
        raise ValueError("unavailable installed companion")
    spec = spec_from_file_location("github_feature_" + path.stem, path)
    if spec is None or spec.loader is None:
        raise ValueError("unavailable installed companion")
    mod = module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def artifact(repo: Path, rev: str, path: str, prefix: str, git) -> str:
    """Read a bounded regular Markdown blob under the approved Git tree."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\.md", path) or (
        not path.startswith(prefix) or any(part in {".", ".."} for part in path.split("/"))
    ):
        raise ValueError("invalid artifact path")
    entry = git(repo, "ls-tree", "-l", "-z", rev, "--", path)
    if not entry or not entry.endswith("\t" + path + "\0"):
        raise ValueError("artifact unavailable")
    mode, kind, oid, size = entry.split("\t", 1)[0].split()
    if mode != "100644" or kind != "blob" or int(size) > 512 * 1024:
        raise ValueError("unsafe artifact")
    return git(repo, "cat-file", "blob", oid)


def pickup(
    repo: Path,
    revision: str,
    issue: int,
    acquired: dict,
    envelope: dict,
    architecture: list[str],
    worker_spec: str | None = None,
) -> dict:
    """Check acquisition provenance and return requirements without launch or write authority."""
    source = companion("export_working_view.py")
    content_guard = companion("projection_content.py")
    owner = source._repository(repo)
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision) or (
        source._git(repo, "rev-parse", "HEAD").strip() != revision
    ):
        raise ValueError("revision changed")
    expected = f"https://github.com/{owner}/issues/{issue}"
    if (
        issue < 1
        or acquired.get("number") != issue
        or acquired.get("type") != "Issue"
        or str(acquired.get("url", "")).lower() != expected
    ):
        raise ValueError("acquisition belongs to another issue")
    profile = intake.load_profile()
    record = intake.normalize_record(envelope, profile)
    if record["source"] != intake.trusted_source(acquired, profile) or record["action"] != "start":
        raise ValueError("source identity changed")
    intake._assert_grounded(acquired, record["content"], record["constraints"])
    content = record["content"]
    if not content["outcomes"] or not 1 <= len(architecture) <= 8:
        raise ValueError("feature needs an outcome and prior architecture")
    context = {
        p: artifact(repo, revision, p, "" if p == "ARCHITECTURE.md" else "docs/", source._git)
        for p in architecture
    }
    pointers = {}
    for ref in content["evidence"]:
        match = re.fullmatch(r"(intent|brief): (.+)", ref)
        if match:
            key, path = match.groups()
            if key in pointers:
                raise ValueError("ambiguous feature pointer")
            pointers[key] = path
            context[path] = artifact(repo, revision, path, f"docs/product/{key}s/", source._git)
    if pointers and set(pointers) != {"intent", "brief"}:
        raise ValueError("incomplete feature pointers")
    result = {
        "issue": expected,
        "source": record["source"],
        "revision": revision,
        "requirements": content,
        "context": context,
        "dispatch_authorized": False,
        "next_skill": "author-delivery-brief" if pointers else "work-intake",
        "blocked": content["named_gaps"],
    }
    if worker_spec and not result["blocked"]:
        text = artifact(repo, revision, worker_spec, "docs/specs/", source._git)
        sections = re.split(r"^## (.+)\n", text, flags=re.M)
        fields = {}
        for heading in (
            "Outcome",
            "Inputs",
            "Outputs",
            "Targets",
            "Non-Goals",
            "Acceptance Criteria",
        ):
            matches = [
                sections[i + 1].strip()
                for i in range(1, len(sections), 2)
                if sections[i] == heading
            ]
            if len(matches) != 1 or not matches[0]:
                raise ValueError("incomplete worker contract")
            fields[heading] = matches[0]
        if not re.search(r"\bGIVEN\b.+\bWHEN\b.+\bTHEN\b", fields["Acceptance Criteria"], re.S):
            raise ValueError("missing behavioral acceptance")
        result.update(worker_contract=fields, next_skill="github-pr coordinate")
    content_guard.safe(result)
    return result


def main() -> int:
    """Read bounded local input on stdin and write one attributed feature handoff."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--issue", type=int, required=True)
    parser.add_argument("--architecture", action="append", required=True)
    parser.add_argument("--worker-spec")
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError("input too large")
        inputs = json.loads(raw)
        result = pickup(
            args.repository,
            args.revision,
            args.issue,
            inputs["acquired"],
            inputs["envelope"],
            args.architecture,
            args.worker_spec,
        )
        print(json.dumps(result))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.SubprocessError):
        print("feature handoff refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
