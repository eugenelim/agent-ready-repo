#!/usr/bin/env python3
"""Explicit host-authorized migration of idle run pins to a reviewed installation.

Run from the adopter root after closing attempts with the old supervisor and
committing the reviewed replacement installation. Preview is not approval:
apply requires its exact digest and an owner reference. The host authenticates
the operator; neither hashes nor the reference establish publisher trust.
This utility never installs code, adopts history, or relaxes ordinary preflight.
Standard library only. Python 3.11+.
"""

# ruff: noqa: E402
import sys

if __name__ == "__main__" and not sys.flags.safe_path and sys.path:
    del sys.path[0]

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parent
VERIFIED_SCRIPTS: Path | None = None
MAX_FILES = 50_000
MAX_BYTES = 64 * 1024 * 1024
MAX_RECORD = 16 * 1024 * 1024
HEX = re.compile(r"[0-9a-f]{64}")
RUN = re.compile(r"run-[0-9a-f]{16}")
# The run store's retained gate output: display only, and replaced by every execution.
GATE_OUTPUT = "gate-output.json"


class MigrationRefused(ValueError):
    """An upgrade cannot prove its exact, idle transition."""


def _bootstrap_read(root: Path, path: Path) -> bytes:
    """Read source without trusting any replacement helper or following links."""
    for directory in (root, *path.relative_to(root).parents):
        candidate = directory if directory == root else root / directory
        info = candidate.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
            raise MigrationRefused("replacement directory is not plain")
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > MAX_RECORD:
        raise MigrationRefused("replacement file is not bounded plain source")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_mode, opened.st_nlink) != (
            before.st_dev, before.st_ino, before.st_mode, before.st_nlink
        ):
            raise MigrationRefused("replacement source changed while opening")
        data = stream.read(MAX_RECORD + 1)
        after = os.fstat(stream.fileno())
    identities = {
        (item.st_dev, item.st_ino, item.st_mode, item.st_nlink, item.st_size,
         item.st_mtime_ns, item.st_ctime_ns)
        for item in (before, opened, after, path.lstat())
    }
    if len(identities) != 1 or len(data) > MAX_RECORD:
        raise MigrationRefused("replacement source changed while reading")
    return data


def _bootstrap_git(root: Path, args: list[str], payload: bytes = b"") -> bytes:
    """Run bounded raw object reads with no inherited Git configuration overrides."""
    env = {
        key: os.environ[key]
        for key in ("PATH", "HOME", "LANG", "TMPDIR", "SYSTEMROOT")
        if key in os.environ
    }
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_SYSTEM=os.devnull,
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_NO_LAZY_FETCH="1",
        GIT_OPTIONAL_LOCKS="0",
        GIT_TERMINAL_PROMPT="0",
    )
    command = [
        "git",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.hooksPath=" + os.devnull,
        "-c",
        "core.pager=cat",
        "-C",
        str(root),
        *args,
    ]
    with (
        tempfile.TemporaryFile() as inp,
        tempfile.TemporaryFile() as out,
        tempfile.TemporaryFile() as err,
    ):
        inp.write(payload)
        inp.seek(0)
        with subprocess.Popen(command, stdin=inp, stdout=out, stderr=err, env=env) as proc:
            deadline = time.monotonic() + 30
            while proc.poll() is None:
                if (
                    time.monotonic() > deadline
                    or os.fstat(out.fileno()).st_size > MAX_BYTES * 2
                    or os.fstat(err.fileno()).st_size > 65536
                ):
                    proc.kill()
                    proc.wait()
                    raise MigrationRefused("replacement Git read exceeded its bound")
                time.sleep(0.01)
            if proc.returncode or os.fstat(out.fileno()).st_size > MAX_BYTES * 2:
                raise MigrationRefused("replacement requires a complete committed tree")
        out.seek(0)
        return out.read(MAX_BYTES * 2 + 1)


