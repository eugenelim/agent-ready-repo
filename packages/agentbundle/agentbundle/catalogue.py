"""Catalogue URI resolver — T5 deliverable, reused by T6/T8/T11/T12.

Accepts:
  - Local relative or absolute paths.
  - Hosted HTTPS Git repositories on GitHub, GitLab, or Bitbucket Cloud.

For GitLab and Bitbucket Cloud, Git fetches the requested ref. For GitHub the resolver:
  1. Parses owner, repo, and optional ref.
  2. Constructs a GitHub archive URL (tag, branch, or SHA — tried in
     that order by a light heuristic: tags contain only ``v`` + semver
     chars or no slash; SHAs are exactly 40 hex chars; everything else
     is a branch).
  3. Fetches the public archive with urllib. On an access-related HTTP
     status it tries the same repository through the user's Git credentials.
  4. Extracts with ``tarfile`` into a per-call tempdir and returns the
     inner ``<repo>-<ref>/`` directory.

``git+ssh://`` URIs raise ``CatalogueError`` immediately — SSH is
deferred to v1.1.

Unreachable URLs raise ``CatalogueError`` with the tarball URL in the
message so the caller can report exactly what was attempted.

TLS trust is delegated to ``system_trust.py``: the fetch honours the
corporate CA-bundle environment variables, and a certificate-verification
failure is retried exactly once against operating-system trust anchors,
announced on stderr. Verification is never weakened on any path.

"""

from __future__ import annotations

import atexit
import contextlib
import contextvars
import gzip
import os
import re
import shutil
import ssl
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path

# A black-holing corporate proxy accepts the connection and never answers, so an
# unbounded fetch hangs forever rather than failing. The value matches
# https_catalogue._HTTP_TIMEOUT deliberately: both fetch archives over the same
# networks, and one number is easier to reason about than two. urllib applies it
# per socket operation, not to the whole transfer, so a large archive on a slow
# link is unaffected — only 30s of silence trips it.
_FETCH_TIMEOUT_S = 30

_SSH_PREFIX = "git+ssh://"
_HTTPS_PREFIX = "git+https://"

# Only GitLab supports nested namespaces. The host and each repository path
# segment must be literal, with no userinfo, port, query, or URL escapes.
_HTTPS_RE = re.compile(
    r"git\+https://(?P<host>github\.com|gitlab\.com|bitbucket\.org)/"
    r"(?P<path>(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+?)(?:\.git)?(?:@(?P<ref>[^@]+))?"
)

# A SHA is exactly 40 lowercase hex digits (or 7–40 for abbreviated SHAs;
# we accept the full pattern only to keep the heuristic simple).
_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")


