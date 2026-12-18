"""Build instruction-pack arm overlays and derive what they protect.

The README's "Matrix format" (arm kinds) and "Backend invocations" (arm hooks,
protected overlay paths) sections own the rules applied here.
"""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import shutil
import subprocess  # nosec B404  # list-form argv only
import sys
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from tasks import AGENT_CONTEXT_PATHS

ADAPTER_FOR_BACKEND = {"claude-code": "claude-code", "codex": "codex", "antigravity": "gemini"}
SKILL_DIRS = {
    "claude-code": ".claude/skills",
    "codex": ".agents/skills",
    "antigravity": ".gemini/skills",
}
HOOK_SCRIPT = re.compile(
    r"(?:\$\{CLAUDE_PROJECT_DIR[^}]*\}/|\./)?((?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+\.(?:py|sh|js|mjs))"
)
GIT_PROTECTED = (".git/config", ".git/hooks")
REF_TEXT = re.compile(r"^[A-Za-z0-9._/@{}~^-]+$")


class ArmError(ValueError):
    """An arm that cannot be built safely."""


@dataclass(frozen=True)
class Overlay:
    """A built arm overlay for one backend."""

    arm: str
    backend: str
    root: Path
    digest: str
    hooks: str
    skills: tuple[str, ...]
    protected: tuple[str, ...]


def tree_digest(root: Path, extra: Mapping[str, str]) -> str:
    """SHA-256 over sorted relative paths, bytes, and the extra metadata."""
    digest = hashlib.sha256(json.dumps(dict(extra), sort_keys=True).encode())
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root).as_posix().encode()
        data = path.read_bytes()
        digest.update(len(rel).to_bytes(8, "big") + rel + len(data).to_bytes(8, "big") + data)
    return digest.hexdigest()


def copy_dir_arm(source: Path, dest: Path) -> None:
    """Copy a directory arm, refusing any entry that resolves outside it."""
    source = source.resolve()
    for path in source.rglob("*"):
        if not path.resolve().is_relative_to(source):
            raise ArmError(f"dir arm entry escapes its directory: {path.relative_to(source)}")
    shutil.copytree(source, dest, symlinks=False, dirs_exist_ok=True)
    for path in sorted(dest.rglob("*.arm")):
        path.rename(path.with_suffix(""))


