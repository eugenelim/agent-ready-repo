#!/usr/bin/env python3
"""Jira REST API CLI (Atlassian Cloud v3 + Server / Data Center v2).

Subcommands:
    check               Verify credentials and reachability. On SSO-cookie
                        auth it re-establishes an expired session headlessly;
                        --register captures a new one (the user runs that).
    whoami              Print the authenticated user record.

    # Issues
    get-issue KEY                Fetch an issue.
    create-issue                 POST /issue with body from --field/--data-file.
    cluster-ticket               Create or reconcile one issue from an approved cluster plan.
    plan-update KEY              Read-only preview of a field write (digest, per-field
                                 dispositions); saves the plan file.
    update-issue KEY             Apply an approved plan: --plan FILE --approved-digest HEX.
    plan-undo --record FILE      Turn a saved prior-value record into an undo plan.
    delete-issue KEY --yes       Delete an issue (irreversible).
    transition KEY               Apply a workflow transition by name or id.
    list-transitions KEY         Show available transitions for an issue.
    comment KEY --body TEXT      Add a comment.
    attach KEY --file PATH       Upload an attachment.

    # Search
    search "JQL"                 JQL search with auto-pagination.

    # Projects
    get-project KEY              Fetch a project.
    list-projects                Paginate /project/search.

    # Users
    get-user                     Cloud: --account-id; Server: --username/--key.
    list-users --query Q         Search users.

    # Escape hatch
    raw METHOD PATH              Arbitrary request when nothing above fits.

The Jira API token / PAT is never accepted on the command line. It is
resolved via the ``credbroker`` library (Tier 1 env → Tier 2 OS keyring →
Tier 3 dotfile); run ``credential-setup`` skill to populate the namespace.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import json
import logging
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

# Bootstrap when invoked as ``python '<skill-dir>/scripts/jira.py'`` so the
# relative imports of sibling modules (e.g. ``_client``) resolve
# against the siblings in this directory. Gated on
# ``__spec__ is None`` so the block only fires for true file-path
# invocation; an importlib-based test harness is responsible for
# its own package context.
if __package__ in (None, "") and __spec__ is None:
    # Windows console hardening: this CLI writes UTF-8 payloads to stdout,
    # and sys.stdout defaults to errors="strict" — so on a legacy Windows
    # console (cp1252) a non-ASCII write raises UnicodeEncodeError. Force
    # UTF-8 on stdout here, before any write. stderr defaults to
    # backslashreplace (it mojibakes rather than crashing), but reconfigure
    # it too for clean bytes; doing both before the import guard means even
    # its messages emit correctly. Guarded: a replaced stream (StringIO under
    # a test harness) or pythonw's None has no reconfigure().
    for _stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            _stream.reconfigure(encoding="utf-8")
    _here = Path(__file__).resolve().parent
    sys.path.insert(0, str(_here.parent))
    # Vendored credbroker floor (~/.agentbundle/lib) at LOWEST precedence:
    # a no-repo user-scope install resolves ``import credbroker`` from the
    # floor, while a pip-installed credbroker in site-packages still wins
    # (it precedes the appended floor). Append, never insert(0) — a stale
    # floor must never shadow a real install. Guarded on the dir existing,
    # so its absence degrades to today's behavior.
    _floor = Path("~/.agentbundle/lib").expanduser()
    if _floor.is_dir() and str(_floor) not in sys.path:
        sys.path.append(str(_floor))
    __package__ = _here.name

try:
    from urllib.parse import urlsplit  # noqa: E402

    from . import _preserve_write as pw  # noqa: E402
    from ._client import (  # noqa: E402
        REGISTER_COMMAND,
        AuthError,
        IntakeRequestPolicy,
        JiraClient,
        JiraError,
        SsoSessionUnavailable,
        _adf_wrap_fields,  # noqa: E402
        load_base_url,
        load_credentials,
        operator_command,
    )
    from ._client import identity_of as _identity_of  # noqa: E402
    from ._cluster_transport import run_cluster_ticket as _cmd_cluster_ticket
    from ._sso_config import _select_auth_path  # noqa: E402
except ModuleNotFoundError as _import_exc:  # noqa: E402
    # A missing module here is a non-secret dependency (e.g. httpx).
    # `credbroker` is deliberately outside this guard — see the block below:
    # its absence must not refuse every token-path subcommand.
    sys.stderr.write(
        f"error: missing dependency {_import_exc.name!r} — run: "
        "python -m pip install -r requirements.txt\n"
    )
    raise SystemExit(2) from None

# Bound at module scope rather than lazily, because the SSO-cookie `check` path
# feature-detects on it for the version floor. Guarded, and deliberately *not*
# part of the import guard above: the token path never reaches credbroker
# through this module, so its absence must degrade to today's behaviour rather
# than refusing every subcommand.
try:
    import credbroker  # noqa: E402
except ImportError:  # pragma: no cover — absent, or a half-projected floor
    # `ImportError`, not `ModuleNotFoundError`: a partially-projected
    # `~/.agentbundle/lib/credbroker` raises the parent class, and killing
    # `jira.py` at import time would refuse `get-issue` as readily as `check`.
    # `_credbroker_floor_error()` already produces the right remediation for the
    # None state.
    credbroker = None  # type: ignore[assignment]

if TYPE_CHECKING:  # pragma: no cover — annotations only
    from ._sso_config import SsoConfig

log = logging.getLogger("jira.cli")

# Banded exit-code taxonomy:
#   0     success
#   1     functional / operational error — bad args, server 5xx, transport,
#         keychain hard-fail, unexpected; the stderr message carries the cause
#   2     user must act — credential missing/invalid/expired, 401/403, or a
#         missing dependency; `check` returns this
#   3-9   reserved for the credential/auth band (never reuse for functional)
#   10    write refused by the preserve-first guard (no verified plan, stale
#         plan, lossy replace, unsafe plan or record file, transition with
#         field content); rerun `plan-update` and approve again
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USER_ACTION = 2
EXIT_GUARD = pw.GUARD_EXIT_CODE

# Superset of the the credentialed-skill contract § The argv ban canonical six
# (--token, --api-token, --api-key, --bearer, --pat, --password) plus the
# short -t and a Jira-specific alias.
TOKEN_CLI_FLAGS = frozenset({
    "--token", "--api-token", "--api-key", "--bearer", "-t",
    "--jira-token", "--pat", "--password",
})


def _reject_token_on_cli(argv: list[str]) -> None:
    """Jira tokens / PATs are secret; refuse to accept them as CLI args."""
    for arg in argv:
        head = arg.split("=", 1)[0]
        if head in TOKEN_CLI_FLAGS:
            sys.stderr.write(
                "error: API tokens must not be passed on the command line. "
                "Run `credential-setup` skill to store JIRA_API_TOKEN "
                "via env / keyring / dotfile.\n"
            )
            sys.exit(EXIT_ERROR)


class _ScrubbingArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that scrubs token-shaped values from error messages.

    argparse's stock ``error()`` echoes the offending argv tokens verbatim —
    including the value half of an unrecognised ``--flag VALUE``. A token
    passed under a flag the deny-list doesn't enumerate (``--credential
    SECRET``, ``--apikey SECRET``) would otherwise leak ``SECRET`` to stderr
    / the agent transcript. This subclass redacts any argv token of length
    >= 20 on a likely-credential character set before chaining to the stock
    error handler.
    """

    # Credential-shaped token: >= 20 chars on a base64 / base64url / JWT /
    # percent-encoded charset. `.` and `~` are included so dotted bearer /
    # JWT tokens (header.payload.signature) match — without `.` the anchored
    # regex fails on the separators and the value would leak. The >= 20 floor
    # is deliberate (modern PATs/tokens exceed it); a shorter value under an
    # out-of-set flag is not redacted.
    _CREDENTIAL_LOOKING_RE = re.compile(r"^[A-Za-z0-9_/+=%.~-]{20,}$")
    _STRIP_CHARS = "'\"`(),;:."

    def error(self, message: str) -> None:  # type: ignore[override]
        def _check(value: str) -> bool:
            core = value.strip(self._STRIP_CHARS)
            return bool(self._CREDENTIAL_LOOKING_RE.match(core))

        def _scrub(match: re.Match[str]) -> str:
            tok = match.group(0)
            if tok.startswith("-"):
                # Glued ``--flag=VALUE`` — check the RHS of the first ``=``
                # for credential shape and replace only that half.
                if "=" in tok:
                    flag, _, value = tok.partition("=")
                    if _check(value):
                        return f"{flag}=<scrubbed>"
                return tok
            if _check(tok):
                return "<scrubbed>"
            return tok

        scrubbed = re.sub(r"\S+", _scrub, message)
        super().error(pw.encode_text(scrubbed, keep_newline=False))