class CatalogueError(ValueError):
    """Raised when a catalogue URI cannot be resolved.

    ``code`` and ``remediation`` are optional so the direct route can carry a
    registered diagnostic code and its recovery text on the same exception the
    catalogue route already raises.  The string form stays exactly the message,
    so the sixty-one existing raise sites and every ``pytest.raises(match=...)``
    assertion against them are unaffected by the added fields.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        remediation: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.remediation = remediation


def resolve_catalogue(uri: str) -> Path:
    """Resolve *uri* to a local directory rooted at the catalogue.

    Returns a ``Path`` to the local directory. For ``git+https://`` URIs
    the path lives inside a per-call tempdir registered with ``atexit``
    so it's removed at process exit — see ``_resolve_https``. Callers
    must not assume the directory survives past process termination.
    """
    if uri.startswith(_SSH_PREFIX):
        raise CatalogueError(
            "SSH git URLs deferred to v1.1; use https or local path."
        )

    # Explicit reject for http:// variants — layer-1 explicit arg bypasses
    # _is_valid_source, so we must guard here to avoid silent local-path fallback.
    if uri.startswith(("catalogue+http://", "archive+http://")):
        raise CatalogueError(
            "HTTPS-only: catalogue+http:// and archive+http:// are not supported; "
            "use catalogue+https:// or archive+https://"
        )

    # Dispatch new HTTPS catalogue schemes
    if uri.startswith(("catalogue+https://", "archive+https://")):
        from agentbundle.https_catalogue import fetch_catalogue_archive
        return fetch_catalogue_archive(uri)

    if uri.startswith(_HTTPS_PREFIX):
        return _resolve_https(uri)

    # Local path — relative or absolute.
    return Path(uri)


def resolve_git_ref(uri: str) -> str | None:
    """Return the ref a ``git+https://`` URI names, or ``None`` for any other form.

    A missing ``@<ref>`` suffix resolves to ``"main"`` — the same default
    ``_resolve_https`` fetches against, so this is the one parse both the
    fetch and the pin read, rather than two parses that could
    disagree. A local path and the digest-bearing ``archive+https://`` and
    ``catalogue+https://`` schemes don't name a ref at all, so each of those
    resolves to ``None``.
    """
    parsed = _parse_git_uri(uri)
    return parsed[2] if parsed else None


def _parse_git_uri(uri: str) -> tuple[str, str, str] | None:
    """Parse a hosted catalogue URI into host, repository path, and revision."""
    match = _HTTPS_RE.fullmatch(uri)
    if not match:
        return None
    host, path, ref = match.groups()
    parts = path.split("/")
    if any(part in {".", ".."} for part in parts) or (host != "gitlab.com" and len(parts) != 2):
        return None
    return host, path, ref or "main"


def _resolve_https(uri: str) -> Path:
    parsed = _parse_git_uri(uri)
    if not parsed:
        raise CatalogueError(
            "Cannot parse git+https URI. Expected git+https://<host>/<owner>/<repo>[@<ref>] "
            "on github.com, gitlab.com, or bitbucket.org."
        )
    host, path, ref = parsed
    remote = f"https://{host}/{path}.git"
    tmpdir = Path(tempfile.mkdtemp(prefix="agentbundle-catalogue-"))
    # Best-effort cleanup at process exit — atexit handlers run on normal
    # interpreter shutdown; for crash paths the OS reaps /tmp eventually.
    atexit.register(shutil.rmtree, str(tmpdir), True)
    if host != "github.com":
        _fetch_with_git(remote, ref, tmpdir)
        return tmpdir
    owner, repo = path.split("/")
    tarball_url = _github_archive_url(owner, repo, ref)
    try:
        _fetch_and_extract(tarball_url, tmpdir)
    except CatalogueError as exc:
        cause = exc.__cause__
        if not isinstance(cause, urllib.error.HTTPError) or cause.code not in (401, 403, 404):
            raise
        _fetch_with_git(remote, ref, tmpdir)
        return tmpdir
    # The GitHub archive extracts to <repo>-<ref>/ (with '/' → '-' in SHAs).
    return _find_inner_dir(tmpdir)


def _git_protocols(command: list[str], work: str, env: dict[str, str]) -> str:
    """Intersect Git's configured transport policy with the catalogue allowlist."""
    result = subprocess.run(  # nosec B603 -- fixed executable and list-form arguments
        [*command, "config", "--null", "--get-regexp", r"^protocol(\.(https|ssh))?\.allow$"],
        cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, timeout=120, check=False,
    )
    # git config exits 1 for no matching keys. Later values at higher config
    # precedence replace earlier entries, and a protocol-specific policy wins.
    if result.returncode != 1:
        result.check_returncode()
    settings = {}
    for entry in result.stdout.split(b"\0"):
        if entry:
            key, _, value = entry.partition(b"\n")
            settings[key] = value.lower()
    allowed = env.get("GIT_ALLOW_PROTOCOL", "https:ssh").split(":")
    from_user = env.get("GIT_PROTOCOL_FROM_USER", "1").lower() in {"1", "yes", "on", "true"}
    protocols = []
    for protocol in ("https", "ssh"):
        key = f"protocol.{protocol}.allow".encode("ascii")
        policy = settings.get(key, settings.get(b"protocol.allow", b"always"))
        if protocol in allowed and (policy == b"always" or (policy == b"user" and from_user)):
            protocols.append(protocol)
    return ":".join(protocols)


