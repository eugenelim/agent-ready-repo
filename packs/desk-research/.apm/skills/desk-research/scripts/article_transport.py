"""Bounded public HTTPS transport and optional offline Chromium replay.

Replay requires a supported, OS-isolated Linux browser.
Untrusted inline JavaScript runs in an opaque frame with network access denied.
"""

from __future__ import annotations

import contextlib
import http.client
import importlib.util
import ipaddress
import queue
import re
import socket
import ssl
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

USER_AGENT = "desk-research-article-reader/1"
MAX_REPLAY_BYTES = 64 * 1024
MAX_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_REDIRECTS = 5
TIMEOUT = 30.0


class ArticleTransportError(RuntimeError):
    """An article could not be obtained within the reader's policy."""


class UnsafeURL(ArticleTransportError):
    """A destination violates the public HTTPS policy."""


class AccessDenied(ArticleTransportError):
    """The service or its robots policy refused this reader."""


class TransportUnavailable(ArticleTransportError):
    """The network or isolated renderer is unavailable."""


class LimitExceeded(ArticleTransportError):
    """A transfer or process exceeded its resource budget."""


def _remaining(deadline: float) -> float:
    """Return the remaining shared attempt budget."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise LimitExceeded("Article reading exceeded its deadline")
    return remaining


def checked_url(url: str) -> str:
    """Validate and normalize a public HTTPS URL before resolution."""
    if len(url) > 8192:
        raise UnsafeURL("URL is too long")
    if any(ord(char) <= 32 or ord(char) == 127 for char in url) or "\\" in url:
        raise UnsafeURL("URL contains whitespace, controls or a backslash")
    try:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.port not in (None, 443):
            raise UnsafeURL("Only HTTPS on port 443 is supported")
        if parsed.username is not None or parsed.password is not None:
            raise UnsafeURL("URL credentials are unsupported")
        if not parsed.hostname or "%" in parsed.hostname:
            raise UnsafeURL("URL has no valid hostname")
        host = parsed.hostname.rstrip(".").encode("idna").decode("ascii").lower()
        authority = f"[{host}]" if ":" in host else host
        path = quote(parsed.path or "/", safe="/%;:@!$&'()*+,=-._~")
        query = quote(parsed.query, safe="/?%;:@!$&'()*+,=-._~")
        return urlunsplit(("https", authority, path, query, ""))
    except (ValueError, UnicodeError) as exc:
        raise UnsafeURL("Malformed HTTPS URL") from exc


def _resolve(host: str, deadline: float) -> list[tuple]:
    """Resolve under the deadline and reject mixed public/private answers."""
    results: queue.Queue = queue.Queue(maxsize=1)

    def work() -> None:
        try:
            results.put(socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM))
        except OSError as exc:
            results.put(exc)

    threading.Thread(target=work, daemon=True).start()
    try:
        addresses = results.get(timeout=_remaining(deadline))
    except queue.Empty as exc:
        raise LimitExceeded("DNS resolution exceeded the deadline") from exc
    if isinstance(addresses, Exception):
        raise TransportUnavailable("Public hostname could not be resolved") from addresses
    if not addresses:
        raise TransportUnavailable("Public hostname has no addresses")
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if (
            not ip.is_global
            or ip.is_multicast
            or (
                isinstance(ip, ipaddress.IPv6Address)
                and (
                    ip.ipv4_mapped is not None
                    or ip.sixtofour is not None
                    or ip.teredo is not None
                    or ip in ipaddress.IPv6Network("64:ff9b::/96")
                    or ip in ipaddress.IPv6Network("64:ff9b:1::/48")
                )
            )
        ):
            raise UnsafeURL("Hostname resolves to a non-public address")
    return addresses


def _close_socket(sock: socket.socket) -> None:
    """Interrupt header or body trickling at the absolute deadline."""
    with contextlib.suppress(OSError):
        sock.shutdown(socket.SHUT_RDWR)
    sock.close()


def _request(url: str, deadline: float, transfer: list[int]) -> tuple[int, dict[str, str], bytes]:
    """Connect to a checked address while verifying TLS for its hostname."""
    parsed = urlsplit(checked_url(url))
    host = parsed.hostname or ""
    addresses = _resolve(host, deadline)
    last_error: Exception | None = None
    for family, kind, proto, _, address in addresses:
        sock = socket.socket(family, kind, proto)
        conn = http.client.HTTPConnection(host, timeout=_remaining(deadline))
        timer: threading.Timer | None = None
        try:
            sock.settimeout(_remaining(deadline))
            sock.connect(address)
            sock.settimeout(_remaining(deadline))
            context = ssl.create_default_context()
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            tls = context.wrap_socket(sock, server_hostname=host)
            conn.sock = tls
            timer = threading.Timer(_remaining(deadline), _close_socket, (tls,))
            timer.daemon = True
            timer.start()
            path = urlunsplit(("", "", parsed.path, parsed.query, ""))
            conn.request(
                "GET",
                path,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept-Encoding": "identity",
                    "Connection": "close",
                },
            )
            tls.settimeout(_remaining(deadline))
            response = conn.getresponse()
            headers = {key.lower(): value for key, value in response.getheaders()}
            if response.status != 200:
                return response.status, headers, b""
            if headers.get("content-encoding", "identity").lower() != "identity":
                raise TransportUnavailable("Server returned an unsupported content encoding")
            chunks: list[bytes] = []
            size = 0
            while size <= MAX_BYTES:
                tls.settimeout(_remaining(deadline))
                chunk = response.read1(min(65536, MAX_BYTES + 1 - size))
                if not chunk:
                    return response.status, headers, b"".join(chunks)
                size += len(chunk)
                transfer[0] += len(chunk)
                if size > MAX_BYTES or transfer[0] > MAX_TOTAL_BYTES:
                    raise LimitExceeded("Article transfer exceeded its byte budget")
                chunks.append(chunk)
        except (OSError, http.client.HTTPException) as exc:
            _remaining(deadline)
            last_error = exc
        finally:
            if timer is not None:
                timer.cancel()
            conn.close()
            sock.close()
    raise TransportUnavailable("HTTPS request failed") from last_error


def _robots_octets(path: str) -> str:
    """Normalize unreserved percent escapes for robots path comparison."""

    def normalize(match: re.Match[str]) -> str:
        char = chr(int(match[1], 16))
        return char if char.isascii() and (char.isalnum() or char in "-._~") else match[0].upper()

    return re.sub(r"%([0-9a-fA-F]{2})", normalize, quote(path, safe="/?%:;&=+$,@!*'()-._~"))


def _robots_match(pattern: str, target: str) -> bool:
    """Match robots wildcards using bounded literal searches."""
    anchored = pattern.endswith("$")
    parts = pattern.removesuffix("$").split("*")
    if not target.startswith(parts[0]):
        return False
    if len(parts) == 1:
        return not anchored or target == parts[0]
    start = len(parts[0])
    if anchored:
        suffix = parts.pop()
        if not target.endswith(suffix) or len(target) - len(suffix) < start:
            return False
        target = target[: len(target) - len(suffix)]
    for part in parts[1:]:
        position = target.find(part, start)
        if position < 0:
            return False
        start = position + len(part)
    return True


def _robots_allows(body: bytes, target: str) -> bool:
    """Apply matching agent groups and the most specific allow/disallow rule."""
    if len(body) > 512_000:
        raise LimitExceeded("Robots policy exceeds the supported size")
    parsed = urlsplit(target)
    path = (
        _robots_octets(parsed.path + ("?" + parsed.query if parsed.query else ""))
        .replace("*", "%2A")
        .replace("$", "%24")
    )
    agents: list[str] = []
    groups: list[tuple[list[str], list[tuple[str, bool]]]] = []
    rules: list[tuple[str, bool]] = []
    for line in body.decode("utf-8-sig", "replace").splitlines():
        field, _, value = line.partition("#")[0].partition(":")
        field, value = field.strip().lower(), value.strip()
        if field == "user-agent":
            if rules:
                groups.append((agents, rules))
                agents, rules = [], []
            if value:
                agents.append(value.lower())
        elif agents and field in {"allow", "disallow"}:
            rules.append((_robots_octets(value), field == "allow"))
    groups.append((agents, rules))
    product = USER_AGENT.split("/")[0].lower()
    chosen = [rules for agents, rules in groups if product in agents]
    if not chosen:
        chosen = [rules for agents, rules in groups if "*" in agents]
    best = (-1, True)
    for rules in chosen:
        for pattern, permit in rules:
            if pattern and _robots_match(pattern, path):
                best = max(best, (len(pattern.rstrip("$").replace("*", "")), permit))
    return best[1]


def _download(
    url: str,
    deadline: float,
    transfer: list[int],
    robots: dict[str, bytes] | None,
    redirects: list[int],
) -> tuple[str, dict[str, str], bytes]:
    """Follow bounded redirects, checking policy before every request."""
    target = checked_url(url)
    while True:
        parsed = urlsplit(target)
        origin = urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
        if robots is not None:
            if origin not in robots:
                _, _, body = _download(origin + "/robots.txt", deadline, transfer, None, redirects)
                robots[origin] = body
            if not _robots_allows(robots[origin], target):
                raise AccessDenied("robots.txt excludes this article reader")
        status, headers, body = _request(target, deadline, transfer)
        if status in (301, 302, 303, 307, 308):
            redirects[0] += 1
            if redirects[0] > MAX_REDIRECTS or not headers.get("location"):
                raise LimitExceeded("Article redirect limit exceeded")
            target = checked_url(urljoin(target, headers["location"]))
            continue
        if status in (401, 403, 429):
            raise AccessDenied(f"HTTP {status} refused this request")
        if status == 404 and robots is None:
            return target, headers, b""
        if status != 200:
            raise TransportUnavailable(f"HTTP {status} did not return an article")
        return target, headers, body


def fetch(url: str, *, deadline: float | None = None) -> tuple[str, str, bool]:
    """Fetch one public HTML article and honor each destination's robots rules."""
    attempt_deadline = deadline if deadline is not None else time.monotonic() + TIMEOUT
    final_url, headers, body = _download(url, attempt_deadline, [0], {}, [0])
    mime = headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if mime not in ("text/html", "application/xhtml+xml"):
        raise TransportUnavailable("Response is not an HTML document")
    charset = (
        headers.get("content-type", "").partition("charset=")[2].split(";", 1)[0].strip(' "')
        or "utf-8"
    )
    try:
        # Replaying a response outside its original origin cannot preserve these
        # headers. Keep static evidence and defer rendering to the host reader.
        replay_allowed = not (
            headers.get("content-security-policy") or headers.get("x-frame-options")
        )
        return final_url, body.decode(charset, "replace"), replay_allowed
    except (LookupError, UnicodeError) as exc:
        raise TransportUnavailable("Unsupported document character encoding") from exc


def render(final_url: str, document: str, *, deadline: float | None = None) -> str:
    """Replay a checked public response in the browser's opaque sandbox."""
    checked_url(final_url)
    if len(document.encode()) > MAX_BYTES:
        raise LimitExceeded("Replay input exceeded its byte budget")
    attempt_deadline = deadline if deadline is not None else time.monotonic() + TIMEOUT
    _remaining(attempt_deadline)
    module_path = Path(__file__).with_name("article_replay.py")
    spec = importlib.util.spec_from_file_location("desk_research_article_replay", module_path)
    if spec is None or spec.loader is None:
        raise TransportUnavailable("Browser replay helper is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        return module.replay(document, attempt_deadline)
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        raise TransportUnavailable("Browser replay is unavailable") from exc
