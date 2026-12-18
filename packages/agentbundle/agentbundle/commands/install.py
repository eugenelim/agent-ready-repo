"""``agentbundle install`` — constrained-network pack installer.

The install verb is the load-bearing CLI surface for the
scope dimension. The handler enforces:

  - **Scope resolution** via :mod:`agentbundle.scope` (CLI flag > pack
    ``default-scope`` > built-in ``"repo"``).
  - **Cross-scope conflict** with ``--force`` semantics:
      - Pack already at the *requested* scope → refused (use ``upgrade``).
      - Pack at the *other* scope, no ``--force`` → refused; stderr
        names the other scope and the bypass flag.
      - Pack at the other scope, with ``--force`` → dual-scope install:
        re-confirms the existing scope and installs at the new scope,
        printing two ``installed:`` lines in repo-then-user order.
  - **Pre-flight order**: every scope's preconditions (``~``-expansion,
    Rails A/B/C re-check, path-jail probe) run **before** any write to
    either scope. A user-scope failure after a repo write would leave a
    half-applied install on disk, so we sequence: resolve → check → write.
  - **State-file v0.1 refusal** is delegated to
    :func:`config.load_state(..., for_write=True)`.

Tier-1/2/3 classification is unchanged from the pre-scope-dimension shape;
both scope roots use :func:`_classify_for_install`. Writes go through
:func:`safety.write_jailed` with the matching ``scope`` and
``allowed_prefixes`` so the user-scope jail fires.
"""

from __future__ import annotations

import functools
import io
import os
import re
import stat
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    import argparse

    from agentbundle.config import State
    from agentbundle.https_catalogue import CatalogueArchiveResult
    from agentbundle.safety import Tier
    from agentbundle.user_config import UserConfig

import contextlib
from datetime import UTC

from agentbundle.build import route_lookup
from agentbundle.build.main import _load_distribution_route_contract
from agentbundle.commands._drop_warning import enumerate_event_dropped_wirings

# enumerate_event_dropped_wirings is imported at module level so it is
# patchable from tests (the mock target is
# ``agentbundle.commands.install.enumerate_event_dropped_wirings``).

# The bundled route declarations decide which recipes and output roots belong
# to the opt-in dist-tree install surface.


@functools.cache
def _legacy_install_route_recipes() -> tuple[str, ...]:
    """Return the recipes the opt-in dist-tree install surface renders."""
    from agentbundle.build.main import default_recipes

    return default_recipes()


def _declared_output_subdirs() -> tuple[str, ...]:
    """Return declared output subtrees in the order routes are built.

    Ordered by each route's declared build order rather than alphabetically:
    two user-visible lines are rendered from this, and build order keeps the
    routes that existed before in the positions they already occupied, so a new
    route appends rather than reshuffling what adopters read.
    """
    contract = _load_distribution_route_contract()
    declarations = route_lookup.read_route_declarations(contract)
    behaviors = route_lookup.resolve_route_behaviors(contract)
    return tuple(
        declarations[identity].output_subdir
        for identity in sorted(
            declarations, key=lambda name: behaviors[name].build_order
        )
    )


# Read once on first use rather than at import. `diff` and `upgrade` import
# this module for the shared prefix predicate, and an unreadable bundled
# contract must reach them as a raised failure they can report, not as an
# import-time traceback out of an unrelated command.
@functools.cache
def _distribution_output_subdirs() -> tuple[str, ...]:
    """Return the declared output subtrees, reading the contract once."""
    return _declared_output_subdirs()


@functools.cache
def _dist_tree_prefixes() -> tuple[str, ...]:
    """Return each declared output subtree as a path prefix."""
    return tuple(f"{subdir}/" for subdir in _distribution_output_subdirs())


def _is_dist_tree_path(relpath: str) -> bool:
    """Return whether a recorded path belongs to a distribution route."""
    return relpath == "marketplace.json" or relpath.startswith(_dist_tree_prefixes())


def _resolves_under(candidate: Path, root: Path) -> bool:
    """Whether ``candidate`` really lives under ``root`` after resolution.

    These paths are composed from an output subdirectory the route contract
    supplies, and the result is handed to `shutil.rmtree`. The schema pins the
    declared values today, but a destructive path should not depend on that:
    resolve links first, then verify the prefix.
    """
    try:
        resolved_root = root.resolve(strict=False)
        resolved = candidate.resolve(strict=False)
    except (OSError, RuntimeError):
        return False
    return resolved != resolved_root and resolved.is_relative_to(resolved_root)


def _dist_tree_pack_subtrees(root: Path, pack_name: str) -> tuple[Path, ...]:
    """Return the contract-declared dist-tree subtrees for one pack."""
    return tuple(
        root / subdir / pack_name
        for subdir in _distribution_output_subdirs()
    )


def _emitted_install_routes_line(
    pack_name: str, route_paths: list[str]
) -> str:
    """Format the ordered route-emission summary for one installed pack."""
    return (
        f"emitted install routes for {pack_name} at "
        f"{_format_route_list(route_paths)}"
    )


def _dist_tree_removal_lines(subtree_roots: list[str]) -> list[str]:
    """Format the ordered destructive-action notices for dist-tree subtrees."""
    return [
        f"install --force will REMOVE legacy dist-tree subtree: "
        f"{root_rel}/ (recursively)"
        for root_rel in subtree_roots
    ]


@dataclass
class _ScopePlan:
    """One scope's worth of pre-flight + write data.

    Computed during pre-flight and consumed at write time. Keeping the
    fields in a dataclass lets the dual-scope path assemble *all*
    plans (and surface any pre-flight failure across either scope)
    before any side-effect runs.
    """

    scope: str
    root: Path  # absolute path of the scope's root
    state_path: Path  # absolute path of the scope's state file
    allowed_prefixes: list[str] | None
    state: State  # the loaded state at this scope (read-only mode)
    already_installed: bool
    # `.upstream.<ext>` companion relpaths written during this scope's
    # step-9 projection loop. Threaded to the install marker so the
    # adapt-to-project skill can surface class-2 work without re-walking
    # the tree. Stays empty when nothing collided.
    new_companions: list[str] = field(default_factory=list)


def _check_source_conflict(
    pack_name: str, scope: str, state: State | None, source_uri: str
) -> str | None:
    """Return an error message string if a source conflict is detected, else None.

    Refuse an install at ``scope`` when existing
    (pack, adapter) rows at that scope have a different canonical source from
    ``source_uri``. ``--force`` is NOT a parameter — callers must not gate
    this check on ``force``. ``source_uri`` is the logical catalogue URI
    (derived at the call site via ``getattr(args, "_source_uri", None) or
    catalogue_uri``); do not pass ``catalogue_uri`` directly.
    """
    if state is None:
        return None
    existing_rows = state.rows_for_pack(pack_name)
    if not existing_rows:
        return None
    from agentbundle.config import canonicalize_source
    incoming_canonical = canonicalize_source(source_uri)
    conflicts: list[tuple[str, str]] = []
    for adapter, ps in sorted(existing_rows.items()):
        existing_canonical = canonicalize_source(ps.source)
        if (
            incoming_canonical is None
            or existing_canonical is None
            or existing_canonical != incoming_canonical
        ):
            display = (
                existing_canonical if existing_canonical is not None else "unknown/legacy source"
            )
            conflicts.append((adapter, display))
    if not conflicts:
        return None
    incoming_display = (
        incoming_canonical if incoming_canonical is not None else "unknown/legacy source"
    )
    lines = [
        f"{pack_name}: source conflict at {scope} scope \u2014 "
        f"incoming source '{incoming_display}' differs from existing installation(s):",
    ]
    for adapter, display in conflicts:
        lines.append(f"  {adapter}: '{display}'")
    lines.append("--force does not override source conflicts.")
    lines.append(
        f"Recovery: run 'agentbundle upgrade --pack {pack_name}' from a concrete source "
        f"to migrate a legacy row, or uninstall all existing adapters first "
        f"('agentbundle uninstall --pack {pack_name}') then reinstall."
    )
    return "\n".join(lines)


def _owner_of(relpath: str, states: list[tuple[str, object]]) -> str | None:
    """Return "<scope>:<pack>" if any state records ownership of *relpath*."""
    for scope_name, state in states:
        if state is None:
            continue
        for (pack, _adapter), pack_state in getattr(state, "packs", {}).items():
            if relpath in getattr(pack_state, "files", {}):
                return f"{scope_name}:{pack}"
    return None


def _local_preflight_refusal(
    *,
    root: Path,
    pack_name: str,
    relpaths: list[str],
    repo_state: object,
    user_state: object,
    local_state: object,
) -> str | None:
    """Reasons a local-scope install must refuse, or ``None`` to proceed.

    Local scope promises to leave no trace: files are git-invisible via an
    exclude block, and uninstall restores the tree exactly. Each check below is
    a case where that promise cannot be kept, so refusing is the only honest
    outcome — and all three are ``--force``-immune, because ``--force`` cannot
    make a deletion reversible.
    """
    from agentbundle.local_exclude import tracked_paths

    # A tracked target. Writing over it would make the file dirty in
    # git while the exclude block claims it is invisible, and uninstall would
    # delete a file the repository owns.
    tracked = tracked_paths(root, relpaths)
    if tracked:
        listed = "\n  ".join(tracked[:10])
        more = f"\n  … and {len(tracked) - 10} more" if len(tracked) > 10 else ""
        return (
            f"refusing --scope local: {len(tracked)} target path(s) are already "
            f"tracked by git:\n  {listed}{more}\n"
            "A local install must leave no trace, and it cannot delete a tracked "
            "file on uninstall. This refusal is not overridable with --force."
        )

    # An untracked file with no ownership record anywhere. Matching
    # content does NOT grant ownership: uninstall would delete a file this tool
    # never created, which is the exact-restoration guarantee broken.
    states = [("repo", repo_state), ("user", user_state), ("local", local_state)]
    unowned = [
        rel for rel in relpaths
        if (root / rel).exists() and _owner_of(rel, states) is None
    ]
    if unowned:
        listed = "\n  ".join(unowned[:10])
        more = f"\n  … and {len(unowned) - 10} more" if len(unowned) > 10 else ""
        return (
            f"refusing --scope local: {len(unowned)} target path(s) already exist "
            f"and are not owned by any agentbundle install:\n  {listed}{more}\n"
            "Identical content would not make them ours — uninstall would delete "
            "a file this tool did not create. Move or remove them first. This "
            "refusal is not overridable with --force."
        )

    # Path-level collision with the opposing scope, across ANY pack.
    # The pack-level mutual exclusion upstream only catches the same pack
    # installed at both scopes; two DIFFERENT packs projecting the same path
    # slipped through, and the second install would silently take ownership of
    # the first's file.
    for rel in relpaths:
        owner = _owner_of(rel, [("repo", repo_state)])
        if owner is not None:
            return (
                f"refusing --scope local: {rel} is already owned by "
                f"{owner} at repo scope. Local and repo installs cannot share a "
                "projected path — uninstalling either would delete the other's "
                "file. This refusal is not overridable with --force."
            )
    return None


def run(args: argparse.Namespace) -> int:
    """Entry point for ``agentbundle install``.

    Returns 0 on success, non-zero on any failure. See module docstring
    for the dual-scope contract.
    """
    from agentbundle.build.adapters._sweep_guard import OrphanSweepRefused

    try:
        return _run(args)
    except OrphanSweepRefused as exc:
        # The refusal is correct — a sweep that cannot read the state file
        # must not delete what it cannot prove is unowned — but install reaches
        # it through each adapter's `project()`, and unhandled it arrived as a
        # traceback with internal paths on stderr.
        print(f"install: {exc}", file=sys.stderr)
        return 1


