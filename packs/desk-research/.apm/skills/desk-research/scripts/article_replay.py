"""Offline inline-script replay in an opaque, sandboxed Chromium frame."""

from __future__ import annotations

import base64
import contextlib
import html
import json
import os
import secrets
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MAX_BYTES = 2 * 1024 * 1024


def build_wrapper(document: str, token: str) -> str:
    """Embed untrusted HTML as encoded data inside an opaque sandboxed frame."""
    encoded = base64.b64encode(document.encode()).decode()
    harness = r"""<script>
addEventListener('load', () => {
    const visible = element => {
        for (let node = element; node && node.nodeType === 1; node = node.parentElement) {
            const style = getComputedStyle(node);
            if (node.hidden || style.display === 'none' || style.visibility === 'hidden' ||
                style.contentVisibility === 'hidden' || style.opacity === '0') return false;
        }
        return true;
    };
    const output = document.createElement('article');
    const pageTitle = document.createElement('title');
    pageTitle.textContent = document.title;
    output.append(pageTitle);
    for (const element of document.querySelectorAll('h1,h2,h3,h4,h5,h6,p,li,table')) {
        const excluded = element.closest('nav,aside,footer,script,style,template');
        let boilerplate = false;
        for (let node = element; node; node = node.parentElement) {
            const label = node.id + ' ' + node.className;
            if (/(^|[\s_-])(ads?|advertisement|sponsored|cookie|newsletter|related)([\s_-]|$)/i
                .test(label)) boilerplate = true;
        }
        if (!visible(element) || excluded || boilerplate) continue;
        if (element.tagName !== 'TABLE' && element.closest('table')) continue;
        const selected = document.createElement(element.tagName);
        selected.id = element.id;
        selected.className = element.className;
        if (element.tagName === 'TABLE') {
            if (element.caption && visible(element.caption)) {
                const caption = document.createElement('caption');
                caption.textContent = element.caption.innerText;
                selected.append(caption);
            }
            for (const row of element.rows) {
                if (!visible(row)) continue;
                const resultRow = document.createElement('tr');
                for (const cell of row.cells) {
                    if (!visible(cell)) continue;
                    const resultCell = document.createElement(cell.tagName);
                    resultCell.textContent = cell.innerText;
                    resultRow.append(resultCell);
                }
                selected.append(resultRow);
            }
        } else {
            selected.textContent = element.innerText;
        }
        if (selected.textContent.trim()) output.append(selected);
    }
    parent.postMessage({token: REPLAY_TOKEN, identity: location.href,
                        body: output.outerHTML}, '*');
});
</script>""".replace("REPLAY_TOKEN", json.dumps(token))
    common_policy = (
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; "
    )
    prefix = (
        '<meta http-equiv="Content-Security-Policy" content="'
        + html.escape(common_policy + "frame-src 'none'", quote=True)
        + '">'
    )
    controller = r"""<script>
const token = REPLAY_TOKEN;
const frame = document.createElement('iframe');
let loads = 0;
let result = null;
frame.sandbox = 'allow-scripts';
frame.width = '1280';
frame.height = '900';
frame.onload = () => loads++;
addEventListener('message', event => {
    if (event.source === frame.contentWindow && event.data && event.data.token === token &&
        event.data.identity === 'about:srcdoc') result = event.data.body;
});
const decode = text => new TextDecoder().decode(
    Uint8Array.from(atob(text), character => character.charCodeAt(0)));
frame.srcdoc = REPLAY_PREFIX + decode(REPLAY_DOCUMENT) + decode(REPLAY_HARNESS);
document.body.append(frame);
setTimeout(() => {
    const output = document.createElement('pre');
    output.id = 'article-replay-result';
    output.dataset.token = token;
    if (loads === 1 && typeof result === 'string') {
        output.textContent = JSON.stringify({token, body: result});
    }
    document.body.append(output);
}, 1250);
</script>"""
    controller = (
        controller
        .replace("REPLAY_TOKEN", json.dumps(token))
        .replace("REPLAY_PREFIX", json.dumps(prefix))
        .replace("REPLAY_DOCUMENT", json.dumps(encoded))
        .replace("REPLAY_HARNESS", json.dumps(base64.b64encode(harness.encode()).decode()))
    )
    return (
        '<!doctype html><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" content="'
        + html.escape(common_policy + "frame-src 'self'", quote=True)
        + '"><body>'
        + controller
    )