def _build_parser() -> argparse.ArgumentParser:
    p = _ScrubbingArgumentParser(
        prog=pw.encode_text(operator_command("jira.py"), keep_newline=False),
        description="Query the Jira REST API (Cloud v3 or Server/DC v2).",
    )
    p.add_argument("--verbose", action="store_true", help="Enable debug logging.")
    p.add_argument(
        "--insecure",
        action="store_true",
        help="Disable TLS verification. Only if the user explicitly asks.",
    )
    p.add_argument(
        "--format",
        choices=("json", "jsonl", "csv"),
        default="json",
        help="Output format (default: json).",
    )
    p.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write output to this file instead of stdout.",
    )
    p.add_argument(
        "--intake-profile",
        type=Path,
        default=None,
        help="Bind this invocation to a reviewed, read-only intake profile.",
    )

    sub = p.add_subparsers(
        dest="command", required=True, parser_class=_ScrubbingArgumentParser,
    )

    p_check = sub.add_parser("check", help="Verify credentials and reachability.")
    p_check.add_argument(
        "--register",
        action="store_true",
        help=(
            "SSO-cookie auth only: capture a new browser session first, then "
            "check. Opens a headed browser — the user runs this, never the agent."
        ),
    )
    sub.add_parser("whoami", help="Show the authenticated user record.")

    # --- issues ---
    gi = sub.add_parser("get-issue", help="Fetch a single issue.")
    gi.add_argument("issue_key", help="Issue key (e.g. PROJ-123) or numeric id.")
    gi.add_argument("--fields", default=None,
                    help="Comma-separated field list (e.g. summary,status). "
                         "Use *all for everything, -comment to exclude.")
    gi.add_argument("--expand", default=None,
                    help="Comma-separated expand list "
                         "(renderedFields, names, schema, transitions, ...).")

    ci = sub.add_parser("create-issue", help="Create a new issue.")
    _add_body_flags(ci)

    ct = sub.add_parser("cluster-ticket", help="Create or reconcile one approved cluster ticket.")
    ct.add_argument("--repository", type=Path, required=True)
    ct.add_argument("--approved-digest", required=True)
    ct.add_argument("--item", required=True, help="Stable ticket ID from the approved plan.")
    ct.add_argument("--reconcile-key", help="Existing Jira key to verify after an unknown effect.")

    pu = sub.add_parser(
        "plan-update",
        help="Read-only preview of a field write; prints one digest: line.",
    )
    pu.add_argument("issue_key")
    pu.add_argument("--field", action="append", default=[], metavar="NAME=VALUE",
                    help="Field to write (repeatable). VALUE is parsed as JSON if "
                         "possible, otherwise sent as a string.")
    pu.add_argument("--disposition", action="append", default=[],
                    metavar="NAME=keep|append|replace",
                    help="What happens to the text already in NAME (repeatable). "
                         "Required for a field that already holds text.")
    pu.add_argument("--no-notify", action="store_true",
                    help="Suppress the watcher notification email.")

    ui = sub.add_parser(
        "update-issue",
        help="Apply an approved plan: one verified field write (PUT).",
    )
    ui.add_argument("issue_key")
    ui.add_argument("--plan", required=True, type=Path,
                    help="Plan file saved by plan-update or plan-undo.")
    ui.add_argument("--approved-digest", required=True,
                    help="The digest the person approved, as printed by the plan.")
    ui.add_argument("--allow-lossy", action="store_true",
                    help="Proceed with a replace that drops ADF node or mark types.")

    pn = sub.add_parser(
        "plan-undo",
        help="Write an undo plan from a saved prior-value record.",
    )
    pn.add_argument("--record", required=True, type=Path,
                    help="Prior-value record saved by update-issue.")
    pn.add_argument("--no-notify", action="store_true",
                    help="Suppress the watcher notification email.")

    di = sub.add_parser("delete-issue", help="Delete an issue (irreversible).")
    di.add_argument("issue_key")
    di.add_argument("--delete-subtasks", action="store_true",
                    help="Also delete subtasks (otherwise the call 400s).")
    di.add_argument("--yes", action="store_true",
                    help="Required confirmation flag.")

    tr = sub.add_parser("transition", help="Apply a workflow transition.")
    tr.add_argument("issue_key")
    g = tr.add_mutually_exclusive_group(required=True)
    g.add_argument("--to", dest="transition_name",
                   help="Transition name (e.g. 'Done'). Resolved to id.")
    g.add_argument("--id", dest="transition_id",
                   help="Transition id from list-transitions.")
    tr.add_argument("--field", action="append", default=[], metavar="KEY=VALUE",
                    help="Field to set during the transition (repeatable). "
                         "JSON-parsed if possible, else string.")

    lt = sub.add_parser("list-transitions",
                        help="Show available transitions for an issue.")
    lt.add_argument("issue_key")

    cm = sub.add_parser("comment", help="Add a comment to an issue.")
    cm.add_argument("issue_key")
    cm.add_argument("--body", required=True, help="Comment text. Plain string; "
                    "wrapped to ADF on Cloud automatically.")

    at = sub.add_parser("attach", help="Upload an attachment.")
    at.add_argument("issue_key")
    at.add_argument("--file", dest="file_path", required=True, type=Path,
                    help="Local file path to upload.")

    # --- search ---
    sr = sub.add_parser("search", help="JQL search with auto-pagination.")
    sr.add_argument("jql", help="JQL expression, quoted.")
    sr.add_argument("--fields", default=None,
                    help="Comma-separated field list.")
    sr.add_argument("--expand", default=None,
                    help="Comma-separated expand list.")
    sr.add_argument("--limit", type=int, default=None,
                    help="Total max issues across all pages (default: all).")
    sr.add_argument("--page-size", type=int, default=50,
                    help="Issues per request (max 100).")

    # --- projects ---
    gp = sub.add_parser("get-project", help="Fetch a project.")
    gp.add_argument("key_or_id", help="Project key (PROJ) or numeric id.")

    lp = sub.add_parser("list-projects", help="Paginate /project/search.")
    lp.add_argument("--query", default=None,
                    help="Optional substring filter on project name/key.")
    lp.add_argument("--limit", type=int, default=None)
    lp.add_argument("--page-size", type=int, default=50)

    # --- users ---
    gu = sub.add_parser("get-user", help="Fetch a user record.")
    gu.add_argument("--account-id", default=None,
                    help="Cloud lookup: 24-char accountId.")
    gu.add_argument("--username", default=None,
                    help="Server/DC lookup: username.")
    gu.add_argument("--key", default=None,
                    help="Server/DC lookup: user key (legacy).")

    lu = sub.add_parser("list-users", help="Search users.")
    lu.add_argument("--query", required=True,
                    help="Cloud: name/email substring. Server: username substring.")
    lu.add_argument("--limit", type=int, default=None)
    lu.add_argument("--page-size", type=int, default=50)

    # --- raw ---
    rw = sub.add_parser("raw", help="Issue an arbitrary request.")
    rw.add_argument(
        "method",
        choices=("GET", "POST", "PUT", "PATCH", "DELETE"),
        help="HTTP method.",
    )
    rw.add_argument(
        "path",
        help=(
            "Path. Absolute (/rest/api/3/...) or relative to the API "
            "prefix (e.g. 'issue/PROJ-1/worklog')."
        ),
    )
    rw.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Query parameter (repeatable).",
    )
    rw.add_argument(
        "--data-file",
        type=Path,
        default=None,
        help="Path to a JSON file to send as the request body.",
    )

    return p