def _run(args: argparse.Namespace) -> int:
    """The install body; `run` owns the sweep-refusal boundary."""
    # Structural git answers are cached for this invocation only.
    from agentbundle.local_exclude import reset_git_query_cache

    reset_git_query_cache()

    from agentbundle import safety
    from agentbundle import scope as scope_mod
    from agentbundle.build import scope_rails
    from agentbundle.catalogue import CatalogueError, resolve_catalogue
    from agentbundle.commands._common import (
        check_spec_version_gate,
        confirm_or_refuse,
        format_plan_line,
        plan_action,
        resolve_catalogue_uri,
        summarize_plan,
    )
    from agentbundle.config import (
        ConfigError,
        PackState,
        canonicalize_source,
        load_pack_toml,
        load_state,
    )
    from agentbundle.render import render_pack

    # pack-profiles: `install --profile <name>` dispatches to the
    # batch orchestrator. The CLI mutex guarantees exactly one of --pack /
    # --profile; `--scope` is rejected here because a profile declares its own
    # scope (argparse can't express that mutex — --scope is valid with --pack).
    # Guarded before `args.pack` is read, which is None under --profile.
    if args.profile:
        if args.scope is not None:
            print(
                "install: --scope is not allowed with --profile; a profile "
                "declares its own scope in its manifest",
                file=sys.stderr,
            )
            return 1
        return _run_profile(args)

    # `--pack` / `--profile` is no longer an argparse-required group,
    # because a direct source arrives as the positional with neither flag.
    # "Exactly one of --pack / --profile / a direct source" is enforced here
    # instead, and a usage error still exits 2 so the observable contract is
    # what it was.
    if not args.pack:
        from agentbundle.commands._common import direct_source_root
        from agentbundle.commands.validate import _has_direct_marker
        from agentbundle.direct_install import _print_refusal, run_direct_install
        from agentbundle.direct_source import DirectAdmissionError

        positional = args.catalogue
        if positional and positional.startswith("git+https://"):
            # A remote direct source is a string, not a path; acquisition
            # resolves it to a tree before admission sees it.
            return run_direct_install(args, positional)
        # Normalised once, at the boundary: `classify_direct_source` takes the
        # source's identity from the last segment of its root, and `install .`
        # — the canonical spelling of "this directory" — has no last segment.
        candidate = direct_source_root(positional) if positional else None
        try:
            marked = candidate is not None and _has_direct_marker(candidate)
        except DirectAdmissionError as exc:
            # The marker probe refuses (entry bound, link-like child). Uncaught,
            # that reached the terminal as a stack trace carrying internal paths
            # instead of the registered exit-1 refusal every other direct
            # refusal prints.
            _print_refusal(exc.diagnostic)
            return 1
        if marked:
            return run_direct_install(args, candidate)
        print(
            "install: one of --pack, --profile, or a direct source directory "
            "is required\n"
            "  --pack NAME       install a pack from a catalogue\n"
            "  --profile NAME    install a curated set of packs\n"
            "  <path>            install a skill folder, a skills/ collection, "
            "or a direct pack",
            file=sys.stderr,
        )
        return 2

    pack_name: str = args.pack
    # Resolve the default source when the `catalogue` positional was
    # omitted (an explicit arg short-circuits through layer 1 unchanged).
    try:
        catalogue_uri: str = resolve_catalogue_uri(args)
    except CatalogueError as exc:
        print(f"install: {exc}", file=sys.stderr)
        return 1
    cli_scope: str | None = args.scope
    force: bool = bool(args.force)
    force_merge: bool = bool(args.force_merge)
    dry_run: bool = bool(args.dry_run)
    yes: bool = bool(args.yes)
    cli_adapter: str | None = args.adapter
    # User-config attached by `cli.py:main()` via args._user_config.
    # Default to None for callers that construct an args namespace by
    # hand (tests) or for any code path that bypasses main(). The
    # pre-flight in `_resolve_target_adapter` no-ops when this is None,
    # so legacy callers see exactly today's behavior.
    user_config: UserConfig | None = getattr(args, "_user_config", None)
    # Org preferred-adapter hint — read once, used at every _resolve_target_adapter
    # call site below.  A blank or absent [organization].preferred_adapter yields
    # None and leaves all existing behaviour unchanged.  A present but invalid
    # value (not in the shipped adapter contract) is diagnosed here, before any
    # I/O, so the install exits 1 with a clear error message.
    from agentbundle.source_defaults import read_packaged_preferred_adapter as _read_pref_adapter
    try:
        _org_preferred_adapter: str | None = _read_pref_adapter()
    except CatalogueError as exc:
        print(f"install: {exc}", file=sys.stderr)
        return 1
    output_root = Path(args.output).resolve()

    # `--force-merge` runtime binding (Step 2's resolved scope is the
    # source of truth — see below). The early check here catches an
    # explicit ``--scope repo``; the resolved-scope check after
    # Step 2 catches the case where the pack defaults to repo scope.
    if force_merge and cli_scope == "repo":
        print(
            "install: --force-merge is bound to user scope; pass --scope user "
            "or omit --force-merge",
            file=sys.stderr,
        )
        return 1

    # `--dry-run` is a read-only preview; `--force` performs destructive
    # cleanup (Step 3c's rmtree / orphan unlink / state rewrite). The two are
    # contradictory — refuse up front, before Step 3c can touch anything, so a
    # preview never runs that cleanup. Previewing *what --force would clean* is
    # a separate future feature.
    if dry_run and force:
        print(
            "install: --dry-run is incompatible with --force: --force performs "
            "destructive cleanup (removing leftover files, rewriting state) that "
            "a read-only preview must not do. Run --dry-run without --force to "
            "preview, or --force without --dry-run to apply.",
            file=sys.stderr,
        )
        return 1

    # `--adapter` is admitted at both scopes; there is no
    # user-scope-only binding. The handler-level
    # mutex with `--emit-install-routes` runs after `scope.resolve()`
    # so it consults the resolved scope (matches the existing
    # `force_merge` precedent below).
    #
    # Backward-compat for test fixtures: argparse always sets the
    # attribute (default False) so `hasattr` is the discriminator
    # between "real CLI invocation" (attribute present) and "test
    # fixture with a bare SimpleNamespace" (attribute absent). Test
    # fixtures that pre-date per-IDE projection *at repo scope* want
    # the legacy dist-tree shape; treating absent-attribute as the
    # "legacy dist-tree" value preserves their assertions while real
    # CLI calls without the flag flow through the new per-IDE
    # projection path. The fallback is scope-dependent because the
    # `emit_install_routes` flag is only meaningful at repo scope —
    # firing the user-scope binding refusal on every legacy test
    # fixture would be a false positive. Note: cli_scope is the raw
    # CLI flag here (Step 2's `requested_scope` resolution hasn't
    # run yet); user-scope tests pass `scope="user"` explicitly so
    # the discriminator is accurate.
    if hasattr(args, "emit_install_routes"):
        emit_install_routes: bool = bool(args.emit_install_routes)
    else:
        # Absent attribute → repo-scope legacy callers want dist-tree
        # shape; user-scope and local-scope callers want the new path-jail.
        # Use `not in ("user", "local")` rather than `== "repo"` so
        # legacy/programmatic callers with cli_scope=None continue to get the
        # dist-tree path (None not in ("user", "local") is True).
        emit_install_routes = cli_scope not in ("user", "local")

    # Range-check the CLI-supplied pack name before any I/O. The manifest's
    # `pack.name` is checked by `_assert_pack_metadata_shape` below; this
    # second check covers `args.pack` itself, which becomes a TOML key in
    # `dump_state` and a TOML basic-string value in `_append_install_marker`.
    # Injection is structurally prevented by `_emit_basic_string` /
    # `_toml_key`, but refusing here is the bell-rings-loud companion.
    if not _PACK_NAME_RE.fullmatch(pack_name):
        print(
            f"install: pack {pack_name!r} has invalid name: "
            f"must match ^[a-z0-9][a-z0-9-]*$ per docs/README.md",
            file=sys.stderr,
        )
        return 1

    # ── Step 1: Resolve catalogue + locate + spec gate ────────────────────────
    # For catalogue+https:// and archive+https:// sources, call the provenance-
    # aware fetcher directly so artifact_uri / archive_sha256 / source_revision
    # can be recorded in PackState. For all other source types, fall through to
    # resolve_catalogue (which returns only a Path).
    _https_provenance: CatalogueArchiveResult | None = None
    if catalogue_uri.startswith(("catalogue+https://", "archive+https://")):
        from agentbundle.https_catalogue import fetch_catalogue_archive_with_provenance
        try:
            _archive_result = fetch_catalogue_archive_with_provenance(catalogue_uri)
            catalogue_dir = _archive_result.path
            _https_provenance = _archive_result
        except CatalogueError as exc:
            print(f"install: {exc}", file=sys.stderr)
            return 1
    else:
        try:
            catalogue_dir = resolve_catalogue(catalogue_uri)
        except CatalogueError as exc:
            print(f"install: {exc}", file=sys.stderr)
            return 1

    # Refuse source-distribution archives (B4 AC): kind=agentbundle-self-hosted-source.
    # Detected by the presence of self-hosted-source-manifest.json in the resolved dir.
    if catalogue_dir.is_dir() and (catalogue_dir / "self-hosted-source-manifest.json").exists():
        print(
            "install: archive kind is agentbundle-self-hosted-source — "
            "this is a source distribution, not an installable catalogue archive",
            file=sys.stderr,
        )
        return 1

    # Load catalogue.toml for operator-declared user-dir.
    # Absent catalogue.toml → user_dir stays at the default "~/.agentbundle".
    _catalogue_user_dir = "~/.agentbundle"
    try:
        from agentbundle.catalogue_tooling.config import load_catalogue_config
        _cat_config = load_catalogue_config(catalogue_dir)
        if _cat_config is not None:
            _catalogue_user_dir = _cat_config.user_dir
    except Exception:
        pass  # catalogue_tooling optional at install time; default stays

    pack_dir = _locate_pack(catalogue_dir, pack_name)
    if pack_dir is None:
        from agentbundle.pack_renames import hint_for_root, print_not_found

        print_not_found(
            f"install: pack {pack_name!r} not found in catalogue at {catalogue_dir}; "
            "expected packs/<pack>/ or <catalogue>/<pack>/",
            hint_for_root(
                pack_name,
                catalogue_dir=catalogue_dir,
                source=catalogue_uri,
                root=output_root,
                root_arg=args.output,
                command="install",
                explicit_adapter=cli_adapter,
            ),
        )
        return 1
    try:
        pack_toml = load_pack_toml(pack_dir / "pack.toml")
    except ConfigError as exc:
        print(f"install: {exc}", file=sys.stderr)
        return 1
    gate = check_spec_version_gate(pack_toml)
    if gate is not None:
        return gate
    # Defence-in-depth against pack-metadata-driven TOML injection: refuse
    # manifests whose name / version fall outside their canonical grammars
    # before any write. The relpath half of the check runs after
    # `render_pack` (it needs the projection) — see Step 7 below.
    try:
        _assert_pack_metadata_shape(pack_toml)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    # ── Step 2: Resolve scope ─────────────────────────────────────────────────
    # v0.1 vs v0.2 contract acceptance: a stray
    # [pack.install] table on a v0.1 pack is *ignored*. We gate the
    # install table on the declared contract version so a legacy pack
    # carrying `default-scope = "user"` does NOT resolve to user scope.
    # Mirrors validate.py:_allowed_scopes, kept in sync intentionally.
    from agentbundle.config import pack_spec_version

    # v0.2 introduced `[pack.install]`; v0.3 added
    # `user-scope-hooks`; v0.6 added `allowed-adapters`.
    # Mirror validate.py:_allowed_scopes — every version >= 0.2 carries
    # the install table. The v0.1 path stays gateless (legacy implied
    # `default-scope = "repo"`).
    _pack_version = pack_spec_version(pack_toml)
    if _pack_version is None or _pack_version == "0.1":
        pack_install = None
    else:
        pack_install = pack_toml.get("pack", {}).get("install")
    try:
        requested_scope = scope_mod.resolve(
            cli_scope, pack_install, pack_name=pack_name
        )
    except scope_mod.ScopeRefused as exc:
        print(
            f"install: {exc.pack_name}: scope {exc.requested!r} not in "
            f"allowed-scopes {exc.allowed}",
            file=sys.stderr,
        )
        return 1

    # ``--force-merge`` is bound to user scope only.
    # Gate on the *resolved* scope (the source of truth post-Step 2)
    # so a pack defaulting to repo scope also surfaces the refusal,
    # not just an explicit `--scope repo`.
    if force_merge and requested_scope != "user":
        print(
            "install: --force-merge is bound to user scope; pass --scope user "
            "or omit --force-merge",
            file=sys.stderr,
        )
        return 1

    # Handler-level mutex (after Step 2 so requested_scope is
    # the resolved value, matching install.py:197's force_merge
    # precedent). The mutex consults `requested_scope`, not
    # `args.scope`, so a pack whose `[scope] default-scope = "user"`
    # surfaces the binding correctly when `--scope` is omitted.
    if requested_scope == "local" and emit_install_routes:
        # --emit-install-routes is incompatible with --scope local.
        # The plugins route has its own local-scope behaviour; the
        # catalogue-publishing opt-in must not run for per-clone installs.
        print(
            "install: --emit-install-routes is not supported at --scope local; "
            "the plugins route has its own local-scope behaviour",
            file=sys.stderr,
        )
        return 1
    if requested_scope == "user" and emit_install_routes:
        print(
            "install: --emit-install-routes is bound to --scope repo",
            file=sys.stderr,
        )
        return 1
    if (
        requested_scope == "repo"
        and cli_adapter is not None
        and emit_install_routes
    ):
        print(
            "install: --adapter and --emit-install-routes are mutually "
            "exclusive at --scope repo",
            file=sys.stderr,
        )
        return 1

    # Local scope requires a git work tree. Check before any
    # git-dependent helper (derive_worktree_id, get_exclude_path) can be called.
    # The check is cheap (one git invocation) and surfaces a clear message rather
    # than a cryptic failure deep in the exclude-block path.
    if requested_scope == "local":
        from agentbundle.local_exclude import is_git_repo

        if not is_git_repo(output_root):
            print(
                f"install: --scope local requires a git work tree; "
                f"{output_root} does not appear to be inside one",
                file=sys.stderr,
            )
            return 1

    # ── Step 3: Pre-flight — load state at *both* scopes ──────────────────────
    # Read-only loads (for_write=False) — we do the v0.1 refusal *only*
    # for scopes we're about to write to, after we know which they are.
    # Loading both is cheap and reveals the cross-scope conflict.
    repo_state_path = output_root / ".agentbundle-state.toml"
    user_root: Path | None
    user_state_path: Path | None
    try:
        repo_state = load_state(repo_state_path)
    except ConfigError as exc:
        print(f"install: {exc}", file=sys.stderr)
        return 1

    # User scope resolution fires when the install itself touches user
    # scope, OR when the installing pack declares
    # `[[pack.dependencies.required]]` (union-of-scopes resolution
    # requires user_state to be consulted even for repo-only addons —
    # otherwise a `core` install at user scope is invisible to the
    # gate). Defer the expanduser call to avoid raising on adopters
    # with $HOME=/ when neither condition fires.
    _pack_has_required = bool(
        pack_toml.get("pack", {}).get("dependencies", {}).get("required")
    )
    needs_user_state = (
        requested_scope == "user"
        or "user" in _resolved_allowed_scopes(pack_install)
        or _pack_has_required
    )
    user_state = None
    if needs_user_state:
        try:
            user_root = scope_mod.resolve_user_root()
        except scope_mod.UserScopeUnresolvable:
            user_root = None  # surface only if we actually need to write
        if user_root is not None:
            user_state_path = user_root / ".agentbundle" / "state.toml"
            try:
                user_state = load_state(user_state_path)
            except ConfigError as exc:
                print(f"install: {exc}", file=sys.stderr)
                return 1
        else:
            user_state_path = None
    else:
        user_root = None
        user_state_path = None

    # Local state — read the per-clone state file for cross-scope
    # conflict detection and dependency resolution.
    local_state_path_pre = output_root / ".agentbundle-local-state.toml"
    from agentbundle.config import State as _State

    try:
        local_state: State = load_state(local_state_path_pre)
    except ConfigError:
        local_state = _State()

    # ── Step 3b: Dependency gate — [pack.dependencies.required] ──────────────
    # Resolves required deps against the union of repo + user + local state.
    # Gate runs before any write (and before the already-installed check, so
    # dep errors surface even when another early-exit would fire).
    _effective_user_state: State = user_state if user_state is not None else _State()
    try:
        validate_dependencies_required(
            pack_toml,
            repo_state=repo_state,
            user_state=_effective_user_state,
            local_state=local_state if requested_scope == "local" else None,
            # Under a profile install, a required dep may be
            # satisfied by another pack in the same batch. None for single-pack.
            also_installing=getattr(args, "_batch_packs", None),
        )
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    # ── Source conflict guard ──────────────────────────────────────────────────────────
    # Must fire before Step-3c --force cleanup (the earliest mutation point).
    # --force does NOT bypass; this call has no conditional on `force`.
    # Derive the logical source URI: profile sub-installs set
    # `args._source_uri` to the logical catalogue URI; `catalogue_uri` is the
    # resolved temp dir in that case. `or catalogue_uri` also handles the
    # `_source_uri = None` case (attribute present but None).
    _guard_source_uri = getattr(args, "_source_uri", None) or catalogue_uri
    # Three-way selection: local reads local_state (not repo_state) so
    # source-conflict checking uses the correct state for each scope.
    _src_conflict_state = (
        local_state if requested_scope == "local"
        else (repo_state if requested_scope == "repo" else user_state)
    )
    _src_conflict = _check_source_conflict(
        pack_name,
        requested_scope,
        _src_conflict_state,
        _guard_source_uri,
    )
    if _src_conflict is not None:
        print(f"install: {_src_conflict}", file=sys.stderr)
        return 1

    # ── Step 3c: in-band legacy-state detection (repo scope, per-IDE) ──
    # Legacy dist-tree state must surface migration messaging *before* the
    # already-installed branch fires its "use 'upgrade'" refusal —
    # otherwise an adopter with stale state would receive misleading
    # advice ("just upgrade") instead of the correct uninstall +
    # reinstall path. Detection is gated to ``--scope repo`` without
    # ``--emit-install-routes`` per the narrowed-inference rule
    # (the legacy dist-tree producer must not trigger (b) on its own
    # output). The resolver is lifted here so the (a) trigger has a
    # ``repo_target_adapter`` to compare against ``state.adapter``; the
    # same values are reused downstream and the original computation
    # block below is now a no-op for this code path.
    _pack_allowed_adapters: list[str] | None = None
    if isinstance(pack_install, dict):
        _raw = pack_install.get("allowed-adapters")
        if isinstance(_raw, list):
            _pack_allowed_adapters = [s for s in _raw if isinstance(s, str)]
    _pack_contract_version = pack_spec_version(pack_toml)
    repo_target_adapter: str | None = None
    allowed_prefixes_repo: list[str] | None = None
    if requested_scope in ("repo", "local") and not emit_install_routes:
        try:
            repo_target_adapter = _resolve_target_adapter(
                pack_dir,
                scope="repo",
                adapter=cli_adapter,
                allowed_adapters=_pack_allowed_adapters,
                contract_version=_pack_contract_version,
                state_adapter=None,
                command_name="install",
                user_config=user_config,
                preferred_adapter=_org_preferred_adapter,
            )
        except _AdapterResolutionRefused as exc:
            print(str(exc), file=sys.stderr)
            return 1
        allowed_prefixes_repo = _adapter_allowed_prefixes_repo(
            repo_target_adapter
        )
        # Issue #190: render the current per-IDE projection's relpaths so
        # orphan recovery can exclude paths Step 9 companion-protects.
        # Best-effort and deterministic (same inputs as the Step-7 render).
        # On FileNotFoundError/ValueError the orphan filter degrades to off
        # (None) and Step 7 re-renders to surface the canonical error; any
        # other render exception propagates here exactly as it did from
        # Step 7 before this change (no new swallowing).
        # The render's adapter diagnostics are held back: Step 7 renders
        # again and prints them once. They are replayed only if an
        # unexpected exception escapes from here instead.
        _orphan_filter_relpaths: set[str] | None = None
        _early_render_stderr = io.StringIO()
        try:
            with contextlib.redirect_stderr(_early_render_stderr):
                _, _early_repo_projection = _render_for_repo_scope(
                    pack_dir,
                    adapter=cli_adapter,
                    allowed_adapters=_pack_allowed_adapters,
                    contract_version=_pack_contract_version,
                    state_adapter=None,
                    command_name="install",
                    user_config=user_config,
                    preferred_adapter=_org_preferred_adapter,
                )
            _orphan_filter_relpaths = set(_early_repo_projection.keys())
        except (FileNotFoundError, ValueError):
            _orphan_filter_relpaths = None
        except BaseException:
            sys.stderr.write(_early_render_stderr.getvalue())
            raise
        rc = _classify_pre_rfc0012_state(
            output_root=output_root,
            pack_name=pack_name,
            pack_dir=pack_dir,
            repo_state=repo_state,
            repo_target_adapter=repo_target_adapter,
            allowed_prefixes_repo=allowed_prefixes_repo,
            force=force,
            yes=yes,
            projection_relpaths=_orphan_filter_relpaths,
        )
        if rc is not None:
            return rc

    # Resolve the user-scope target adapter early when the request targets
    # user scope, so the already-installed gate below can be **adapter-aware**
    # A pack already installed for a *different* adapter at this
    # scope is not "already installed" — it coexists. (Only resolve when
    # requested_scope=="user"; resolving unconditionally would surface the
    # copilot user-scope-capability refusal on a repo-only install.) The
    # dual-scope --force path resolves it again at Step 5 if still None.
    user_target_adapter: str | None = None
    allowed_prefixes_user: list[str] | None = None
    if requested_scope == "user":
        try:
            user_target_adapter = _resolve_target_adapter(
                pack_dir,
                scope="user",
                adapter=cli_adapter,
                allowed_adapters=_pack_allowed_adapters,
                contract_version=_pack_contract_version,
                state_adapter=None,
                command_name="install",
                user_config=user_config,
                preferred_adapter=_org_preferred_adapter,
            )
        except _AdapterResolutionRefused as exc:
            print(str(exc), file=sys.stderr)
            return 1
        allowed_prefixes_user = _adapter_allowed_prefixes_user(user_target_adapter)

    # ``installed_at_*`` is computed AFTER Step 3c because (b)+--force
    # drops the stale state row inside ``_classify_pre_rfc0012_state``
    # so the subsequent install proceeds as a clean reinstall. Computing
    # the flag before detection would cache pre-cleanup state and fire
    # the misleading "use 'upgrade' to change version" refusal at
    # Step 4 even after --force succeeded.
    #
    # Adapter-aware: a scope counts as "already installed" only
    # when the SAME (pack, adapter) row is present there. A different adapter
    # is a coexisting install, fixing the reported bug (research/codex after
    # research/claude-code). When the scope's target adapter isn't resolved
    # yet (e.g. repo adapter under an emit-install-routes run), fall back to
    # pack-level membership — that path has no per-adapter rows to coexist.
    installed_at_repo = (
        repo_state.row(pack_name, repo_target_adapter) is not None
        if repo_target_adapter is not None
        else repo_state.has_pack(pack_name)
    )
    installed_at_user = user_state is not None and (
        user_state.row(pack_name, user_target_adapter) is not None
        if user_target_adapter is not None
        else user_state.has_pack(pack_name)
    )
    # Local scope — adapter-identity check (refuse only when
    # the exact (pack, adapter) row already exists, not pack-level boolean).
    installed_at_local = (
        local_state.row(pack_name, repo_target_adapter) is not None
        if repo_target_adapter is not None
        else local_state.has_pack(pack_name)
    )

    # ── Step 4: Branch on already-installed shape ─────────────────────────────
    # 4a. Already at requested scope → offer to upgrade instead; --force does
    #     not bypass this case.
    #
    #   - `--dry-run` keeps the historical refusal (a read-only preview makes no
    #     offer and never prompts).
    #   - On a non-TTY without `--yes`, `confirm_or_refuse` prints the historical
    #     refusal (`already installed at <scope>` + `use 'upgrade' to change
    #     version`) and returns 1 — the CI/test contract is unchanged.
    #   - On a TTY, it offers to upgrade; `--yes` auto-confirms. Confirming hands
    #     off to `upgrade.run` against the same catalogue/scope.
    if (requested_scope == "repo" and installed_at_repo) or (
        requested_scope == "user" and installed_at_user
    ):
        if dry_run:
            print(
                f"install: {pack_name} already installed at {requested_scope}; "
                "use 'upgrade' to change version",
                file=sys.stderr,
            )
            return 1
        if not confirm_or_refuse(
            yes=yes,
            question=(
                f"{pack_name} is already installed at {requested_scope}. "
                f"Upgrade it instead? [y/N] "
            ),
            refuse_message=(
                f"install: {pack_name} already installed at {requested_scope}; "
                "use 'upgrade' to change version"
            ),
            abort_message=(
                f"install: {pack_name} already installed at {requested_scope}; "
                "not upgrading. Use 'upgrade' to change version"
            ),
        ):
            return 1
        return _offer_upgrade(
            args,
            pack_name=pack_name,
            scope=requested_scope,
            catalogue_uri=catalogue_uri,
            resolved_adapter=(
                user_target_adapter if requested_scope == "user" else repo_target_adapter
            ),
        )
    # Local reinstall guard uses adapter-identity check.
    # upgrade.run does not support local scope in v1; refuse without offering.
    # A second *different* adapter for the same pack falls through to the
    # union-write path. `installed_at_local` already uses adapter-identity.
    if requested_scope == "local" and installed_at_local:
        print(
            f"install: {pack_name} already installed at local scope "
            f"(adapter: {repo_target_adapter}); "
            "uninstall --scope local then re-install to refresh",
            file=sys.stderr,
        )
        return 1

    # 4b. Already at the *other* scope, no --force → refuse cross-scope.
    # repo/local mutual exclusion is --force-immune.
    # user/local coexists (user-scope files land in ~/.claude/, outside
    # the working tree and the exclude block).
    if requested_scope == "local" and installed_at_repo:
        # Force-immune: local scope cannot coexist with a repo-scope install.
        print(
            f"install: {pack_name} already installed at repo scope; "
            "--scope local and --scope repo are mutually exclusive; "
            "uninstall the repo install first",
            file=sys.stderr,
        )
        return 1
    if requested_scope == "repo" and installed_at_local:
        # Force-immune: repo scope cannot coexist with a local-scope install.
        print(
            f"install: {pack_name} already installed at local scope; "
            "--scope repo and --scope local are mutually exclusive; "
            "uninstall the local install first",
            file=sys.stderr,
        )
        return 1
    other_scope = "user" if requested_scope == "repo" else "repo"
    other_already = installed_at_user if requested_scope == "repo" else installed_at_repo
    if other_already and not force:
        print(
            f"install: {pack_name} already installed at {other_scope}; "
            "pass --force to install at both",
            file=sys.stderr,
        )
        return 1

    # ── Step 5: Build the scope plan(s) ───────────────────────────────────────
    # Determine which scopes this run will write to. Dual-scope is the
    # --force-and-pack-already-at-other-scope case; everything else is
    # single-scope. Pre-flight all of them before any write.
    scopes_to_install: list[str] = (
        ["repo", "user"] if force and other_already else [requested_scope]
    )

    # Probe per-adapter scope metadata (for allowed-prefixes at user
    # scope). Every shipped adapter carries a [scope] block. Resolve which
    # adapter the user-scope install targets via the six-step (0–5)
    # lookup and use that adapter's `allowed-prefixes.user`.
    # ``_pack_allowed_adapters`` and ``_pack_contract_version`` were
    # lifted to Step 3c above so the detection block can resolve
    # the repo-target adapter early; reuse the same values here.
    # Only resolve the user-scope target adapter when user scope is in
    # this run's plan. Resolving unconditionally at scope="user" would
    # surface the user-scope-capability subcheck refusal (e.g.
    # `--adapter copilot` against a repo-only install) even though the
    # install would never write to user scope.
    # Resolved early (before the gate) when requested_scope=="user"; the
    # dual-scope --force path reaches user scope without a user request, so
    # resolve here when still unresolved.
    if "user" in scopes_to_install and user_target_adapter is None:
        try:
            user_target_adapter = _resolve_target_adapter(
                pack_dir,
                scope="user",
                adapter=cli_adapter,
                allowed_adapters=_pack_allowed_adapters,
                contract_version=_pack_contract_version,
                state_adapter=None,  # First install has no prior state here.
                command_name="install",
                user_config=user_config,
                preferred_adapter=_org_preferred_adapter,
            )
        except _AdapterResolutionRefused as exc:
            print(str(exc), file=sys.stderr)
            return 1
        allowed_prefixes_user = _adapter_allowed_prefixes_user(user_target_adapter)

    # Repo-scope per-IDE resolution: ``repo_target_adapter``
    # and ``allowed_prefixes_repo`` were lifted to Step 3c above so the
    # detection block (which covers the orphan-refusal path
    # as trigger (c)) can run before the already-installed branch.
    # No re-resolution here.

    # Refuse install --scope user against an adapter
    # that doesn't declare a working user-scope hook-wiring mode. The
    # heuristic above picks kiro/claude-code; this guard catches a
    # contract-misconfiguration regression (e.g. someone strips
    # `user-merge-json` from the contract or sets `dropped`) before
    # any byte is written.
    user_scope_hooks_opt_in = bool(
        isinstance(pack_install, dict)
        and pack_install.get("user-scope-hooks") is True
    )
    if (
        user_scope_hooks_opt_in
        and requested_scope == "user"
        # Canonicalize the deprecated `kiro` alias to `kiro-ide` so it makes
        # the SAME refuse decision as its canonical target: the
        # IDE has no user-scope hook-wiring mode, so a `user-scope-hooks`
        # pack is refused — not silently accepted-and-dropped. The legacy
        # `[adapter.kiro]` block still declares `merge-into-agent-json`, so
        # without canonicalizing here the alias would diverge from kiro-ide.
        and not _adapter_supports_user_scope_hook_wiring(
            _canonical_install_adapter(user_target_adapter)
        )
    ):
        print(
            f"install: adapter {user_target_adapter!r} does not declare a "
            f"hook-wiring mode that supports user scope; pack {pack_name} "
            f"requires it",
            file=sys.stderr,
        )
        return 1

    plans: list[_ScopePlan] = []
    for scope_value in scopes_to_install:
        if scope_value == "repo":
            # At repo scope without --emit-install-routes,
            # thread the repo-adapter's `allowed-prefixes.repo` into
            # the plan so the path-jail fences each write under the
            # per-IDE directory (`<repo>/.kiro/`, `<repo>/.claude/`,
            # etc.). With --emit-install-routes the legacy dist-tree
            # producer runs and the prefix list stays None.
            plans.append(
                _ScopePlan(
                    scope="repo",
                    root=output_root,
                    state_path=repo_state_path,
                    allowed_prefixes=allowed_prefixes_repo,
                    state=repo_state,
                    already_installed=installed_at_repo,
                )
            )
        elif scope_value == "local":
            # Local scope shares repo-style paths and the same
            # allowed_prefixes as repo scope; state file is the per-clone
            # .agentbundle-local-state.toml (never committed).
            local_state_path = output_root / ".agentbundle-local-state.toml"
            try:
                local_state_for_write = load_state(local_state_path, for_write=True)
            except ConfigError as exc:
                print(f"install: {exc}", file=sys.stderr)
                return 1
            plans.append(
                _ScopePlan(
                    scope="local",
                    root=output_root,
                    state_path=local_state_path,
                    allowed_prefixes=allowed_prefixes_repo,
                    state=local_state_for_write,
                    already_installed=installed_at_local,
                )
            )
        else:
            # User scope: surface unresolvable $HOME *now* so failures
            # land in pre-flight, before any write.
            try:
                user_root_resolved = scope_mod.resolve_user_root()
            except scope_mod.UserScopeUnresolvable:
                print(
                    "install: cannot resolve user scope: $HOME unset or invalid",
                    file=sys.stderr,
                )
                return 1
            # Print the resolved root to stderr so the adopter sees
            # the destination before any side-effect.
            print(f"install: user scope resolved to {user_root_resolved}", file=sys.stderr)
            # Re-load user state in for-write mode so a v0.1 file fails
            # here (after the resolved-root line so adopters see context).
            try:
                user_state_for_write = load_state(
                    user_root_resolved / ".agentbundle" / "state.toml", for_write=True
                )
            except ConfigError as exc:
                print(f"install: {exc}", file=sys.stderr)
                return 1
            plans.append(
                _ScopePlan(
                    scope="user",
                    root=user_root_resolved,
                    state_path=user_root_resolved / ".agentbundle" / "state.toml",
                    allowed_prefixes=allowed_prefixes_user,
                    state=user_state_for_write,
                    already_installed=installed_at_user,
                )
            )

    # If the repo plan is going to be written to (not just a recap),
    # also load the state in for-write mode so v0.1 refusal fires.
    for plan in plans:
        if plan.scope == "repo" and not plan.already_installed:
            try:
                plan.state = load_state(plan.state_path, for_write=True)
            except ConfigError as exc:
                print(f"install: {exc}", file=sys.stderr)
                return 1

    # Dropped-primitives warning rail. Pre-write barrier: Step 5's
    # plans are built and both target adapters are resolved by here;
    # Step 6's pre-flight
    # hasn't fired yet; no byte has been written. Emit one warning per
    # (root, pack_name, adapter, scope) where the resolved adapter has
    # any `dropped` mode for a primitive type the pack actually ships.
    # Contract-driven — no hardcoded adapter literals.
    #
    # Dual-scope late-resolution: `repo_target_adapter` is set at Step 3c
    # only when ``requested_scope == "repo"``. When ``requested_scope ==
    # "user"`` AND ``force + other_already`` (Step 4b's dual-scope path),
    # the run writes to repo too but Step 3c didn't resolve. Resolve here
    # so the warning fires for both scopes — without this, the
    # ``--scope user --force`` dual-scope path silently drops the repo-
    # side warning even though the install does land at repo scope.
    if "repo" in scopes_to_install and repo_target_adapter is None:
        try:
            repo_target_adapter = _resolve_target_adapter(
                pack_dir,
                scope="repo",
                adapter=cli_adapter,
                allowed_adapters=_pack_allowed_adapters,
                contract_version=_pack_contract_version,
                state_adapter=None,
                command_name="install",
                user_config=user_config,
                preferred_adapter=_org_preferred_adapter,
            )
        except _AdapterResolutionRefused:
            # Repo resolution failed; defer the actual refusal to the
            # downstream render step which already raises with adopter-
            # facing wording. Silently skipping the warning is
            # acceptable in this corner because the install itself
            # will halt before any byte is written.
            repo_target_adapter = None

    for plan in plans:
        scope_adapter = (
            repo_target_adapter if plan.scope in ("repo", "local") else user_target_adapter
        )
        if scope_adapter is None:
            continue
        _maybe_emit_dropped_warning(
            root=plan.root,
            pack_dir=pack_dir,
            pack_name=pack_name,
            adapter=scope_adapter,
            scope=plan.scope,
        )

    # ── Step 6: Pre-flight — rails A/B/C for any user-scope write ────────────
    # Also run the kiro attach-to-agent rail (`scope_rails.check_kiro_wiring`)
    # for user-scope packs targeting the MERGING adapter (`kiro-cli`).
    # Catches malformed wiring TOMLs (missing/typo'd `attach-to-agent`,
    # path-traversal payloads) before any render — the build-pipeline error
    # message ("internal: <path> missing") isn't actionable for adopters;
    # this rail surfaces the actual contract violation. The `kiro` alias
    # (= kiro-ide) DROPS hook-wiring, so it has no merge target to validate
    # and is intentionally NOT gated here (matches kiro-ide: drop + warn,
    # don't refuse).
    if any(p.scope == "user" for p in plans) and user_target_adapter == "kiro-cli":
        target_adapters = {"kiro-cli"}
        kiro_refusal = scope_rails.check_kiro_wiring(
            pack_dir, pack_name, target_adapters
        )
        if kiro_refusal is not None:
            print(f"install: {kiro_refusal}", file=sys.stderr)
            return 1
    for plan in plans:
        if plan.scope == "user":
            allowed_scopes = _resolved_allowed_scopes(pack_install)
            # Rail B — user-scope lift: the
            # `[pack.install] user-scope-hooks = true` consent gesture
            # threads through to the rail at install time too. Without
            # this, validate and install would disagree on the same
            # pack: validate would accept (post-T3), install would
            # refuse — a surface-mismatch class of bug.
            user_scope_hooks = bool(pack_install.get("user-scope-hooks") is True)
            rail_refusal = scope_rails.run_all(
                pack_dir, allowed_scopes, user_scope_hooks
            )
            if rail_refusal is not None:
                print(
                    f"install: {pack_name}: {rail_refusal}",
                    file=sys.stderr,
                )
                return 1

    # ── Step 7: Render projection — per-scope shape ───────────────────────────
    # A user-scope install lands a Claude Code overlay (paths
    # under `.claude/...`), not the dist-tree shape `render_pack`
    # produces. We render twice when the run spans both scopes: once for
    # the dist-tree (consumed by repo-scope writes) and once for the
    # Claude-Code-only projection (consumed by user-scope writes). The
    # dist-tree render is cached for the lifetime of this run; the
    # Claude-Code render uses the same adapter the `make build --self`
    # path uses, which is the user-scope projection target.
    repo_projection: dict[str, bytes] | None = None
    user_projection: dict[str, bytes] | None = None
    # Hook-body at user scope: user-scope packs ship hook
    # bodies that project to `<adapter>/hooks/<pack>/` (not the legacy
    # `tools/hooks/`); hook-wiring lands the wiring merger
    # against the adopter's settings or pack-owned agent JSON instead
    # of writing the wiring TOML to disk. Both rewrites happen
    # post-render and pre-path-jail.
    # `user_target_adapter` resolved earlier (alongside allowed_prefixes_user).
    try:
        if any(p.scope in ("repo", "local") for p in plans):
            if emit_install_routes:
                # Legacy dist-tree producer (the catalogue-publishing
                # opt-in on the CLI surface).
                repo_projection = render_pack(
                    pack_dir,
                    recipes=_legacy_install_route_recipes(),
                )
            else:
                # Default: per-IDE projection at repo scope.
                # `_render_for_repo_scope` returns (adapter, projection);
                # we already resolved the adapter above for the
                # path-jail prefix list, but the helper re-resolves so
                # the caller gets a paired return.
                _resolved_adapter, repo_projection = _render_for_repo_scope(
                    pack_dir,
                    adapter=cli_adapter,
                    allowed_adapters=_pack_allowed_adapters,
                    contract_version=_pack_contract_version,
                    state_adapter=None,
                    command_name="install",
                    user_config=user_config,
                    preferred_adapter=_org_preferred_adapter,
                )
        if any(p.scope == "user" for p in plans):
            user_projection = _render_for_user_scope(
                pack_dir,
                adapter=cli_adapter,
                allowed_adapters=_pack_allowed_adapters,
                contract_version=_pack_contract_version,
                state_adapter=None,
                command_name="install",
                user_config=user_config,
                preferred_adapter=_org_preferred_adapter,
            )
            user_scope_hooks_enabled = bool(
                isinstance(pack_install, dict)
                and pack_install.get("user-scope-hooks") is True
            )
            if user_scope_hooks_enabled:
                user_projection = _rewrite_user_scope_hook_paths(
                    user_projection,
                    pack_name=pack_name,
                    target_adapter=user_target_adapter,
                )
            if user_target_adapter == "copilot":
                # Copilot's whole prefix diverges at user scope
                # (`.github/…`→`.copilot/…`) for every primitive — not just
                # hooks — so this runs unconditionally for copilot, before
                # the path-jail probe below (copilot-full-parity).
                user_projection = _rewrite_copilot_user_scope_paths(
                    user_projection
                )
    except (FileNotFoundError, ValueError) as exc:
        print(f"install: render failed for pack {pack_name!r}: {exc}", file=sys.stderr)
        return 1

    # ``--force-merge`` is Claude-Code-only. The
    # kiro merge target is a pack-owned agent JSON; adopter collision
    # is structurally a non-case. Refuse early once the target adapter
    # is known.
    if force_merge and user_target_adapter != "claude-code" and any(
        p.scope == "user" for p in plans
    ):
        print(
            "install: --force-merge applies only to Claude-Code-targeted packs; "
            f"pack {pack_name} resolves to adapter '{user_target_adapter}' at user scope",
            file=sys.stderr,
        )
        return 1

    # Full re-check including projection relpaths now that `render_pack`
    # has produced the per-scope projection(s). Name + version are
    # idempotently re-validated (already passed once after `load_pack_toml`);
    # the load-bearing addition at this site is the relpath loop, which
    # needs the projection's keys to run. Refuses if a single bad path
    # appears at either scope.
    try:
        for _projection in (repo_projection, user_projection):
            if _projection is not None:
                _assert_pack_metadata_shape(pack_toml, projection=_projection)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    pack_version: str = pack_toml.get("pack", {}).get("version", "0.0.0")

    # ── Step 8: Pre-flight — path-jail probe every projected file ─────────────
    # The probe is read-only: assert_under + (for user) prefix check.
    # This catches a pack whose projection rule resolves under
    # ~/Documents/ before any byte is written.
    for plan in plans:
        projection = repo_projection if plan.scope in ("repo", "local") else user_projection
        if projection is None:
            continue
        try:
            safety.assert_projection_jailed(
                plan.root, projection.keys(), plan.allowed_prefixes, command="install"
            )
        except safety.PathJailError as exc:
            print(str(exc), file=sys.stderr)
            return 1

    # ── Dry-run: all read-only pre-flight passed — preview and stop ───────────
    # At the top of Step 9 (after Step 8's path-jail probe) so every pre-flight
    # refusal in Steps 1–8 has already returned the real run's exit code.
    # Classify each plan's projection with the SAME `_classify_for_install` the
    # write loop below uses, print the per-file plan to stdout, and return
    # before any write — skipping the rest of Step 9 and Steps 10–13 (file
    # writes, seed delivery, state, install marker, chained adapt, `installed:`
    # recap). `--force` is refused up front, so there is exactly one writing
    # plan here (dual-scope writes arise only under --force).
    if dry_run:
        from agentbundle.commands._common import _classify_seeds

        actions: list[str] = []
        for plan in plans:
            if plan.already_installed:
                continue
            projection = repo_projection if plan.scope in ("repo", "local") else user_projection
            if projection is None:
                continue
            for relpath, content in sorted(projection.items()):
                tier = _classify_for_install(
                    relpath, plan.root, content, plan.state, pack_name=pack_name,
                )
                action = plan_action(tier, on_disk=(plan.root / relpath).exists())
                companion = (
                    safety.companion_path(Path(relpath)).as_posix()
                    if tier is safety.Tier.TIER_2
                    else None
                )
                print(format_plan_line(action, tier.value, relpath, companion))
                actions.append(action)
            if plan.scope == "repo":
                seeds_dir = pack_dir / "seeds"
                if seeds_dir.is_dir():
                    for record in _classify_seeds(seeds_dir, plan.root):
                        if record.action == "skipped":
                            continue
                        verb = "create" if record.action == "wrote" else "companion"
                        tier_str = "tier-1" if record.action == "wrote" else "tier-2"
                        path_str = (
                            record.relpath
                            if record.action == "wrote"
                            else f"{record.relpath} -> {record.companion_relpath}"
                        )
                        print(format_plan_line(verb, tier_str, path_str))
                        actions.append(verb)
        print(summarize_plan(actions))
        return 0

    # ── Step 9: All pre-flight passed — perform writes ────────────────────────
    for plan in plans:
        # Skip the write for the already-installed scope in a dual-scope
        # --force run: the state file is already correct; we re-emit
        # the `installed:` line for the recap, but we don't rewrite.
        if plan.already_installed:
            continue

        projection = repo_projection if plan.scope in ("repo", "local") else user_projection
        if projection is None:
            projection = {}

        # The adapter this scope's row is keyed by. emit-install-
        # routes (legacy dist-tree) has no per-IDE adapter → claude-code.
        scope_adapter = (
            repo_target_adapter if plan.scope in ("repo", "local") else user_target_adapter
        ) or "claude-code"

        # ── Footprint gate ────────────────────────────────────────────────
        # Resolve every incoming relpath against the union of installed
        # footprints at this scope: new → write+claim; same-pack same-SHA →
        # co-own (record, skip the write); different-SHA or cross-pack →
        # conflict. A conflict refuses (naming the paths) unless --force, which
        # routes through the existing Tier-2 `.upstream` companion writer.
        #
        # The gate is the per-IDE projection's model. The **legacy dist-tree
        # producer** (`--emit-install-routes`, or the no-resolved-adapter
        # fallback render at repo scope) legitimately aggregates shared files
        # across packs — most notably `claude-plugins/marketplace.json` — so it
        # is exempt; there every path is treated as a normal write.
        #
        # Concurrency bound: this verdict is computed against the pre-flight
        # state snapshot, NOT under the state lock. The lock (below) guarantees
        # that two concurrent installs' *rows* both land (disjoint or
        # co-owned-at-equal-content). It does not
        # make the conflict decision atomic: two simultaneous installs writing
        # *different* content to the same shared path is outside that
        # guarantee (each passes the gate against its stale snapshot). That
        # genuine-conflict-under-true-concurrency case is not a supported
        # scenario; the single-process gate refuses it.
        from agentbundle.config import FootprintPlan, FootprintVerdict, footprint_plan

        # Detect the dist-tree shape by its aggregation paths (mirrors the
        # detection in diff.py) — robust to legacy packs that resolve an
        # adapter but still render the dist-tree fallback, not just the
        # explicit --emit-install-routes producer.
        _is_dist_tree = emit_install_routes or any(
            _is_dist_tree_path(rp) for rp in projection
        )
        if _is_dist_tree:
            fp = FootprintPlan(FootprintVerdict.PROCEED, {}, [])
        else:
            incoming = {
                relpath: safety.sha256_bytes(content)
                for relpath, content in projection.items()
            }
            fp = footprint_plan(plan.state, pack_name, scope_adapter, incoming)
            if fp.verdict is FootprintVerdict.REFUSE and not force:
                print(
                    "install: refusing — these paths are already owned at a "
                    "different content (or by another pack):\n  "
                    + "\n  ".join(fp.conflicts)
                    + "\n  Pass --force to keep your version as a .upstream "
                    "companion.",
                    file=sys.stderr,
                )
                return 1

        # ── Local-scope pre-flight: refuse before writing anything ────────────
        # Runs BEFORE the exclude block and before any file write, so a refusal
        # leaves no footprint at all — which is the guarantee local scope sells.
        if plan.scope == "local":
            _refusal = _local_preflight_refusal(
                root=plan.root,
                pack_name=pack_name,
                relpaths=sorted(projection.keys()),
                repo_state=repo_state,
                user_state=user_state,
                local_state=local_state,
            )
            if _refusal is not None:
                print(f"install: {_refusal}", file=sys.stderr)
                return 1

        # ── Local-scope: write exclude block before files (commit order) ───────
        # Write the .git/info/exclude block for this
        # pack+worktree BEFORE any projected file is written to disk.  Files
        # are git-invisible even if the process dies between this step and the
        # file writes; the no-footprint guarantee holds across abrupt death.
        # Rollback order: delete written files FIRST, then restore the
        # exclude block — deleting before restoring prevents a transient window
        # where files are on disk but not excluded.
        _local_exclude_path: Path | None = None
        _local_prior_exclude: bytes | None = None
        _local_written_files: list[Path] = []
        if plan.scope == "local":
            from agentbundle.local_exclude import (
                derive_worktree_id,
                get_exclude_path,
                rollback_exclude_block,
                snapshot_exclude,
                write_exclude_block,
            )

            try:
                _local_worktree_id = derive_worktree_id(plan.root)
                _local_exclude_path = get_exclude_path(plan.root)
            except RuntimeError as _git_exc:
                # Mid-run git failure (git binary removed, repo deleted mid-install).
                # The pre-flight already verified the repo exists; this is a
                # transient environment failure. Nothing has been written yet.
                print(
                    f"install: git error during local-scope setup: {_git_exc}",
                    file=sys.stderr,
                )
                return 1
            _local_prior_exclude = snapshot_exclude(_local_exclude_path)

            # Union of patterns: existing other-adapter rows for this pack
            # (so the block always covers the full installed footprint) plus
            # the new projection's relpaths.  The state file is always included
            # so it is also git-invisible.
            _union_relpaths: set[str] = set()
            for (pname, _), pst in local_state.packs.items():
                if pname == pack_name:
                    _union_relpaths.update(pst.files.keys())
            _union_relpaths.update(projection.keys())
            _exclude_patterns = (
                ["/.agentbundle-local-state.toml"]
                + ["/" + r for r in sorted(_union_relpaths)]
            )
            try:
                write_exclude_block(
                    _local_exclude_path, pack_name, _local_worktree_id,
                    _exclude_patterns,
                )
            except OSError as exc:
                print(f"install: failed to write exclude block: {exc}", file=sys.stderr)
                return 1

        # Reset the PackState for this scope's install.
        prior = plan.state.row(pack_name, scope_adapter)
        new_pack_state = PackState(
            installed_version=pack_version,
            source=canonicalize_source(getattr(args, "_source_uri", None) or catalogue_uri),
            # A profile install records "profile"; the
            # orchestrator sets `args._install_route`. Default "cli" keeps
            # single-pack callers unchanged.
            install_route=getattr(args, "_install_route", "cli"),
            scope=plan.scope,
            adapter=scope_adapter,
            primitives=_collect_primitives(pack_dir),
            files={},
            primitive_versions=dict(prior.primitive_versions) if prior else {},
            # Write user-root from catalogue.user-dir so
            # pack_dir() can resolve the correct user-scope directory at runtime.
            user_root=_catalogue_user_dir,
            artifact_uri=_https_provenance.artifact_uri if _https_provenance is not None else None,
            archive_sha256=(
                _https_provenance.archive_sha256 if _https_provenance is not None else None
            ),
            source_revision=(
                _https_provenance.source_revision if _https_provenance is not None else None
            ),
        )

        for relpath, content in sorted(projection.items()):
            verdict = fp.per_path.get(relpath, "new")
            if verdict in ("coown", "own") and (plan.root / relpath).exists():
                # A sibling adapter row of the same pack (or this row on an
                # upgrade) already owns this path at the same content, and the
                # file is present on disk → record our claim and skip the write
                # so a cohort install doesn't rewrite a shared skill. If the
                # file was deleted, fall through to the normal write (Tier-1
                # self-heal — mirrors safety.classify's absent-on-disk rule).
                new_pack_state.files[relpath] = {
                    "sha": incoming[relpath],
                    "from-pack-version": pack_version,
                }
                continue

            tier = _classify_for_install(
                relpath, plan.root, content, plan.state, pack_name=pack_name,
            )
            # A footprint conflict reaches here only under --force (refused
            # above otherwise) → drop a .upstream companion rather than
            # overwriting a differing-content path.
            if tier is safety.Tier.TIER_2 or verdict == "conflict":
                try:
                    safety.write_companion(plan.root, relpath, content)
                except safety.PathJailError as exc:
                    if plan.scope == "local" and _local_exclude_path is not None:
                        for _p in _local_written_files:
                            with contextlib.suppress(OSError):
                                _p.unlink(missing_ok=True)
                        rollback_exclude_block(_local_exclude_path, _local_prior_exclude)
                    print(f"install: {exc}", file=sys.stderr)
                    return 1
                companion_relpath = safety.companion_path(Path(relpath)).as_posix()
                plan.new_companions.append(companion_relpath)
                # Rollback: track the companion file so that a subsequent
                # state-write failure removes it along with regular projected files.
                # Without this, the exclude-block restore after rollback would
                # leave the .upstream companion git-visible.
                if plan.scope == "local":
                    _local_written_files.append(plan.root / companion_relpath)
            else:
                try:
                    safety.write_jailed(
                        plan.root,
                        relpath,
                        content,
                        scope=plan.scope,
                        allowed_prefixes=plan.allowed_prefixes,
                    )
                except safety.PathJailError as exc:
                    if plan.scope == "local" and _local_exclude_path is not None:
                        for _p in _local_written_files:
                            with contextlib.suppress(OSError):
                                _p.unlink(missing_ok=True)
                        rollback_exclude_block(_local_exclude_path, _local_prior_exclude)
                    print(f"install: {exc}", file=sys.stderr)
                    return 1
                if plan.scope == "local":
                    _local_written_files.append(plan.root / relpath)
            new_pack_state.files[relpath] = {
                "sha": safety.sha256_bytes(content),
                "from-pack-version": pack_version,
            }

        # ── User-scope `.agentbundle/{lib,bin}/` delivery rail ────────────
        # (credbroker-user-scope T4) The vendored `credbroker` floor
        # (`.apm/user-libs/**` → `~/.agentbundle/lib/`) and the
        # `adapter-root-bins/*.py` + companion shim
        # (`~/.agentbundle/bin/`) are build-pipeline-only primitives with no
        # per-adapter projection rule, so the Step-7 render never emits them;
        # this is the install-time half of the same `.agentbundle/` rail the
        # build pipeline projects at self-host scope. Fenced by the user
        # adapter's `allowed-prefixes.user` (every one includes
        # `.agentbundle/`), so `write_jailed` admits the writes without a jail
        # change. Pure file projection — no pip, no credential value touched
        # (no-leak). Skipped at repo scope (the floor is a user-scope
        # `sys.path` fallback; repo consumers run from the monorepo).
        if plan.scope == "user":
            try:
                floor_refusal = _deliver_user_scope_floor(
                    pack_dir=pack_dir,
                    root=plan.root,
                    allowed_prefixes=plan.allowed_prefixes,
                )
            except (OSError, safety.PathJailError) as exc:
                print(f"install: {exc}", file=sys.stderr)
                return 1
            if floor_refusal is not None:
                print(f"install: {floor_refusal}", file=sys.stderr)
                return 1

        # Deliver the pack's seeds (governance docs: AGENTS.md, docs/CHARTER.md,
        # …) into the repo at repo scope. Seeds land at the repo root / docs/,
        # outside the adapter projection prefixes, so they never interact with
        # the orphan scan. Tier-1/2/3 + composition-fragment handling is shared
        # with `scaffold` via `deliver_seeds`; here we also record each delivered
        # seed in state so upgrades give edited seeds Tier-2 companion safety.
        if plan.scope == "repo":
            seeds_dir = pack_dir / "seeds"
            if seeds_dir.is_dir():
                from agentbundle.commands._common import deliver_seeds

                try:
                    seed_deliveries = deliver_seeds(seeds_dir, plan.root)
                except safety.PathJailError as exc:
                    print(f"install: {exc}", file=sys.stderr)
                    return 1
                for rec in seed_deliveries:
                    new_pack_state.files[rec.relpath] = {
                        "sha": safety.sha256_bytes(rec.content),
                        "from-pack-version": pack_version,
                    }
                    if rec.companion_relpath is not None:
                        plan.new_companions.append(rec.companion_relpath)
                # Observability: tell the operator that seeds landed and,
                # crucially, when an edited file was preserved as a companion
                # rather than overwritten (the silent-companion diagnosability
                # gap on a brownfield install). stderr so the stdout
                # `installed:` rail stays parseable.
                if seed_deliveries:
                    _n_companion = sum(
                        1 for r in seed_deliveries if r.action == "companion"
                    )
                    _summary = (
                        f"install: delivered {len(seed_deliveries)} seed(s) "
                        f"for pack {pack_name}"
                    )
                    if _n_companion:
                        _summary += (
                            f"; {_n_companion} collided with your edits and "
                            f"were kept as *.upstream.<ext> companions"
                        )
                    print(_summary, file=sys.stderr)

        # User-scope hook-wiring merge phase.
        # Runs after file writes (so hook bodies exist where wiring
        # entries reference them via $HOOK_BODY_PATH-style placeholders;
        # T8b's resolver-time substitution is the consumer's concern).
        # Captures (event, id[, target-file]) tuples and writes them
        # to ``hook_wiring_owned`` on the PackState so uninstall can
        # be precise.
        if plan.scope == "user":
            # Record the resolved adapter unconditionally for
            # every user-scope install (lifted out of the Kiro-specific
            # branch below). Without this, installs without user-scope hook
            # wiring silently default the state field, breaking the
            # state-shape assertions and the upgrade-side state-hint
            # short-circuit on subsequent upgrades.
            new_pack_state.adapter = user_target_adapter

            user_scope_hooks_enabled = bool(
                isinstance(pack_install, dict)
                and pack_install.get("user-scope-hooks") is True
            )
            if user_scope_hooks_enabled:
                try:
                    owned_rows = _merge_user_scope_hook_wiring(
                        pack_dir=pack_dir,
                        pack_name=pack_name,
                        target_adapter=user_target_adapter,
                        install_root=plan.root,
                        force_merge=force_merge,
                    )
                except Exception as exc:
                    print(f"install: {exc}", file=sys.stderr)
                    return 1
                new_pack_state.hook_wiring_owned = owned_rows

                # The merge phase re-wrote the agent JSON (Kiro) with
                # the hook entries we just merged in. Refresh the
                # state.files SHA so uninstall's Tier-1 check still
                # passes — see ``_refresh_merge_target_shas``.
                _refresh_merge_target_shas(
                    pack_state=new_pack_state,
                    owned_rows=owned_rows,
                    root=plan.root,
                )
        elif plan.scope in ("repo", "local") and repo_target_adapter is not None:
            # Record the resolved adapter on every repo/local-scope
            # per-IDE install. State-hint short-circuit at upgrade time
            # (parity at repo scope) depends on this. Skipped
            # when `--emit-install-routes` is set — the legacy dist-tree
            # producer has no single adapter to pin.  Local scope uses the
            # same repo_target_adapter — the adapter resolves identically.
            new_pack_state.adapter = repo_target_adapter

        from agentbundle.config import STATE_SCHEMA_VERSION

        row_key = (pack_name, scope_adapter)
        plan.state.packs[row_key] = new_pack_state
        plan.state.schema_version = STATE_SCHEMA_VERSION
        # State file is CLI-owned metadata, not pack-projected content.
        # At repo scope the path is `<root>/.agentbundle-state.toml` —
        # a top-level file that wouldn't match any `.agentbundle/`-style
        # prefix. Skip the prefix check (the jail-under-root check still
        # fires) so the state-write isn't blocked by the
        # per-IDE prefix list. At user scope the state file is under
        # `~/.agentbundle/state.toml` which already matches the prefix.
        state_relpath = str(plan.state_path.relative_to(plan.root))
        state_prefixes = plan.allowed_prefixes
        # State files are CLI-owned metadata, not pack-projected content; skip
        # the adapter prefix check (the jail-under-root check still fires).
        # Covers both repo (.agentbundle-state.toml) and local scope
        # (.agentbundle-local-state.toml) — neither matches any adapter prefix.
        if plan.scope in ("repo", "local") and state_relpath in (
            ".agentbundle-state.toml",
            ".agentbundle-local-state.toml",
        ):
            state_prefixes = None

        # Persist under the cross-process lock: re-read the
        # latest state and merge **only this row**, so two concurrent
        # installs of different adapter rows of one pack both land (the
        # naive read-modify-write would drop the first's row — lost update).
        from agentbundle import statelock

        def _merge_row(fresh, _key=row_key, _row=new_pack_state):
            fresh.packs[_key] = _row
            fresh.schema_version = STATE_SCHEMA_VERSION

        try:
            statelock.persist_state_locked(
                plan.state_path,
                _merge_row,
                scope=plan.scope,
                allowed_prefixes=state_prefixes,
                root=plan.root,
                relpath=state_relpath,
            )
        except Exception as exc:  # noqa: BLE001
            # Rollback: on ANY state-write failure, undo projected files
            # and the exclude block so the local-scope install leaves no trace.
            # Inline (no nested function) to avoid B023 loop-variable closure.
            if plan.scope == "local" and _local_exclude_path is not None:
                from agentbundle.local_exclude import (
                    rollback_exclude_block as _roll_excl,
                )

                for _p in _local_written_files:
                    with contextlib.suppress(OSError):
                        _p.unlink(missing_ok=True)
                _roll_excl(_local_exclude_path, _local_prior_exclude)
            if isinstance(exc, safety.PathJailError):
                print(f"install: {exc}", file=sys.stderr)
                return 1
            if isinstance(exc, ConfigError):
                # persist_state_locked re-reads state under the lock; a concurrent
                # process could have rewritten it to a foreign schema between
                # pre-flight and now. For non-local scopes: files are on disk —
                # surface that so the adopter can reconcile. For local scope:
                # rollback already ran, so no files remain.
                if plan.scope == "local":
                    print(
                        f"install: state write failed, rollback complete: {exc}",
                        file=sys.stderr,
                    )
                else:
                    print(
                        f"install: files were written but state was not recorded: "
                        f"{exc}; reconcile {plan.state_path} and re-run",
                        file=sys.stderr,
                    )
                return 1
            raise

        # Cross-adapter disclosure rail: if this
        # install wrote to a `shared` prefix, name the prefix's other shipped
        # cohort adapters and the skills-shared / private-needs-own-install
        # boundary. stderr so the stdout `installed:` rail stays parseable.
        _disclosure = _shared_prefix_disclosure(
            pack_name, scope_adapter, plan.scope, set(new_pack_state.files)
        )
        if _disclosure:
            print(_disclosure, file=sys.stderr)

    # ── Step 10: recommends cross-scope warnings (stderr) ─────────────────────
    # Emitted once per scope per recommended pack. The warning text
    # distinguishes three cases (compatible-present / missing-installable /
    # scope-disjoint). Output goes to
    # stderr so the `installed:` rail on stdout stays parseable.
    recommends = pack_toml.get("pack", {}).get("recommends", [])
    if isinstance(recommends, list):
        for plan in plans:
            # The recommending scope is each plan's scope; a dual-scope
            # --force install emits one warning per scope per recommend.
            for rec in recommends:
                if not isinstance(rec, str):
                    continue
                _emit_recommends_warning(
                    rec,
                    recommending_scope=plan.scope,
                    catalogue_dir=catalogue_dir,
                    repo_state=repo_state,
                    user_state=user_state,
                )

    # ── Step 11: Write install marker(s) per non-local scope ─────────────────
    # After a successful repo or user install, append a `[[packs-installed]]`
    # entry to `.adapt-install-marker.toml` at the install's scope root. The
    # file's *path* encodes the scope. Local scope deliberately skips marker
    # and layout writes below.
    pack_version = pack_toml.get("pack", {}).get("version", "")
    # Markers are repo-only, so unresolved-markers is computed
    # off the **repo-scope** projection regardless of which scopes the
    # install touched. User-scope marker files always carry [].
    repo_unresolved_markers = (
        _collect_unresolved_markers(repo_projection)
        if repo_projection is not None
        else []
    )
    # Maintain an adopter-owned `agentbundle-layout.toml`
    # if one already exists at the scope's location — append the pack's
    # scope-keyed `[pack.layout.<scope>]` default, never creating the file and
    # never overwriting an existing section. No-op for packs that ship no
    # `[pack.layout]` (most), and for any scope whose sub-table is omitted.
    pack_layout = pack_toml.get("pack", {}).get("layout", {})
    for plan in plans:
        # Local-scope installs are ephemeral (never committed); skip
        # the install marker and layout writes.  The marker covers every
        # successful repo/user install; local scope is excluded here.
        if plan.scope == "local":
            continue
        scope_markers = repo_unresolved_markers if plan.scope == "repo" else []
        # The marker stays fatal: uninstall and `adapt` read what it writes,
        # so an install reporting success with no marker entry is a worse
        # outcome than a failed install.
        try:
            _append_install_marker(
                plan.root,
                plan.scope,
                pack_name=pack_name,
                pack_version=pack_version,
                unresolved_markers=scope_markers,
                new_companions=plan.new_companions,
                allowed_prefixes=plan.allowed_prefixes,
            )
        except (OSError, safety.PathJailError) as exc:
            print(f"install: {exc}", file=sys.stderr)
            return 1

        # Layout maintenance is best-effort and handles every failure itself,
        # reporting on stderr and returning. It is deliberately outside the
        # handler above: sharing it would mean a relaxation for one became a
        # relaxation for both.
        _append_layout_section(
            plan.root,
            plan.scope,
            pack_name=pack_name,
            pack_layout=pack_layout,
            allowed_prefixes=plan.allowed_prefixes,
        )

    # ── Step 12: Chained adapt (in-process) ──────────────────────────────────
    # Invoke `agentbundle.commands.adapt.run` in-process
    # with --values-from <repo>/.adapt-discovery.toml unless this is a
    # local-scope-only install.  Local-scope
    # installs are ephemeral; adapt-discovery re-running would apply to files
    # the user considers git-invisible, producing confusing churn.  The marker
    # file was deliberately NOT written in step 11 for local scope, so the
    # rule that adapt-discovery is invoked regardless of install scope
    # (markers are repo-only) does not apply here.  Two failure modes
    # exist for repo/user scope.
    if requested_scope != "local":
        repo_plan = next((p for p in plans if p.scope == "repo"), None)
        repo_root_for_adapt = (
            repo_plan.root if repo_plan is not None else Path(args.output).resolve()
        )
        adapt_rc = _chain_adapt(repo_root_for_adapt)
        if adapt_rc != 0:
            # A malformed `.adapt-discovery.toml` causes the
            # chained adapt to raise; install exits non-zero. The marker
            # file was already written in step 11 — that's by design.
            return adapt_rc

    # ── Step 13: Emit installed: lines (repo first, user last) ───────────────
    # User-scope output carries ` via <adapter>` and an
    # optional ` (other declared adapters: …; use --adapter to override)`
    # suffix when multiple CLI homes match the pack's allowed-adapters.
    # Repo-scope output carries the same `via <adapter>`
    # shape for per-IDE projection; the `--emit-install-routes` path
    # emits an `emitted install routes for ...` line instead (no
    # single adapter to pin). Repo scope carries no "other
    # declared adapters" suffix (no probe runs).
    for plan in plans:
        if plan.scope == "user":
            line = f"installed: {pack_name} @ user via {user_target_adapter}"
            if cli_adapter is None and _pack_allowed_adapters:
                probes = _user_scope_adapter_probes()
                home = Path.home()
                populated_others = [
                    a
                    for a in _pack_allowed_adapters
                    if a != user_target_adapter
                    and a in probes
                    and probes[a](home)
                ]
                if populated_others:
                    line += (
                        f"  (other declared adapters: "
                        f"{', '.join(populated_others)}; "
                        f"use --adapter to override)"
                    )
            print(line)
        elif plan.scope == "repo" and emit_install_routes:
            # Dist-tree shape — the two per-pack-emitting recipes
            # produce `<repo>/claude-plugins/<pack>/` and
            # `<repo>/apm/<pack>/`. The `marketplace` recipe doesn't
            # produce a per-pack directory and is excluded from the
            # route list for the repo-scope install-time message rail.
            # The claude-plugins route publishes only packs whose
            # `allowed-scopes` admits "user", so a repo-only pack produces
            # no such directory. Gate on what the
            # projection actually wrote rather than re-deriving the predicate
            # here — it has already run by this point, and a second copy of the
            # rule would drift from the one in build/main.py.
            routes = []
            for route_dir in _dist_tree_pack_subtrees(Path(output_root), pack_name):
                if route_dir.is_dir():
                    routes.append(f"{route_dir}/")
            # Emit both the new route-list summary AND the legacy
            # plain-text line. Order: route-list first (the new info)
            # so adopters reading the tail see the existing
            # ``installed: <pack> @ repo`` recap last — preserves the
            # invariant every legacy-layout integration test asserts
            # against (last non-empty stdout line is the install
            # recap).
            print(_emitted_install_routes_line(pack_name, routes))
            print(f"installed: {pack_name} @ repo")
        elif plan.scope == "repo" and repo_target_adapter is not None:
            # Per-IDE projection at repo scope.
            print(
                f"installed: {pack_name} @ repo via {repo_target_adapter}"
            )
        elif plan.scope == "local":
            # Local-scope install; files excluded via info/exclude.
            from agentbundle.local_exclude import get_exclude_path
            _step13_exclude = get_exclude_path(plan.root)
            print(
                f"installed: {pack_name} @ local"
                f" (excluded via {_step13_exclude})"
            )
        else:
            # Defensive fallback: matches the legacy wording for any
            # path the new branches don't capture.
            print(f"installed: {pack_name} @ {plan.scope}")

    # ── Step 14: First-value handoff ─────────────────────────────────────────
    _emit_first_value_handoff(
        pack_toml.get("pack", {}).get("first-value", {})
    )

    return 0