def read_replay(output: str, token: str) -> str:
    """Read only the wrapper's result marker from a browser DOM dump."""
    from html.parser import HTMLParser

    class Result(HTMLParser):
        """Extract the verified wrapper response without reading frame markup."""

        def __init__(self) -> None:
            super().__init__()
            self.inside = False
            self.parts: list[str] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            fields = dict(attrs)
            if (
                tag == "pre"
                and fields.get("id") == "article-replay-result"
                and fields.get("data-token") == token
            ):
                self.inside = True

        def handle_endtag(self, tag: str) -> None:
            if tag == "pre":
                self.inside = False

        def handle_data(self, data: str) -> None:
            if self.inside:
                self.parts.append(data)

    parser = Result()
    parser.feed(output)
    try:
        result = json.loads("".join(parser.parts))
    except (ValueError, TypeError) as exc:
        raise RuntimeError("Browser replay produced no verified document") from exc
    if result.get("token") != token or not isinstance(result.get("body"), str):
        raise RuntimeError("Browser replay document identity failed")
    return result["body"]


def _runtime() -> tuple[str, str]:
    """Require OS network isolation before any untrusted script executes."""
    if sys.platform != "linux":
        raise RuntimeError("Browser replay requires Linux bubblewrap network isolation")
    wrapper = next(
        (path for path in ("/usr/bin/bwrap", "/bin/bwrap") if Path(path).is_file()), None
    )
    executable = next(
        (
            path
            for path in (
                "/usr/lib/chromium/chromium",
                "/usr/bin/chromium",
                "/usr/bin/chromium-browser",
                "/opt/google/chrome/chrome",
            )
            if Path(path).is_file()
        ),
        None,
    )
    if wrapper is None or executable is None:
        raise RuntimeError("Isolated browser replay requires installed bubblewrap and Chromium")
    return wrapper, executable


def check_isolation(wrapper: str, deadline: float) -> None:
    """Verify namespace permission and a non-root browser UID before replay."""
    command = [
        wrapper,
        "--unshare-all",
        "--die-with-parent",
        "--uid",
        "1000",
        "--gid",
        "1000",
        "--ro-bind",
        "/",
        "/",
        "/usr/bin/id",
        "-u",
    ]
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise RuntimeError("Browser replay exceeded its deadline")
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            timeout=min(2, remaining),
            check=False,
            env={"PATH": "/usr/bin:/bin"},
        )  # noqa: S603
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("OS browser isolation is unavailable") from exc
    if result.returncode or result.stdout.strip() != b"1000":
        raise RuntimeError("OS browser isolation is unavailable: kernel namespace permission")


def replay(document: str, deadline: float) -> str:
    """Render inline scripts inside a separate Linux network and file namespace.

    Chromium retains its own sandbox. A proxy or browser flag alone does not
    confine WebRTC, so other platforms return an unavailable status.
    """
    wrapper, executable = _runtime()
    check_isolation(wrapper, deadline)
    token = secrets.token_hex(24)
    with tempfile.TemporaryDirectory(prefix="article-replay-") as directory:
        path = Path(directory) / "wrapper.html"
        path.write_text(build_wrapper(document, token), encoding="utf-8")
        command = [
            wrapper,
            "--unshare-all",
            "--die-with-parent",
            "--uid",
            "1000",
            "--gid",
            "1000",
            "--clearenv",
            "--tmpfs",
            "/",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",  # nosec B108 - private tmpfs inside the new mount namespace
            "--dir",
            "/etc",
        ]
        for runtime_path in (
            "/usr",
            "/lib",
            "/lib64",
            "/bin",
            "/opt/google/chrome",
            "/etc/ld.so.cache",
            "/etc/fonts",
        ):
            if Path(runtime_path).exists():
                command.extend(("--ro-bind", runtime_path, runtime_path))
        command.extend((
            "--ro-bind",
            str(path),
            "/article-wrapper.html",
            "--setenv",
            "HOME",
            "/tmp",  # nosec B108 - private tmpfs inside the new mount namespace
            "--setenv",
            "LANG",
            "C.UTF-8",
            executable,
            "--headless",
            "--use-mock-keychain",
            "--password-store=basic",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-sync",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-crash-reporter",
            "--user-data-dir=/tmp/article-profile",
            "--virtual-time-budget=2000",
            "--dump-dom",
            "file:///article-wrapper.html",
        ))
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
        )  # noqa: S603 - fixed installed runtime and browser
        output = bytearray()
        try:
            assert process.stdout is not None
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while selector.get_map():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise RuntimeError("Browser replay exceeded its deadline")
                    for key, _ in selector.select(min(0.1, remaining)):
                        part = os.read(key.fd, 65536)
                        if not part:
                            selector.unregister(key.fd)
                        output.extend(part)
                        if len(output) > MAX_BYTES:
                            raise RuntimeError("Browser replay exceeded its byte budget")
            process.wait(timeout=max(0.001, deadline - time.monotonic()))
            if process.returncode:
                raise RuntimeError("Isolated browser replay failed")
            return read_replay(output.decode("utf-8", "replace"), token)
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            process.stdout.close()