@contextlib.contextmanager
def _bootstrap(cwd: Path | None) -> Any:
    """Verify all source before importing it, then execute a private byte snapshot."""
    global VERIFIED_SCRIPTS
    root = (cwd or Path.cwd()).resolve()
    while not (root / ".git").exists():
        if root.parent == root:
            raise MigrationRefused("replacement requires a complete committed tree")
        root = root.parent
    prefix = SCRIPTS.parent.relative_to(root).as_posix()
    if prefix not in {
        f"{home}/skills/work-loop" for home in (".agents", ".claude", ".kiro", ".github")
    }:
        raise MigrationRefused("replacement must be an installed skill")
    head = _bootstrap_git(root, ["rev-parse", "--verify", "HEAD^{commit}"]).strip().decode("ascii")
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", head):
        raise MigrationRefused("invalid committed replacement identity")
    listing = _bootstrap_git(root, ["ls-tree", "-r", "-z", "--full-tree", head, "--", prefix])
    objects: dict[str, str] = {}
    for record in listing.split(b"\0"):
        if not record:
            continue
        meta, raw_name = record.split(b"\t", 1)
        mode, kind, oid = meta.decode("ascii").split()
        relative = Path(os.fsdecode(raw_name)).relative_to(prefix)
        if mode not in ("100644", "100755") or kind != "blob" or ".." in relative.parts:
            raise MigrationRefused("replacement committed tree contains non-plain source")
        objects[relative.as_posix()] = oid
        if len(objects) > MAX_FILES:
            raise MigrationRefused("replacement tree exceeds file bound")
    sources: dict[str, bytes] = {}
    entries = total = 0
    pending = [SCRIPTS.parent]
    while pending:
        directory = pending.pop()
        if len(directory.relative_to(SCRIPTS.parent).parts) > 32:
            raise MigrationRefused("replacement tree exceeds depth bound")
        with os.scandir(directory) as children:
            for child in children:
                entries += 1
                if entries > MAX_FILES * 2:
                    raise MigrationRefused("replacement tree exceeds entry bound")
                path = Path(child.path)
                info = child.stat(follow_symlinks=False)
                if getattr(info, "st_file_attributes", 0) & 1024:
                    raise MigrationRefused("replacement entry is not plain")
                if stat.S_ISDIR(info.st_mode):
                    if child.name != "__pycache__":
                        pending.append(path)
                    continue
                data = _bootstrap_read(root, path)
                total += len(data)
                if total > MAX_BYTES or len(sources) >= MAX_FILES:
                    raise MigrationRefused("replacement source exceeds byte bound")
                sources[path.relative_to(SCRIPTS.parent).as_posix()] = data
    if sources.keys() != objects.keys():
        raise MigrationRefused("replacement differs from complete committed tree")
    # Raw Git blob identities require no filters, text conversions, or helper imports.
    algorithm = "sha1" if len(head) == 40 else "sha256"
    for name, data in sources.items():
        digest = hashlib.new(
            algorithm, b"blob " + str(len(data)).encode() + b"\0" + data
        ).hexdigest()
        if digest != objects[name]:
            raise MigrationRefused("replacement differs from committed tree")
    with tempfile.TemporaryDirectory(prefix="work-loop-verified-") as temporary:
        snapshot = Path(temporary)
        for name, data in sources.items():
            target = snapshot / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        VERIFIED_SCRIPTS = snapshot / "scripts"
        try:
            yield
        finally:
            VERIFIED_SCRIPTS = None
            for name, module in list(sys.modules.items()):
                source = getattr(module, "__file__", None)
                if source and str(source).startswith(str(snapshot) + os.sep):
                    sys.modules.pop(name, None)


def _cli() -> Any:
    """Load the explicitly selected release, without invoking normal preflight."""
    if VERIFIED_SCRIPTS is None:
        raise MigrationRefused("replacement source has not been verified")
    alias = (
        "work_loop_migration_cli_"
        + hashlib.sha256(str(VERIFIED_SCRIPTS).encode()).hexdigest()[:12]
    )
    if alias not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            alias, VERIFIED_SCRIPTS / "work-supervisor.py"
        )
        if spec is None or spec.loader is None:
            raise MigrationRefused("cannot load the selected supervisor source")
        module = importlib.util.module_from_spec(spec)
        previous = (sys.dont_write_bytecode, sys.pycache_prefix)
        try:
            with tempfile.TemporaryDirectory(prefix="work-loop-migration-pyc-") as scratch:
                sys.dont_write_bytecode, sys.pycache_prefix = True, scratch
                sys.modules[alias] = module
                spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(alias, None)
            raise
        finally:
            sys.dont_write_bytecode, sys.pycache_prefix = previous
    return sys.modules[alias]