# ---------------------------------------------------------------------------
# First-value handoff
# ---------------------------------------------------------------------------


def _emit_first_value_handoff(first_value: dict) -> None:
    """Emit the first-value handoff block to stdout after install.

    Step 14 of :func:`run`. Reads from the pack's ``[pack.first-value]`` dict:

    - Empty dict (no section): no output.
    - Level A (``level-b`` absent or false): blank line + ``Verify:`` and an
      optional ``Next:`` label.
    - Level B (``level-b = true``): blank line + ``Verify:`` / ``Try:`` /
      ``Expected:`` / optional ``Next:`` labels.

    Labels are padded to 10 chars (label + colon + spaces) so values align.
    The ``Try:`` value is the verbatim ``starter-prompt`` — no substitution.
    """
    if not first_value:
        return
    print()  # blank-line separator from the installed: line(s)
    print(f"Verify:   {first_value['verification']}")
    if first_value.get("level-b"):
        print(f"Try:      {first_value['starter-prompt']}")
        print(f"Expected: {first_value['expected-result']}")
    if first_value.get("next-action"):
        print(f"Next:     {first_value['next-action']}")


# ---------------------------------------------------------------------------
# User-scope `.agentbundle/{lib,bin}/` delivery rail (credbroker-user-scope T4)
# ---------------------------------------------------------------------------