def _fetch_with_git(remote: str, ref: str, dest: Path) -> None:
    """Export the requested revision without checking out files or running hooks."""
    # fetch accepts refspecs, including wildcard and destination refs. A
    # catalogue selects exactly one remote ref and never specifies a destination.
    if ref.startswith(("-", "+", "^")) or any(c in ref for c in ":*?[]~^\\") or any(
        ord(c) <= 32 or ord(c) == 127 for c in ref
    ):
        raise CatalogueError("Invalid Git catalogue ref.")
    git = shutil.which("git")
    if not git:
        raise CatalogueError("Install Git to access this catalogue with your Git credentials.")

    env = os.environ.copy()
    # A caller running from a hook or alternate worktree may export these.
    # The new repository must own every object, ref, and configuration write.
    for key in (
        "GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE",
        "GIT_SHALLOW_FILE", "GIT_QUARANTINE_PATH",
    ):
        env.pop(key, None)
    env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    command = [git, "-c", f"core.hooksPath={os.devnull}"]
    with tempfile.TemporaryDirectory(prefix="agentbundle-git-") as work:
        try:
            subprocess.run(  # nosec B603 -- fixed executable and arguments
                [*command, "init", "--bare", "--template=", "."], cwd=work, env=env,
                check=True, timeout=120, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            env["GIT_ALLOW_PROTOCOL"] = _git_protocols(command, work, env)
            for arguments in (
                ["fetch", "--depth=1", "--no-tags", "--no-recurse-submodules", "--", remote, ref],
                ["archive", "--format=tar", "--output=catalogue.tar", "FETCH_HEAD"],
            ):
                subprocess.run(  # nosec B603 -- fixed executable and list-form arguments
                    [*command, *arguments], cwd=work, env=env, check=True, timeout=120,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            with tarfile.open(Path(work) / "catalogue.tar", mode="r:") as archive:
                archive.extractall(path=dest, filter="data")
        except (OSError, subprocess.SubprocessError, tarfile.TarError) as exc:
            raise CatalogueError(
                "Git could not fetch the catalogue. Check the repository, ref, "
                "and access for the active Git account. Use the full SHA when selecting a commit."
            ) from exc


def _ref_type(ref: str) -> str:
    """Heuristically classify a ref as 'tag', 'sha', or 'branch'.

    The plan specifies: try tag, then branch, then SHA order — but we
    need to pick exactly one URL at construction time because the caller
    doesn't retry across URL forms (the tarball fetch either succeeds or
    raises ``CatalogueError``).

    Heuristic:
      - Exactly 40 lowercase hex chars → SHA.
      - Looks like a version tag (optional 'v' + digits/dots, e.g. v1.0
        or 1.0.0) → tag.
      - Anything else → branch.

    This matches the plan's examples: ``v1.0`` → tag, ``main`` → branch,
    ``deadbeef`` (7 chars) or a full 40-char SHA → sha.

    Abbreviated SHAs (7–39 chars, all hex) are treated as SHA because
    that's the most likely intent and ``archive/<sha>`` accepts prefixes.
    """
    if _SHA_RE.match(ref):
        return "sha"
    # Version tag pattern: optional 'v', one or more numeric segments
    if re.match(r"^v?\d+(\.\d+)*$", ref):
        return "tag"
    return "branch"


def _github_archive_url(owner: str, repo: str, ref: str) -> str:
    rtype = _ref_type(ref)
    if rtype == "tag":
        return f"https://github.com/{owner}/{repo}/archive/refs/tags/{ref}.tar.gz"
    if rtype == "branch":
        return f"https://github.com/{owner}/{repo}/archive/refs/heads/{ref}.tar.gz"
    # SHA
    return f"https://github.com/{owner}/{repo}/archive/{ref}.tar.gz"


def _install_certificates_hint() -> str | None:
    """The python.org certificate-setup command, with the real version in it.

    Printing a literal "Python 3.x" placeholder means the adopter cannot paste
    what they are shown — and the adopters who see this message are the ones who
    least need an extra substitution step. Returns ``None`` when the script is
    not present, which is the signal that this interpreter is not a python.org
    framework build and the advice would be wrong.
    """
    minor = f"{sys.version_info.major}.{sys.version_info.minor}"
    script = Path(f"/Applications/Python {minor}/Install Certificates.command")
    if script.is_file():
        return f'open "{script}"'
    return None


def _is_cert_verification_failure(exc: BaseException) -> bool:
    """True when *exc* is a certificate-verification failure.

    ``urlopen`` never lets ``ssl.SSLCertVerificationError`` escape directly — it
    wraps it in ``URLError.reason`` — so matching the bare exception type would
    silently never fire the fallback. Both shapes are accepted.
    """
    if isinstance(exc, ssl.SSLCertVerificationError):
        return True
    reason = getattr(exc, "reason", None)
    return isinstance(reason, ssl.SSLCertVerificationError)


def _verification_failure_message(
    url: str,
    detail: object,
    *,
    fallback_note: str,
    offer_opt_out: bool = True,
    empty_store: bool = False,
) -> str:
    """Explain a verification failure in terms of the adopter's next action.

    A raw OpenSSL string tells an adopter behind a TLS-inspecting proxy nothing
    they can act on, which is how this failure reaches a maintainer instead of
    being self-served.

    *fallback_note* keeps the diagnosis honest — the caller states what actually
    happened to the operating-system fallback, because claiming the anchors were
    exhausted when they were never consulted sends the adopter after the wrong
    cause. *offer_opt_out* is false once the adopter has already opted out, so
    the message never advises setting a variable that is already set.
    """
    host = urllib.parse.urlsplit(url).netloc

    # Numbered at render time: the empty-store step only appears when it applies,
    # and a hardcoded list would misnumber every step after it.
    steps: list[str] = []
    if empty_store:
        # Almost certainly, not certainly: a populated capath is excluded before
        # we get here, but the store could still be empty *and* the network
        # inspected.
        hint = _install_certificates_hint() if sys.platform == "darwin" else None
        if hint:
            remedy = (
                f"       {hint}\n"
                "     Or point it at the system bundle:\n"
                "       export SSL_CERT_FILE=/etc/ssl/cert.pem"
            )
        elif sys.platform == "darwin":
            remedy = "       export SSL_CERT_FILE=/etc/ssl/cert.pem"
        else:
            remedy = (
                "       install your certificate authorities into this "
                "interpreter's trust\n"
                "     store, or set SSL_CERT_FILE to a PEM bundle containing them"
            )
        steps.append(
            "This Python trusts ZERO certificate authorities, so every HTTPS\n"
            "     request from it fails — almost certainly not a corporate-proxy\n"
            "     problem. Fix the interpreter's trust store:\n" + remedy
        )
    steps += [
        "Install from a local clone — needs no HTTPS at all:\n"
        "       git clone <catalogue-repo> && agentbundle install --pack "
        "<pack> ./<clone>",
        "Ask your IT team for the corporate CA bundle, then:\n"
        "       export AGENTBUNDLE_CA_BUNDLE=/path/to/corporate-ca.pem",
        "Check whether a different Python already trusts this network. "
        "Interpreters\n"
        "     do not share a certificate store, so one may work where another "
        "fails:\n"
        '       python3 -c "import ssl; print(ssl.get_default_verify_paths())"\n'
        "     Run that under each python3 on your PATH. If one differs and "
        "works, point\n"
        "     SSL_CERT_FILE at its cafile. Creating a virtualenv does NOT "
        "change trust —\n"
        "     a venv inherits its base interpreter's store unchanged.",
        "Confirm your proxy allows every host in the redirect chain. A "
        "GitHub\n"
        "     archive fetch redirects github.com to codeload.github.com; an "
        "allowlist\n"
        "     permitting only the first host fails here even once "
        "certificates work.",
    ]
    if offer_opt_out:
        steps.append(
            "Set AGENTBUNDLE_NO_SYSTEM_TRUST=1 to see the raw verification error."
        )
    body = "\n\n".join(f"  {n}. {s}" for n, s in enumerate(steps, start=1))

    if empty_store:
        diagnosis = (
            f"The certificate for {host} could not be verified. {fallback_note}"
        )
    else:
        diagnosis = (
            f"The certificate for {host} could not be verified. {fallback_note} On "
            "a corporate network this usually means a TLS-inspecting proxy "
            "re-signs traffic with a private root CA that Python does not read."
        )
    return (
        f"Failed to fetch catalogue archive: {url} — {detail}\n"
        "\n"
        f"{diagnosis}\n"
        "\n"
        "Troubleshooting, cheapest first:\n"
        "\n"
        f"{body}"
    )


def _system_trust_module():
    """Import ``system_trust`` lazily.

    Deferred to avoid a circular import — ``system_trust`` raises ``CatalogueError``.
    """
    from agentbundle import system_trust

    return system_trust


INTERCEPTED_TRANSPORT_ERRORS: tuple[type[BaseException], ...] = (
    # `URLError` is listed rather than `HTTPError` because the latter subclasses
    # it; both arrive here. `OSError` covers a connect-time failure raised
    # outside urllib's wrapping. The archive-decode errors are intercepted so a
    # corrupt or bomb-shaped payload is observable through this one seam rather
    # than escaping past it uncaught.
    urllib.error.URLError,
    ssl.SSLError,
    TimeoutError,
    tarfile.TarError,
    gzip.BadGzipFile,
)
# Deliberately NOT a bare `OSError`. The catalogue attempt body extracts as well
# as fetches, so intercepting every `OSError` reported a local `ENOSPC` or
# `EACCES` during extraction as "Failed to fetch catalogue archive", sending the
# reader after a network fault that never happened. `URLError`, `ssl.SSLError`,
# and `TimeoutError` are the OSError subclasses the transport actually raises.


@dataclass(frozen=True)
class TransportAttempt:
    """What one transport attempt did, classified but not interpreted.

    This carries the originating exception rather than an outcome enum, and the
    reason is worth recording because three narrower designs were tried first.
    A three-valued enum could not separate a non-certificate TLS failure from a
    socket timeout; a four-valued one still could not separate a non-2xx HTTP
    status, because `urllib.error.HTTPError` subclasses `urllib.error.URLError`
    and lands in the same `except` arm. Every added value left the next
    collapse, so the caller receives the exception and classifies it directly.
    """

    ok: bool
    exception: BaseException | None = None
    certificate_failure: bool = False
    anchors: str | None = None
    empty_store: bool = False
    system_trust_disabled: bool = False


_SYSTEM_TRUST_RETRY_BLOCKED: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "agentbundle_system_trust_retry_blocked", default=False
)


@contextlib.contextmanager
def system_trust_retry_blocked() -> Generator[None]:
    """Within this block a certificate failure is never retried on system anchors.

    For a best-effort lookup whose stderr is discarded on failure: a widened-trust
    retry announces itself on stderr, and that notice must never be swallowed. The
    classifier then reports the failure as if the adopter had opted out.
    """
    token = _SYSTEM_TRUST_RETRY_BLOCKED.set(True)
    try:
        yield
    finally:
        _SYSTEM_TRUST_RETRY_BLOCKED.reset(token)


def classify_transport_attempt(
    attempt: Callable[[ssl.SSLContext], None],
) -> TransportAttempt:
    """Run *attempt* against the default context and classify the result.

    The single shared entry point for both the catalogue and direct routes. It
    **never raises and never formats a message**: message construction stays
    per-route so each caller renders its own diagnostic and applies its own
    escaping to any transport detail. Resolving the trust anchors here — before
    any caller announces anything — is deliberate: on a platform with no
    administrator trust store to read, a second connection against an identical
    context is pure noise, and telling the adopter the anchors "did not complete
    the chain" sends them after the wrong cause.
    """

    system_trust = _system_trust_module()
    try:
        attempt(system_trust.build_context())
    except INTERCEPTED_TRANSPORT_ERRORS as exc:
        if not _is_cert_verification_failure(exc):
            return TransportAttempt(ok=False, exception=exc)
        if _SYSTEM_TRUST_RETRY_BLOCKED.get() or system_trust.system_trust_disabled():
            return TransportAttempt(
                ok=False,
                exception=exc,
                certificate_failure=True,
                system_trust_disabled=True,
            )
        empty_store = system_trust.default_store_is_empty()
        anchors = system_trust.system_anchor_pem(include_public_roots=empty_store)
        return TransportAttempt(
            ok=False,
            exception=exc,
            certificate_failure=True,
            anchors=anchors or None,
            empty_store=empty_store,
        )
    return TransportAttempt(ok=True)


def _fetch_and_extract(url: str, dest: Path) -> None:
    system_trust = _system_trust_module()

    def attempt(context: ssl.SSLContext) -> None:
        # Buffer to a seekable temporary file rather than extracting straight
        # from the response, because "r|gz" is forward-only and that breaks on
        # Windows. A catalogue carries symlinks (CLAUDE.md -> AGENTS.md); when
        # os.symlink is unavailable — the default on Windows without Developer
        # Mode or SeCreateSymbolicLink — tarfile falls back to copying the link
        # target, which means re-reading a member the stream has already passed.
        # On a forward-only stream that raises
        # "seeking backwards is not allowed"; "r:gz" over a real file lets the
        # fallback do its job. Observed in the field on Windows; macOS and Linux
        # never hit it because os.symlink succeeds there.
        #
        # B310: constant github.com archive base assembled from parsed owner/repo/ref.
        with urllib.request.urlopen(  # nosec B310
            url, timeout=_FETCH_TIMEOUT_S, context=context
        ) as resp, tempfile.TemporaryFile() as spool:
            shutil.copyfileobj(resp, spool)
            spool.seek(0)
            with tarfile.open(fileobj=spool, mode="r:gz") as tf:
                # filter="data" rejects unsafe members (absolute paths, ..
                # links, devices, setuid bits) — Python 3.12+ default but
                # explicit for 3.11 compatibility and to silence the 3.14
                # DeprecationWarning. Path-jail is belt; this is braces.
                tf.extractall(path=dest, filter="data")

    # One shared classifier for both routes; message construction stays here.
    outcome = classify_transport_attempt(attempt)
    if outcome.ok:
        return
    exc = outcome.exception
    assert exc is not None, "a non-ok attempt always carries its exception"
    if isinstance(exc, tarfile.TarError | gzip.BadGzipFile):
        raise CatalogueError(f"Failed to extract tarball from {url}: {exc}") from exc
    detail = getattr(exc, "reason", None) or exc
    if not outcome.certificate_failure:
        raise CatalogueError(
            f"Failed to fetch catalogue archive: {url} — {detail}"
        ) from exc
    if outcome.system_trust_disabled:
        raise CatalogueError(
            _verification_failure_message(
                url,
                detail,
                fallback_note=(
                    "The operating-system trust fallback was not attempted, "
                    "because AGENTBUNDLE_NO_SYSTEM_TRUST is set."
                ),
                offer_opt_out=False,
            )
        ) from exc
    # Resolve the anchors BEFORE announcing anything. On a platform with no
    # administrator trust store to read, a second connection against an
    # identical context would be pure noise, and claiming the anchors "did
    # not complete the chain" would send the adopter after the wrong cause.
    # An interpreter with an empty trust store is a different fault from an
    # inspected network: nothing verifies, and the administrator keychain
    # alone cannot repair it because it holds private roots, not public ones.
    # Observed in the field on a python.org macOS build whose
    # Install Certificates.command was never run.
    empty_store = outcome.empty_store
    anchors = outcome.anchors
    if not anchors:
        # Two different causes, and conflating them misdirects the adopter.
        # Off macOS the fallback does not apply at all. *On* macOS it applied
        # and found an empty administrator keychain, which means the
        # authority is installed somewhere this deliberately does not read.
        if sys.platform == "darwin":
            note = (
                "The administrator keychain holds no certificates to retry "
                "with, so the authority is likely installed somewhere else — "
                "a login keychain, or an application's own store. Only "
                "/Library/Keychains/System.keychain is read, because it is "
                "the one store that requires administrator rights to write."
            )
        elif system_trust.running_under_wsl():
            # True on WSL but not on Windows, and the distinction is the
            # whole point: Windows needs no fallback (Python reads the CA
            # and ROOT stores and honours per-certificate trust settings),
            # while a WSL distribution reports linux and inherits none of
            # it. The generic linux message is accurate and useless here —
            # it does not name the cause the adopter can act on.
            note = (
                "No operating-system trust anchors were consulted: this is a "
                "WSL distribution, which keeps its own trust store separate "
                "from Windows'. A certificate authority pushed to Windows by "
                "Group Policy or Intune is not visible here until it is "
                "installed into the distribution as well — export the "
                "authority to a .crt, place it in "
                "/usr/local/share/ca-certificates/, and run "
                "`sudo update-ca-certificates`."
            )
        else:
            note = (
                f"No operating-system trust anchors were consulted on "
                f"{sys.platform}: the automatic fallback is macOS-only, "
                "because macOS is the only platform where Python ignores "
                "the operating system's trust store."
            )
        raise CatalogueError(
            _verification_failure_message(
                url, detail, fallback_note=note, empty_store=empty_store
            )
        ) from exc
    retry_with_system_trust(url, dest, attempt, anchors, empty_store=empty_store)


def retry_with_system_trust(
    url: str,
    dest: Path,
    attempt: Callable[[ssl.SSLContext], None],
    anchors: str,
    *,
    empty_store: bool = False,
) -> None:
    """Retry *attempt* once against operating-system trust *anchors*.

    Announced on stderr unconditionally: a trust decision the adopter cannot see
    is a trust decision they cannot audit. Bounded at one extra attempt, reached
    only for a certificate-verification failure — never a timeout, DNS failure,
    or HTTP error — and only when *anchors* actually exist, so the notice never
    describes work that did not happen.
    """
    system_trust = _system_trust_module()
    host = urllib.parse.urlsplit(url).netloc
    if empty_store:
        # Recovering the fetch is not the same as fixing the interpreter: the
        # anchors are loaded in memory for this process only. Saying so is the
        # difference between a one-off rescue and quietly masking a broken
        # Python that will fail the adopter's next pip or requests call.
        # Name the wider trust set explicitly. The narrow decision was already
        # auditable; this one adds a public root set on top, and a trust decision
        # the adopter cannot see is one they cannot audit.
        extra = (
            "the administrator keychain plus the system public certificate "
            "bundle" if sys.platform == "darwin" else "operating-system trust anchors"
        )
        hint = _install_certificates_hint() if sys.platform == "darwin" else None
        if hint:
            fix = f"  {hint}\n  (or: export SSL_CERT_FILE=/etc/ssl/cert.pem)"
        elif sys.platform == "darwin":
            fix = "  export SSL_CERT_FILE=/etc/ssl/cert.pem"
        else:
            fix = (
                "  install your certificate authorities into this interpreter's\n"
                "  trust store, or set SSL_CERT_FILE to a PEM bundle"
            )
        print(
            f"agentbundle: this Python trusts no certificate authorities, so "
            f"verification failed for {host}. Retrying against {extra} — this "
            "rescues the install but does not fix the interpreter, so every "
            "other tool will keep failing. To stop that:\n" + fix,
            file=sys.stderr,
        )
    else:
        print(
            f"agentbundle: certificate verification failed for {host}; "
            "retrying with operating-system trust anchors",
            file=sys.stderr,
        )
    if empty_store:
        exhausted = (
            "This Python trusts no certificate authority at all — its trust store "
            "is empty — and the operating-system anchors did not complete the "
            "chain either."
        )
    else:
        exhausted = (
            "The operating-system trust anchors did not complete the chain either."
        )
    # Attempt 1 may have extracted part of the archive before failing mid-stream.
    # Clearing the destination keeps the retry from layering a second download
    # over the first and producing a catalogue that is a mix of both.
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True, exist_ok=True)
    try:
        attempt(system_trust.build_context(system_anchors=anchors))
    except (urllib.error.URLError, ssl.SSLError, TimeoutError) as exc:
        # Same tuple as the first attempt: a read-phase stall or TLS error is not
        # wrapped by urlopen and would otherwise escape as a bare exception.
        detail = getattr(exc, "reason", None) or exc
        raise CatalogueError(
            _verification_failure_message(
                url, detail, fallback_note=exhausted, empty_store=empty_store
            )
        ) from exc
    except tarfile.TarError as exc:
        raise CatalogueError(
            f"Failed to extract tarball from {url}: {exc}"
        ) from exc


def _find_inner_dir(tmpdir: Path) -> Path:
    """Return the single top-level directory inside *tmpdir*.

    GitHub archives always produce exactly one top-level directory
    (``<repo>-<ref>/``). If the extraction produced something else,
    return *tmpdir* itself so callers still have something to work with.
    """
    children = [p for p in tmpdir.iterdir() if p.is_dir()]
    if len(children) == 1:
        return children[0]
    return tmpdir