def _json(value: Any) -> bytes:
    """Use one deterministic, strict representation for digest and receipt."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _digest(data: bytes) -> str:
    """Hash exact bytes without accepting a caller-provided digest."""
    return hashlib.sha256(data).hexdigest()


def _read(ws: Any, root: Path, path: Path, limit: int = MAX_RECORD) -> bytes:
    """Read one bounded plain file through the existing confinement boundary."""
    safety = _cli()._supervisor("_supervisor_commit.py").sibling("_file_safety.py")
    return bytes(safety.read_confined_regular_file(root, path, max_bytes=limit))


def _tree(ws: Any, root: Path, *, installed: bool = False) -> dict[str, str]:
    """Fingerprint a bounded tree; cached Python bytecode is not installed code."""
    safety = _cli()._supervisor("_supervisor_commit.py").sibling("_file_safety.py")
    files = safety.list_confined_regular_files(
        root,
        root,
        max_files=MAX_FILES,
        max_entries=MAX_FILES * 2,
        max_depth=32,
    )
    found: dict[str, str] = {}
    remaining = MAX_BYTES
    for path in sorted(files):
        relative = path.relative_to(root)
        if installed and "__pycache__" in relative.parts:
            continue
        if not installed and relative.name == GATE_OUTPUT and (
                len(relative.parts) == 1
                or (len(relative.parts) == 2 and RUN.fullmatch(relative.parts[0]))):
            continue  # display-only output that gate execution rewrites; never read
        data = _read(ws, root, path, min(MAX_RECORD, remaining))
        remaining -= len(data)
        found[relative.as_posix()] = _digest(data)
    return found


def _decode(data: bytes) -> dict[str, Any]:
    """Reject duplicate fields and non-object records."""
    record = _cli()._supervisor("_supervisor_execution.py").load_json(data)
    if not isinstance(record, dict):
        raise MigrationRefused("migration record must be an object")
    return record


def _runs(ws: Any) -> dict[str, str]:
    """Find every existing run, refusing ambiguous store identities."""
    safety = _cli()._supervisor("_supervisor_commit.py").sibling("_file_safety.py")
    base = ws.git.hardened.pins.git_dir / "agentbundle-supervisor"
    result: dict[str, str] = {}
    safety.validate_confined_directory(ws.git.hardened.pins.git_dir, base)
    with os.scandir(base) as entries:
        for count, entry in enumerate(entries, 1):
            if count > 1000 or (entry.name != "gates" and not RUN.fullmatch(entry.name)):
                raise MigrationRefused("unknown or oversized supervisor store directory set")
            directory = base / entry.name
            safety.validate_confined_directory(base, directory)
            if entry.name == "gates":
                continue  # Reserved metadata remains covered by the full-store snapshot.
            raw = _read(ws, directory, directory / "spec", 65536).decode("utf-8")
            if _cli()._clean_spec(raw) != raw:
                raise MigrationRefused("run store has an invalid spec identity")
            result[directory.name] = raw
    if not result or len(result) > 1000:
        raise MigrationRefused("no bounded set of existing runs")
    return result


def _idle(ws: Any, runs: dict[str, str], selected: str, target: dict[str, str]) -> None:
    """All run work must be settled before installation control changes."""
    admission = _cli()._supervisor("_supervisor_admission.py")
    for run_id, spec in runs.items():
        other = admission.Workspace(ws.root, spec)
        store = other.attempts._store_dir(run_id)
        pins = other.attempts._store_record(run_id, "pins.json")
        if pins is None or pins.get("spec") != spec:
            raise MigrationRefused("run has missing or mismatched pins")
        digests = other.attempts._digest_map(pins, "digests", "pins.json")
        if any(
            digests.get(name) != target[name]
            for name in ("supervisor-policy.json", "review-rules.json")
        ):
            raise MigrationRefused("migration cannot change governing policy or review rules")
        if run_id != selected and spec == ws.spec_rel and digests != target:
            raise MigrationRefused("another run for this spec has incompatible pins")
        issuance = other.attempts._load(run_id, store)
        if issuance is not None and not (
            issuance.reported or issuance.superseded or (issuance.refused and issuance.cleared)
        ):
            raise MigrationRefused(
                "close every open or uncleared attempt with its pinned tools first"
            )
        names = _tree(other, store)
        for name in names:
            marker = re.fullmatch(
                r"attempts/(\d{6})\.(?:reported|superseded|cleared|stale|refused\.json)",
                name,
            )
            if marker is not None and f"attempts/{marker[1]}.json" not in names:
                raise MigrationRefused("attempt marker has no issuance record")
        if any(name in names for name in ("regenerate.json", "admitted-skill.json")):
            raise MigrationRefused("pending regeneration must finish before migration")
        for name in names:
            if name.startswith("exec-") and name.endswith(".started.json"):
                prefix = name.removesuffix(".started.json")
                execution = _cli()._supervisor("_supervisor_execution.py")
                started = execution.decode_execution(_read(other, store, store / name))
                if (
                    started["run_id"] != run_id
                    or started["outcome"] != "started"
                    or started["execution_id"] != prefix
                ):
                    raise MigrationRefused("gate execution identity is malformed")
                if prefix + ".completed.json" in names:
                    completed = execution.decode_execution(
                        _read(other, store, store / (prefix + ".completed.json"))
                    )
                    if (
                        completed["run_id"] != run_id
                        or completed["outcome"] == "started"
                        or completed["execution_id"] != started["execution_id"]
                    ):
                        raise MigrationRefused("completed gate execution does not match its start")
                elif prefix + ".recovered" in names:
                    if _read(other, store, store / (prefix + ".recovered")) != b"recovered\n":
                        raise MigrationRefused("gate recovery marker is malformed")
                else:
                    raise MigrationRefused(
                        "unfinished gate execution must settle with pinned tools"
                    )
            if name.startswith("consumed/"):
                record = _decode(_read(other, store, store / name))
                if (
                    type(record.get("schema_version")) is not int
                    or record["schema_version"] != 1
                    or record.get("run_id") != run_id
                    or not isinstance(record.get("request_id"), str)
                    or not isinstance(record.get("task_id"), str)
                    or not HEX.fullmatch(str(record.get("revision", "")))
                ):
                    raise MigrationRefused("concurrent execution record is malformed")
                if record.get("state") not in (
                    "landed",
                    "floor",
                    "discarded",
                    "cancelled",
                    "conflict",
                ):
                    raise MigrationRefused("unresolved concurrent execution prevents migration")
        if other.attempts.held_state(run_id):
            raise MigrationRefused("held results prevent migration")
        product = other.git.product_record(run_id)
        if product is None or not other.git.product_ref_view(product)[2]:
            raise MigrationRefused("product ref is missing or differs from its recorded value")


def _target(ws: Any) -> tuple[str, dict[str, str], dict[str, str]]:
    """Require every installed byte to equal the committed tracked skill."""
    skill = SCRIPTS.parent
    prefix = skill.relative_to(ws.root).as_posix()
    if not any(
        prefix == home + "work-loop"
        for home in (
            ".agents/skills/",
            ".claude/skills/",
            ".kiro/skills/",
            ".github/skills/",
        )
    ):
        raise MigrationRefused("run migration from a tracked installed work-loop skill")
    installed = _tree(ws, skill, installed=True)
    tracked = {
        name[len(prefix) + 1 :]: entry
        for name, entry in ws.git.tree_modes().items()
        if name.startswith(prefix + "/")
    }
    if set(tracked) != set(installed):
        raise MigrationRefused("complete installed skill must match its committed tree")
    remaining = MAX_BYTES
    ordered = sorted(tracked)
    if any(tracked[name][0] not in ("100644", "100755") for name in ordered):
        raise MigrationRefused("committed installed files must be regular files")
    deadline = time.monotonic() + 60

    def check_budget() -> None:
        """Bound committed-blob verification inside the held locks."""
        if time.monotonic() >= deadline:
            raise MigrationRefused("installed tree verification exceeded its time budget")

    with contextlib.closing(
        ws.git.iter_blobs(
            (tracked[name][1] for name in ordered),
            check_budget=check_budget,
            limit=MAX_RECORD,
        )
    ) as blobs:
        for name, data in zip(ordered, blobs, strict=True):
            remaining -= len(data)
            if remaining < 0 or _digest(data) != installed[name]:
                raise MigrationRefused("complete installed skill must match its committed tree")
    pinned = {name: digest for name, digest in installed.items() if ws.attempts._pinned_name(name)}
    if not all(name in pinned for name in ("supervisor-policy.json", "review-rules.json")):
        raise MigrationRefused("replacement lacks governing policy or review rules")
    return prefix, installed, pinned


def _snapshot(
    ws: Any,
    runs: dict[str, str],
    run_id: str,
    replay: dict[str, Any] | None = None,
    approved: str | None = None,
) -> dict[str, Any]:
    """Capture the exact transition, normalizing only its own interrupted writes."""
    ws.git.fresh_head()
    prefix, installed, target = _target(ws)
    _idle(ws, runs, run_id, target)
    store = ws.attempts._store_dir(run_id)
    pin_bytes = _read(ws, store, store / "pins.json")
    old_bytes = pin_bytes
    if replay is not None:
        old_bytes = replay["preview"]["old_pins"].encode()
        old = _decode(old_bytes)
        new_bytes = _json({**old, "digests": target})
        if pin_bytes not in (old_bytes, new_bytes):
            raise MigrationRefused("pins differ from both sides of the approved transition")
    pins = _decode(old_bytes)
    _json(pins)  # Reject non-finite JSON values before creating a receipt.
    if (
        type(pins.get("schema_version")) is not int
        or pins["schema_version"] != 1
        or pins.get("run_id") != run_id
        or pins.get("spec") != ws.spec_rel
    ):
        raise MigrationRefused("pin identity does not match this run")
    if "gate_execution_protocol" in pins and (
        type(pins["gate_execution_protocol"]) is not int or pins["gate_execution_protocol"] != 1
    ):
        raise MigrationRefused("unknown gate execution protocol")
    old_digests = ws.attempts._digest_map(pins, "digests", "pins.json")
    if replay is None and old_digests == target:
        raise MigrationRefused("run pins already match this installation")
    for name in ("supervisor-policy.json", "review-rules.json"):
        if old_digests.get(name) != target[name]:
            raise MigrationRefused("migration cannot change governing policy or review rules")
    base = ws.git.hardened.pins.git_dir / "agentbundle-supervisor"
    history = _tree(ws, base)
    history[run_id + "/pins.json"] = _digest(old_bytes)
    if replay is not None:
        history.pop(run_id + "/migration-" + str(approved) + ".json", None)
    product = ws.git.product_record(run_id)
    if product is None:
        raise MigrationRefused("product record disappeared during preview")
    return {
        "schema_version": 1,
        "root": str(ws.root),
        "git_dir": str(ws.git.hardened.pins.git_dir),
        "spec": ws.spec_rel,
        "run_id": run_id,
        "head": ws.git.head(),
        "head_ref": ws.attempts.head_state()[0],
        "product": {"name": product.name, "recorded": product.recorded},
        "skill": prefix,
        "installed": installed,
        "target": target,
        "old_pins": old_bytes.decode("utf-8"),
        "history": history,
    }


def _checkpoint(stage: str) -> None:
    """Crash-injection seam; production never interrupts the transition here."""


def migrate(
    ws: Any, *, approved: str | None = None, authority_ref: str | None = None
) -> dict[str, Any]:
    """Preview or apply under checkout admission and all existing spec locks."""
    cli = _cli()
    admission = cli._supervisor("_supervisor_admission.py")
    commit = cli._supervisor("_supervisor_commit.py")
    safety = commit.sibling("_file_safety.py")
    lock = commit.sibling("_statelock.py")
    mutation = commit.sibling("_confined_mutation.py")
    if approved is not None and (
        not HEX.fullmatch(approved) or not admission.check_authority_ref(authority_ref, "owner")
    ):
        raise MigrationRefused(
            "apply requires an exact preview digest and owner authority reference"
        )
    admission.check_git_config(ws)
    admission.refuse_unsupported_ref_storage(ws)
    options = {
        "timeout": float(ws.policy["run_lock_timeout_seconds"]),
        "stale_after": float(ws.policy["run_lock_stale_seconds"]),
    }
    with contextlib.ExitStack() as stack:
        stack.enter_context(lock.exclusive(admission._checkout_path(ws), **options))
        runs = _runs(ws)
        for spec in sorted(set(runs.values())):
            other = admission.Workspace(ws.root, spec)
            safety.validate_confined_directory(ws.root, other.local.lock_target.parent)
            stack.enter_context(lock.exclusive(other.local.lock_target, **options))
        if runs != _runs(ws):
            raise MigrationRefused("run identities changed while locking")
        approvals = ws.approvals()
        if not approvals or approvals[0]["run_id"] not in runs:
            raise MigrationRefused("committed approvals do not name an existing run")
        run_id = approvals[0]["run_id"]
        store = ws.attempts._store_dir(run_id)
        receipt_path = store / ("migration-" + str(approved) + ".json")
        replay = None
        if approved is not None and os.path.lexists(receipt_path):
            replay = _decode(_read(ws, store, receipt_path))
            if (
                set(replay) != {"schema_version", "authority_ref", "preview"}
                or type(replay["schema_version"]) is not int
                or replay["schema_version"] != 1
                or replay["authority_ref"] != authority_ref
                or not isinstance(replay["preview"], dict)
                or not isinstance(replay["preview"].get("old_pins"), str)
                or _digest(_json(replay["preview"])) != approved
            ):
                raise MigrationRefused("existing transition receipt differs from approval")
        preview = _snapshot(ws, runs, run_id, replay, approved)
        digest = _digest(_json(preview))
        if approved is None:
            return {"preview": preview, "digest": digest}
        if digest != approved:
            raise MigrationRefused("preview is stale; review a fresh preview")
        receipt = {"schema_version": 1, "authority_ref": authority_ref, "preview": preview}
        if replay is None:
            mutation.confined_create(store, receipt_path, _json(receipt))
        _checkpoint("receipt-written")
        if _digest(_json(_snapshot(ws, runs, run_id, receipt, approved))) != approved:
            raise MigrationRefused("transition changed before pin replacement")
        pins = {**_decode(preview["old_pins"].encode()), "digests": preview["target"]}
        target_bytes = _json(pins)
        if _read(ws, store, store / "pins.json") != target_bytes:
            mutation.confined_atomic_replace(store, store / "pins.json", target_bytes)
        _checkpoint("pins-replaced")
        return {
            "migrated": run_id,
            "digest": digest,
            "receipt": receipt_path.relative_to(ws.git.hardened.pins.git_dir).as_posix(),
        }


def main(argv: list[str] | None = None, *, cwd: Path | None = None) -> int:
    """Print one JSON result; exit 1 for a refusal and 2 for invalid CLI syntax."""
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="verb", required=True)
    verbs.add_parser("preview").add_argument("spec_dir")
    apply = verbs.add_parser("apply")
    apply.add_argument("spec_dir")
    apply.add_argument("--digest", required=True)
    apply.add_argument("--authority-ref", required=True)
    args = parser.parse_args(argv)
    try:
        with _bootstrap(cwd):
            return _main_verified(args, cwd)
    except (ValueError, OSError, RuntimeError) as exc:
        print(
            json.dumps({
                "refusal": {"code": "migration-refused", "owner": "controller", "detail": str(exc)}
            })
        )
        return 1


def _main_verified(args: argparse.Namespace, cwd: Path | None) -> int:
    """Run only after the complete replacement source has passed bootstrap."""
    cli = _cli()
    undo = cli._isolate_bytecode()
    admission = cli._supervisor("_supervisor_admission.py")
    commit = cli._supervisor("_supervisor_commit.py")
    lock = commit.sibling("_statelock.py")
    mutation = commit.sibling("_confined_mutation.py")
    try:
        root = cli._repo_root(cwd)
        if cli._clean_spec(args.spec_dir) != args.spec_dir:
            raise MigrationRefused("spec path must be canonical and repository-relative")
        spec = cli._spec_rel(root, args.spec_dir)
        admission = cli._supervisor("_supervisor_admission.py")
        ws = admission.Workspace(root, spec)
        result = migrate(
            ws,
            approved=getattr(args, "digest", None),
            authority_ref=getattr(args, "authority_ref", None),
        )
        print(json.dumps(result, sort_keys=True))
        return 0
    except (
        ValueError,
        OSError,
        RuntimeError,
        cli.UsageError,
        admission.Refusal,
        commit.SupervisorGitError,
        lock.StateLockError,
        mutation.MutationDenied,
    ) as exc:
        print(
            json.dumps({
                "refusal": {"code": "migration-refused", "owner": "controller", "detail": str(exc)}
            })
        )
        return 1
    finally:
        undo()


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        configure = getattr(stream, "reconfigure", None)
        if configure is not None:
            configure(encoding="utf-8")
    raise SystemExit(main())
