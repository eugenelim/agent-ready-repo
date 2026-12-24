"""``agentbundle verify-installed`` — installed files against their recorded SHA-256.

A read-only, offline gate for adopter CI. For every file entry a scope's state
file records under the selected packs, it compares the on-disk SHA-256 with the
recorded one and lists each entry that is ``changed``, ``missing`` or
``unverifiable``. Exit codes: 0 when it checked at least one entry and listed
none, 1 when it listed any, 2 when it cannot run a meaningful check (an unknown
pack, a requested scope without a state file, nothing to check, or an unusable
state file).

The check trusts the state file in the same checkout: an edit that also
rewrites or removes the recorded entry passes, and an unrecorded file is never
read. Pair it with required review of state-file changes.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

CHANGED, MISSING, UNVERIFIABLE = "changed", "missing", "unverifiable"
DEFAULT_SCOPES = ["user", "repo", "local"]
SHA256_HEX = re.compile(r"[0-9a-f]{64}")
# A state file larger than this is refused rather than read into memory.
STATE_FILE_LIMIT = 64 << 20


class _Refusal(Exception):
    """A condition under which the command checks nothing and exits 2."""


def _load(base: Path, state_path: Path):
    """Load one state file through a confined, no-follow, single-link read.

    Returns None only when nothing at all exists at the path; a dangling link,
    a directory or any other entry is a refusal, never "no state file".
    """
    from agentbundle.catalogue_tooling.file_safety import (
        UnsafeContentError,
        read_confined_regular_file,
    )
    from agentbundle.config import ConfigError, parse_state_text

    try:
        os.lstat(state_path)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise _Refusal(f"cannot read state file {state_path}: {exc}") from exc
    try:
        raw = read_confined_regular_file(base, state_path, max_bytes=STATE_FILE_LIMIT)
        text = raw.decode("utf-8")
        state = parse_state_text(text, state_path)
        _refuse_dropped_file_entries(text, state_path)
        return state
    except _Refusal:
        raise
    except (UnsafeContentError, ConfigError, OSError, UnicodeDecodeError) as exc:
        raise _Refusal(f"cannot read state file {state_path}: {exc}") from exc
    except Exception as exc:  # noqa: BLE001 - a malformed state file must refuse (exit 2)
        # The state parser can fail in shapes it does not wrap (a TypeError from a
        # wrongly typed value, a RecursionError from deep nesting); a gate refuses all of them.
        raise _Refusal(f"state file {state_path} is not valid: {type(exc).__name__}") from exc


def _refuse_dropped_file_entries(text: str, state_path: Path) -> None:
    """Refuse a file entry the state parser would drop because it is not a table.

    The shared parser keeps only table-valued ``files`` entries, so a corrupted
    entry would vanish from the check instead of failing it.
    """
    import tomllib

    for pack_body in tomllib.loads(text).get("pack", {}).values():
        for adapter_body in pack_body.get("adapters", {}).values():
            for relpath, entry in (adapter_body.get("files") or {}).items():
                if not isinstance(entry, dict):
                    raise _Refusal(
                        f"state file {state_path} is not valid: "
                        f"the entry for {relpath} is not a table"
                    )


def _classify(base: Path, relpath: str, recorded: object) -> str | None:
    """Return the entry's status, or None when the file matches its recorded SHA."""
    from agentbundle.catalogue_tooling.file_safety import (
        UnsafeContentError,
        sha256_confined_regular_file,
    )

    if not isinstance(recorded, str) or not SHA256_HEX.fullmatch(recorded):
        return UNVERIFIABLE
    try:
        digest = sha256_confined_regular_file(base, base / relpath)
    except UnsafeContentError as exc:
        return MISSING if isinstance(exc.__cause__, FileNotFoundError) else UNVERIFIABLE
    except (OSError, ValueError):
        return UNVERIFIABLE
    return None if digest == recorded else CHANGED


def _check(args: argparse.Namespace) -> tuple[int, list[dict]]:
    """Return ``(checked, listed)`` for the selection, or raise ``_Refusal``."""
    from agentbundle.commands._common import state_locations

    scopes = [args.scope] if args.scope else DEFAULT_SCOPES
    wanted = set(args.pack or [])
    rows = []
    for scope, base, state_path in state_locations(Path(args.root).resolve(), scopes):
        state = _load(base, state_path)
        if state is None:
            if args.scope:
                raise _Refusal(f"no state file for the {scope} scope at {state_path}")
            continue
        for (pack, adapter), pack_state in state.packs.items():
            if not wanted or pack in wanted:
                rows.append((scope, pack, adapter, base, pack_state))
    unknown = sorted(wanted - {pack for _, pack, *_ in rows})
    if unknown:
        raise _Refusal("not installed in the selected scopes: " + ", ".join(unknown))
    checked, listed = 0, []
    for scope, pack, adapter, base, pack_state in sorted(rows, key=lambda r: r[:3]):
        for relpath in sorted(pack_state.files):
            checked += 1
            status = _classify(base, relpath, pack_state.file_sha(relpath))
            if status:
                listed.append({
                    "status": status,
                    "scope": scope,
                    "pack": pack,
                    "adapter": adapter,
                    "path": relpath,
                })
    if checked == 0:
        raise _Refusal("nothing was verified: the selection records no installed files")
    return checked, listed


def run(args: argparse.Namespace) -> int:
    """Entry point for ``agentbundle verify-installed``."""
    from agentbundle.catalogue_tooling.diagnostics import escape_rendered_value as esc

    try:
        checked, listed = _check(args)
    except _Refusal as exc:
        print("verify-installed: " + esc(str(exc)), file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps({"ok": not listed, "checked": checked, "files": listed}, indent=2))
    else:
        if listed:
            print("STATUS        SCOPE  PACK  ADAPTER  PATH")
        for f in listed:
            fields = (f["status"], f["scope"], f["pack"], f["adapter"], f["path"])
            print("  ".join(esc(v) for v in fields))
        print(f"{checked} files checked, {len(listed)} listed")
    return 1 if listed else 0
