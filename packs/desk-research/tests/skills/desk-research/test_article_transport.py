"""Behavior checks for bounded article transport and browser replay."""

import importlib.util
import socket
import time
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[3] / ".apm/skills/desk-research/scripts/article_transport.py"
)
SPEC = importlib.util.spec_from_file_location("desk_research_article_transport_tests", SCRIPT)
assert SPEC and SPEC.loader
transport = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(transport)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org/",
        "https://name:secret@example.org/",
        "https://example.org:444/",
        "https://example.org/\nnext",
        "https://example.org\\@127.0.0.1/",
    ],
)
def test_rejects_unsafe_url_shapes(url):
    """Reject unsupported transports and parser ambiguity before a connection."""
    with pytest.raises(transport.UnsafeURL):
        transport.checked_url(url)


@pytest.mark.parametrize(
    "addresses",
    [
        ["127.0.0.1"],
        ["93.184.216.34", "10.1.2.3"],
        ["169.254.169.254"],
        ["224.0.0.1"],
        ["::ffff:127.0.0.1"],
    ],
)
def test_rejects_private_or_mixed_resolution(monkeypatch, addresses):
    """One forbidden DNS answer rejects the entire target."""
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *a, **kw: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)) for ip in addresses
        ],
    )
    with pytest.raises(transport.UnsafeURL):
        transport._resolve("example.org", time.monotonic() + 1)


def test_robots_is_checked_before_article(monkeypatch):
    """An exclusion prevents even the first article request."""
    calls = []

    def request(url, *_args):
        calls.append(url)
        return 200, {}, b"User-agent: *\nDisallow: /article\n"

    monkeypatch.setattr(transport, "_request", request)
    with pytest.raises(transport.AccessDenied):
        transport.fetch("https://example.org/article")
    assert calls == ["https://example.org/robots.txt"]


def test_allowed_redirect_returns_final_identity(monkeypatch):
    """Each redirect destination is checked before its article is fetched."""
    calls = []

    def request(url, *_args):
        calls.append(url)
        if url.endswith("/robots.txt"):
            return 404, {}, b""
        if url.endswith("/start"):
            return 302, {"location": "https://example.net/final"}, b""
        return 200, {"content-type": "text/html; charset=utf-8"}, b"<article>Evidence</article>"

    monkeypatch.setattr(transport, "_request", request)
    assert transport.fetch("https://example.org/start") == (
        "https://example.net/final",
        "<article>Evidence</article>",
        True,
    )
    assert calls == [
        "https://example.org/robots.txt",
        "https://example.org/start",
        "https://example.net/robots.txt",
        "https://example.net/final",
    ]


@pytest.mark.parametrize("status", [401, 403, 429])
def test_denial_is_terminal(monkeypatch, status):
    """Service refusals receive no retry or browser launch."""
    monkeypatch.setattr(transport, "_request", lambda *_: (status, {}, b""))
    with pytest.raises(transport.AccessDenied, match=str(status)):
        transport.fetch("https://example.org/article")


def test_renderer_rejects_expired_attempt():
    """A parent deadline applies before starting any browser."""
    with pytest.raises(transport.LimitExceeded, match="deadline"):
        transport.render("https://example.org/article", "<p>x</p>", deadline=0)


@pytest.mark.parametrize("over_cap", [False, True])
def test_connects_to_checked_ip_with_original_tls_name(monkeypatch, over_cap):
    """The second connection step cannot resolve the hostname again."""
    seen = {}

    class Socket:
        def settimeout(self, _timeout):
            pass

        def connect(self, address):
            seen["connected"] = address

        def close(self):
            pass

    class TLS:
        def wrap_socket(self, sock, *, server_hostname):
            assert self.minimum_version == transport.ssl.TLSVersion.TLSv1_2
            seen["tls_name"] = server_hostname
            return sock

    class Response:
        status = 200

        def getheaders(self):
            return [("Content-Type", "text/html")]

        def read1(self, _size):
            return b"x" if over_cap else b""

    class Connection:
        def __init__(self, *_a, **_kw):
            self.sock = None

        def request(self, _method, path, *, headers):
            seen["path"] = path
            seen["headers"] = headers

        def getresponse(self):
            return Response()

        def close(self):
            pass

    monkeypatch.setattr(
        transport,
        "_resolve",
        lambda *_: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
    )
    monkeypatch.setattr(socket, "socket", lambda *_: Socket())
    monkeypatch.setattr(transport.ssl, "create_default_context", TLS)
    monkeypatch.setattr(transport.http.client, "HTTPConnection", Connection)
    if over_cap:
        monkeypatch.setattr(transport, "MAX_BYTES", 0)
        with pytest.raises(transport.LimitExceeded, match="byte budget"):
            transport._request("https://example.org/a?q=1", time.monotonic() + 1, [0])
        return
    assert transport._request("https://example.org/a?q=1", time.monotonic() + 1, [0])[0] == 200
    assert seen["connected"] == ("93.184.216.34", 443)
    assert seen["tls_name"] == "example.org"
    assert seen["path"] == "/a?q=1"
    assert "Authorization" not in seen["headers"]


def test_unicode_destination_is_encoded_without_double_encoding():
    assert (
        transport.checked_url("https://example.org/café/%20?q=é")
        == "https://example.org/caf%C3%A9/%20?q=%C3%A9"
    )


def test_robots_and_document_share_redirect_budget(monkeypatch):
    def request(url, *_):
        if url.endswith("robots.txt"):
            return 302, {"location": "/policy"}, b""
        if url.endswith("/policy"):
            return 200, {}, b""
        return 302, {"location": "/next"}, b""

    monkeypatch.setattr(transport, "_request", request)
    monkeypatch.setattr(transport, "MAX_REDIRECTS", 1)
    with pytest.raises(transport.LimitExceeded):
        transport.fetch("https://example.org/article")


def test_robots_wildcard_end_anchor_and_more_specific_allow():
    body = b"User-agent: *\nDisallow: /a/*/secret$\nAllow: /a/test/secret\n"
    assert not transport._robots_allows(body, "https://example.org/a/x/secret")
    assert transport._robots_allows(body, "https://example.org/a/test/secret")
    assert transport._robots_allows(body, "https://example.org/a/x/secret/info")


@pytest.mark.parametrize(("literal", "encoded"), [("*", "%2A"), ("$", "%24")])
def test_robots_excludes_encoded_literals(literal, encoded):
    """Percent-encoded robots literals match their unescaped URL form."""
    policy = f"User-agent: *\nDisallow: /article-{encoded}\n".encode()
    assert not transport._robots_allows(policy, "https://example.org/article-" + literal)


def test_non_text_charset_reports_unavailable(monkeypatch):
    """A hostile charset label produces a bounded transport error."""

    def request(url, *_args):
        if url.endswith("/robots.txt"):
            return 404, {}, b""
        return 200, {"content-type": "text/html; charset=idna"}, b"evidence"

    monkeypatch.setattr(transport, "_request", request)
    with pytest.raises(transport.TransportUnavailable, match="character encoding"):
        transport.fetch("https://example.org/article")