# Subtrees never delivered into the floor: bytecode caches and any in-package
# test tree. Mirrors ``build.user_libs.EXCLUDED_DIR_NAMES`` so importing the
# pack copy (which writes ``__pycache__/``) can't smuggle stale bytecode into
# ``~/.agentbundle/lib/``.
_USER_LIBS_EXCLUDED_DIR_NAMES = frozenset({"__pycache__", "tests"})


def _assert_user_floor_dirs_safe(root: Path) -> str | None:
    """POSIX guard: refuse delivery into a group/world-writable floor.

    The vendored floor under ``~/.agentbundle/lib`` is appended to
    ``sys.path`` at lowest precedence by every credentialed consumer
    bootstrap (credbroker-user-scope T1), and ``~/.agentbundle/bin`` carries
    executable broker scripts. A group/other-writable artifact dir is
    therefore a local code-execution vector — another account could drop a
    malicious ``credbroker/__init__.py`` or ``sso-broker.py`` that a consumer
    then imports/runs. Delivery owns the floor's integrity (T1's bootstrap
    relies on it), so refuse *before* writing if any existing artifact dir —
    ``.agentbundle`` itself, ``lib/``/``bin/``, **and every leaf already under
    them** (e.g. a pre-existing ``lib/credbroker/``) — carries a loose mode.
    Walking the whole tree, not three fixed dirs, closes the
    loose-leaf-passes-the-check gap; :func:`_harden_floor_dir_modes` only
    repairs modes *after* a successful write.

    Returns a refusal string, or ``None`` when safe. No-op on Windows: the
    POSIX mode bits don't model the DACL the floor inherits from
    ``%USERPROFILE%`` there.

    TOCTOU: this is a check-then-write guard, so it assumes a single-user
    ``$HOME`` (the floor's trust boundary). A world-loose ``$HOME`` shared
    with a hostile local account can still race the window between this check
    and the write — out of scope for the file-projection threat model.
    """
    if os.name != "posix":
        return None
    base = root / ".agentbundle"
    candidates: list[Path] = [base]
    for sub in (base / "lib", base / "bin"):
        if sub.is_dir():
            for dirpath, _dirnames, _filenames in os.walk(sub):
                candidates.append(Path(dirpath))
    for d in candidates:
        if d.is_dir():
            mode = d.stat().st_mode & 0o777
            if mode & 0o022:
                return (
                    f"refusing user-scope delivery: {d} is group/world-writable "
                    f"(mode {mode:#o}); a writable floor is a local "
                    f"code-execution vector — run 'chmod go-w' on it and retry"
                )
    return None


def _harden_floor_dir_modes(root: Path) -> None:
    """Strip group/world *write* bits from the delivered floor dirs (POSIX).

    ``write_jailed`` creates parent directories under the process umask; a
    permissive umask (``002``/``000``) would otherwise leave
    ``~/.agentbundle/{lib,bin}`` and their subdirs group/world-writable —
    re-opening the code-execution vector :func:`_assert_user_floor_dirs_safe`
    refuses on entry. Delivered *files* are already restrictive (``mkstemp``
    creates ``0o600``; ``bin/`` is explicitly ``0o755``), so only directory
    modes need hardening. No-op on Windows (DACL model).
    """
    if os.name != "posix":
        return
    base = root / ".agentbundle"
    for d in (base, base / "lib", base / "bin"):
        if not d.is_dir():
            continue
        for dirpath, _dirnames, _filenames in os.walk(d):
            cur = Path(dirpath).stat().st_mode & 0o777
            if cur & 0o022:
                Path(dirpath).chmod(cur & ~0o022)


def _deliver_user_scope_floor(
    *,
    pack_dir: Path,
    root: Path,
    allowed_prefixes: list[str] | None,
) -> str | None:
    """Deliver the user-scope ``.agentbundle/{lib,bin}/`` rail for one pack.

    Two halves, both written through ``safety.write_jailed`` under the
    user-scope path-jail (the target stays under ``.agentbundle/``, which
    every user-scope adapter's ``allowed-prefixes.user`` already permits):

    - **lib/** — the pack's ``.apm/user-libs/**`` vendored floor (e.g.
      ``credbroker/``) → ``~/.agentbundle/lib/**``. Importable Python, written
      with **default** mode (no exec bit). The consumer bootstraps append
      ``~/.agentbundle/lib`` to ``sys.path`` at lowest precedence (T1), so a
      no-repo user-scope install regains Tier-2/3 credential resolution.
    - **bin/** — the pack's ``.apm/adapter-root-bins/*.py`` plus the
      companion ``credentials_shim.py`` (ship-both) → ``~/.agentbundle/bin/``
      with POSIX ``0o755`` (Windows inherits the parent DACL). Closes the
      long-missing user-scope half of the ``sso-broker`` delivery.

    These are *shared, idempotent* floor artifacts — one copy serving every
    credentialed consumer — not pack-private projected files, so they are
    delivered on every fresh user-scope install and deliberately **not**
    recorded in the pack's ``state.files``: uninstalling one pack must not
    strip a co-installed pack's floor.

    Returns a refusal string when the floor-safety guard fails (the caller
    aborts the install), or ``None`` on success / when the pack ships no
    floor content (then this is a no-op — a pack that writes nothing to the
    floor never triggers the group/world-writable refusal).
    """
    from agentbundle import safety
    from agentbundle.build import adapter_root_bins

    bin_sources = adapter_root_bins.collect_pack_root_bins(pack_dir)
    lib_src_root = pack_dir / ".apm" / "user-libs"
    # Reject a symlinked primitive dir itself (os.walk(top=symlink) enumerates
    # the link target's real files, which the per-entry is_symlink() skip below
    # would not catch) — see collect_pack_root_bins for the bin/ twin.
    try:
        lib_src_is_symlink = lib_src_root.is_symlink()
    except OSError:
        lib_src_is_symlink = True  # can't determine; skip conservatively
    has_lib = lib_src_root.is_dir() and not lib_src_is_symlink
    if not bin_sources and not has_lib:
        # No floor content in this pack — nothing to deliver, and no reason to
        # gate the install on the floor dirs' modes.
        return None

    floor_refusal = _assert_user_floor_dirs_safe(root)
    if floor_refusal is not None:
        return floor_refusal

    # bin/ half — companion-aware, single-pack enumeration. 0o755 on POSIX.
    bin_mode = adapter_root_bins.EXECUTABLE_MODE if os.name == "posix" else None
    for basename, src in sorted(bin_sources.items()):
        relpath = (adapter_root_bins.TARGET_SUBDIR / basename).as_posix()
        safety.write_jailed(
            root,
            relpath,
            src.read_bytes(),
            mode=bin_mode,
            scope="user",
            allowed_prefixes=allowed_prefixes,
        )

    # lib/ half — the vendored floor, written default-mode (importable Python,
    # no exec bit). Walk the pack's whole .apm/user-libs/** tree with
    # followlinks=False and skip file symlinks: a crafted pack must not read an
    # out-of-tree file (e.g. /etc/passwd) into the floor via a symlink (the
    # write target can't escape the jail, but the *content* would). Matches the
    # repo's os.walk(followlinks=False) convention for pack-content walks.
    if has_lib:
        for dirpath, dirnames, filenames in os.walk(lib_src_root, followlinks=False):
            # Prune excluded subtrees in place (don't recurse into caches) and
            # keep the walk deterministic.
            dirnames[:] = sorted(
                d for d in dirnames if d not in _USER_LIBS_EXCLUDED_DIR_NAMES
            )
            for fname in sorted(filenames):
                src = Path(dirpath) / fname
                try:
                    src_is_symlink = src.is_symlink()
                except OSError:
                    src_is_symlink = True  # can't determine; skip conservatively
                if src_is_symlink:
                    continue
                rel = src.relative_to(lib_src_root)
                relpath = (Path(".agentbundle") / "lib" / rel).as_posix()
                safety.write_jailed(
                    root,
                    relpath,
                    src.read_bytes(),
                    scope="user",
                    allowed_prefixes=allowed_prefixes,
                )

    _harden_floor_dir_modes(root)
    return None


_INBAND_DETECTION_SEEN: set[tuple[str, str]] = set()
"""Once-per-``(root, pack_name)`` short-circuit for in-band detection.

Process-scoped mutable state. The detection block consults this set; an
entry means "we already emitted a migration line for this (root, pack) in
this process and any further ``install`` invocation should stay silent."
Production ``agentbundle`` CLI invocations are short-lived processes so
the set resets naturally; long-running embedders (an MCP shim that loops
``install.run`` calls, a test harness) MUST reset via
:func:`_clear_inband_detection_seen` between logical sessions or detection
will silently skip on the second call."""


def _clear_inband_detection_seen() -> None:
    """Reset the once-per-session detection set.

    Public-by-convention (single leading underscore) helper for callers
    that need to bypass the once-per-process short-circuit — tests, and
    any long-running embedder restarting an install loop. Prefer this
    over reaching into :data:`_INBAND_DETECTION_SEEN` directly so the
    storage shape can change without breaking callers.
    """
    _INBAND_DETECTION_SEEN.clear()


# ---------------------------------------------------------------------------
# Dropped-primitives warning rail
# ---------------------------------------------------------------------------


_DROPPED_WARNING_SEEN: set[tuple[str, str, str, str]] = set()
"""Once-per-``(root, pack_name, adapter, scope)`` short-circuit for the
dropped-primitives warning rail.

The 4-tuple key's `scope` component is load-bearing: dual-scope installs
fire one warning per scope where the resolved adapter has dropped modes,
each silenceable independently on repeat."""


def _clear_dropped_warning_seen() -> None:
    """Reset the once-per-session dropped-warning set.

    Public-by-convention helper for tests + long-running embedders;
    mirrors :func:`_clear_inband_detection_seen` (PR #141 precedent).
    """
    _DROPPED_WARNING_SEEN.clear()


def _enumerate_dropped_primitives(
    pack_dir: Path,
    adapter: str,
    contract: dict | None = None,
) -> dict[str, int]:
    """Return ``{primitive-type-name: count}`` for primitives the pack
    ships AND the adapter projects with ``mode = "dropped"``.

    Counts come from ``<pack_dir>/.apm/<source-dir>/`` (where
    ``<source-dir>`` is the contract's ``primitive.<type>.source-path``
    last segment — e.g., ``hook-body`` → ``hooks/``). Each entry counts
    as one primitive only if it matches the type's expected shape
    (skills/agents/commands are directories or .md files; hook-wiring is
    .toml; hook-body is any file). Junk files (``.DS_Store``, editor
    swap files) and stray directories don't inflate the count. Empty
    mapping when:

      - The adapter has no ``dropped`` entries at all (e.g. claude-code).
      - The pack ships nothing under any of the adapter's dropped types.
    """
    if contract is None:

        from agentbundle.build.main import _load_bundled_toml

        contract = _load_bundled_toml("adapter.toml")

    primitives = contract.get("primitive", {})
    adapter_entries = contract.get("adapter", {}).get(adapter, {}).get("projection", [])
    out: dict[str, int] = {}
    for entry in adapter_entries:
        if entry.get("mode") != "dropped":
            continue
        ptype = entry.get("primitive")
        if not ptype:
            continue
        source_path = primitives.get(ptype, {}).get("source-path", "")
        source_dir = pack_dir / source_path.strip("/")
        if not source_dir.exists():
            continue
        count = _count_primitive_entries(source_dir, ptype)
        if count > 0:
            out[ptype] = count
    return out


_JUNK_NAMES = {"Thumbs.db", "desktop.ini"}
"""Cross-platform editor / OS artifacts that aren't pack content.
Leading-dot files (``.DS_Store``, editor swaps) are caught by the
dotfile skip; these are the named exceptions that don't start with a
dot but still aren't primitives."""


def _is_junk_name(name: str) -> bool:
    """Return True for entries that aren't pack content regardless of type."""
    if name.startswith("."):
        return True
    if name in _JUNK_NAMES:
        return True
    # Editor swap / backup suffixes.
    return bool(name.endswith(("~", ".swp", ".bak")))


def _count_primitive_entries(source_dir: Path, ptype: str) -> int:
    """Count entries in ``source_dir`` that match ``ptype``'s shape.

    Per the bundled contract's primitive layout:
      - ``skill``: subdirectories (each a skill bundle with SKILL.md).
      - ``agent``, ``command``: ``.md`` files.
      - ``hook-body``: ``.sh`` or ``.py`` files (the two shapes the
        contract's adapters project via direct-file today; a future
        primitive shape extends this set explicitly).
      - ``hook-wiring``: ``.toml`` files.

    Junk entries (``.DS_Store``, ``Thumbs.db``, ``desktop.ini``, editor
    swap/backup files, stray subdirs) are skipped — they would
    otherwise inflate the warning rail's count.
    """
    count = 0
    for entry in source_dir.iterdir():
        if _is_junk_name(entry.name):
            continue
        if ptype == "skill":
            if entry.is_dir():
                count += 1
        elif ptype in ("agent", "command"):
            if entry.is_file() and entry.suffix == ".md":
                count += 1
        elif ptype == "hook-wiring":
            if entry.is_file() and entry.suffix == ".toml":
                count += 1
        elif ptype == "hook-body":
            if entry.is_file() and entry.suffix in (".sh", ".py"):
                count += 1
        else:
            # Unknown primitive type — admit conservatively but only
            # files (not stray subdirs) so a future contract addition
            # is surfaced rather than silently filtered.
            if entry.is_file():
                count += 1
    return count


def _enumerate_compatible_primitives(
    pack_dir: Path,
    adapter: str,
    contract: dict | None = None,
) -> list[str]:
    """Return primitive-type names where ``mode != "dropped"`` AND the
    pack ships at least one file. Order matches the adapter's projection
    declaration order for stable output."""
    if contract is None:

        from agentbundle.build.main import _load_bundled_toml

        contract = _load_bundled_toml("adapter.toml")

    primitives = contract.get("primitive", {})
    adapter_entries = contract.get("adapter", {}).get(adapter, {}).get("projection", [])
    out: list[str] = []
    for entry in adapter_entries:
        if entry.get("mode") == "dropped":
            continue
        ptype = entry.get("primitive")
        if not ptype:
            continue
        source_path = primitives.get(ptype, {}).get("source-path", "")
        source_dir = pack_dir / source_path.strip("/")
        if not source_dir.exists():
            continue
        if _count_primitive_entries(source_dir, ptype) > 0:
            out.append(ptype)
    return out


def _format_dropped_warning(
    pack_name: str,
    adapter: str,
    dropped_counts: dict[str, int],
    compatible_types: list[str],
) -> str:
    """Backward-compat shim — delegates to the shared formatter.

    Thin positional-argument wrapper around
    :func:`agentbundle.commands._drop_warning.format_drop_message` so
    existing callers (tests + ``_maybe_emit_dropped_warning``) keep
    working without modification. The canonical implementation lives in
    ``_drop_warning.py``; this shim stays here for backward compat.

    Raises:
        ValueError: when ``dropped_counts`` has no nonzero entries (same
            contract as the pre-move implementation).
    """
    from agentbundle.commands._drop_warning import format_drop_message

    return format_drop_message(
        pack_name=pack_name,
        adapter=adapter,
        dropped_counts=dropped_counts,
        compatible_types=compatible_types,
    )


def _maybe_emit_dropped_warning(
    *,
    root: Path,
    pack_dir: Path,
    pack_name: str,
    adapter: str,
    scope: str,
) -> None:
    """If the pack ships any primitive type the adapter drops, or any
    hook-wiring file uses an event the adapter doesn't support, emit the
    warning to stderr. Short-circuits once per
    ``(root, pack_name, adapter, scope)`` per process so repeat calls
    in the same process stay silent.

    Covers both the coarse-grained primitive-type drop rail
    (``_enumerate_dropped_primitives``) and the per-file event-level
    drop rail (``enumerate_event_dropped_wirings``). The short-circuit
    key is unchanged — both drop kinds derive from the same inputs, so
    one warning per scope per process covers both.

    Pre-write barrier: callers invoke this after Step 5's plans-list is
    built (both target adapters resolved) and before Step 6's pre-flight
    rails fire / Step 9's writes execute.
    """
    from agentbundle.commands._drop_warning import format_drop_message

    key = (str(root), pack_name, adapter, scope)
    if key in _DROPPED_WARNING_SEEN:
        return

    # Load the contract once for both enumerators so we don't hit disk twice.

    from agentbundle.build.main import _load_bundled_toml
    contract = _load_bundled_toml("adapter.toml")

    # Enumerate against the *canonical* adapter so the deprecated `kiro`
    # alias reports kiro-ide's drops (hook-wiring + command), matching what
    # is actually projected — but keep the adopter's chosen name (`kiro`) in
    # the warning *text*, since the recorded adapter identity is preserved
    # (keeps `kiro` a named alias).
    canonical_adapter = _canonical_install_adapter(adapter)
    dropped = _enumerate_dropped_primitives(pack_dir, canonical_adapter, contract)
    event_drops = enumerate_event_dropped_wirings(pack_dir, canonical_adapter, contract)

    if not dropped and not event_drops:
        # Adapter has no dropped modes OR pack ships nothing droppable.
        # Record the no-op so even a "no warning" decision is short-circuited
        # — a future caller flipping the pack's primitives wouldn't expect
        # a sudden warning mid-process.
        _DROPPED_WARNING_SEEN.add(key)
        return
    compatible = _enumerate_compatible_primitives(pack_dir, canonical_adapter, contract)
    msg = format_drop_message(
        pack_name=pack_name,
        adapter=adapter,
        dropped_counts=dropped,
        compatible_types=compatible,
        event_drops=event_drops,
        mode="install_warning",
    )
    print(msg, file=sys.stderr)
    _DROPPED_WARNING_SEEN.add(key)


def _scan_dist_tree_artifacts(root: Path, pack_name: str) -> list[Path]:
    """Return legacy dist-tree projection files for ``pack_name``.

    Scans every contract-declared route subtree. Other top-level directories
    belong to ``safety.scan_for_pack_artifacts`` instead.
    """
    out: list[Path] = []
    for base in _dist_tree_pack_subtrees(root, pack_name):
        if not base.exists():
            continue
        for entry in base.rglob("*"):
            if entry.is_file():
                out.append(entry)
    return sorted(out)


def _offer_upgrade(
    args: argparse.Namespace,
    *,
    pack_name: str,
    scope: str,
    catalogue_uri: str,
    resolved_adapter: str | None = None,
) -> int:
    """Hand off an already-installed `install` to `upgrade`.

    The install-side offer is the confirmation, so the upgrade runs with
    ``yes=True``. Builds the FULL attribute set ``upgrade.run`` reads — mapping
    ``install.output`` → ``upgrade.root``, pinning the concrete install-resolved
    ``scope`` (never ``None`` so upgrade's own multi-scope disambiguator is a
    no-op), forwarding ``--adapter`` and threading ``_user_config`` so adapter
    resolution matches a direct ``upgrade`` invocation, and leaving all five
    primitive flags unset (whole-pack). Returns ``upgrade.run``'s exit code.

    ``resolved_adapter`` is the adapter install auto-detected for this run (may
    differ from ``args.adapter`` when ``--adapter`` was omitted). Used as a
    fallback so the upgrade targets the same row the install would have written,
    even when the pack is installed for multiple adapters at this scope.
    """
    import argparse as _argparse

    from agentbundle.commands import upgrade as _upgrade

    ns = _argparse.Namespace()
    ns.pack = pack_name
    # Carry the concrete source already resolved by `run()` rather
    # than `args.catalogue` (which is `None` on a bare install) — the upgrade
    # hand-off must not re-resolve and risk a divergent second detection.
    ns.catalogue = catalogue_uri
    ns.root = args.output
    ns.scope = scope
    # Forward the install-side `--adapter` so upgrade targets the same
    # adapter the user picked. Without this, a pack installed for multiple
    # adapters at one scope trips upgrade's multi-adapter disambiguator even
    # though the operator already passed `--adapter` to `install`.
    # Fall back to `resolved_adapter` when --adapter was omitted: install
    # auto-detects a target adapter and the upgrade offer must target that same
    # row rather than leaving upgrade to re-disambiguate (and fail) when multiple
    # adapter rows exist at this scope.
    ns.adapter = args.adapter or resolved_adapter
    ns.yes = True
    ns.dry_run = False
    ns.skill = ns.agent = ns.hook = ns.seed = ns.command = None
    # Whole-pack offer, so the bulk and source-override paths stay off and the
    # plan prints in its default shape. These three carry the `upgrade`
    # subparser's own defaults; `test_offer_upgrade_namespace_is_complete`
    # fails if that subparser grows a dest this namespace does not set.
    ns.all = False
    ns.source = None
    ns.format = "table"
    ns._user_config = getattr(args, "_user_config", None)
    return _upgrade.run(ns)