def _add_body_flags(sub: argparse.ArgumentParser) -> None:
    """Body-source flags for create-issue / update-issue."""
    sub.add_argument(
        "--data-file",
        type=Path,
        default=None,
        help=(
            "Path to a JSON file containing the request body. The body may "
            "be a flat fields dict or already wrapped as {\"fields\": {...}}."
        ),
    )
    sub.add_argument(
        "--field",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help=(
            "Field to include in the body (repeatable). VALUE is parsed as "
            "JSON if possible (numbers, true/false, null, arrays, objects), "
            "otherwise sent as a string. Merges over --data-file. "
            "Examples: --field summary=\"...\" --field "
            "project='{\"key\":\"PROJ\"}' --field labels='[\"a\",\"b\"]'."
        ),
    )


def _parse_field_pairs(pairs: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for pair in pairs:
        if "=" not in pair:
            raise ValueError(f"--field {pair!r} must be KEY=VALUE")
        k, v = pair.split("=", 1)
        if not k:
            raise ValueError(f"--field {pair!r} has an empty key")
        try:
            out[k] = json.loads(v)
        except json.JSONDecodeError:
            out[k] = v
    return out


def _load_body(args: argparse.Namespace) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if args.data_file is not None:
        raw = json.loads(args.data_file.read_text("utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("--data-file must contain a JSON object")
        body.update(raw)
    overrides = _parse_field_pairs(args.field)
    if overrides:
        # If the loaded body is already wrapped ({"fields": {...}} — as Jira's
        # own create / update payloads are), merge --field overrides INTO
        # body["fields"]. Merging at the top level would leave both
        # body["fields"]["summary"] and body["summary"] populated, which
        # the API would either silently drop or 400 on.
        if any(k in body for k in ("fields", "update", "transition")):
            existing_fields = dict(body.get("fields") or {})
            existing_fields.update(overrides)
            body["fields"] = existing_fields
        else:
            body.update(overrides)
    if not body:
        raise ValueError("no body provided — pass --data-file or --field")
    return body


# --- command implementations ----------------------------------------------


def _print_connected(client: JiraClient, info: dict) -> int:
    # The identical selector the cookie path's expired-session guard uses. Two
    # lists that happened to agree would drift: a field the guard accepts but
    # this does not still prints `as ?` at exit 0, which is the outcome the
    # guard exists to stop.
    name = _identity_of(info) or "?"
    print(f"ok: connected to {client.base_url} ({client.flavor}) as {name}")
    return EXIT_OK


async def _cmd_check(client: JiraClient) -> int:
    try:
        info = await client.whoami()
    except AuthError as exc:
        print(f"auth failed: {exc}", file=sys.stderr)
        return EXIT_USER_ACTION
    except JiraError as exc:
        print(f"server error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    return _print_connected(client, info)


# --- SSO-cookie `check`: probe, recapture, re-probe -------------------------
#
# Scoped to `check` and to the SSO-cookie path, deliberately. `_run` routes here
# *before* the shared client construction below, because that construction runs
# for every subcommand — so recovering inside it would recapture on a `get-issue`
# too, which nothing asked for.

# The minimum credbroker carrying the recapture API. The pip layer precedes the
# vendored floor on sys.path, so an adopter pinned to an older release silently
# gets the old library.
_CREDBROKER_FLOOR = "0.5.0"

# Addressed to the *user*, not to the agent: the agent relays this command, it
# does not run it.
_REGISTER_REMEDIATION = f"ask the user to run: {REGISTER_COMMAND}"


def _credbroker_floor_error() -> str | None:
    """The upgrade remediation, or ``None`` when the floor is satisfied.

    A feature-detect rather than a version-string compare. Placed in the
    sso-cookie branch of `check` and nowhere else: in the shared bootstrap it
    would break every token-path subcommand, whose credential resolution does
    not touch this API at all.
    """
    if credbroker is None:
        return (
            "error: credbroker is not installed — install the credential-brokers "
            f"pack, or run: python -m pip install 'credbroker>={_CREDBROKER_FLOOR}'"
        )
    if not hasattr(credbroker, "refresh_sso_session"):
        found = getattr(credbroker, "__version__", "an older release")
        return (
            f"error: 'check' on the SSO-cookie path needs credbroker "
            f">={_CREDBROKER_FLOOR}, found {found}. Run: "
            f"python -m pip install --upgrade 'credbroker>={_CREDBROKER_FLOOR}'"
        )
    return None


async def _probe(sso_config: SsoConfig) -> int:
    """Build the cookie-path client, ask who we are, and close it.

    Calls ``whoami()`` **directly** rather than routing through `_cmd_check`,
    which catches `AuthError` and returns an ``int`` — that would swallow
    `SsoSessionUnavailable` at the two primary expired-session sites and no
    recovery would ever fire.
    """
    client = JiraClient.from_sso_cookies(sso_config)
    try:
        info = await client.whoami()
        return _print_connected(client, info)
    finally:
        await client.__aexit__(None, None, None)


# The port a scheme implies when a URL omits it, so `https://host` and
# `https://host:443` compare equal — they are the same origin, and a server is
# free to spell either.
_DEFAULT_PORTS = {"https": 443, "http": 80}


def _origin_of(url: str) -> str:
    """`scheme://host:port` with the port made explicit — the comparison unit.

    Normalised rather than compared raw: the configured `login_url` usually
    omits `:443` while a derived `authorization_endpoint` is free to include
    it, and refusing that would push the operator onto the unattested
    `setup_sso.py` escape for a destination that was correct.
    """
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:  # a malformed port; compare it verbatim rather than crash
        return f"{scheme}://{parts.netloc.lower()}"
    # `port is None`, not `port or …`: an explicit `:0` is a port, and treating
    # it as absent would make `https://h:0` and `https://h` compare equal.
    if port is None:
        port = _DEFAULT_PORTS.get(scheme, 0)
    if ":" in host:          # IPv6 literal — `hostname` strips the brackets
        host = f"[{host}]"
    return f"{scheme}://{host}:{port}"


def _attest_sign_in_destination(sso_config: SsoConfig) -> str | None:
    """``None`` to proceed; a stderr-ready refusal otherwise.

    Asks the instance where it sends users to sign in, rather than trusting
    `sso-config.toml`. **Defence in depth, not the control** — `base_url` lives
    in the same file as `login_url`, so one write moves both and the comparison
    passes. Consent rests on this command being operator-typed.

    Comparison is topology-aware, because plain host equality would refuse the
    *majority* Jira DC configuration. In SP-initiated SAML `login_url` sits on
    the SP host while the vendor probe's redirect names the IdP host.
    """
    # Compared as scheme+authority, not bare hostname: `derive_sso_destination`
    # returns the port when the server names one, so reducing both sides to
    # `.hostname` would accept a derived `https://idp:8443` against a configured
    # `https://idp:9999` — a different origin, and on many corporate networks a
    # different service.
    login_origin = _origin_of(sso_config.login_url)
    base_origin = _origin_of(sso_config.base_url)
    # Branch 2, evaluated first and short-circuiting: where the configured
    # sign-in host *is* the instance host, no derivation request is made.
    # It attests nothing — an attacker who writes base_url, cookie_domains and
    # login_url to one host satisfies it, and within-host path and query are
    # unconstrained. Accepted rather than fixed: requiring derivation here would
    # refuse every SSO-with-local-fallback adopter, and derivation is explicitly
    # not the control. Recorded as `sso-branch2-destination-attestation`.
    if login_origin and login_origin == base_origin:
        return None

    try:
        derived = credbroker.derive_sso_destination(
            sso_config.base_url, strategies=("atlassian-seraph",)
        )
    except credbroker.SsoError:
        derived = None

    if derived is None:
        # Never falls back to the configured value. `setup_sso.py` is the
        # escape, and is safe only because it too is operator-typed — a refusal
        # with no remedy gets worked around by editing the config.
        return (
            f"error: could not confirm where {base_origin} sends users to sign "
            f"in, so the configured destination {login_origin} cannot be "
            f"attested. If it is correct, register with: "
            f"{operator_command('setup_sso.py')}"
        )

    if _origin_of(derived) == login_origin:
        return None

    # Reported as the origins that were compared, not bare hostnames: the
    # comparison includes the port, so a port-only mismatch would otherwise
    # print the same host twice and name nothing actionable.
    derived_origin = _origin_of(derived)
    return (
        f"error: {base_origin} sends users to sign in at {derived_origin}, but "
        f"sso-config.toml points at {login_origin}. Refusing to open a browser. "
        f"If {login_origin} is correct, register with: {operator_command('setup_sso.py')}"
    )


def _register_session(sso_config: SsoConfig) -> int:
    """Operator-typed first capture. Attested where it can be, then disclosed."""
    refusal = _attest_sign_in_destination(sso_config)
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return EXIT_USER_ACTION

    host = urlsplit(sso_config.login_url).hostname or "(unknown host)"
    print(
        f"notice: capturing a new SSO session for profile {sso_config.profile}. "
        f"A browser window will open at {host} for you to sign in.",
        file=sys.stderr,
    )
    log.info("SSO capture requested for profile %s at %s", sso_config.profile, host)
    try:
        credbroker.register_sso_session(
            sso_config.profile,
            login_url=sso_config.login_url,
            success_url_pattern=sso_config.success_url_pattern,
            cookie_domains=sso_config.cookie_domains,
            validation_endpoint=sso_config.validation_endpoint,
            session_filename=sso_config.session_filename,
            ttl_hint_minutes=sso_config.ttl_hint_minutes,
        )
    except credbroker.SsoError as exc:
        print(f"error: could not capture an SSO session: {exc}", file=sys.stderr)
        log.info("SSO capture failed for profile %s", sso_config.profile)
        return EXIT_USER_ACTION
    log.info("SSO capture completed for profile %s", sso_config.profile)
    return EXIT_OK


async def _cmd_check_sso(sso_config: SsoConfig, args: argparse.Namespace) -> int:
    """`check` on the SSO-cookie path: probe, recapture once, re-probe."""
    if args.insecure:
        # Inert here — `from_sso_cookies` builds its own SSL context and this
        # flag is never forwarded to the engine. Say so rather than letting the
        # user believe verification was disabled.
        print(
            "warning: --insecure is ignored on the SSO-cookie path (the session "
            "cookie is a bearer secret; TLS verification stays on).",
            file=sys.stderr,
        )

    if args.register:
        rc = _register_session(sso_config)
        if rc != EXIT_OK:
            return rc
        # No recapture on this path — the capture just happened.
        try:
            return await _probe(sso_config)
        except AuthError as exc:
            print(f"auth failed: {exc}", file=sys.stderr)
            return EXIT_USER_ACTION
        except JiraError as exc:
            print(f"server error: {exc}", file=sys.stderr)
            return EXIT_ERROR

    try:
        return await _probe(sso_config)
    except SsoSessionUnavailable as exc:
        # The one recoverable signal. Every other AuthError — a 403, a failed
        # confinement check, a missing engine — is terminal below.
        log.info("SSO session unavailable for profile %s: %s", sso_config.profile, exc)
    except AuthError as exc:
        print(f"auth failed: {exc}", file=sys.stderr)
        return EXIT_USER_ACTION
    except JiraError as exc:
        print(f"server error: {exc}", file=sys.stderr)
        return EXIT_ERROR

    # Disclosure before anything is spawned. Path-specific: this notice must not
    # mention a headed browser, because the automatic path never opens one.
    #
    # Not an audit record. `logging.basicConfig` below has no filename and no
    # handler, so this goes to the stderr of a process the caller may discard.
    # It makes the attempt visible in the invoking session; an unattended
    # re-authentication remains repudiable. A durable sink is deferred
    # (`sso-recapture-audit-sink`).
    print(
        f"notice: the SSO session for profile {sso_config.profile} has expired. "
        f"Re-establishing it headlessly — no browser will be shown, and the "
        f"sign-in destination comes from the engine's stored profile, not from "
        f"sso-config.toml.",
        file=sys.stderr,
    )
    log.info("recapture attempt for profile %s", sso_config.profile)

    try:
        # Profile only. The signature accepts no destination, which is what
        # makes an automated recapture structurally unable to choose one.
        credbroker.refresh_sso_session(sso_config.profile)
    except credbroker.SsoProfileNotRegisteredError:
        log.warning("recapture refused for profile %s: never registered", sso_config.profile)
        print(
            f"error: no SSO session has ever been captured for profile "
            f"{sso_config.profile} on this machine — {_REGISTER_REMEDIATION}",
            file=sys.stderr,
        )
        return EXIT_USER_ACTION
    except credbroker.SsoInteractionRequiredError:
        log.warning(
            "recapture failed for profile %s: a human must sign in",
            sso_config.profile,
        )
        print(
            f"error: the stored browser session for profile {sso_config.profile} "
            f"could not re-authenticate on its own, so a person must sign in. No "
            f"browser was opened — {_REGISTER_REMEDIATION}",
            file=sys.stderr,
        )
        return EXIT_USER_ACTION
    except credbroker.SsoError as exc:
        # Do not echo broker exception text into the agent transcript: it may
        # contain an engine path or other environment detail.
        log.error(
            "recapture failed for profile %s (%s)",
            sso_config.profile, type(exc).__name__,
        )
        print(
            f"error: could not re-establish the SSO session — {_REGISTER_REMEDIATION}",
            file=sys.stderr,
        )
        return EXIT_USER_ACTION

    log.info("recapture completed for profile %s; re-probing", sso_config.profile)

    # Exactly one retry. The probe, not the recapture's exit code, is the
    # success criterion: `refresh` returns 0 whenever the success-URL pattern
    # matched, so it can succeed while leaving nothing resolvable.
    try:
        return await _probe(sso_config)
    except AuthError as exc:
        print(f"auth failed after re-authentication: {exc}", file=sys.stderr)
        return EXIT_USER_ACTION
    except JiraError as exc:
        print(f"server error: {exc}", file=sys.stderr)
        return EXIT_ERROR


async def _cmd_whoami(client: JiraClient, writer: OutputWriter) -> int:
    info = await client.whoami()
    writer.emit_single(info)
    return EXIT_OK


async def _cmd_get_issue(
    client: JiraClient, args: argparse.Namespace, writer: OutputWriter
) -> int:
    issue = await client.get_issue(
        args.issue_key, fields=args.fields, expand=args.expand
    )
    writer.emit_single(issue)
    return EXIT_OK


async def _cmd_create_issue(
    client: JiraClient, args: argparse.Namespace, writer: OutputWriter
) -> int:
    try:
        body = _load_body(args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    result = await client.create_issue(body)
    writer.emit_single(result if isinstance(result, dict) else {"value": result})
    return EXIT_OK


def _holds_text(value: Any) -> bool:
    """True for a non-empty string or an ADF document with content."""

    if isinstance(value, str):
        return bool(value)
    return isinstance(value, dict) and bool(value.get("content"))


def _parse_dispositions(pairs: list[str], names: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in pairs:
        name, sep, disposition = pair.partition("=")
        if not sep or disposition not in pw.DISPOSITIONS:
            raise ValueError(f"--disposition {pair!r} must be NAME=keep|append|replace")
        if name not in names:
            raise ValueError(f"--disposition names {name!r}, which has no --field")
        out[name] = disposition
    return out


async def _read_fields(client: JiraClient, key: str, names: list[str]) -> dict[str, Any]:
    """GET the named fields as they are now."""

    issue = await client.get_issue(key, fields=",".join(names))
    fields = issue.get("fields") if isinstance(issue, dict) else None
    if not isinstance(fields, dict):
        raise JiraError(f"issue {key} returned no fields")
    if issue.get("key") != key or any(n not in fields for n in names):
        raise JiraError(f"issue {key} or its requested fields could not be verified")
    return {n: fields[n] for n in names}


async def _cmd_plan_update(client: JiraClient, args: argparse.Namespace) -> int:
    """Read-only preview: GET the fields, build the plan, save it, print the preview."""

    if not re.fullmatch(pw.JIRA_KEY, args.issue_key):
        print(
            f"error: invalid issue key: {pw.encode_text(args.issue_key, keep_newline=False)}",
            file=sys.stderr,
        )
        return EXIT_ERROR
    try:
        proposed = _parse_field_pairs(args.field)
        if not proposed:
            raise ValueError("no field named — pass --field NAME=VALUE")
        dispositions = _parse_dispositions(args.disposition, list(proposed))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    if client.flavor == "cloud":
        proposed = _adf_wrap_fields({"fields": proposed})["fields"]
    names = list(proposed)
    current = await _read_fields(client, args.issue_key, names)
    plan_fields: dict[str, dict[str, Any]] = {}
    for name in names:
        disposition = dispositions.get(name)
        if disposition is None:
            if _holds_text(current[name]):
                print(
                    f"error: field {pw.encode_text(name, keep_newline=False)} already "
                    f"holds text; choose --disposition "
                    f"{pw.encode_text(name, keep_newline=False)}=keep|append|replace",
                    file=sys.stderr,
                )
                return EXIT_ERROR
            disposition = "replace"
        plan_fields[name] = {
            "current": current[name], "proposed": proposed[name], "disposition": disposition,
        }
    plan = pw.build_plan(
        target=args.issue_key, flavor=client.flavor, base_url=client.base_url,
        method="PUT", notify=not args.no_notify, fields=plan_fields,
    )
    preview = pw.render_preview(plan)
    path = pw.write_plan_file(plan)
    print(preview)
    print(f"plan_file: {pw.encode_text(str(path), keep_newline=False)}")
    return EXIT_OK


def _matches_written_field(name: str, expected: Any, observed: Any) -> bool:
    """Compare Jira reference fields by their submitted selectors and other fields exactly."""

    selectors = {
        "assignee": {"accountId", "name"},
        "reporter": {"accountId", "name"},
        "priority": {"id", "name"},
        "issuetype": {"id", "name"},
        "resolution": {"id", "name"},
    }
    if isinstance(expected, list) and isinstance(observed, list):
        if name == "labels" and all(isinstance(v, str) for v in [*expected, *observed]):
            return sorted(observed) == sorted(expected)
        if name in {"components", "versions", "fixVersions"} and expected:
            for key in ("id", "name"):
                if all(
                    isinstance(v, dict) and set(v) == {key} and isinstance(v[key], str)
                    for v in expected
                ) and all(isinstance(v, dict) and isinstance(v.get(key), str) for v in observed):
                    return sorted(v[key] for v in expected) == sorted(v[key] for v in observed)
    if (
        name in selectors
        and isinstance(expected, dict)
        and len(expected) == 1
        and isinstance(observed, dict)
    ):
        key, value = next(iter(expected.items()))
        if key in selectors[name] and isinstance(value, str) and value:
            return observed.get(key) == value
    return json.dumps(observed, sort_keys=True) == json.dumps(expected, sort_keys=True)


async def _cmd_update_issue(
    client: JiraClient, args: argparse.Namespace
) -> int:
    """Apply an approved plan: verify, re-read, stale-check, save prior values, write once."""

    if not re.fullmatch(pw.JIRA_KEY, args.issue_key):
        print(
            f"error: invalid issue key: {pw.encode_text(args.issue_key, keep_newline=False)}",
            file=sys.stderr,
        )
        return EXIT_ERROR
    client.assert_writes_supported()
    plan = pw.load_plan(args.plan, base_url=client.base_url)
    # The one digest line: the recomputed digest, printed before any check can refuse.
    print(pw.digest_line(plan.recomputed_digest()))
    pw.preflight_folders(client.base_url, args.plan)
    verified = pw.verify_plan(plan, args.approved_digest)
    if plan.target != args.issue_key or plan.flavor != client.flavor:
        raise pw.GuardRefused("plan target or flavor differs from this command and instance")
    names = list(plan.fields)
    current = await _read_fields(client, args.issue_key, names)
    write = pw.prepare_write(verified, current, allow_lossy=args.allow_lossy)
    written = write.body["fields"]
    record = pw.build_prior_record(
        identifier=plan.target,
        plan_digest=plan.digest,
        entries=[(n, current[n], written[n]) for n in names if n in written],
    )
    # The callback only builds the coroutine, so the record is on disk (and its
    # path printed) before the awaited call sends the one write request.
    _path, send = pw.write_prior_then_call(
        client.base_url,
        record,
        lambda: client.update_issue(
            args.issue_key, write.body, notify_users=plan.notify, verified_plan=verified
        ),
        announce=lambda p: print(
            f"prior-value record: {pw.encode_text(str(p), keep_newline=False)}", file=sys.stderr,
        ),
    )
    try:
        await send
    except (JiraError, pw.GuardRefused):
        print(
            "note: the write was not verified. Inspect Jira before retrying. "
            "Prior values are saved at the record path printed above",
            file=sys.stderr,
        )
        raise
    try:
        observed = await _read_fields(client, args.issue_key, list(written))
    except JiraError as exc:
        raise JiraError("readback unavailable after write. Inspect Jira before retrying") from exc
    if any(not _matches_written_field(n, v, observed[n]) for n, v in written.items()):
        raise JiraError("fields differ on readback after write. Inspect Jira before retrying")
    print(f"ok: updated {args.issue_key} (verified by readback)", file=sys.stderr)
    return EXIT_OK


async def _cmd_plan_undo(client: JiraClient, args: argparse.Namespace) -> int:
    """Turn a saved record into an undo plan file; print only its path and digest."""

    pw.preflight_folders(client.base_url, args.record)
    record = pw.load_record(args.record)
    plan = pw.build_undo_plan(
        record, flavor=client.flavor, base_url=client.base_url, method="PUT",
        notify=not args.no_notify,
    )
    digest = pw.digest_line(plan.digest)
    path = pw.write_plan_file(plan)
    print(f"plan_file: {pw.encode_text(str(path), keep_newline=False)}")
    print(digest)
    return EXIT_OK


async def _cmd_delete_issue(
    client: JiraClient, args: argparse.Namespace
) -> int:
    if not args.yes:
        print(
            "error: delete is destructive — pass --yes to confirm.",
            file=sys.stderr,
        )
        return EXIT_ERROR
    await client.delete_issue(
        args.issue_key, delete_subtasks=args.delete_subtasks, confirm=args.yes
    )
    print(f"ok: deleted {args.issue_key}", file=sys.stderr)
    return EXIT_OK


async def _cmd_list_transitions(
    client: JiraClient, args: argparse.Namespace, writer: OutputWriter
) -> int:
    transitions = await client.list_transitions(args.issue_key)
    for t in transitions:
        writer.emit_record(t)
    writer.finish()
    return EXIT_OK


async def _cmd_transition(
    client: JiraClient, args: argparse.Namespace
) -> int:
    try:
        fields = _parse_field_pairs(args.field) if args.field else None
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    await client.transition_issue(
        args.issue_key,
        transition_id=args.transition_id,
        transition_name=args.transition_name,
        fields=fields,
    )
    label = args.transition_name or args.transition_id
    print(f"ok: transitioned {args.issue_key} → {label}", file=sys.stderr)
    return EXIT_OK


async def _cmd_comment(
    client: JiraClient, args: argparse.Namespace, writer: OutputWriter
) -> int:
    result = await client.add_comment(args.issue_key, args.body)
    writer.emit_single(result if isinstance(result, dict) else {"value": result})
    return EXIT_OK


async def _cmd_attach(
    client: JiraClient, args: argparse.Namespace, writer: OutputWriter
) -> int:
    if not args.file_path.is_file():
        print(f"error: file not found: {args.file_path}", file=sys.stderr)
        return EXIT_ERROR
    results = await client.add_attachment(args.issue_key, args.file_path)
    for r in results:
        writer.emit_record(r)
    writer.finish()
    return EXIT_OK


async def _cmd_search(
    client: JiraClient, args: argparse.Namespace, writer: OutputWriter
) -> int:
    if args.page_size <= 0 or args.page_size > 100:
        print("error: --page-size must be 1..100", file=sys.stderr)
        return EXIT_ERROR
    async for issue in client.iter_search(
        args.jql,
        fields=args.fields,
        expand=args.expand,
        page_size=args.page_size,
        limit=args.limit,
    ):
        writer.emit_record(issue)
    writer.finish()
    return EXIT_OK


async def _cmd_get_project(
    client: JiraClient, args: argparse.Namespace, writer: OutputWriter
) -> int:
    proj = await client.get_project(args.key_or_id)
    writer.emit_single(proj)
    return EXIT_OK


async def _cmd_list_projects(
    client: JiraClient, args: argparse.Namespace, writer: OutputWriter
) -> int:
    async for proj in client.iter_projects(
        query=args.query, page_size=args.page_size, limit=args.limit
    ):
        writer.emit_record(proj)
    writer.finish()
    return EXIT_OK


async def _cmd_get_user(
    client: JiraClient, args: argparse.Namespace, writer: OutputWriter
) -> int:
    if not (args.account_id or args.username or args.key):
        print(
            "error: provide --account-id (cloud) or --username/--key (server).",
            file=sys.stderr,
        )
        return EXIT_ERROR
    user = await client.get_user(
        account_id=args.account_id, username=args.username, key=args.key
    )
    writer.emit_single(user)
    return EXIT_OK


async def _cmd_list_users(
    client: JiraClient, args: argparse.Namespace, writer: OutputWriter
) -> int:
    async for user in client.iter_users(
        args.query, page_size=args.page_size, limit=args.limit
    ):
        writer.emit_record(user)
    writer.finish()
    return EXIT_OK


async def _cmd_raw(
    client: JiraClient, args: argparse.Namespace, writer: OutputWriter
) -> int:
    params: dict[str, str] = {}
    for pair in args.param:
        if "=" not in pair:
            print(f"error: --param {pair!r} must be KEY=VALUE", file=sys.stderr)
            return EXIT_ERROR
        k, v = pair.split("=", 1)
        params[k] = v
    body: Any = None
    if args.data_file is not None:
        body = json.loads(args.data_file.read_text("utf-8"))
    result = await client.raw(
        args.method, args.path, params=params or None, json_body=body
    )
    if isinstance(result, list):
        for item in result:
            writer.emit_record(item if isinstance(item, dict) else {"value": item})
        writer.finish()
    elif isinstance(result, dict):
        writer.emit_single(result)
    elif result is None:
        print("(no content)", file=sys.stderr)
    else:
        writer.emit_single({"value": result})
    return EXIT_OK


# --- output writer ---------------------------------------------------------


class OutputWriter:
    """Streams records in json / jsonl / csv."""

    def __init__(self, fmt: str, output: Path | None) -> None:
        self._fmt = fmt
        self._path = output
        self._fh = (
            output.open("w", encoding="utf-8", newline="") if output else sys.stdout
        )
        self._close = output is not None
        self._buffer: list[dict] = []
        self._csv_writer: csv.DictWriter | None = None
        self._csv_fields: set[str] = set()
        self._csv_warned: set[str] = set()

    def emit_single(self, record: dict) -> None:
        if self._fmt == "json":
            json.dump(record, self._fh, indent=2, default=str)
            self._fh.write("\n")
        elif self._fmt == "jsonl":
            self._fh.write(json.dumps(record, default=str) + "\n")
        elif self._fmt == "csv":
            self._write_csv_row(record)

    def emit_record(self, record: dict) -> None:
        if self._fmt == "json":
            self._buffer.append(record)
        elif self._fmt == "jsonl":
            self._fh.write(json.dumps(record, default=str) + "\n")
        elif self._fmt == "csv":
            self._write_csv_row(record)

    def finish(self) -> None:
        if self._fmt == "json":
            json.dump(self._buffer, self._fh, indent=2, default=str)
            self._fh.write("\n")

    def _write_csv_row(self, record: dict) -> None:
        if self._csv_writer is None:
            self._csv_fields = set(record.keys())
            self._csv_writer = csv.DictWriter(
                self._fh,
                fieldnames=list(record.keys()),
                extrasaction="ignore",
                quoting=csv.QUOTE_MINIMAL,
            )
            self._csv_writer.writeheader()
        else:
            # Warn (once per key) when a row has keys that aren't in the
            # CSV header. DictWriter with extrasaction="ignore" will
            # silently drop them, which is silent data loss the user
            # needs to know about. Cleanly switching to a wider header
            # mid-stream isn't possible in CSV; the user should rerun
            # with --format jsonl or pass --fields to pin the schema.
            extras = set(record.keys()) - self._csv_fields - self._csv_warned
            if extras:
                self._csv_warned |= extras
                print(
                    f"warning: CSV header was fixed from the first row; "
                    f"these keys appear in later rows and will be omitted: "
                    f"{', '.join(sorted(extras))}. Use --format jsonl for "
                    f"a complete export, or pass --fields to pin the "
                    f"schema explicitly.",
                    file=sys.stderr,
                )
        self._csv_writer.writerow(
            {k: _csv_scalar(v) for k, v in record.items()}
        )

    def close(self) -> None:
        if self._close:
            self._fh.close()


def _csv_scalar(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return str(value)
    return json.dumps(value, default=str)


# --- entrypoint ------------------------------------------------------------


async def _run(args: argparse.Namespace) -> int:
    # Auth selector: an sso-config.toml with auth_default = "sso-cookie"
    # routes to the cookie path; absent or "creds" → today's token path unchanged.
    try:
        auth_path, sso_config = _select_auth_path()
    except ImportError as exc:
        # An old pinned `credbroker` shadows the vendored floor, and the loader's
        # `from credbroker import (…, validate_sso_profile)` fails on a name the
        # old release does not export. This is the *first* thing an out-of-date
        # install hits, before the feature-detect below ever runs, so it gets the
        # same upgrade remediation rather than a raw ImportError naming an
        # internal path.
        #
        # Reachable on the SSO-cookie path only: `load_sso_config` returns before
        # its credbroker import when `auth_default` is absent or `creds`, so the
        # token path cannot land here.
        if "credbroker" in str(exc) or getattr(exc, "name", "") == "credbroker":
            # Fixed text, cause chained rather than interpolated: the raw
            # ImportError names an installed-package path.
            log.debug("credbroker import failed", exc_info=exc)
            print(
                _credbroker_floor_error()
                or (
                    "error: the installed credbroker does not provide the SSO "
                    f"surface this skill needs; run: python -m pip install "
                    f"--upgrade 'credbroker>={_CREDBROKER_FLOOR}'"
                ),
                file=sys.stderr,
            )
        else:
            print(f"error: {exc}", file=sys.stderr)
        return EXIT_USER_ACTION
    except Exception as exc:  # noqa: BLE001 — malformed SSO config → fail closed
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USER_ACTION

    intake_policy: IntakeRequestPolicy | None = None
    if args.intake_profile is not None:
        if args.insecure:
            print(
                "error: --insecure is incompatible with tracker intake",
                file=sys.stderr,
            )
            return EXIT_USER_ACTION
        try:
            destination = (
                sso_config.base_url
                if auth_path == "sso-cookie"
                else load_base_url()
            )
            intake_policy = IntakeRequestPolicy.from_profile(
                args.intake_profile, destination
            )
        except AuthError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USER_ACTION

    # `--register` only means anything on the SSO-cookie path. On the token
    # path it parsed and was ignored, so the operator got `ok: connected …` and
    # exit 0 with no capture — a silent no-op on the one command whose whole
    # purpose is capturing a session.
    if getattr(args, "register", False) and auth_path != "sso-cookie":
        print(
            "error: --register applies to SSO-cookie auth only; this instance "
            "is on the token path. Set auth_default = \"sso-cookie\" in "
            "references/sso-config.toml first.",
            file=sys.stderr,
        )
        return EXIT_USER_ACTION

    # `check` on the SSO-cookie path routes to its own handler *before* the
    # shared construction below. That construction runs for every subcommand, so
    # recovering inside it would recapture on a `get-issue` too. Every other
    # command keeps today's path unchanged.
    if (
        auth_path == "sso-cookie"
        and args.command == "check"
        and intake_policy is None
    ):
        floor_error = _credbroker_floor_error()
        if floor_error is not None:
            print(floor_error, file=sys.stderr)
            return EXIT_USER_ACTION
        return await _cmd_check_sso(sso_config, args)

    if args.command == "cluster-ticket" and (args.insecure or auth_path == "sso-cookie"):
        print("error: cluster-ticket requires a TLS-verified token connection", file=sys.stderr)
        return EXIT_USER_ACTION

    try:
        if auth_path == "sso-cookie":
            if args.insecure:
                # The boundary is "warn whenever it fires *or is ignored*", so
                # the notice cannot be scoped to `check`: every subcommand on
                # this path ignores the flag.
                print(
                    "warning: --insecure is ignored on the SSO-cookie path (the "
                    "session cookie is a bearer secret; TLS verification stays on).",
                    file=sys.stderr,
                )
            client = JiraClient.from_sso_cookies(
                sso_config, intake_policy=intake_policy
            )
        else:
            if args.insecure:
                # The credentialed-skill contract requires this whenever the flag fires; the token
                # path was silent.
                print(
                    "warning: --insecure disables TLS certificate verification "
                    "for this invocation.",
                    file=sys.stderr,
                )
            credentials = load_credentials()
            client = JiraClient(
                credentials,
                verify_tls=not args.insecure,
                intake_policy=intake_policy,
            )
    except AuthError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USER_ACTION

    writer = OutputWriter(args.format, args.output)
    try:
        async with client:
            cmd = args.command
            if cmd == "check":
                return await _cmd_check(client)
            if cmd == "whoami":
                return await _cmd_whoami(client, writer)
            if cmd == "get-issue":
                return await _cmd_get_issue(client, args, writer)
            if cmd == "cluster-ticket":
                return await _cmd_cluster_ticket(client, args, writer)
            if cmd == "create-issue":
                return await _cmd_create_issue(client, args, writer)
            if cmd == "plan-update":
                return await _cmd_plan_update(client, args)
            if cmd == "update-issue":
                return await _cmd_update_issue(client, args)
            if cmd == "plan-undo":
                return await _cmd_plan_undo(client, args)
            if cmd == "delete-issue":
                return await _cmd_delete_issue(client, args)
            if cmd == "list-transitions":
                return await _cmd_list_transitions(client, args, writer)
            if cmd == "transition":
                return await _cmd_transition(client, args)
            if cmd == "comment":
                return await _cmd_comment(client, args, writer)
            if cmd == "attach":
                return await _cmd_attach(client, args, writer)
            if cmd == "search":
                return await _cmd_search(client, args, writer)
            if cmd == "get-project":
                return await _cmd_get_project(client, args, writer)
            if cmd == "list-projects":
                return await _cmd_list_projects(client, args, writer)
            if cmd == "get-user":
                return await _cmd_get_user(client, args, writer)
            if cmd == "list-users":
                return await _cmd_list_users(client, args, writer)
            if cmd == "raw":
                return await _cmd_raw(client, args, writer)
            print(f"error: unknown command {cmd!r}", file=sys.stderr)
            return EXIT_ERROR
    except AuthError as exc:
        print(f"auth error: {exc}", file=sys.stderr)
        return EXIT_USER_ACTION
    except pw.GuardRefused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return EXIT_GUARD
    except JiraError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    finally:
        writer.close()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    _reject_token_on_cli(argv)
    parser = _build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # Top-level catch-all: no exception escapes as a traceback. `except
    # Exception` deliberately does NOT catch SystemExit / KeyboardInterrupt
    # (BaseException) — argparse usage exits and Ctrl-C (130) pass through.
    try:
        import asyncio  # lazy: avoids asyncio IOCP probe on Windows before --help runs
        return asyncio.run(_run(args))
    except Exception as exc:  # noqa: BLE001 — intentional functional catch-all
        name = type(exc).__name__
        if name == "Tier2HardFailError":
            sys.stderr.write(
                f"error: OS keyring unavailable ({name}); set JIRA_API_TOKEN "
                "via env or the dotfile, or run `credential-setup`.\n"
            )
        else:
            # Never echo str(exc) on the unexpected path — it may carry a
            # token-shaped value. Print the type only.
            sys.stderr.write(f"error: unexpected {name}; report this if it persists.\n")
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
