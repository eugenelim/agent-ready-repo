"""Export a GitHub working-view plan from selected, committed repository records."""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import subprocess
import sys
from functools import lru_cache
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
REFERENCE = Path(__file__).resolve().parents[1] / "references/sub-issue-limits.json"
UPPER = {"product-vision", "product-strategy", "capability", "opportunity", "intervening-intent"}
ROOTS = ("docs/product/intents", "docs/product/briefs")


class ProjectionRefusal(ValueError):
    """A bounded, operator-facing classification or vendor limit diagnostic."""


@lru_cache(maxsize=2)
def _installed(path: Path):
    """Load a fixed pack companion once, independently of the selected checkout."""
    spec = spec_from_file_location("github_export_" + path.stem, path)
    if path.resolve(strict=True) != path or spec is None or spec.loader is None:
        raise ValueError("unavailable installed companion")
    mod = module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _git(root: Path, *arguments: str) -> str:
    """Read local Git with bounded pipes and without inherited repository overrides."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    runner = _installed(
        Path(__file__).resolve().parents[2] / "github-brief-intake/scripts/intake_adapter.py"
    )
    result = runner._run_gh_bounded(
        ["git", "--no-replace-objects", "-C", str(root), *arguments],
        env=env,
        timeout=30,
        max_bytes=2 * 1024 * 1024,
    )
    return result.stdout


def _repository(root: Path) -> str:
    """Resolve only a GitHub repository identified by a supported credential-free origin."""
    if Path(_git(root, "rev-parse", "--show-toplevel").strip()).resolve() != root.resolve():
        raise ValueError("select a checkout root")
    origin = _git(root, "config", "--get", "remote.origin.url").strip().removesuffix(".git")
    match = re.fullmatch(
        r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
        r"([A-Za-z0-9-]+/[A-Za-z0-9_.-]+)",
        origin,
    )
    if not match or match[1].split("/")[-1] in {".", ".."}:
        raise ValueError("expected a GitHub repository origin")
    return match[1].lower()


def _field(text: str, name: str) -> str:
    """Read an artifact header, excluding examples and historical extracts in its body."""
    header = text.split("\n## ", 1)[0]
    match = re.search(r"^[-*] \*\*" + re.escape(name) + r":\*\*[ \t]*(.+)$", header, re.M)
    return match[1].split("<!--", 1)[0].strip().strip("`") if match else ""


def bounded_parents(
    parents: dict[str, str | None], limits: dict[str, int]
) -> dict[str, str | None]:
    """Collapse over-depth relationships to trace links and refuse oversized native fan-out."""
    result: dict[str, str | None] = {}
    for item, parent in parents.items():
        visited = {item}
        ancestor = parent
        while ancestor:
            if ancestor in visited or ancestor not in parents:
                raise ValueError("invalid managed hierarchy")
            visited.add(ancestor)
            ancestor = parents[ancestor]
        result[item] = parent if len(visited) - 1 <= limits["nested_levels"] else None
    counts = collections.Counter(parent for parent in result.values() if parent is not None)
    if any(count > limits["children_per_parent"] for count in counts.values()):
        raise ProjectionRefusal(
            f"fan-out exceeds {limits['children_per_parent']} children per parent"
        )
    return result


def export(
    repository: Path, sources: list[str], source_repositories: list[Path] | None = None
) -> dict:
    """Resolve admitted sources and all ancestors at each independently selected Git revision."""
    checkouts = [repository, *(source_repositories or [])]
    if not 1 <= len(sources) <= 250 or len(checkouts) > 20:
        raise ValueError("selection exceeds scope")
    by_id: dict[str, list[dict]] = collections.defaultdict(list)
    by_path: dict[str, list[str]] = collections.defaultdict(list)
    revisions: dict[str, str] = {}
    target = _repository(repository)
    remaining_bytes = 32 * 1024 * 1024
    remaining_files = 2048
    for checkout in checkouts:
        owner = _repository(checkout)
        revision = _git(checkout, "rev-parse", "--verify", "HEAD^{commit}").strip()
        if owner in revisions:
            raise ValueError("duplicate source repository")
        revisions[owner] = revision
        listing = _git(checkout, "ls-tree", "-r", "-l", "-z", revision, "--", *ROOTS)
        for entry in listing.split("\0"):
            if not entry:
                continue
            metadata, path = entry.split("\t", 1)
            mode, kind, oid, size = metadata.split()
            if mode != "100644" or kind != "blob" or not path.endswith(".md"):
                continue
            if int(size) > 1024 * 1024:
                continue
            remaining_files -= 1
            remaining_bytes -= int(size)
            if remaining_files < 0 or remaining_bytes < 0:
                raise ValueError("canonical index exceeds file or byte budget")
            text = _git(checkout, "cat-file", "blob", oid)
            slug = _field(text, "Slug")
            if not SLUG.fullmatch(slug) or _field(text, "Tombstone"):
                continue
            brief = path.startswith(ROOTS[1] + "/")
            key = ("brief:" if brief else "intent:") + slug
            by_id[key].append({
                "text": text,
                "repository": owner,
                "revision": revision,
                "path": path,
                "level": "brief" if brief else _field(text, "Level"),
            })
            by_path[path].append(key)
            by_path[owner + "#" + path].append(key)
    chains: dict[str, list[str]] = {}
    nodes: dict[str, dict] = {}
    for source in sources:
        if len(by_path[source]) != 1:
            raise ValueError("selected path missing or ambiguous")
        chain: list[str] = []
        key = by_path[source][0]
        while key:
            if len(by_id[key]) != 1 or key in chain:
                raise ValueError("canonical ancestry missing, ambiguous or cyclic")
            node = by_id[key][0]
            nodes[key] = node
            level = node["level"]
            if level not in UPPER | {"feature", "brief"}:
                name = (
                    level if SLUG.fullmatch(level) and len(level) <= 60 else "invalid level name"
                )
                raise ProjectionRefusal(f"unmapped canonical level: {name}")
            chain.append(key)
            parent = _field(node["text"], "Parent intent")
            if not parent or parent == "none":
                break
            prefix, sep, slug = parent.partition(":")
            if not sep or not SLUG.fullmatch(slug):
                raise ValueError("invalid canonical parent")
            key = ("brief:" if prefix == "brief" else "intent:") + slug
        for i, identity in enumerate(chain):
            chains[identity] = chain[i + 1 :]
    managed = set()
    for key, node in nodes.items():
        if node["repository"] != target:
            continue
        feature = next((nodes[a] for a in chains[key] if nodes[a]["level"] == "feature"), None)
        if node["level"] == "feature" or (
            node["level"] == "brief" and feature and feature["repository"] != target
        ):
            managed.add(key)
    if not managed:
        raise ValueError("selection has no managed floor in target repository")
    parents = bounded_parents(
        {k: next((a for a in chains[k] if a in managed), None) for k in managed},
        json.loads(REFERENCE.read_text()),
    )
    items = []
    for key in sorted(managed):
        node = nodes[key]
        text = node["text"]
        heading = re.search(r"^# (.+)$", text, re.M)
        outcome = re.search(r"^## Outcome\s*\n(.+?)(?=^## |\Z)", text, re.M | re.S)
        if not heading or not outcome or not outcome[1].strip():
            raise ValueError("managed record needs a title and outcome")
        links = []
        for ancestor in [key, *chains[key]]:
            origin = nodes[ancestor]
            links.append(
                f"- {ancestor} — https://github.com/{origin['repository']}/blob/"
                f"{origin['revision']}/{origin['path']}"
            )
        items.append({
            "identity": key,
            "title": heading[1],
            "source_path": node["path"],
            "body": outcome[1].strip() + "\n\nCanonical records\n" + "\n".join(links),
            "parent": parents[key],
        })
    result = {"repository": target, "revision": revisions[target], "items": items}
    _installed(Path(__file__).resolve().with_name("projection_content.py")).safe(result)
    return result


def main() -> int:
    """Print the canonical export for review without contacting GitHub."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--source", action="append", required=True)
    parser.add_argument("--source-repository", type=Path, action="append")
    args = parser.parse_args()
    try:
        print(json.dumps(export(args.repository, args.source, args.source_repository)))
    except ProjectionRefusal as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (ValueError, OSError, subprocess.SubprocessError):
        print("canonical export refused", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