def _classify_pre_rfc0012_state(
    *,
    output_root: Path,
    pack_name: str,
    pack_dir: Path,
    repo_state: State,
    repo_target_adapter: str,
    allowed_prefixes_repo: list[str],
    force: bool,
    yes: bool = False,
    projection_relpaths: set[str] | None = None,
) -> int | None:
    """In-band detection of legacy dist-tree state.

    Triggers evaluated per-pack in precedence ``(b) → (a) → (c)``; only
    the first match emits. Detection runs once per
    ``(output_root, pack_name)`` per process; subsequent calls
    short-circuit to silence.

    When ``--force`` would *delete* on-disk paths (the dist-tree (b) and
    orphan (c) branches), the deletion is confirmed first: ``yes`` skips the
    prompt, a non-interactive stdin refuses rather than deleting unattended,
    and the paths to be removed are listed on stderr before the prompt
    The confirm gates the *whole* destructive block —
    for (b) that is the ``rmtree`` plus the in-memory ``packs.pop`` plus the
    state-file rewrite — so a decline mutates nothing.

    Returns:
      - ``None`` — no trigger fired, or ``--force`` cleared the
        trigger's on-disk shape; caller proceeds with the install.
      - ``1`` — refused with pinned stderr (or the operator declined the
        ``--force`` cleanup); caller returns 1.
    """
    from agentbundle import safety
    from agentbundle.commands._common import confirm_or_refuse

    key = (str(output_root), pack_name)
    if key in _INBAND_DETECTION_SEEN:
        return None

    # Adapter-aware: the "state row" is this adapter's row, not
    # the pack's. A row for a *different* adapter is a coexisting install, not
    # a legacy-layout signal — so it falls through to the orphan branch (c),
    # where sibling-row files are recognised as owned, not swept.
    state_row = repo_state.row(pack_name, repo_target_adapter)

    # (b) Shape-mismatch — state row exists AND dist-tree files exist.
    # Legacy-layout signal: state.toml carries a row AND
    # the on-disk shape is the legacy dist-tree (today the only
    # code path producing those files is ``--emit-install-routes``,
    # which short-circuits before this detection runs).
    if state_row is not None:
        dist_tree = _scan_dist_tree_artifacts(output_root, pack_name)
        if dist_tree:
            _INBAND_DETECTION_SEEN.add(key)
            if force:
                # --force is the corrective action for (b)'s
                # cross-invocation false positive — clean the dist-tree
                # files AND drop the stale state row so the install
                # proceeds as a clean reinstall. Without the row drop
                # Step 4 would refuse with "use 'upgrade'", trapping the
                # adopter in a loop (upgrade at repo scope re-emits the
                # dist-tree shape today). The caller re-computes
                # ``installed_at_repo`` after this helper returns; the
                # on-disk state.toml is rewritten here too because the
                # per-scope plan loop reloads state from disk at
                # ``install.py:519`` (``load_state(for_write=True)``) and
                # an in-memory-only pop would silently resurrect.
                import shutil

                from agentbundle.config import dump_state

                # Confirm before the FIRST mutation. The
                # deletion unit is the subtree root `rmtree` removes (not the
                # scanned file list, which could diverge from what rmtree
                # actually takes). Decline → return 1 having touched nothing:
                # no rmtree, no packs.pop, no state rewrite.
                subtrees = tuple(
                    subtree
                    for subtree in _dist_tree_pack_subtrees(output_root, pack_name)
                    if subtree.exists() and _resolves_under(subtree, output_root)
                )
                subtree_roots = [
                    subtree.relative_to(output_root).as_posix()
                    for subtree in subtrees
                ]
                for line in _dist_tree_removal_lines(subtree_roots):
                    print(line, file=sys.stderr)
                if not confirm_or_refuse(
                    yes=yes,
                    question=(
                        f"Remove the listed dist-tree subtree(s) for "
                        f"{pack_name} and reinstall? [y/N] "
                    ),
                    refuse_message=(
                        f"install: refusing to remove dist-tree files for "
                        f"{pack_name} without confirmation; pass --yes to "
                        f"clean and reinstall non-interactively"
                    ),
                    abort_message="install: aborted; no changes made",
                ):
                    # Decline/refuse: discard the once-per-session marker so a
                    # later in-process retry re-prompts instead of short-
                    # circuiting to a plain install over the un-cleaned shape.
                    _INBAND_DETECTION_SEEN.discard(key)
                    return 1

                for subtree in subtrees:
                    with contextlib.suppress(OSError):
                        shutil.rmtree(subtree)
                repo_state.packs.pop((pack_name, repo_target_adapter), None)
                state_path = output_root / ".agentbundle-state.toml"
                if state_path.exists():
                    # Direct write (not ``safety.write_jailed``) because
                    # the path *is* the jail anchor plus a fixed top-
                    # level filename; the durability guarantee comes from
                    # the post-install atomic rewrite at line ~809 a few
                    # hundred milliseconds later. If detection is ever
                    # lifted into a standalone verb, route through
                    # ``safety.write_jailed`` for atomicity.
                    state_path.write_text(
                        dump_state(repo_state), encoding="utf-8", newline="\n"
                    )
                return None
            print(
                f"install: legacy dist-tree files for pack "
                f"{pack_name} at "
                f"{_format_route_list([str(p) for p in dist_tree])} — "
                f"state recorded but on-disk shape predates per-IDE "
                f"projection; rerun with --force to clean and reinstall, "
                f"or delete the listed paths and rerun",
                file=sys.stderr,
            )
            return 1

        # (a) Adapter disagreement — REMOVED. A row for a
        # different adapter is no longer a disagreement; cross-adapter
        # coexistence is the whole point of the footprint model. Because
        # ``state_row`` is now resolved for ``repo_target_adapter``
        # specifically, ``state_row.adapter == repo_target_adapter`` always
        # holds here, so the old refusal could never fire anyway. A clean
        # same-adapter row with no dist-tree falls through to ``return None``
        # — Step 4's already-installed branch handles the upgrade offer.
    else:
        # (c) Orphan recovery — no state row AND per-IDE artifacts
        # exist under the resolved adapter's allowed-prefixes.repo.
        # The scan is **per-pack scoped** via ``pack_dir`` +
        # ``pack_name`` so a third pack's orphan files (left under the
        # same adapter prefix by a different crashed install) don't
        # surface here as a false positive — the cross-pack residual
        # ROADMAP named after PR #141.
        orphans = safety.scan_for_pack_artifacts(
            output_root, allowed_prefixes_repo,
            pack_dir=pack_dir, pack_name=pack_name,
        )
        # Canonicalise relpaths (NFC + ``os.path.normcase``) before any
        # membership test so a case-insensitive filesystem (Windows NTFS,
        # HFS+) or one that returns paths in a different Unicode normal
        # form (macOS NFD ↔ NFC) doesn't fail-open. Shared by the
        # issue-#190 projection filter and the foreign-owned filter below;
        # both compare on-disk orphan paths against an authored relpath set.
        import os as _os
        import unicodedata as _unicodedata

        def _canon_relpath(rel: str) -> str:
            return _unicodedata.normalize("NFC", _os.path.normcase(rel))

        # Issue #190: a file the *current* projection ships is not an
        # interrupted-install orphan — it is a path Step 9 companion-
        # protects (adopter edit → ``*.upstream.<ext>``; identical →
        # clean Tier-1). Drop those from the orphan set so a first
        # install over hand-authored primitives proceeds to Step 9
        # instead of refusing. What remains is the genuine residual:
        # files under a still-shipped primitive's dir that the current
        # projection no longer includes (a stale crumb from an older or
        # interrupted install — or an adopter file the scanner's
        # primitive-name heuristic happened to match). Canonicalise both
        # sides so the comparison can't fail-open and leave a projected
        # path in the unlink set on a case-folding / NFD filesystem.
        if orphans and projection_relpaths is not None:
            _canon_projection = {_canon_relpath(r) for r in projection_relpaths}
            orphans = [
                p for p in orphans
                if _canon_relpath(p.relative_to(output_root).as_posix())
                not in _canon_projection
            ]
        # The scanner's primitive-name heuristic is best-effort scoping,
        # not authoritative ownership. When two packs ship primitives
        # whose names collide (segment-match or stem-match), the
        # scanner mis-attributes the foreign pack's file as an orphan
        # of the installing pack — and the --force branch below would
        # unlink another state-tracked pack's file. ``state.toml`` IS
        # authoritative: filter out paths claimed by any other pack's
        # state row before treating the scanner's result as orphans.
        #
        # ``state.toml`` is authoritative: filter out paths claimed by any
        # other pack's state row (compared with the same ``_canon_relpath``
        # canonicalisation defined above) before treating the scanner's
        # result as orphans.
        if orphans:
            foreign_owned: set[str] = set()
            # Any path recorded by ANY row (including sibling
            # adapter rows of the *same* pack) is owned, not an orphan — a
            # cursor install must not sweep codex's shared `.agents/skills/`
            # files. We are in branch (c) precisely because this adapter has
            # no row yet, so even same-pack rows are "other".
            for other_state in repo_state.packs.values():
                foreign_owned.update(
                    _canon_relpath(rel) for rel in other_state.files
                )
            if foreign_owned:
                orphans = [
                    p for p in orphans
                    if _canon_relpath(p.relative_to(output_root).as_posix())
                    not in foreign_owned
                ]
        if orphans:
            _INBAND_DETECTION_SEEN.add(key)
            if force:
                # List the exact files to be unlinked and
                # confirm before the FIRST unlink. Decline → return 1, nothing
                # removed.
                for orphan in orphans:
                    print(
                        f"install --force will REMOVE orphan file: "
                        f"{orphan.relative_to(output_root).as_posix()}",
                        file=sys.stderr,
                    )
                if not confirm_or_refuse(
                    yes=yes,
                    question=(
                        f"Remove the listed orphan file(s) for {pack_name} "
                        f"and reinstall? [y/N] "
                    ),
                    refuse_message=(
                        f"install: refusing to remove orphan files for "
                        f"{pack_name} without confirmation; pass --yes to "
                        f"clean and reinstall non-interactively"
                    ),
                    abort_message="install: aborted; no changes made",
                ):
                    # Decline/refuse: discard the once-per-session marker so a
                    # later in-process retry re-prompts instead of short-
                    # circuiting to a plain install over the orphan files.
                    _INBAND_DETECTION_SEEN.discard(key)
                    return 1
                for orphan in orphans:
                    with contextlib.suppress(OSError):
                        orphan.unlink()
                return None
            print(
                f"install: unrecognized files at projection paths not "
                f"shipped by pack {pack_name} at "
                f"{_format_route_list([str(p) for p in orphans])} — these "
                f"may be left over from an older or interrupted install, or "
                f"your own files; rerun with --force to remove them and "
                f"reinstall, or move them aside and rerun",
                file=sys.stderr,
            )
            return 1

    _INBAND_DETECTION_SEEN.add(key)
    return None


def _format_route_list(routes: list[str]) -> str:
    """Format a list of route paths for the repo-scope install-time
    message rail.

      - ``N=1`` → ``"X"``
      - ``N=2`` → ``"X and Y"``
      - ``N>=3`` → ``"X, Y, and Z"`` (serial-comma + final "and")
    """
    if not routes:
        return ""
    if len(routes) == 1:
        return routes[0]
    if len(routes) == 2:
        return f"{routes[0]} and {routes[1]}"
    return ", ".join(routes[:-1]) + f", and {routes[-1]}"


_PACK_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_PACK_VERSION_RE = re.compile(
    r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$"
)


def _assert_pack_metadata_shape(
    pack_toml: dict,
    *,
    projection: dict[str, bytes] | None = None,
) -> None:
    """Defence-in-depth: refuse a pack whose manifest or projection
    relpaths fall outside the canonical TOML-safe grammars.

    The structural fix for pack-metadata-driven TOML injection lives in
    :func:`config._emit_basic_string`. This validator is the bell-rings-
    loud companion at the install boundary: it stops the install before
    any write to either scope's state file. The three checks:

    - ``pack.name`` matches ``^[a-z0-9][a-z0-9-]*$`` per
      ``docs/architecture/pack-layout.md``.
    - ``pack.version`` matches a SemVer-ish grammar
      ``^[0-9]+\\.[0-9]+\\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$``.
      ``pack.schema.json`` types this as a bare string today; we tighten
      here because every value that lands in a basic-string position
      should be regex-shaped, not free-form.
    - If *projection* is supplied, every relpath contains no ``"``,
      ``\\``, or control character (U+0000..U+001F, U+007F).

    Raises ``RuntimeError`` on the first violation with a message
    shaped ``install: pack '<name>' has invalid <field>: <reason>`` —
    callers print ``str(exc)`` to stderr and exit non-zero.
    """
    pack_block = pack_toml.get("pack", {}) if isinstance(pack_toml, dict) else {}
    name_raw = pack_block.get("name", "") if isinstance(pack_block, dict) else ""
    version_raw = pack_block.get("version", "") if isinstance(pack_block, dict) else ""

    # `name` is the visible identifier in the error message — if it's
    # not a string, fall back to the type-name for the operator's sake
    # but don't interpolate the raw value (which may itself be
    # adversarial). `<unknown>` matches the placeholder used by
    # validate_dependencies_required for the same reason.
    name_for_message = name_raw if isinstance(name_raw, str) else "<unknown>"

    if not isinstance(name_raw, str) or not _PACK_NAME_RE.fullmatch(name_raw):
        raise RuntimeError(
            f"install: pack {name_for_message!r} has invalid name: "
            f"must match ^[a-z0-9][a-z0-9-]*$ per docs/README.md"
        )

    if not isinstance(version_raw, str) or not _PACK_VERSION_RE.fullmatch(version_raw):
        # The raw value is operator-untrusted (it's the attack vector); do
        # not interpolate it into stderr — that surface can carry ANSI or
        # other terminal-bound bytes. The operator can `cat pack.toml` to
        # inspect it themselves.
        raise RuntimeError(
            f"install: pack {name_for_message!r} has invalid version: "
            f"must match ^[0-9]+\\.[0-9]+\\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$"
        )

    if projection is not None:
        for relpath in projection:
            if not isinstance(relpath, str):
                raise RuntimeError(
                    f"install: pack {name_for_message!r} has invalid "
                    f"projection relpath: not a string"
                )
            # Refuse `"`, `\`, and any control char. Newlines, tabs and
            # carriage returns are control chars; null bytes too. The
            # path-jail probe (Step 8 in `run`) catches traversal; this
            # check catches TOML-grammar bombs that the path-jail would
            # let through. Same stderr discipline as version: do not
            # interpolate the raw relpath into the message — only its
            # length, which is bounded and operator-safe.
            if any(c == '"' or c == "\\" or ord(c) < 0x20 or ord(c) == 0x7F for c in relpath):
                raise RuntimeError(
                    f"install: pack {name_for_message!r} has invalid "
                    f"projection relpath (length {len(relpath)}): contains a "
                    f"quote, backslash, or control character"
                )


def _strip_markdown_code(text: str) -> str:
    """Remove fenced code blocks and inline-code spans from Markdown text.

    Issue #190 minor: a `<adapt:NAME>`-shaped token inside a code span is
    *documentation about* the marker syntax (e.g. the `adapt-to-project`
    SKILL.md says "for each `<adapt:name>` marker …"), not a live
    substitution marker. Stripping code before the marker scan keeps such
    examples from leaking into the install-marker's `unresolved-markers`.
    Heuristic, not a full CommonMark parser — fences first, then inline spans.
    """
    import re

    # Fenced blocks: a line opening with 3+ backticks/tildes to the matching
    # close fence (or end-of-text for an unclosed fence).
    no_fences = re.sub(
        r"(?ms)^[ \t]*(`{3,}|~{3,}).*?(?:^[ \t]*\1[ \t]*$|\Z)", "", text
    )
    # Inline code: a run of N backticks to the next run of exactly N backticks.
    return re.sub(r"(`+)(?:.|\n)*?\1", "", no_fences)


def _collect_unresolved_markers(projection: dict) -> list[str]:
    """Return sorted, deduplicated list of `<adapt:NAME>` markers found
    in the projection's byte content. The skill resolves these later;
    the install marker just enumerates them for the nudge surface.

    Markers inside Markdown code spans/blocks are ignored — those are
    documentation examples, not live substitution points (issue #190)."""
    import re

    marker_re = re.compile(r"<adapt:([a-z][a-z0-9-]*)>")
    seen: set[str] = set()
    for _relpath, content in projection.items():
        if isinstance(content, bytes):
            try:
                text = content.decode("utf-8", errors="ignore")
            except Exception:
                continue
        else:
            text = str(content)
        for name in marker_re.findall(_strip_markdown_code(text)):
            seen.add(name)
    return sorted(seen)


def _append_install_marker(
    root: Path,
    scope: str,
    *,
    pack_name: str,
    pack_version: str,
    unresolved_markers: list[str],
    new_companions: list[str],
    allowed_prefixes: list[str] | None,
) -> None:
    """Append a `[[packs-installed]]` entry to `.adapt-install-marker.toml`
    at *root* via `os.replace` atomic rename. Repo-scope marker lives
    at `<repo>/.adapt-install-marker.toml`; user-scope at
    `<user-root>/.agentbundle/.adapt-install-marker.toml`.

    Scope is encoded by the file's location, not as a
    field — the path is the source of truth.
    """
    from datetime import datetime

    from agentbundle import safety

    if scope == "user":
        # Route through `safety.user_state_path` so the dot-directory
        # is created with mode 0o700 + symlink/non-directory probe.
        # The helper returns `<home>/.agentbundle/state.toml`; we sit
        # the marker next to it.
        state_path = safety.user_state_path(home=root)
        marker_path = state_path.parent / ".adapt-install-marker.toml"
        marker_relpath = ".agentbundle/.adapt-install-marker.toml"
    else:
        marker_path = root / ".adapt-install-marker.toml"
        marker_relpath = ".adapt-install-marker.toml"

    # Read existing entries if present.
    entries: list[dict] = []
    if marker_path.exists():
        try:
            existing = tomllib.loads(marker_path.read_text(encoding="utf-8"))
        except Exception as exc:
            # Spec rail: silent discard would hide prior pack adaptations
            # from the next session's nudge. Warn explicitly so the
            # override is auditable; proceed with the fresh entry.
            print(
                f"install: warning: existing install marker at {marker_path} "
                f"is malformed ({exc}); prior entries lost — re-run install "
                f"for any earlier packs",
                file=sys.stderr,
            )
            existing = {}
        raw_entries = existing.get("packs-installed", [])
        if isinstance(raw_entries, list):
            for e in raw_entries:
                if not isinstance(e, dict):
                    continue
                # Defence-in-depth: a CLI-written marker has `installed-at`
                # as a TOML datetime literal, which `tomllib` parses to a
                # `datetime.datetime`. A hand-edited or attacker-mediated
                # marker could carry `installed-at = "...\nphantom = ..."`
                # (a TOML basic-string in the position) which `tomllib`
                # parses to a `str` containing real control chars — and
                # bare re-emission would land phantom TOML structure on
                # the next install. Drop any entry whose `installed-at`
                # isn't a `datetime`; warn so the operator can investigate.
                ts = e.get("installed-at")
                if not isinstance(ts, datetime):
                    print(
                        f"install: warning: dropping marker entry with non-"
                        f"datetime installed-at at {marker_path} "
                        f"(prior entry will not surface in the next nudge)",
                        file=sys.stderr,
                    )
                    continue
                # Security Concern 2: type-validate name/version/install-route.
                # A tampered marker with name=42 (TOML integer) or version=[]
                # survives the installed-at filter but raises ValueError at
                # _emit_basic_string time, bricking subsequent installs.
                _skip_entry = False
                for _field in ("name", "version"):
                    _val = e.get(_field)
                    if _val is not None and not isinstance(_val, str):
                        _label = e.get("name") if _field != "name" else "<unnamed>"
                        _label_str = _label if isinstance(_label, str) else "<unnamed>"
                        print(
                            f"install: warning: marker entry at {marker_path} "
                            f"has non-string {_field} "
                            f"(got {type(_val).__name__}); dropping entry for "
                            f"pack {_label_str!r}",
                            file=sys.stderr,
                        )
                        _skip_entry = True
                        break
                if not _skip_entry:
                    _route_val = e.get("install-route")
                    if _route_val is not None and not isinstance(_route_val, str):
                        _name_val = e.get("name", "<unnamed>")
                        _name_str = _name_val if isinstance(_name_val, str) else "<unnamed>"
                        print(
                            f"install: warning: marker entry for {_name_str!r} at "
                            f"{marker_path} has non-string install-route "
                            f"(got {type(_route_val).__name__}); dropping field",
                            file=sys.stderr,
                        )
                        e = dict(e)
                        del e["install-route"]
                if _skip_entry:
                    continue
                # Security Concern 1: coerce unresolved-markers and new-companions
                # to list[str]. Mirrors install-marker.py _read_entries:400-414.
                e = dict(e)  # shallow copy so we don't mutate the tomllib-parsed dict
                for _field in ("unresolved-markers", "new-companions"):
                    if _field not in e:
                        continue
                    _raw_val = e[_field]
                    if not isinstance(_raw_val, list) or not all(
                        isinstance(_item, str) for _item in _raw_val
                    ):
                        _name_val = e.get("name", "?")
                        _name_str = _name_val if isinstance(_name_val, str) else "?"
                        print(
                            f"install: warning: existing marker entry for "
                            f"{_name_str} has malformed {_field} "
                            f"({type(_raw_val).__name__}); dropping field",
                            file=sys.stderr,
                        )
                        del e[_field]
                entries.append(e)

    new_entry = {
        "name": pack_name,
        "version": pack_version,
        # Store as a `datetime` (not a strftime'd string) so the emit loop
        # has a single uniform type to handle for both new and re-read
        # entries, with the canonical strftime applied at emission time.
        "installed-at": datetime.now(UTC),
        "unresolved-markers": unresolved_markers,
        "new-companions": new_companions,
    }
    entries.append(new_entry)

    # Serialise. Single source of truth: this writer (no shared helper
    # because the install marker is a different shape from the other
    # CLI artifacts). Every pack-sourced basic-string position routes
    # through `_emit_basic_string` so adversarial pack metadata cannot
    # land phantom TOML structure here (see `config._emit_basic_string`).
    from agentbundle.config import _emit_basic_string

    lines: list[str] = [
        f"marker-schema-version = {_emit_basic_string('0.1')}",
        "",
    ]
    for entry in entries:
        lines.append("[[packs-installed]]")
        lines.append(f"name = {_emit_basic_string(entry['name'])}")
        lines.append(f"version = {_emit_basic_string(entry['version'])}")
        # `installed-at` is emitted bare as a TOML offset-datetime
        # literal. The dict's value is always a `datetime` (new entries
        # are stored that way above; re-read entries are filtered to
        # datetime-only at load time). `strftime` produces the canonical
        # `YYYY-MM-DDTHH:MM:SSZ` shape; no basic-string position, no
        # injection vector.
        ts_str = entry["installed-at"].strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(f"installed-at = {ts_str}")
        # Re-emitted entries preserve their original install-route; newly
        # constructed entries (built in this function with no "install-route"
        # key) default to "cli" because this is the CLI install path.
        route = entry.get("install-route", "cli")
        lines.append(f"install-route = {_emit_basic_string(route)}")
        markers_repr = ", ".join(
            _emit_basic_string(m) for m in entry.get("unresolved-markers", [])
        )
        lines.append(f"unresolved-markers = [{markers_repr}]")
        comps_repr = ", ".join(
            _emit_basic_string(c) for c in entry.get("new-companions", [])
        )
        lines.append(f"new-companions = [{comps_repr}]")
        lines.append("")
    content = "\n".join(lines).rstrip() + "\n"

    # Atomic-rename write, routed through the per-scope
    # path-jail (safety.write_jailed) so user-scope marker writes
    # honour `allowed-prefixes.user` and a future contract change
    # cannot let the marker escape the jail without code review
    # noticing. At repo scope the marker is a top-level
    # `.adapt-install-marker.toml` (not under `.agentbundle/`); the
    # per-prefix check is skipped here because the file is CLI-owned
    # metadata, not pack-projected content, and the same root-level
    # placement was the legacy contract.
    marker_prefixes = allowed_prefixes
    if scope == "repo" and marker_relpath == ".adapt-install-marker.toml":
        marker_prefixes = None
    safety.write_jailed(
        root,
        marker_relpath,
        content,
        scope=scope,
        allowed_prefixes=marker_prefixes,
    )