def install_agentbundle(catalogue: Path, pack: str, adapter: str, dest: Path) -> None:
    """Run agentbundle install into dest as a subprocess; refuse anything outside dest."""
    env = {**os.environ, "PYTHONPATH": str(catalogue / "packages" / "agentbundle")}
    stage = Path(tempfile.mkdtemp(prefix="mbench-arm-"))
    try:
        subprocess.run(
            ["git", "init", "-q"], cwd=stage, check=True, stdin=subprocess.DEVNULL, timeout=60
        )  # nosec B603 B607
        result = subprocess.run(  # nosec B603  # fixed argv
            [
                sys.executable,
                "-m",
                "agentbundle",
                "install",
                str(catalogue),
                "--pack",
                pack,
                "--scope",
                "repo",
                "--adapter",
                adapter,
                "--output",
                str(stage),
                "--yes",
            ],
            cwd=stage,
            env=env,
            capture_output=True,
            text=True,
            timeout=600,
            stdin=subprocess.DEVNULL,
            check=False,
        )
        if result.returncode != 0:
            raise ArmError(
                f"agentbundle install failed for {pack}/{adapter}: {result.stderr.strip()[-400:]}"
            )
        shutil.rmtree(stage / ".git")
        for path in stage.rglob("*"):
            if not path.resolve().is_relative_to(stage.resolve()):
                raise ArmError(f"agentbundle wrote outside the overlay: {path}")
        shutil.copytree(stage, dest, symlinks=True, dirs_exist_ok=True)
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def git_env() -> dict[str, str]:
    """The parent environment without GIT_* variables, which could re-point the repository."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _git_bytes(repo: Path, *args: str, stdin: bytes | None = None) -> bytes:
    """Run one git command in repo and return its stdout; raise ArmError on failure."""
    try:
        result = subprocess.run(  # nosec B603 B607
            ["git", "-C", str(repo), *args],
            input=stdin,
            capture_output=True,
            timeout=600,
            check=False,
            env=git_env(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ArmError(f"git {args[0]} failed in {repo}: {exc}") from exc
    if result.returncode != 0:
        raise ArmError(f"git {args[0]} failed in {repo}: {result.stderr.decode(errors='replace')}")
    return result.stdout


def _tree_path(raw: bytes, label: str) -> str:
    """A committed path as a safe relative path, refusing anything that could escape."""
    path = raw.decode("utf-8", "surrogateescape")
    parts = path.split("/")
    if path.startswith("/") or any(p in ("", ".", "..") or p.lower() == ".git" for p in parts):
        raise ArmError(f"{label} holds an unsafe path {path!r}")
    return path


def export_ref(repo: Path, ref: str, dest: Path, label: str = "arm ref") -> str:
    """Write a git ref's committed tree into dest byte for byte; return the resolved commit.

    Blobs are read with cat-file, so no attribute, filter, or repository-local setting
    changes the result, as git archive's export-ignore and export-subst would.
    """
    if ref.startswith("-") or not REF_TEXT.match(ref):
        raise ArmError(f"{label} {ref!r} is not a plain git ref")
    try:
        sha = _git_bytes(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()
    except ArmError as exc:
        raise ArmError(f"{label} {ref!r} does not resolve in {repo}") from exc
    entries = []
    for record in _git_bytes(repo, "ls-tree", "-r", "-z", "--full-tree", sha).split(b"\0"):
        if record:
            meta, raw = record.split(b"\t", 1)
            mode, _kind, oid = meta.decode().split(" ")
            entries.append((mode, oid, _tree_path(raw, label)))
    blobs = [oid for mode, oid, _ in entries if mode != "160000"]
    request = "".join(f"{oid}\n" for oid in blobs).encode()
    batch = _git_bytes(repo, "cat-file", "--batch", stdin=request)
    contents: dict[str, bytes] = {}
    at = 0
    for oid in blobs:
        header_end = batch.find(b"\n", at)
        header = batch[at:header_end].split(b" ") if header_end >= 0 else []
        if len(header) != 3 or header[0].decode() != oid or header[1] != b"blob":
            raise ArmError(f"{label}: git cat-file gave no blob for {oid}")
        size = int(header[2]) if header[2].isdigit() else -1
        if size < 0 or len(batch) < header_end + 2 + size:
            raise ArmError(f"{label}: git cat-file gave a short blob for {oid}")
        contents[oid] = batch[header_end + 1 : header_end + 1 + size]
        at = header_end + 2 + size
    root = dest.resolve()

    def inside(path: Path) -> bool:
        # Judged on disk: resolve() follows every link already written, whatever the case rules.
        return path.resolve().is_relative_to(root)

    # Links are written last, so no file write can pass through a link this export made.
    links = []
    for mode, oid, path in sorted(entries, key=lambda e: e[0] == "120000"):
        target = dest / path
        if not inside(target.parent):
            raise ArmError(f"{label} writes {path} through a link leaving the tree")
        target.parent.mkdir(parents=True, exist_ok=True)
        if mode == "160000":  # a submodule checks out as an empty directory
            target.mkdir(exist_ok=True)
        elif mode == "120000":
            link = contents[oid].decode("utf-8", "surrogateescape")
            # Committed paths and link targets are POSIX, whatever the host.
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), link))
            if link.startswith("/") or resolved == ".." or resolved.startswith("../"):
                raise ArmError(f"{label} holds a link leaving the tree: {path} -> {link}")
            if target.is_symlink() or target.exists():
                raise ArmError(f"{label} holds two entries for {path}")
            target.symlink_to(link)
            links.append((path, link))
        else:
            target.write_bytes(contents[oid])
            target.chmod(0o755 if mode == "100755" else 0o644)
    # A later link can redirect an earlier one, so every link is checked once all exist.
    for path, link in links:
        if not inside(dest / path):
            raise ArmError(f"{label} holds a link leaving the tree: {path} -> {link}")
    return sha


def merge_local_settings(root: Path) -> None:
    """Merge .claude/settings.local.json into settings.json; only project settings load."""
    local = root / ".claude" / "settings.local.json"
    if not local.exists():
        return
    project = root / ".claude" / "settings.json"
    merged = json.loads(project.read_text(encoding="utf-8")) if project.exists() else {}
    for key, value in json.loads(local.read_text(encoding="utf-8")).items():
        if key == "hooks" and isinstance(value, dict):
            hooks = merged.setdefault("hooks", {})
            for event, entries in value.items():
                hooks.setdefault(event, []).extend(entries)
        else:
            merged.setdefault(key, value)
    project.write_text(json.dumps(merged, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    local.unlink()


def strip_hooks(root: Path) -> None:
    """Remove hook wiring for backends where hooks would run outside any protection."""
    codex_hooks = root / ".codex" / "hooks.json"
    if codex_hooks.exists():
        codex_hooks.unlink()
    gemini = root / ".gemini" / "settings.json"
    if gemini.exists():
        data = json.loads(gemini.read_text(encoding="utf-8"))
        if data.pop("hooks", None) is not None:
            gemini.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def hook_script_dirs(root: Path) -> list[str]:
    """Directories holding a file a Claude hook command runs."""
    settings = root / ".claude" / "settings.json"
    if not settings.exists():
        return []
    hooks = json.loads(settings.read_text(encoding="utf-8")).get("hooks", {})
    dirs: set[str] = set()
    for entries in hooks.values():
        for entry in entries:
            for hook in entry.get("hooks", []):
                for match in HOOK_SCRIPT.finditer(str(hook.get("command", ""))):
                    script = Path(match.group(1))
                    if (root / script).exists():
                        dirs.add(script.parent.as_posix())
    return sorted(dirs)


def protected_paths(root: Path, backend: str, hook_inputs: Iterable[str]) -> tuple[str, ...]:
    """Agent-context paths, git config and hooks, hook script dirs, and declared hook inputs."""
    paths = set(AGENT_CONTEXT_PATHS) | set(GIT_PROTECTED)
    if backend == "claude-code":
        paths |= set(hook_script_dirs(root)) | set(hook_inputs)
    return tuple(sorted(paths))


def skills(root: Path, backend: str) -> tuple[str, ...]:
    """Skill directory names the overlay adds for this backend."""
    if backend not in SKILL_DIRS:
        return ()
    skill_root = root / SKILL_DIRS[backend]
    if not skill_root.is_dir():
        return ()
    return tuple(sorted(p.name for p in skill_root.iterdir() if p.is_dir()))


def build(
    arm: str, spec: Mapping[str, object], backend: str, dest: Path, matrix_dir: Path
) -> Overlay:
    """Build one arm overlay for one backend into dest."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    kind = spec.get("kind")
    commit: str | None = None
    if kind == "empty":
        pass
    elif kind == "dir":
        copy_dir_arm(matrix_dir / str(spec["path"]), dest)
    elif kind == "agentbundle" and spec.get("ref"):
        with tempfile.TemporaryDirectory(prefix="mbench-ref-") as tree:
            commit = export_ref(
                (matrix_dir / str(spec["catalogue"])).resolve(), str(spec["ref"]), Path(tree)
            )
            install_agentbundle(Path(tree), str(spec["pack"]), ADAPTER_FOR_BACKEND[backend], dest)
    elif kind == "agentbundle":
        install_agentbundle(
            (matrix_dir / str(spec["catalogue"])).resolve(),
            str(spec["pack"]),
            ADAPTER_FOR_BACKEND[backend],
            dest,
        )
    else:
        raise ArmError(f"arm {arm}: unknown kind {kind!r}")
    if backend == "claude-code":
        merge_local_settings(dest)
        hooks = "loaded"
    else:
        strip_hooks(dest)
        hooks = "stripped"
    hook_inputs = [str(p) for p in spec.get("hook_inputs", [])]  # type: ignore[attr-defined]
    protected = protected_paths(dest, backend, hook_inputs)
    meta = {"hooks": hooks, "backend": backend, "ref": spec.get("ref"), "commit": commit}
    digest = tree_digest(dest, meta)
    (dest.parent / f"{dest.name}.json").write_text(
        json.dumps(
            {
                "digest": digest,
                "hooks": hooks,
                "protected": protected,
                "skills": skills(dest, backend),
                "ref": spec.get("ref"),
                "commit": commit,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return Overlay(arm, backend, dest, digest, hooks, skills(dest, backend), protected)


def load(arm: str, backend: str, root: Path) -> Overlay:
    """Load a previously built overlay and its recorded metadata."""
    meta = json.loads((root.parent / f"{root.name}.json").read_text(encoding="utf-8"))
    return Overlay(
        arm,
        backend,
        root,
        meta["digest"],
        meta["hooks"],
        tuple(meta["skills"]),
        tuple(meta["protected"]),
    )