def _append_layout_section(
    root: Path,
    scope: str,
    *,
    pack_name: str,
    pack_layout: dict,
    allowed_prefixes: list[str] | None,
) -> None:
    """Append a pack's declared layout section to an adopter-owned
    ``agentbundle-layout.toml`` at *root* — appending only, never creating the
    file and never replacing a section the adopter wrote.

    The table is named by the manifest's ``[pack.layout.<scope>].section`` and
    carries its ``output_dir``. The section name is declared rather than
    derived from the pack name: ``experience-design`` writes ``[design]``,
    ``desk-research`` writes ``[research]``, and every consuming skill resolves
    its section by prose instruction in its own ``SKILL.md``, so nothing at
    runtime could reconcile a name the pack does not already document.

    **Best-effort maintenance.** This never raises and never fails the install.
    It returns having written one table or nothing, and reports on stderr
    whenever it declines — except for the three states that are the contract
    working, where a message would be noise on the majority of installs. The
    caller's handler is therefore scoped to ``_append_install_marker``, which
    stays fatal because uninstall and ``adapt`` read what it writes.

    The reachable states, **in this order**:

    1.  declaration incomplete — silent
    2.  layout path is a symlink, by ``lstat`` — report
    3.  no layout file at the scope — silent
    4.  ``section`` outside the character class — report
    5.  ``output_dir`` relative at user scope — report
    6.  ``output_dir`` resolves outside the confinement root — report
    7.  file or user-state directory cannot be opened — report
    8.  not decodable as UTF-8 — report
    9.  not parseable as TOML — report
    10. section already present as a table — silent
    11. name present as a scalar or array of tables — report
    12. the write itself fails — report
    13. otherwise — one table appended
    14. any failure not enumerated above — report

    Order carries three decisions. The symlink probe uses ``lstat`` and
    precedes the existence check, because ``Path.exists()`` follows the link
    and a layout file pointing at a moved target would otherwise read as absent
    and go silent. Manifest faults (4-6) precede the file-state checks, so a
    pack whose declaration is wrong is reported even on a re-install where
    state 10 would be silent. And state 7 covers the read side, including
    ``safety.user_state_path`` raising before the file even exists — the wide
    ``except`` at the call site absorbs that today, and narrowing it without
    this row would turn it into a traceback after projection.

    The adopter's bytes are never round-tripped through a parser. The file is
    read as bytes, parsed from a throwaway copy only to decide occupancy, and
    written back as the original bytes plus one table — so comments, key order,
    quoting style and line endings all survive. The file's mode is carried
    across the atomic replace, which would otherwise hand it the temporary
    file's private mode. Only the mode is carried: the replace writes a fresh
    inode, so group ownership, ACLs and extended attributes are not preserved
    and a hard link to the layout file is broken.

    The read and the write are separate syscalls with no lock between them, so
    two installs racing on one layout file can lose the earlier append. The
    window is small and the loss is a missing default rather than damaged
    adopter content, so it is accepted as a residual rather than taking the
    state lock.
    """

    from agentbundle import safety
    from agentbundle.config import _emit_basic_string, _toml_key

    def _report(message: str) -> None:
        print(f"install: {message}", file=sys.stderr)

    # ── 1. Declaration incomplete ⇒ silent ──────────────────────────────────
    # Most packs declare no layout at all, and a pack carrying only one of the
    # two keys has not opted in either. Both are the common case; neither is an
    # error to report.
    scope_table = pack_layout.get(scope) if isinstance(pack_layout, dict) else None
    section = scope_table.get("section") if isinstance(scope_table, dict) else None
    output_dir = scope_table.get("output_dir") if isinstance(scope_table, dict) else None
    if not isinstance(section, str) or not isinstance(output_dir, str):
        return

    try:
        # ── 7 (partial). Locating the file can fail before it is read ───────
        if scope == "user":
            layout_relpath = ".agentbundle/agentbundle-layout.toml"
            # Name the path before preparing the directory, so a failure here
            # reports row 7 with the file named rather than falling through to
            # the catch-all's placeholder. The location is derivable; only the
            # 0o700 creation and its symlink probe can fail.
            layout_path = root / ".agentbundle" / "agentbundle-layout.toml"
            try:
                state_path = safety.user_state_path(home=root)
            except Exception as exc:
                _report(
                    f"cannot prepare the user state directory at "
                    f"{root / '.agentbundle'} ({exc}); leaving {layout_path} "
                    f"untouched (no [{section}] appended)"
                )
                return
            layout_path = state_path.parent / "agentbundle-layout.toml"
        else:
            layout_path = root / "agentbundle-layout.toml"
            layout_relpath = "agentbundle-layout.toml"

        # ── 2. Symlink ⇒ report. `lstat`, before the existence check ────────
        if layout_path.is_symlink():
            _report(
                f"layout file at {layout_path} is a symbolic link; leaving it "
                f"untouched (no [{section}] appended)"
            )
            return

        # ── 3. Absent ⇒ silent. The file is adopter-owned; never create it ──
        if not layout_path.exists():
            return

        # ── 4. Section character class ⇒ report ─────────────────────────────
        # The value becomes a TOML table header and the key every reader
        # trusts. Injection is structurally prevented by `_emit_basic_string`;
        # refusing here is the bell-rings-loud companion, and it also rejects a
        # well-formed name carrying `/` or `.` that no reader could match.
        if not output_dir:
            _report(
                f"pack {pack_name} declares an empty output_dir; leaving "
                f"{layout_path} untouched (no [{section}] appended)"
            )
            return
        if not _PACK_NAME_RE.fullmatch(section):
            _report(
                f"pack {pack_name} declares layout section {section!r}, which "
                f"must match ^[a-z0-9][a-z0-9-]*$; leaving {layout_path} "
                "untouched"
            )
            return

        # ── 5/6. Confine the declared base to the root we write under ───────
        # `output_dir` is catalogue-sourced and reaches a filesystem root for
        # the first time here, so it is confined to the same root the write
        # jail uses for this scope. A relative value is anchored to that
        # root, never to the process working directory — anchoring to the
        # CWD is the defect the resolver side repairs, and it would also
        # refuse every shipped default whenever the CLI runs from another
        # directory.
        confine_root = root.resolve()
        candidate = Path(output_dir).expanduser()
        if not candidate.is_absolute():
            if scope == "user":
                # One profile serves many repositories, so a relative value has
                # no stable base. The resolver refuses exactly this shape;
                # writing it would install a configuration our own reader
                # rejects.
                _report(
                    f"pack {pack_name} declares a relative user-scope "
                    f"output_dir {output_dir!r}; a user-scope value must be "
                    f"absolute. Leaving {layout_path} untouched"
                )
                return
            candidate = confine_root / candidate
        resolved = candidate.resolve()
        if resolved != confine_root and confine_root not in resolved.parents:
            _report(
                f"pack {pack_name} declares output_dir {output_dir!r}, which "
                f"resolves to {resolved} outside {confine_root}; leaving "
                f"{layout_path} untouched"
            )
            return
        # At user scope the root is the adopter's whole home, which is far
        # wider than anything the installer may write. Narrow it to the
        # adapter's declared prefixes by calling the same helper `write_jailed`
        # uses, rather than re-implementing containment here, so the two cannot
        # drift apart.
        #
        # The trailing-slash invariant — the thing that stops `.claude/`
        # admitting `.claudefoo` — is enforced by `write_jailed` itself, not by
        # the helper, which does a bare prefix comparison. A slashless entry is
        # already refused by the adapter contract schema, and the layout
        # write's own `write_jailed` call would refuse one that slipped
        # through, so nothing widens here today. Reordering these two calls
        # would change that, which is why the ownership is written down.
        if scope == "user" and allowed_prefixes is not None:
            if resolved == confine_root:
                _report(
                    f"pack {pack_name} declares the user root itself as "
                    f"output_dir; leaving {layout_path} untouched"
                )
                return
            try:
                # `output_dir` is a base, not a file, so ask the helper where a
                # file written *under* it would land. Handing it the base
                # itself would refuse a legitimate `~/.claude`, whose contents
                # are in-zone even though the directory entry is the zone root.
                probe = f"{resolved.relative_to(confine_root).as_posix()}/.probe"
                safety.assert_projection_jailed(
                    confine_root, [probe], allowed_prefixes,
                    command="layout output_dir",
                )
            except safety.PathJailError as exc:
                _report(
                    f"pack {pack_name} declares user-scope output_dir "
                    f"{output_dir!r}, which is outside the prefixes this "
                    f"install may write ({exc}); leaving {layout_path} "
                    f"untouched"
                )
                return

        # ── 7. Read as bytes ⇒ report on failure ────────────────────────────
        # Bytes, not text: `read_text` folds CRLF and lone CR to LF, so a
        # text-mode read would rewrite every Windows adopter's file.
        try:
            original = layout_path.read_bytes()
        except OSError as exc:
            _report(
                f"cannot read layout file at {layout_path} ({exc}); leaving it "
                f"untouched (no [{section}] appended)"
            )
            return

        # ── 8. Decode ⇒ report. A throwaway copy, only to inspect ───────────
        try:
            text = original.decode("utf-8")
        except UnicodeDecodeError as exc:
            _report(
                f"layout file at {layout_path} is not valid UTF-8 ({exc}); "
                f"leaving it untouched (no [{section}] appended)"
            )
            return

        # ── 9. Parse ⇒ report ───────────────────────────────────────────────
        # Appending to a file we cannot parse risks a duplicate table or a
        # corrupt write, both worse than skipped maintenance.
        try:
            existing = tomllib.loads(text)
        except Exception as exc:
            _report(
                f"existing layout file at {layout_path} is malformed ({exc}); "
                f"leaving it untouched (no [{section}] appended)"
            )
            return

        # ── 10/11. Occupancy ────────────────────────────────────────────────
        if section in existing:
            if isinstance(existing[section], dict):
                # The steady state: every re-install of a configured pack, and
                # every adopter who wrote the section by hand. Never replace
                # it, and do not announce the non-event.
                return
            # A scalar or array of tables holds the name. TOML cannot express
            # `[section]` beside it, so preserving the adopter's value and
            # appending are jointly unsatisfiable — preservation wins.
            _report(
                f"layout file at {layout_path} already uses {section!r} as a "
                f"{type(existing[section]).__name__}; leaving it untouched "
                f"(no [{section}] appended)"
            )
            return

        # ── 12/13. Append the table to the bytes already on disk ────────────
        # Line-ending style is the file's own; a mixed file takes its last
        # terminator, so the result is derivable rather than chosen.
        # Last terminator wins, so a mixed-ending file has a derivable
        # oracle rather than one the implementer picks.
        last_lf = original.rfind(b"\n")
        if last_lf == -1:
            newline = b"\n"
        elif last_lf > 0 and original[last_lf - 1 : last_lf] == b"\r":
            newline = b"\r\n"
        else:
            newline = b"\n"

        separator = b"" if (not original or original.endswith(b"\n")) else newline
        table = (
            f"[{_toml_key(section)}]".encode()
            + newline
            + f"output_dir = {_emit_basic_string(output_dir)}".encode()
            + newline
        )
        content = original + separator + table

        # Mirror `_append_install_marker`'s per-scope jail: at repo scope the
        # layout file is top-level, so the per-prefix check is skipped; at user
        # scope it sits under `.agentbundle/` and the adapter's
        # `allowed-prefixes.user` list applies.
        layout_prefixes = allowed_prefixes
        if scope == "repo" and layout_relpath == "agentbundle-layout.toml":
            layout_prefixes = None

        # Carry the adopter's mode across the atomic replace. Without this the
        # target inherits the temp file's 0600 and a group-readable layout file
        # silently becomes owner-only — invisible to a byte comparison.
        try:
            existing_mode = stat.S_IMODE(layout_path.stat().st_mode)
        except OSError:
            existing_mode = None

        try:
            safety.write_jailed(
                root,
                layout_relpath,
                content,
                mode=existing_mode,
                scope=scope,
                allowed_prefixes=layout_prefixes,
            )
        except (OSError, safety.PathJailError) as exc:
            _report(
                f"cannot write layout file at {layout_path} ({exc}); no "
                f"[{section}] appended"
            )
            return

    # ── 14. Anything not enumerated above ⇒ report ──────────────────────────
    # The never-raise property rests on this, not on the enumeration being
    # exhaustive. `Path.expanduser()` raises `RuntimeError` with no resolvable
    # home — real in corporate sandboxes and containers — and `write_jailed`
    # can raise `TypeError`. Either would escape as a traceback after the
    # projection and the marker are already written.
    except Exception as exc:  # noqa: BLE001 - deliberate catch-all; see above
        _report(
            f"layout maintenance failed for pack {pack_name} at {scope} scope "
            f"({type(exc).__name__}: {exc}); no [{section}] appended to "
            f"{locals().get('layout_path', 'the layout file')}; install is "
            "unaffected"
        )
        return


def _chain_adapt(repo_root: Path) -> int:
    """Run `agentbundle.commands.adapt.run` in-process with
    `--values-from <repo>/.adapt-discovery.toml`.

    Two failure modes:
      (i) missing `<repo>/.adapt-discovery.toml` → adapt step is
          skipped, emits one stderr line; install exits 0.
      (ii) malformed discovery → adapt returns non-zero; the install
          caller propagates non-zero. The marker file is still on disk
          because step 11 wrote it before this step.
    """
    import argparse as _argparse

    from agentbundle.commands import adapt as _adapt

    discovery_path = repo_root / ".adapt-discovery.toml"
    if not discovery_path.exists():
        print(
            "adapt: no .adapt-discovery.toml at repo root; markers left unresolved",
            file=sys.stderr,
        )
        return 0

    ns = _argparse.Namespace(
        root=str(repo_root),
        values_from=str(discovery_path),
        ci=False,
    )
    return _adapt.run(ns)


def _emit_recommends_warning(
    rec_name: str,
    *,
    recommending_scope: str,
    catalogue_dir: Path,
    repo_state,
    user_state,
) -> None:
    """Print the spec-shaped warning for a single `recommends` entry.

    Three cases the spec text distinguishes (all to stderr):
      * Found at a compatible scope → `(found at <observed-scope> scope)`.
      * Not installed anywhere, installable at recommending scope →
        `(not installed)`.
      * Disjoint scopes (recommending scope ∉ recommended's allowed-scopes)
        → ``which is <only>-only; install it in your active project`` /
        ``which is <only>-only; install it at user scope``.

    The dual-scope case (recommended permits both scopes) reduces to one
    of the first two — disjoint can only fire when the recommended
    pack's ``allowed-scopes`` is single-valued.
    """
    import re

    # Pack names follow the catalogue's `^[a-z0-9][a-z0-9-]*$` shape
    # (the pack-layout contract). The contents of `recommends` are not currently
    # schema-validated, so a malicious pack could declare
    # ``recommends = ["../../../etc/passwd"]`` and probe the adopter's
    # filesystem via the lookup below. Refuse anything outside the
    # name-shape to keep the catalogue path-jail honest.
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", rec_name):
        print(
            f"install: warning: ignoring malformed recommends entry "
            f"{rec_name!r} (not a legal pack name)",
            file=sys.stderr,
        )
        return

    rec_repo_installed = repo_state.has_pack(rec_name) if repo_state else False
    rec_user_installed = user_state.has_pack(rec_name) if user_state else False

    # Look up the recommended pack's allowed-scopes from the catalogue.
    # We only need this for the disjoint branch; cache the lookup result.
    rec_pack_toml = catalogue_dir / "packs" / rec_name / "pack.toml"
    if not rec_pack_toml.exists():
        rec_pack_toml = catalogue_dir / rec_name / "pack.toml"
    rec_allowed: list[str] = ["repo"]  # legacy default
    if rec_pack_toml.exists():
        try:
            rec_data = tomllib.loads(rec_pack_toml.read_text(encoding="utf-8"))
        except Exception:
            rec_data = {}
        rec_install = rec_data.get("pack", {}).get("install")
        if isinstance(rec_install, dict):
            raw = rec_install.get("allowed-scopes")
            if isinstance(raw, list) and raw:
                rec_allowed = [s for s in raw if isinstance(s, str)]
            else:
                default = rec_install.get("default-scope")
                if isinstance(default, str):
                    rec_allowed = [default]

    # Case 1: installed at any compatible scope.
    if rec_repo_installed and "repo" in rec_allowed:
        print(
            f"note: recommends {rec_name!r} (found at repo scope)",
            file=sys.stderr,
        )
        return
    if rec_user_installed and "user" in rec_allowed:
        print(
            f"note: recommends {rec_name!r} (found at user scope)",
            file=sys.stderr,
        )
        return

    # Case 3: disjoint allowed-scopes. Reachable only when the
    # recommended pack's allowed-scopes is single-valued and excludes
    # the recommending scope (a pack permitting both scopes can never
    # be disjoint from any recommender).
    if recommending_scope not in rec_allowed:
        if rec_allowed == ["repo"]:
            print(
                f"note: recommends {rec_name!r}, which is repo-only; "
                "install it in your active project",
                file=sys.stderr,
            )
            return
        if rec_allowed == ["user"]:
            print(
                f"note: recommends {rec_name!r}, which is user-only; "
                "install it at user scope",
                file=sys.stderr,
            )
            return

    # Case 2: missing but installable at the recommending scope.
    print(
        f"note: recommends {rec_name!r} (not installed)",
        file=sys.stderr,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


# Deprecated adapter aliases → their canonical adapter, for *behavior* only.
# `kiro` is a deprecated alias for `kiro-ide`: same projection
# (`.md` agents, hook-wiring dropped). This mirrors the build registry's
# `_kiro_alias_project`. The adopter's *chosen* name is still recorded in
# `state.adapter` and printed in the install summary — only projection,
# the hook-wiring merge gate, and the dropped-primitives enumeration
# canonicalize through here.
_INSTALL_ADAPTER_ALIASES = {"kiro": "kiro-ide"}


def _canonical_install_adapter(adapter: str) -> str:
    """Resolve a deprecated adapter alias to its canonical adapter for
    behavioral dispatch. Identity for every non-alias adapter."""
    return _INSTALL_ADAPTER_ALIASES.get(adapter, adapter)


def _render_for_user_scope(
    pack_dir: Path,
    *,
    adapter: str | None = None,
    allowed_adapters: list[str] | None = None,
    contract_version: str | None = None,
    state_adapter: str | None = None,
    command_name: str = "install",
    user_config: UserConfig | None = None,
    preferred_adapter: str | None = None,
) -> dict[str, bytes]:
    """Project a pack via the Claude Code / Kiro / Codex adapter
    (depending on adapter resolution), for user-scope install.

    The state-file-per-scope and adapter-level-scope-root rules mean
    user-scope installs land per-adapter outputs (paths under
    ``.claude/...``, ``.kiro/...``, or ``.agents/skills/...``) rather
    than the dist-tree shape ``render.render_pack`` produces. Calling
    the adapter's ``project`` function once into a tempdir gives us the
    per-primitive layout each IDE reads at ``~/``; we collect the
    result as a relpath→bytes mapping for the install walker.

    The five kwargs flow into ``_resolve_target_adapter``'s six-step
    (0–5) lookup with ``scope="user"``. They
    default to ``None`` / ``"install"`` for backward shape with
    legacy positional callers (tests), but every production call
    site threads explicit values.

    Other adapters' projections (apm.yml, plugin manifests, etc.) are
    intentionally out of scope at user-scope install — they're
    dist-time build artifacts that the adopter's `~` should never
    carry.

    Note: for v0.3 packs declaring ``user-scope-hooks = true``, the
    install handler applies a v0.3 post-projection rewrite via
    ``_rewrite_user_scope_hook_paths`` to swap legacy hook-body
    targets (``tools/hooks/``) for the user-scope shape
    (``.claude/hooks/<pack>/`` or ``.kiro/hooks/<pack>/``) and drop
    the v0.2 wiring-target file (``.claude/settings.local.json``)
    from the projection map. The wiring TOMLs themselves are then
    consumed by ``_merge_user_scope_hook_wiring`` post-write.
    """
    import tempfile

    from agentbundle.build.adapters import (
        antigravity,
        claude_code,
        codex,
        copilot,
        cursor,
        gemini,
        kiro_cli,
        kiro_ide,
    )
    from agentbundle.build.main import _load_bundled_toml
    from agentbundle.render import _collect_tree

    contract = _load_bundled_toml("adapter.toml")
    target_adapter = _resolve_target_adapter(
        pack_dir,
        scope="user",
        adapter=adapter,
        allowed_adapters=allowed_adapters,
        contract_version=contract_version,
        state_adapter=state_adapter,
        user_config=user_config,
        command_name=command_name,
        preferred_adapter=preferred_adapter,
    )
    with tempfile.TemporaryDirectory() as raw:
        out = Path(raw)
        if _canonical_install_adapter(target_adapter) == "kiro-ide":
            # `kiro` is a deprecated alias for `kiro-ide`:
            # it projects `.md` agents, identical to `kiro-ide`. Route it
            # through `kiro_ide.project` so the alias and the registry
            # (`ADAPTERS["kiro"]` → `_kiro_alias_project`) stay in lockstep;
            # the legacy `kiro.project` emits `.json` agents (the kiro-cli
            # shape) and must not be reached for the alias.
            kiro_ide.project(pack_dir, contract, out)
        elif target_adapter == "kiro-cli":
            kiro_cli.project(pack_dir, contract, out)
        elif target_adapter == "codex":
            codex.project(pack_dir, contract, out)
        elif target_adapter == "claude-code":
            claude_code.project(pack_dir, contract, out)
        elif target_adapter == "copilot":
            # The copilot build adapter is scope-agnostic and emits
            # repo-relpaths (`.github/…`); the install handler rewrites
            # them to the user-scope home (`.copilot/…`) via
            # `_rewrite_copilot_user_scope_paths` before the path-jail
            # (copilot-full-parity).
            copilot.project(pack_dir, contract, out)
        elif target_adapter == "cursor":
            # Cursor's `.cursor/` prefix is identical at both scopes (the
            # claude-code/codex pattern), so — unlike copilot — there is no
            # post-render prefix rewrite; the generic user-root rooting lands
            # the scope-agnostic `.cursor/…` relpaths under `~`.
            cursor.project(pack_dir, contract, out)
        elif target_adapter == "gemini":
            # Gemini's `.gemini/` prefix is identical at both scopes (the
            # cursor pattern), so there is no post-render prefix rewrite; the
            # generic user-root rooting lands the scope-agnostic `.gemini/…`
            # relpaths under `~` (gemini-full-parity).
            gemini.project(pack_dir, contract, out)
        elif target_adapter == "antigravity":
            # The build adapter emits repo-relpaths; Antigravity reads
            # user-scope agents from `~/.gemini/config/agents/`, so agents
            # move there here. Install, upgrade and diff all render through
            # this function, so each sees the user-scope paths.
            antigravity.project(pack_dir, contract, out)
            return _rewrite_antigravity_user_scope_paths(_collect_tree(out))
        else:
            # Defence-in-depth: every user-scope-capable adapter
            # should have an explicit branch above. A future contract
            # bump that ships a new adapter must extend this dispatch;
            # falling through to claude-code masked the gap.
            raise _AdapterResolutionRefused(
                f"{command_name}: no user-scope projection wired for "
                f"adapter {target_adapter!r}"
            )
        return _collect_tree(out)


def _render_for_repo_scope(
    pack_dir: Path,
    *,
    adapter: str | None = None,
    allowed_adapters: list[str] | None = None,
    contract_version: str | None = None,
    state_adapter: str | None = None,
    command_name: str = "install",
    user_config: UserConfig | None = None,
    preferred_adapter: str | None = None,
) -> tuple[str, dict[str, bytes]]:
    """Project a pack via the resolved adapter (six-step lookup at
    ``scope="repo"``), for repo-scope install at
    ``--scope repo`` without ``--emit-install-routes``.

    Mirrors :func:`_render_for_user_scope` but at the repo-scope root:
    the projection lands under ``<repo>/<adapter-prefix>/...`` instead
    of ``~/<adapter-prefix>/...``. Returns a ``(target_adapter,
    projection)`` tuple so the install handler can record
    ``state.adapter`` and thread the matching ``allowed-prefixes.repo``
    into the path-jail.

    The build pipeline's ``self-host.toml`` recipe is the in-tree
    mechanism that already
    produces per-IDE direct writes; this helper is the generalisation
    of that mechanism to the adopter-side install path.
    """
    import tempfile

    from agentbundle.build.adapters import (
        antigravity,
        claude_code,
        codex,
        copilot,
        cursor,
        gemini,
        kiro_cli,
        kiro_ide,
    )
    from agentbundle.build.main import _load_bundled_toml
    from agentbundle.render import _collect_tree

    contract = _load_bundled_toml("adapter.toml")
    target_adapter = _resolve_target_adapter(
        pack_dir,
        scope="repo",
        adapter=adapter,
        allowed_adapters=allowed_adapters,
        contract_version=contract_version,
        state_adapter=state_adapter,
        command_name=command_name,
        user_config=user_config,
        preferred_adapter=preferred_adapter,
    )
    with tempfile.TemporaryDirectory() as raw:
        out = Path(raw)
        if _canonical_install_adapter(target_adapter) == "kiro-ide":
            # `kiro` is a deprecated alias for `kiro-ide`:
            # it projects `.md` agents, identical to `kiro-ide`. Route it
            # through `kiro_ide.project` so the alias and the registry
            # (`ADAPTERS["kiro"]` → `_kiro_alias_project`) stay in lockstep;
            # the legacy `kiro.project` emits `.json` agents (the kiro-cli
            # shape) and must not be reached for the alias.
            kiro_ide.project(pack_dir, contract, out)
        elif target_adapter == "kiro-cli":
            kiro_cli.project(pack_dir, contract, out)
        elif target_adapter == "codex":
            codex.project(pack_dir, contract, out)
        elif target_adapter == "claude-code":
            claude_code.project(pack_dir, contract, out)
        elif target_adapter == "copilot":
            copilot.project(pack_dir, contract, out)
        elif target_adapter == "cursor":
            cursor.project(pack_dir, contract, out)
        elif target_adapter == "gemini":
            gemini.project(pack_dir, contract, out)
        elif target_adapter == "antigravity":
            antigravity.project(pack_dir, contract, out)
        else:
            raise _AdapterResolutionRefused(
                f"{command_name}: no repo-scope projection wired for "
                f"adapter {target_adapter!r}"
            )
        return target_adapter, _collect_tree(out)


def _refresh_merge_target_shas(
    *,
    pack_state,
    owned_rows: list[dict[str, str]],
    root: Path,
) -> None:
    """Refresh state.files SHA for every merge target the wiring touched.

    The merge phase (user_merge_json / merge_into_agent_json) mutates
    the target file after the projection-write loop recorded its
    pre-merge SHA. Without this refresh, uninstall's Tier-1 check
    (recorded SHA == on-disk SHA) would misclassify the file as
    adopter-edited and refuse to remove it. Claude Code rows omit
    ``target-file`` (the adapter-shared ``~/.claude/settings.json``
    isn't tracked in state.files); Kiro rows carry it explicitly.

    Shared between install and upgrade so the fix is single-sourced.
    """
    from agentbundle import safety

    for row in owned_rows:
        target_file_rel = row.get("target-file")
        if not target_file_rel:
            continue
        target_path = root / target_file_rel.lstrip("/")
        if not target_path.exists():
            continue
        if target_file_rel in pack_state.files:
            pack_state.files[target_file_rel]["sha"] = (
                safety.sha256_file(target_path)
            )


def _adapter_supports_user_scope_hook_wiring(adapter_name: str) -> bool:
    """Return True iff the adapter declares a hook-wiring projection
    mode that works at user scope.

    Three shapes count:
      - Claude Code: ``mode.user = "user-merge-json"``.
      - Kiro: ``mode = "merge-into-agent-json"`` (single mode, no
        scope qualifier — the agent-file target is scope-conditional
        via `<scope-root>` resolution).
      - Copilot: ``mode = "copilot-hooks-json"`` in the **array-form**
        ``[[adapter.copilot.projection]]`` table. Copilot's hooks are
        a *file-based* model
        (one self-contained JSON per wiring file in a directory), not a
        merge into a shared settings/agent file — so they work at user
        scope via the build projection + the install handler's prefix
        rewrite (`_rewrite_copilot_user_scope_paths`), with no
        merge step. `_merge_user_scope_hook_wiring` returns no rows for
        copilot accordingly.

    Anything else (``dropped``, ``degraded-info-log``, absent
    projection) is refused.
    """

    from agentbundle.build.main import _load_bundled_toml

    contract = _load_bundled_toml("adapter.toml")
    adapter_block = contract.get("adapter", {}).get(adapter_name, {})
    projections = adapter_block.get("projections", {}) if isinstance(adapter_block, dict) else {}
    hook_wiring = projections.get("hook-wiring") if isinstance(projections, dict) else None
    if isinstance(hook_wiring, dict):
        mode = hook_wiring.get("mode")
        if isinstance(mode, dict):
            # Claude-Code-shape scope-map: only `user-merge-json` is the
            # documented user-scope mode. `merge-into-agent-json` would
            # be a contract misconfiguration (it targets per-agent files,
            # not a settings file) — refuse it under the scope-map branch.
            return mode.get("user") == "user-merge-json"
        # Bare-string mode: only `merge-into-agent-json` (Kiro shape)
        # implies user-scope support. `merge-json` (the v0.2 repo-only
        # form) does not.
        return mode == "merge-into-agent-json"
    # Array-form projection table (copilot): a hook-wiring entry with the
    # file-based `copilot-hooks-json` mode is user-scope-capable.
    array_form = adapter_block.get("projection", []) if isinstance(adapter_block, dict) else []
    for entry in array_form:
        if (
            isinstance(entry, dict)
            and entry.get("primitive") == "hook-wiring"
            and entry.get("mode") == "copilot-hooks-json"
        ):
            return True
    return False


class _AdapterResolutionRefused(Exception):
    """Raised by :func:`_resolve_target_adapter` for any of the pinned
    refusal paths (publisher-vs-installer drift, ``--adapter`` not in
    pack's set, ``--adapter`` not user-scope-capable at user scope,
    ``--adapter`` not shipped at repo scope). Carries the exact
    stderr text — the install handler prints ``str(exc)`` and returns
    non-zero.
    """


def _user_scope_adapter_probes() -> dict[str, Callable[[Path], bool]]:
    """Per-adapter CLI-home presence probe. Explicit table (not a
    single `Path.home() / f".{ide}"` interpolation) because codex is
    an OR-probe: either `~/.codex/` exists (Codex CLI installed) or
    `~/.agents/skills/` exists (the codex skills root, populated by
    a prior install). The function is module-private (leading
    underscore) — callers use the helpers below.
    """
    return {
        "claude-code": lambda home: (home / ".claude").exists(),
        "kiro": lambda home: (home / ".kiro").exists(),
        "kiro-ide": lambda home: (home / ".kiro").exists(),
        "kiro-cli": lambda home: (home / ".kiro").exists(),
        "codex": lambda home: (
            (home / ".codex").exists()
            or (home / ".agents" / "skills").exists()
        ),
    }


def _resolve_target_adapter(
    pack_dir: Path,
    *,
    scope: str,
    adapter: str | None = None,
    allowed_adapters: list[str] | None = None,
    contract_version: str | None = None,
    state_adapter: str | None = None,
    command_name: str = "install",
    user_config: UserConfig | None = None,
    preferred_adapter: str | None = None,
) -> str:
    """Resolve the adapter that an install/upgrade targets at *scope*
    (substrate; the same lookup resolves at repo scope).

    The six-step (0–5) lookup, with scope-branched points at 0, 1, 4,
    and 5:

      0. **Publisher-vs-installer drift refusal** — if
         ``allowed_adapters`` is declared, intersect with the bundled
         contract's shipped-adapter set; refuse on any miss with the
         pinned message. Runs first so neither ``--adapter`` (step 1)
         nor state-hint (step 2) can leak a no-longer-shipped value
         through. Refusal text is scope-uniform modulo the
         ``<verb>`` prefix; the user-scope-capability subcheck is
         **skipped at repo scope** (Copilot is admissible at repo
         scope but not at user scope).

      1. **``--adapter`` override** — validates against
         ``allowed_adapters`` (when declared) or, at user scope,
         against the contract's user-scope-capable set; at repo
         scope, against the contract's shipped-adapter set (Copilot
         admissible).

      2. **State-hint short-circuit** — return
         ``state_adapter`` when admissible; the install was already
         pinned. Scope-uniform.

      3. **Contract-version gate** — uses
         ``contract_supports_hook_wiring(contract_version)``;
         scope-uniform.

      4. **Per-scope branch**: at user scope, walk the per-adapter
         probe table and return the first match; at repo scope,
         **skip the probe** (symmetric probing was rejected) and
         return ``DEFAULT_ADAPTER``
         if in ``allowed_adapters``, else ``allowed_adapters[0]``.

      5. **Legacy heuristic** — preserved for ``< 0.7`` packs that
         omit ``allowed-adapters``. Always returns ``DEFAULT_ADAPTER``
         so downstream catalogues that monkey-patch the constant
         rebrand uniformly across every resolver branch.

    The function raises :class:`_AdapterResolutionRefused` for any of
    the pinned refusal paths; the caller prints the exception text and
    exits non-zero.

    Known limitation: two packs claiming the same Kiro agent name
    (each ships ``.apm/agents/<name>.md``) will both write to the
    same projected ``.kiro/agents/<name>.json`` and the second install
    will silently overwrite the first's wiring. A follow-on RFC for
    shared-agent ownership will need to address this; this spec
    preserves the behaviour unchanged.
    """
    from agentbundle.build.main import _load_bundled_toml
    from agentbundle.scope import (
        DEFAULT_ADAPTER,
        configured_adapter,
        contract_supports_hook_wiring,
        contract_version_at_least,
        shipped_adapters_from_contract,
        user_scope_capable_adapters_from_contract,
    )

    pack_name = pack_dir.name
    shipped = shipped_adapters_from_contract()
    user_capable = user_scope_capable_adapters_from_contract()

    # Step 0: publisher-vs-installer drift refusal — scope-uniform
    # except the user-scope-capability subcheck is skipped at repo
    # scope (Copilot is admissible there).
    if allowed_adapters is not None:
        for declared in allowed_adapters:
            if declared not in shipped:
                from agentbundle.version import CLI_VERSION as cli_version
                contract = _load_bundled_toml("adapter.toml")
                cv = contract.get("contract", {}).get("version", "?")
                raise _AdapterResolutionRefused(
                    f"{command_name}: pack {pack_name!r} declares "
                    f"allowed-adapter {declared!r} which is not admitted by "
                    f"adapter contract v{cv} shipped with agentbundle "
                    f"{cli_version}"
                )
        if scope == "user":
            # User-scope-capability subcheck — fires only at user
            # scope. Copilot is admissible at repo scope
            # without declaring `[scope].user`, so this subcheck
            # must not fire there.
            for declared in allowed_adapters:
                if declared not in user_capable:
                    contract = _load_bundled_toml("adapter.toml")
                    cv = contract.get("contract", {}).get("version", "?")
                    raise _AdapterResolutionRefused(
                        f"{command_name}: pack {pack_name!r} declares "
                        f"allowed-adapter {declared!r} which does not "
                        f"declare a user-scope root in the v{cv} adapter "
                        f"contract"
                    )

    # Step 1: --adapter override.
    if adapter is not None:
        if allowed_adapters is not None:
            if adapter not in allowed_adapters:
                raise _AdapterResolutionRefused(
                    f"{command_name}: --adapter {adapter} not in pack's "
                    f"allowed-adapters set"
                )
        else:
            if scope == "user":
                if adapter not in user_capable:
                    contract = _load_bundled_toml("adapter.toml")
                    cv = contract.get("contract", {}).get("version", "?")
                    raise _AdapterResolutionRefused(
                        f"{command_name}: --adapter {adapter} not admitted "
                        f"as a user-scope-capable adapter under contract v{cv}"
                    )
            else:
                # Repo scope: any shipped adapter is admissible.
                if adapter not in shipped:
                    contract = _load_bundled_toml("adapter.toml")
                    cv = contract.get("contract", {}).get("version", "?")
                    raise _AdapterResolutionRefused(
                        f"{command_name}: --adapter {adapter} not admitted "
                        f"as a shipped adapter under contract v{cv}"
                    )
        return adapter

    # Step 2: state-hint short-circuit — scope-uniform.
    if state_adapter is not None:
        if allowed_adapters is not None:
            if state_adapter in allowed_adapters:
                return state_adapter
        else:
            admissible = user_capable if scope == "user" else shipped
            if state_adapter in admissible:
                return state_adapter
        # state_adapter is not admissible — fall through to step 3+
        # and the existing upgrade.py cross-adapter refusal will fire
        # if the new resolution differs.

    # Step 2.5: user-config pre-flight. Runs only when state_adapter
    # is None — upgrades
    # preserve whatever adapter the existing install used; user-config
    # only affects fresh installs. When a user actively configured a
    # known adapter, either return it (when admissible at scope and
    # in pack allowed_adapters) or raise with a diagnostic. When
    # nothing is configured, this block is a no-op and Steps 3+ run
    # as today — preserving the probe-by-default behavior for users
    # who never ran `agentbundle config set`.
    candidate = (
        configured_adapter(user_config) if state_adapter is None else None
    )
    if candidate is not None:
        admissible_at_scope = user_capable if scope == "user" else shipped
        if candidate not in admissible_at_scope:
            raise _AdapterResolutionRefused(
                f"{command_name}: configured adapter {candidate!r} is "
                f"not supported at {scope} scope. Adapters supported "
                f"at {scope} scope: {sorted(admissible_at_scope)}. To "
                f"proceed: invoke the command at a different scope "
                f"(e.g. --scope repo) where {candidate!r} is "
                f"supported, or pass --adapter <name> for a per-install "
                f"override, or run `agentbundle config set adapter "
                f"<name>` to change the default, or `agentbundle "
                f"config unset adapter` to clear it."
            )
        if allowed_adapters is not None and candidate not in allowed_adapters:
            raise _AdapterResolutionRefused(
                f"{command_name}: pack {pack_name} is not supported "
                f"with your configured adapter {candidate!r}. The pack "
                f"supports: {sorted(allowed_adapters)}. To proceed: "
                f"pass --adapter <name> for a per-install override, or "
                f"run `agentbundle config set adapter <name>` to change "
                f"the default, or `agentbundle config unset adapter` to "
                f"clear it."
            )
        return candidate

    # Step 2.75: org preferred-adapter hint from packaged
    # _data/install-defaults.toml.  Fires only when state_adapter is None
    # (same gate as step 2.5) so upgrade correctness is preserved — state-hint
    # (step 2) and user-config (step 2.5) already returned above when set.
    # The value was validated against the shipped adapter contract by
    # read_packaged_preferred_adapter(); here we validate against the
    # pack's allowed_adapters and the scope-appropriate admissible set.
    if state_adapter is None and preferred_adapter is not None:
        admissible_at_scope = user_capable if scope == "user" else shipped
        if preferred_adapter not in admissible_at_scope:
            raise _AdapterResolutionRefused(
                f"{command_name}: org preferred_adapter {preferred_adapter!r} is "
                f"not supported at {scope} scope. Adapters supported at "
                f"{scope} scope: {sorted(admissible_at_scope)}. To override: "
                f"pass --adapter <name> or run `agentbundle config set adapter "
                f"<name>`."
            )
        if allowed_adapters is not None and preferred_adapter not in allowed_adapters:
            raise _AdapterResolutionRefused(
                f"{command_name}: org preferred_adapter {preferred_adapter!r} "
                f"is not in pack {pack_name!r}'s allowed-adapters "
                f"{sorted(allowed_adapters)}."
            )
        return preferred_adapter

    # Step 3 + Step 4: contract-version gate + per-scope branch.
    if (
        allowed_adapters is not None
        and contract_supports_hook_wiring(contract_version)
    ):
        if scope == "user":
            # Step 4 (user-scope): per-adapter probe table; first
            # match wins.
            probes = _user_scope_adapter_probes()
            home = Path.home()
            for declared in allowed_adapters:
                probe = probes.get(declared)
                if probe is not None and probe(home):
                    return declared
        # Step 4 (repo-scope): no probe. Symmetric probing was
        # rejected as load-bearing asymmetry —
        # probing `<repo>/.<ide>/` would silently override an explicit
        # `--adapter` (the probe runs only when `--adapter` is omitted,
        # but the same rule reads cleaner stated uniformly).
        if DEFAULT_ADAPTER in allowed_adapters:
            return DEFAULT_ADAPTER
        return allowed_adapters[0]

    # Step 4b (repo-scope v0.7+ pack with no `allowed-adapters`):
    # Step 5 — "legacy heuristic fires only for `< v0.7` packs
    # at repo scope" — means a v0.7+ pack with no `allowed-adapters`
    # at repo scope must NOT fall through to step 5; return the
    # configured default instead. The repo-only-pack v0.2 → v0.7
    # bump is load-bearing precisely for
    # this branch. The version gate is numeric (`contract_version_at_least`)
    # — the prior lexical `>= "0.7"` string compare mis-ordered two-digit
    # minors (`"0.11" < "0.7"` lexically), which the inline comment flagged
    # would break "once major or two-digit minor bumps land." It was latent
    # (Step 4b and the Step-5 fallback both return DEFAULT_ADAPTER), but the
    # v0.11 cursor bump made it live two-digit territory, so it moves to the
    # numeric helper now (cursor-full-parity ride-along).
    if scope == "repo" and contract_version_at_least(contract_version, "0.7"):
        return DEFAULT_ADAPTER

    # Step 5: legacy heuristic — preserved for `< v0.7` packs that
    # omit `allowed-adapters`. Always returns ``DEFAULT_ADAPTER`` so
    # downstream catalogues that monkey-patch the constant rebrand
    # uniformly across every resolver branch. The pre-fix agents-
    # presence ``"kiro"`` hint was a guess about pack-author intent;
    # an explicit downstream ``DEFAULT_ADAPTER`` is authoritative.
    return DEFAULT_ADAPTER


def _rewrite_user_scope_hook_paths(
    projection: dict[str, bytes],
    pack_name: str,
    target_adapter: str,
) -> dict[str, bytes]:
    """Rewrite legacy hook-body paths in *projection* to v0.3 user-
    scope targets for hook-body at user scope, and drop the
    v0.2 wiring-target file (the v0.3 merge engine writes through the
    user-merge-json / merge-into-agent-json path instead).

    Claude Code target: ``.claude/hooks/<pack>/<name>.{sh,py}``.
    Kiro target: ``.kiro/hooks/<pack>/<name>.{sh,py}``.

    For Kiro user-scope installs, the build pipeline's Kiro adapter
    has already merged hook-wiring into the dist's
    ``.kiro/agents/<name>.json``. The install-time merge runs again
    against the user's actual home — to keep ownership of the writes
    single-sourced (and avoid a fragile double-merge), we strip the
    ``hooks`` key from any agent JSON in the user-scope projection
    here; install copies the body-only JSON, and
    ``_merge_user_scope_hook_wiring`` re-adds the hook entries with
    the same id-shape, producing a single set of writes.

    Copilot is an explicit no-op here: its hooks are file-based and the
    `.github/…`→`.copilot/…` rewrite is owned by
    ``_rewrite_copilot_user_scope_paths`` (copilot-full-parity).
    Returning early keeps copilot's no-op intentional rather than relying on
    its `.github/hooks/` paths happening to miss the `tools/hooks/` branch
    below.
    """
    import json

    if target_adapter == "copilot":
        return projection

    hook_subdir = ".claude/hooks" if target_adapter == "claude-code" else ".kiro/hooks"
    drop_keys = {".claude/settings.local.json"}
    hook_body_suffixes = (".sh", ".py")
    rewritten: dict[str, bytes] = {}
    for relpath, content in projection.items():
        if relpath in drop_keys:
            # The v0.2 wiring target — v0.3 merges directly into
            # `~/.claude/settings.json` via user_merge_json instead.
            continue
        if (
            relpath.startswith("tools/hooks/")
            and Path(relpath).suffix in hook_body_suffixes
        ):
            basename = Path(relpath).name
            rewritten[f"{hook_subdir}/{pack_name}/{basename}"] = content
        elif (
            target_adapter == "kiro-cli"
            and relpath.startswith(".kiro/agents/")
            and relpath.endswith(".json")
        ):
            # `kiro-cli` is the adapter that emits agent JSON with a build-
            # merged `hooks` key (the `kiro` alias routes to kiro-ide and
            # emits `.md`, so there is no JSON to strip).
            # Strip the `hooks` key — the install-time merge step
            # re-adds it. Single-writer discipline; double-merge
            # would be idempotent today but fragile under any
            # future timestamp/version field on entries.
            try:
                data = json.loads(content.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                rewritten[relpath] = content
                continue
            if isinstance(data, dict) and "hooks" in data:
                data.pop("hooks")
            rewritten[relpath] = (
                json.dumps(data, indent=2, sort_keys=False) + "\n"
            ).encode("utf-8")
        else:
            rewritten[relpath] = content
    return rewritten


def _rewrite_copilot_user_scope_paths(
    projection: dict[str, bytes],
) -> dict[str, bytes]:
    """Rewrite copilot's repo-relpath projection to the user-scope home.

    The copilot build adapter is scope-agnostic and emits ``.github/…``
    relpaths at every scope (copilot-full-parity). At user scope
    Copilot discovers content from ``~/.copilot/…`` instead, so the install
    handler swaps the prefix for **all** copilot primitives — skill, agent,
    hook-wiring, hook-body — before the path-jail check.

    Unlike claude-code (whose skills share ``.claude/`` at both scopes, so
    only its hooks diverge via ``_rewrite_user_scope_hook_paths``), copilot's
    agent/hook prefix changes, so this rewrite is **not** hook-gated.

    The **skill** primitive no longer routes through here —
    it projects to the scope-agnostic shared `.agents/skills/` home (→
    `~/.agents/skills/` at user scope, no rewrite), shared with the rest of the
    cohort. Only agents + hooks swap to `~/.copilot/`.
    """
    prefix_map = {
        ".github/agents/": ".copilot/agents/",
        ".github/hooks/": ".copilot/hooks/",
    }
    rewritten: dict[str, bytes] = {}
    for relpath, content in projection.items():
        for repo_prefix, user_prefix in prefix_map.items():
            if relpath.startswith(repo_prefix):
                relpath = user_prefix + relpath[len(repo_prefix) :]
                break
        rewritten[relpath] = content
    return rewritten


def _rewrite_antigravity_user_scope_paths(
    projection: dict[str, bytes],
) -> dict[str, bytes]:
    """Move antigravity agents from `.agents/agents/` to `.gemini/config/agents/`.

    Antigravity reads repo-scope agents from `.agents/agents/` and user-scope
    agents from `~/.gemini/config/agents/`. Skills stay in the
    shared `.agents/skills/` home at both scopes.
    """
    repo_prefix, user_prefix = ".agents/agents/", ".gemini/config/agents/"
    rewritten: dict[str, bytes] = {}
    for relpath, content in projection.items():
        if relpath.startswith(repo_prefix):
            relpath = user_prefix + relpath[len(repo_prefix) :]
        rewritten[relpath] = content
    return rewritten


def _merge_user_scope_hook_wiring(
    pack_dir: Path,
    pack_name: str,
    target_adapter: str,
    install_root: Path,
    force_merge: bool,
) -> list[dict[str, str]]:
    """Parse the pack's ``.apm/hook-wiring/*.toml`` and dispatch to the
    appropriate v0.3 merger.

    Returns the list of ``{"event", "id", "target-file"?}`` rows the
    install handler stores on ``PackState.hook_wiring_owned``. The
    ``target-file`` field is omitted for Claude Code rows (the
    adapter's user-scope default target — ``~/.claude/settings.json``
    — is the implicit target on read)
    and explicit for ``kiro-cli`` rows. The deprecated ``kiro`` alias and
    ``kiro-ide`` drop hook-wiring and return no rows.
    """

    wiring_dir = pack_dir / ".apm" / "hook-wiring"
    if not wiring_dir.exists():
        return []
    wiring_tomls: dict[str, dict] = {}
    for entry in sorted(wiring_dir.iterdir()):
        if entry.is_file() and entry.suffix == ".toml":
            wiring_tomls[entry.stem] = tomllib.loads(entry.read_text(encoding="utf-8"))
    if not wiring_tomls:
        return []

    if target_adapter == "copilot":
        # Copilot's hooks are file-based (copilot-full-parity): each
        # wiring `.toml` is already projected to a self-contained
        # `~/.copilot/hooks/<name>.json` by the build adapter + the user-scope
        # prefix rewrite. There is no shared settings/agent file to merge into,
        # so there are no merge-owned rows to record here — the files are
        # tracked as ordinary projection writes (state.files), like skills.
        return []

    if target_adapter == "claude-code":
        from agentbundle.build.projections.user_merge_json import project as _project

        target = install_root / ".claude" / "settings.json"
        owned = _project(target, pack_name, wiring_tomls, force_merge=force_merge)
        return [{"event": event, "id": entry_id} for event, entry_id in owned]

    if _canonical_install_adapter(target_adapter) == "kiro-ide":
        # `kiro` (deprecated alias) and `kiro-ide` both DROP hook-wiring
        # The IDE silently drops any agent carrying a `hooks`
        # key, and the agent is projected as `.md` (no agent JSON to merge
        # into). Return before parsing any wiring TOML or touching the
        # filesystem — the wiring is dropped, surfaced by the
        # dropped-primitives warning rail, not merged.
        return []

    if target_adapter != "kiro-cli":
        # Only `kiro-cli` merges hook-wiring into a pack-owned agent JSON.
        # claude-code / copilot / kiro-ide are handled above; every other
        # adapter has no agent-JSON merge owner, so return empty rather
        # than fall through to the Kiro merge (which would write a spurious
        # `.kiro/agents/*.json`). A future adapter that ships user-scope
        # hooks must add its own branch here, not ride this fall-through.
        return []

    # Kiro CLI: group wiring by attach-to-agent; one merge call per agent.
    from agentbundle import safety
    from agentbundle.build.projections.merge_into_agent_json import (  # type: ignore[assignment]
        project as _project,
    )

    # Defence-in-depth on the merge target path: a malicious
    # ``attach-to-agent`` value (e.g. ``"../../../tmp/escape"``) would
    # otherwise resolve outside the user-scope jail. The Step-8 path-
    # jail probe walks the projection dict; the merge target is
    # constructed here, post-probe, so we re-jail manually.
    _AGENT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

    wiring_by_agent: dict[str, dict[str, dict]] = {}
    for basename, body in wiring_tomls.items():
        attach = body.get("attach-to-agent") if isinstance(body, dict) else None
        if not isinstance(attach, str):
            continue
        if not _AGENT_NAME_RE.fullmatch(attach):
            raise RuntimeError(
                f"install: pack {pack_name}'s hook-wiring {basename}.toml "
                f"declares attach-to-agent={attach!r} which violates the "
                f"agent-name grammar ^[a-z0-9][a-z0-9-]*$ — refusing"
            )
        wiring_by_agent.setdefault(attach, {})[basename] = body

    rows: list[dict[str, str]] = []
    for attach_to_agent, partitioned in wiring_by_agent.items():
        target_file_rel = f".kiro/agents/{attach_to_agent}.json"
        target = install_root / target_file_rel
        try:
            safety.assert_under(install_root, target)
        except safety.PathJailError as exc:
            raise RuntimeError(f"install: merge target outside jail: {exc}") from exc
        owned = _project(target, pack_name, partitioned)
        for event, entry_id in owned:
            rows.append({"event": event, "id": entry_id, "target-file": target_file_rel})
    return rows


def _resolved_allowed_scopes(pack_install: dict | None) -> list[str]:
    """Mirror the rule the validate command applies for rails A/B/C."""
    if not isinstance(pack_install, dict):
        return ["repo"]
    raw = pack_install.get("allowed-scopes")
    if isinstance(raw, list) and raw:
        return [s for s in raw if isinstance(s, str)]
    default = pack_install.get("default-scope")
    if isinstance(default, str):
        return [default]
    return ["repo"]


@functools.cache
def _claude_code_allowed_prefixes_user() -> list[str]:
    """Read the Claude Code adapter's `allowed-prefixes.user` from the
    bundled contract. The function lives here (not in scope.py) so
    callers depending on `agentbundle.scope` don't pay the cost of
    parsing the contract for the common repo-scope path. Cached so the
    five callers (install, uninstall, upgrade, init-state --migrate,
    adapt) parse the contract at most once per CLI invocation.

    Retained as the Claude-Code-specific shortcut; new callers that
    need adapter-aware resolution should use
    ``_adapter_allowed_prefixes_user(adapter_name)`` below.
    """
    return _adapter_allowed_prefixes_user("claude-code")


def _adapter_allowed_prefixes_user(adapter_name: str) -> list[str]:
    """Read *adapter_name*'s `allowed-prefixes.user` from the contract.

    Kiro carries a `[adapter.kiro.scope]` table alongside Claude
    Code's; user-scope installs of Kiro-targeted packs
    need Kiro's prefixes (`.kiro/`, `.agentbundle/`) not Claude Code's
    (`.claude/`, `.agentbundle/`). The fallback (legacy contract
    without a scope table for the requested adapter) is the
    conservative single-prefix list rooted at the adapter's documented
    directory.
    """

    from agentbundle.build.main import _load_bundled_toml

    contract = _load_bundled_toml("adapter.toml")
    try:
        return list(
            contract["adapter"][adapter_name]["scope"]["allowed-prefixes"]["user"]
        )
    except KeyError:
        # Defensive: contract didn't declare a [scope] block for this
        # adapter. Pick a sensible default rooted at the adapter's
        # documented user-scope directory.
        default_prefix = ".kiro/" if adapter_name == "kiro" else ".claude/"
        return [default_prefix]


def _adapter_allowed_prefixes_repo(adapter_name: str) -> list[str]:
    """Read *adapter_name*'s `allowed-prefixes.repo` from the contract.

    Every shipped adapter's scope table carries an
    `allowed-prefixes.repo` entry at contract v0.7. Mirrors the user-scope
    helper above; the fallback is the conservative single-prefix list
    rooted at the adapter's documented repo-scope directory.
    """

    from agentbundle.build.main import _load_bundled_toml

    contract = _load_bundled_toml("adapter.toml")
    try:
        return list(
            contract["adapter"][adapter_name]["scope"]["allowed-prefixes"]["repo"]
        )
    except KeyError:
        # Defensive: contract pre-dates v0.7 or the requested adapter
        # has no scope table.
        defaults = {
            "claude-code": [".claude/", ".agentbundle/"],
            "kiro": [".kiro/", ".agentbundle/"],
            "codex": [".agents/skills/", ".agentbundle/"],
            "copilot": [".github/skills/"],
        }
        return defaults.get(adapter_name, [".agentbundle/"])


import functools as _functools  # noqa: E402


@_functools.lru_cache(maxsize=1)
def _shared_prefix_cohorts() -> dict[str, list[str]]:
    """Return the contract's `[contract.shared-prefixes]` registry — each
    shared prefix → its reader cohort (shipped adapters). Empty when a legacy
    contract predates the registry. Memoised: the bundled contract
    is immutable for the process lifetime."""

    from agentbundle.build.main import _load_bundled_toml

    contract = _load_bundled_toml("adapter.toml")
    sp = contract.get("contract", {}).get("shared-prefixes", {})
    return {k: list(v) for k, v in sp.items() if isinstance(v, list)}


# Display-only native dot-directory per adapter, used by the cross-adapter
# disclosure rail's "Hooks & subagents → <home><native>" line. Only the
# adapters whose dot-dir doesn't equal `.<adapter>/` are listed; the rest fall
# back to that derivation (so no per-adapter prefix literal is hardcoded —
# e.g. `.codex/` is built from the name, not written out; T1 contract-driven).
# Copilot's repo home is `.github/`, its user home `.copilot/`. Antigravity's
# private primitive is its agents folder, which differs by scope.
_ADAPTER_NATIVE_DIR = {
    "antigravity": {"repo": ".agents/agents/", "user": ".gemini/config/agents/"},
    "claude-code": ".claude/",
    "copilot": {"repo": ".github/", "user": ".copilot/"},
    "kiro-ide": ".kiro/",
    "kiro-cli": ".kiro/",
}

# Adapters whose contract drops every hook primitive: their private line names
# subagents only, so it never points hooks at a folder that holds none.
_ADAPTERS_WITHOUT_HOOKS = frozenset({"antigravity"})


def _shared_prefix_disclosure(
    pack_name: str, adapter: str, scope: str, written_relpaths: set[str]
) -> str | None:
    """Build the install-time cross-adapter disclosure.

    When an install wrote to a ``shared`` prefix, name the prefix's **other
    shipped** cohort adapters and state the boundary (skills are shared;
    private primitives need a per-adapter install). Returns the pinned stderr
    block, scope-aware (``~/`` at user scope, repo-relative at repo scope), or
    ``None`` when no shared prefix was touched.
    """
    cohorts = _shared_prefix_cohorts()
    touched = sorted(
        p for p in cohorts if any(rp.startswith(p) for rp in written_relpaths)
    )
    if not touched:
        return None
    home = "~/" if scope == "user" else ""
    native = _ADAPTER_NATIVE_DIR.get(adapter)
    if native is None:
        # codex / cursor / gemini: dot-dir is `.<adapter>/` (derived, not a
        # hardcoded prefix literal).
        native = f".{adapter}/"
    elif isinstance(native, dict):
        native = native.get(scope, native.get("repo"))
    # Exclude both the recorded adapter and its canonical form from "others":
    # installing the deprecated `kiro` alias (→ kiro-ide) must not name
    # kiro-ide as a separate adapter to install. The header keeps the
    # adopter's chosen name (identity-preservation).
    canonical = _canonical_install_adapter(adapter)
    own = {adapter, canonical}
    skill_lines: list[str] = []
    for prefix in touched:
        others = [a for a in cohorts[prefix] if a not in own]
        if not others:
            continue
        others_str = ", ".join(others)
        skill_lines.append(
            f"  Skills → {home}{prefix} — also read by {others_str}."
        )
    # Degenerate cohort: the installed adapter is the only shipped reader of
    # every touched shared prefix → there is nothing to disclose.
    if not skill_lines:
        return None
    lines = [f"Installed {pack_name} for {adapter} ({scope})."]
    lines.extend(skill_lines)
    private = "Subagents" if adapter in _ADAPTERS_WITHOUT_HOOKS else "Hooks & subagents"
    lines.append(
        f"  {private} → {home}{native} — {adapter} only; install those "
        f"adapters\n  separately to get them there."
    )
    return "\n".join(lines)


def _classify_for_install(
    relpath: str,
    root: Path,
    incoming_content: bytes,
    state: State,
    *,
    pack_name: str = "",
) -> Tier:
    """Classify a projected relpath for the install command.

    Unlike ``safety.classify``, this function treats every incoming projected
    path as adapter-contract space (never Tier-3). The distinction is only
    whether the on-disk copy is safe to overwrite:

      - Not on disk OR content matches incoming bundle → Tier-1.
      - On disk with content that matches the *recorded* SHA (from a prior
        install of the same pack at the same version) → Tier-1.
      - On disk with content that differs from the bundle AND from the
        recorded SHA → Tier-2 (adopter has edited).
    """
    from agentbundle import safety as _safety

    on_disk = root / relpath
    if not on_disk.exists():
        return _safety.Tier.TIER_1

    on_disk_sha = _safety.sha256_file(on_disk)
    incoming_sha = _safety.sha256_bytes(incoming_content)

    if on_disk_sha == incoming_sha:
        return _safety.Tier.TIER_1

    for (other_pack_name, _other_adapter), ps in state.packs.items():
        recorded = ps.file_sha(relpath)
        if recorded and on_disk_sha == recorded:
            if pack_name and other_pack_name and other_pack_name != pack_name:
                print(
                    f"install: warning: {relpath!r} is also recorded under "
                    f"pack {other_pack_name!r}; the two packs project the same path",
                    file=sys.stderr,
                )
            return _safety.Tier.TIER_1

    return _safety.Tier.TIER_2


def _locate_pack(catalogue_dir: Path, pack_name: str) -> Path | None:
    """Find the pack directory inside the resolved catalogue."""
    candidate_a = catalogue_dir / "packs" / pack_name
    if candidate_a.is_dir() and (candidate_a / "pack.toml").exists():
        return candidate_a
    candidate_b = catalogue_dir / pack_name
    if candidate_b.is_dir() and (candidate_b / "pack.toml").exists():
        return candidate_b
    return None


def validate_dependencies_required(
    pack_toml: dict,
    *,
    repo_state: State,
    user_state: State,
    local_state: State | None = None,
    also_installing: set[str] | None = None,
) -> None:
    """Enforce [pack.dependencies.required] before any file write.

    Reads the required entries from the installing pack's manifest and
    resolves each one against the *union* of repo_state.packs and
    user_state.packs (key by pack name; a pack at either scope satisfies
    the gate).

    Version ranges use the shared catalogue dependency grammar, including
    caret, tilde, comparator, compound, and prerelease forms.

    ``also_installing`` (pack-profiles) — names of packs being installed in
    the *same batch* as this one (a profile install). A required dep whose name
    is in this set is treated as satisfied **by name**: at pre-flight nothing is
    written yet, so the dep carries no on-disk version to range-check. The
    version range is enforced for real at write time — the profile orchestrator
    writes deps-first, so each dependent's per-pack gate re-runs against actual
    state with the dep's real version — and the profile lint
    (``lint.py (_check_profiles)``) independently checks in-batch version
    satisfiability at author-time. The version-range *grammar* is still
    validated even for an in-batch dep (a malformed range is a manifest bug).
    Default ``None`` → existing single-pack behavior, byte-for-byte.

    Raises:
        RuntimeError: on unsupported range grammar or missing/out-of-range dep.
            Caller is expected to print str(exc) to stderr and exit 1.
    """
    batch = also_installing or set()
    from agentbundle.catalogue_tooling.version_ranges import (
        parse_version_range,
        version_satisfies,
    )

    pack_name = pack_toml.get("pack", {}).get("name", "<unknown>")
    deps = pack_toml.get("pack", {}).get("dependencies", {})
    if not isinstance(deps, dict):
        return
    required = deps.get("required")
    if not required:
        return

    # Union of installed packs across all scopes (pack name → installed
    # version string). A pack may have several adapter rows; any row's
    # version satisfies the dependency check (they share the pack version).
    # local_state included when installing at local scope.
    installed: dict[str, str] = {}
    for (name, _adapter), ps in repo_state.packs.items():
        installed[name] = ps.installed_version
    for (name, _adapter), ps in user_state.packs.items():
        if name not in installed:
            installed[name] = ps.installed_version
    if local_state is not None:
        for (name, _adapter), ps in local_state.packs.items():
            if name not in installed:
                installed[name] = ps.installed_version

    for entry in required:
        if not isinstance(entry, dict):
            continue
        dep_name = entry.get("pack", "")
        dep_range = entry.get("version", "")

        # Validate grammar first (even before checking if the dep is installed).
        if not parse_version_range(dep_range):
            raise RuntimeError(
                f"install: unsupported version range {dep_range!r} for required pack "
                f"{dep_name!r}"
            )

        dep_version = installed.get(dep_name)
        if dep_version is None:
            # Not on disk. Batch-aware (pack-profiles): a dep being
            # installed *later in this same batch* satisfies the gate by name —
            # at pre-flight nothing is written yet, so there is no version to
            # range-check. Deps-first write order means it will be on disk
            # before its dependent's write gate re-runs, where the real version
            # check below fires. The grammar above is already validated.
            if dep_name in batch:
                continue
            raise RuntimeError(
                f"install: pack {pack_name!r} requires {dep_name!r} "
                f"(version {dep_range}); install {dep_name} first"
            )
        # On disk — always range-check the *actual* installed version, even
        # when the dep is also in the batch. This is what makes the write-time
        # gate real: a dep pre-installed (or written earlier in the batch) at a
        # version that does not satisfy the range is refused, not name-bypassed.

        if version_satisfies(dep_version, dep_range) is not True:
            raise RuntimeError(
                f"install: pack {pack_name!r} requires {dep_name!r} "
                f"(version {dep_range}); install {dep_name} first"
            )


def _profile_pack_allowed_adapters(pack_toml: dict) -> list[str] | None:
    """Extract a pack's declared ``allowed-adapters`` (None ⇒ unconstrained).

    Mirrors the gated extraction in ``run()``: the ``[pack.install]`` table is
    only honoured for contract version >= 0.2 (a stray table on a v0.1 pack is
    ignored).
    """
    from agentbundle.config import pack_spec_version

    version = pack_spec_version(pack_toml)
    if version is None or version == "0.1":
        return None
    install = pack_toml.get("pack", {}).get("install")
    if not isinstance(install, dict):
        return None
    raw = install.get("allowed-adapters")
    if isinstance(raw, list):
        return [s for s in raw if isinstance(s, str)]
    return None


def _run_profile(args: argparse.Namespace) -> int:
    """Install a curated, single-scope set of packs in one command.

    A thin orchestrator over single-pack ``run()``: it pins one scope and one
    adapter for the whole batch, runs the full read-only pre-flight (each pack's
    ``run(dry_run=True)``, Steps 1–8 incl. the path-jail probe) for **every**
    pack before writing **any**, then writes each pack by calling ``run()`` in
    deps-first authored order. It reimplements none of ``run()``'s write logic;
    it only sequences and gates.

    Returns 0 on success, non-zero on any pre-flight refusal or write failure.
    """
    import argparse
    import contextlib
    import io

    from agentbundle import safety
    from agentbundle import scope as scope_mod
    from agentbundle.catalogue import CatalogueError, resolve_catalogue
    from agentbundle.commands._common import resolve_catalogue_uri
    from agentbundle.commands.profile import ProfileError, load_profile
    from agentbundle.config import ConfigError, load_pack_toml, load_state

    profile_id: str = args.profile
    # A bare `install --profile X` (no catalogue) resolves through the
    # same default chain as `install --pack X`.
    try:
        catalogue_uri: str = resolve_catalogue_uri(args)
    except CatalogueError as exc:
        print(f"install: {exc}", file=sys.stderr)
        return 1
    cli_adapter: str | None = args.adapter
    user_config = getattr(args, "_user_config", None)
    from agentbundle.source_defaults import (
        read_packaged_preferred_adapter as _read_pref_adapter_profile,
    )
    try:
        _org_preferred_adapter: str | None = _read_pref_adapter_profile()
    except CatalogueError as exc:
        print(f"install: {exc}", file=sys.stderr)
        return 1
    output_root = Path(args.output).resolve()

    # ── Resolve catalogue + load the profile manifest ─────────────────────────
    try:
        catalogue_dir = resolve_catalogue(catalogue_uri)
    except CatalogueError as exc:
        print(f"install: {exc}", file=sys.stderr)
        return 1

    # Refuse source-distribution archives (B4 AC).
    if catalogue_dir.is_dir() and (catalogue_dir / "self-hosted-source-manifest.json").exists():
        print(
            "install: archive kind is agentbundle-self-hosted-source — "
            "this is a source distribution, not an installable catalogue archive",
            file=sys.stderr,
        )
        return 1

    try:
        profile = load_profile(catalogue_dir, profile_id)
    except ProfileError as exc:
        print(f"install: {exc}", file=sys.stderr)
        return 1

    scope_value = profile.scope
    pack_names = list(profile.packs)
    batch = set(pack_names)

    # ── Locate every pack + load its manifest (existence pre-check) ────────────
    pack_dirs: dict[str, Path] = {}
    pack_tomls: dict[str, dict] = {}
    for name in pack_names:
        pack_dir = _locate_pack(catalogue_dir, name)
        if pack_dir is None:
            print(
                f"install: profile {profile_id!r}: pack {name!r} not found in "
                f"catalogue at {catalogue_dir}",
                file=sys.stderr,
            )
            return 1
        try:
            pack_tomls[name] = load_pack_toml(pack_dir / "pack.toml")
        except ConfigError as exc:
            print(f"install: profile {profile_id!r}: {exc}", file=sys.stderr)
            return 1
        pack_dirs[name] = pack_dir

    # ── Resolve ONE adapter for the whole batch, assert each pack allows it ───
    # Explicit --adapter, else the scope's normal resolution run once (via the
    # first pack). Then assert membership per pack; refuse-and-suggest on a
    # mismatch before any write (D5 step 2).
    from agentbundle.config import pack_spec_version

    def _contract_version(name: str) -> str | None:
        return pack_spec_version(pack_tomls[name])

    first = pack_names[0]
    try:
        batch_adapter = _resolve_target_adapter(
            pack_dirs[first],
            scope=scope_value,
            adapter=cli_adapter,
            allowed_adapters=_profile_pack_allowed_adapters(pack_tomls[first]),
            contract_version=_contract_version(first),
            state_adapter=None,
            command_name="install",
            user_config=user_config,
            preferred_adapter=_org_preferred_adapter,
        )
    except _AdapterResolutionRefused as exc:
        print(str(exc), file=sys.stderr)
        return 1

    # Suggestion set: intersection of declared allowed-adapters across the batch
    # (packs that declare none impose no constraint). Used only for the refusal
    # message — never for resolution.
    suggestion: set[str] = set(scope_mod.shipped_adapters_from_contract())
    for name in pack_names:
        declared = _profile_pack_allowed_adapters(pack_tomls[name])
        if declared is not None:
            suggestion &= set(declared)

    for name in pack_names:
        try:
            _resolve_target_adapter(
                pack_dirs[name],
                scope=scope_value,
                adapter=batch_adapter,
                allowed_adapters=_profile_pack_allowed_adapters(pack_tomls[name]),
                contract_version=_contract_version(name),
                state_adapter=None,
                command_name="install",
                user_config=user_config,
                preferred_adapter=_org_preferred_adapter,
            )
        except _AdapterResolutionRefused:
            compat = (
                f" compatible adapters for this profile: "
                f"{sorted(suggestion)}" if suggestion else ""
            )
            print(
                f"install: profile {profile_id!r}: pack {name!r} does not allow "
                f"adapter {batch_adapter!r}; refusing before any write."
                f"{compat}",
                file=sys.stderr,
            )
            return 1

    # ── Determine already-installed packs at the declared scope ───────────────
    if scope_value == "repo":
        state_path = output_root / ".agentbundle-state.toml"
    else:
        try:
            user_root = scope_mod.resolve_user_root()
        except scope_mod.UserScopeUnresolvable:
            print(
                "install: cannot resolve user scope: $HOME unset or invalid",
                file=sys.stderr,
            )
            return 1
        state_path = user_root / ".agentbundle" / "state.toml"
    try:
        state = load_state(state_path)
    except ConfigError as exc:
        print(f"install: {exc}", file=sys.stderr)
        return 1
    already = {name for name in pack_names if state.has_pack(name)}
    remaining = [name for name in pack_names if name not in already]

    # ── Refuse cross-scope: a pack present at the *opposite* scope ────────────
    # A profile is single-scope (Boundary: never mix scopes). A pack already
    # installed at the other scope cannot be cleanly handled — the single-pack
    # path would need --force to dual-install, which the profile surface does
    # not expose. Refuse with a profile-aware message instead of letting the
    # per-pack dry-run surface the misleading single-pack "pass --force" line.
    opposite = "user" if scope_value == "repo" else "repo"
    opp_state = None
    try:
        if opposite == "repo":
            opp_state = load_state(output_root / ".agentbundle-state.toml")
        else:
            opp_root = scope_mod.resolve_user_root()
            opp_state = load_state(opp_root / ".agentbundle" / "state.toml")
    except (scope_mod.UserScopeUnresolvable, ConfigError):
        opp_state = None  # opposite scope unreadable → nothing to conflict with
    if opp_state is not None:
        cross = [name for name in remaining if opp_state.has_pack(name)]
        if cross:
            print(
                f"install: profile {profile_id!r}: pack(s) {cross} already "
                f"installed at {opposite} scope; a profile installs only at its "
                f"declared {scope_value} scope and will not install the same "
                f"pack across scopes. Uninstall them from {opposite} scope "
                f"first, or install them individually.",
                file=sys.stderr,
            )
            return 1

    # ── Per-pack args factory (catalogue pre-resolved to avoid re-cloning) ────
    def _pack_args(name: str, *, dry_run: bool) -> argparse.Namespace:
        ns = argparse.Namespace()
        ns.pack = name
        ns.profile = None  # so run()'s dispatch does not recurse
        ns.catalogue = str(catalogue_dir)
        ns._source_uri = catalogue_uri
        ns.output = args.output
        ns.scope = scope_value  # pin the declared scope for every pack
        ns.adapter = batch_adapter  # pin the one resolved adapter
        ns.force = False
        ns.force_merge = False
        ns.emit_install_routes = False  # modern per-IDE projection at repo scope
        ns.dry_run = dry_run
        # Batch pre-filters already-installed packs before calling run(), so
        # the Step 4a upgrade-offer never fires here; pin yes=False explicitly
        # since the namespace is hand-built and run() now reads `args.yes`.
        ns.yes = False
        ns._user_config = user_config
        ns._install_route = "profile"
        ns._batch_packs = batch  # In-batch deps satisfy the gate
        return ns

    # ── Pre-flight: dry-run EVERY remaining pack before ANY write ─────────────
    # run(dry_run=True) exercises Steps 1–8 — scope, batch dep gate, adapter,
    # render, and the read-only path-jail probe — and returns non-zero without
    # writing. Suppress its stdout (the per-file plan); let stderr (the real
    # error) flow so the adopter sees why.
    for name in remaining:
        with contextlib.redirect_stdout(io.StringIO()):
            rc = run(_pack_args(name, dry_run=True))
        if rc != 0:
            print(
                f"install: profile {profile_id!r}: pre-flight failed for pack "
                f"{name!r}; aborting before any write",
                file=sys.stderr,
            )
            return rc or 1

    # ── Write: install each remaining pack in deps-first authored order ───────
    summary: list[tuple[str, str]] = []
    for idx, name in enumerate(pack_names):
        if name in already:
            summary.append((name, "already present, skipped"))
            continue
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rc = run(_pack_args(name, dry_run=False))
        except (safety.WriteError, OSError) as exc:
            # single-pack run()'s projection write loop catches only
            # PathJailError; a genuine I/O failure (disk full) propagates here.
            print(
                f"install: profile {profile_id!r}: pack {name!r} failed to "
                f"write: {exc}",
                file=sys.stderr,
            )
            rc = 1
        if rc != 0:
            summary.append((name, "failed"))
            # Packs after the failure were never attempted (no rollback of the
            # consistent prefix already written). Report them so the summary
            # reflects the whole batch's state, not just up to the failure.
            for later in pack_names[idx + 1:]:
                summary.append(
                    (later, "already present, skipped"
                     if later in already else "not attempted")
                )
            _emit_profile_summary(profile_id, scope_value, batch_adapter, summary)
            return 1
        summary.append((name, "installed"))

    _emit_profile_summary(profile_id, scope_value, batch_adapter, summary)
    return 0


def _emit_profile_summary(
    profile_id: str,
    scope_value: str,
    adapter: str,
    summary: list[tuple[str, str]],
) -> None:
    """Print the per-pack profile-install summary to stdout."""
    print(f"profile {profile_id} ({scope_value} scope, adapter {adapter}):")
    for name, status in summary:
        print(f"  {name}: {status}")


def _collect_primitives(pack_dir: Path) -> list[str]:
    """Enumerate which primitive types exist under ``.apm/``."""
    apm = pack_dir / ".apm"
    if not apm.exists():
        return []
    names = []
    for subdir_name, ptype in (
        ("skills", "skill"),
        ("agents", "agent"),
        ("hooks", "hook-body"),
        ("hook-wiring", "hook-wiring"),
        ("commands", "command"),
    ):
        if (apm / subdir_name).exists():
            names.append(ptype)
    return names
