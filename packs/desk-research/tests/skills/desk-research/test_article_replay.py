"""Native browser replay isolation and post-JavaScript evidence tests."""

import html
import importlib.util
import json
import os
import selectors
import socket
import threading
import time
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[3] / ".apm/skills/desk-research/scripts/article_replay.py"
SPEC = importlib.util.spec_from_file_location("desk_research_native_replay_tests", PATH)
assert SPEC and SPEC.loader
replay = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(replay)


def test_source_is_encoded_outside_wrapper_script():
    """Source closing tags cannot escape into the controlling document."""
    source = '</script><p id="malicious">Escape</p><script>'
    wrapper = replay.build_wrapper(source, "test-token")
    assert source not in wrapper
    assert "frame.sandbox = 'allow-scripts'" in wrapper
    assert "connect-src" in wrapper
    assert "allow-same-origin" not in wrapper


def test_result_requires_matching_outer_marker():
    """Source text alone cannot impersonate the wrapper result envelope."""
    with pytest.raises(RuntimeError, match="verified"):
        replay.read_replay('<pre id="article-replay-result">{"body":"wrong"}</pre>', "test-token")
    body = json.dumps({"token": "test-token", "body": "<p>Evidence</p>"})
    assert (
        replay.read_replay(
            '<pre id="article-replay-result" data-token="test-token">'
            + html.escape(body)
            + "</pre>",
            "test-token",
        )
        == "<p>Evidence</p>"
    )


def run_native(document):
    """Run actual installed Chrome, skipping only when no runtime is installed."""
    try:
        wrapper, _ = replay._runtime()
        replay.check_isolation(wrapper, time.monotonic() + 2)
    except RuntimeError as exc:
        pytest.skip(str(exc))
    return replay.replay(document, time.monotonic() + 20)


def test_native_inline_script_and_computed_visibility():
    """Return text produced by JS while excluding styles that hide content."""
    output = run_native(
        '<article><h1>Trial</h1><p id="e"></p><p style="display:none">Hidden display</p><p style="opacity:0">Hidden opacity</p><table><tr><th>Group</th><th>Value</th></tr><tr><td>Paid</td><td>12</td></tr></table></article><script>document.querySelector("#e").textContent="Rendered evidence"</script>'
    )
    assert "Rendered evidence" in output
    assert ">Group</th>" in output
    assert ">Paid</td>" in output
    assert "Hidden" not in output


def test_native_source_cannot_read_parent_or_open_child_frame():
    """Opaque source execution cannot alter the wrapper or render nested frames."""
    output = run_native(
        '<article><p>Original evidence</p></article><iframe srcdoc="<p>Nested evidence</p>"></iframe><script>try{parent.document.body.innerHTML="<p>Escaped wrapper</p>"}catch(e){}</script>'
    )
    assert "Original evidence" in output
    assert "Nested evidence" not in output
    assert "Escaped wrapper" not in output


def test_native_self_navigation_has_no_article_result():
    """Navigation cannot lend a second document the original citation."""
    with pytest.raises(RuntimeError, match="verified"):
        run_native('<p>Before navigation</p><script>location.replace("about:blank")</script>')


def test_native_local_network_websocket_and_file_are_unavailable():
    """Scripts cannot reach local TCP/UDP services or read a host file."""
    accepted = []
    stop = threading.Event()
    with socket.socket() as listener, socket.socket(type=socket.SOCK_DGRAM) as udp:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        udp.bind(("127.0.0.1", port))
        listener.setblocking(False)
        udp.setblocking(False)

        def accept():
            with selectors.DefaultSelector() as selector:
                selector.register(listener, selectors.EVENT_READ)
                selector.register(udp, selectors.EVENT_READ)
                while not stop.is_set():
                    for key, _ in selector.select(0.1):
                        if key.fileobj is udp:
                            udp.recvfrom(4096)
                            accepted.append("udp")
                        else:
                            connection, _ = listener.accept()
                            accepted.append("tcp")
                            connection.close()

        worker = threading.Thread(target=accept, daemon=True)
        worker.start()
        script = r"""
fetch('http://127.0.0.1:PORT/secret').catch(() => {});
fetch('http://[::1]:PORT/secret').catch(() => {});
try { new WebSocket('ws://127.0.0.1:PORT/socket'); } catch (error) {}
try {
    const request = new XMLHttpRequest();
    request.open('GET', 'file:///etc/passwd', false);
    request.send();
    document.querySelector('#file').textContent = request.responseText;
} catch (error) {
    document.querySelector('#file').textContent = 'File access refused';
}
try {
    const peer = new RTCPeerConnection({iceServers: [{urls: 'stun:127.0.0.1:PORT'}]});
    peer.createDataChannel('trial');
    peer.createOffer().then(offer => peer.setLocalDescription(offer));
} catch (error) {}
""".replace("PORT", str(port))
        source = '<p>Original evidence</p><p id="file"></p><script>' + script + "</script>"
        try:
            output = run_native(source)
        finally:
            stop.set()
            worker.join(timeout=1)
    assert "Original evidence" in output
    assert "File access refused" in output
    assert accepted == []


@pytest.mark.skipif(os.name != "posix", reason="Linux renderer uses POSIX process groups")
def test_replay_output_and_lifetime_are_bounded(monkeypatch):
    """A browser process exceeding its budget is killed and reaped."""
    import subprocess
    import sys

    native_popen = subprocess.Popen
    monkeypatch.setattr(replay, "check_isolation", lambda *_: None)
    monkeypatch.setattr(replay.sys, "platform", "linux")
    monkeypatch.setattr(replay.Path, "is_file", lambda _: True)
    monkeypatch.setattr(replay, "MAX_BYTES", 1024)

    def excessive_output(command, **kwargs):
        assert "--use-mock-keychain" in command
        assert "--password-store=basic" in command
        return native_popen([sys.executable, "-c", 'print("x"*4096)'], **kwargs)

    monkeypatch.setattr(replay.subprocess, "Popen", excessive_output)
    with pytest.raises(RuntimeError, match="byte budget"):
        replay.replay("<p>Evidence</p>", time.monotonic() + 3)

    def hung_browser(_command, **kwargs):
        return native_popen([sys.executable, "-c", "import time;time.sleep(10)"], **kwargs)

    monkeypatch.setattr(replay.subprocess, "Popen", hung_browser)
    start = time.monotonic()
    with pytest.raises(RuntimeError, match="deadline"):
        replay.replay("<p>Evidence</p>", start + 0.1)
    assert time.monotonic() - start < 2


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_unsupported_host_fails_before_launch(monkeypatch, platform):
    """An ordinary browser or deny proxy cannot provide OS isolation."""
    monkeypatch.setattr(replay.sys, "platform", platform)
    monkeypatch.setattr(
        replay.subprocess, "Popen", lambda *a, **kw: pytest.fail("browser launched")
    )
    with pytest.raises(RuntimeError, match="network isolation"):
        replay.replay("<p>Evidence</p>", time.monotonic() + 5)


def test_blocked_kernel_is_an_unavailable_runtime(monkeypatch):
    """Installed binaries alone do not admit untrusted browser execution."""
    import subprocess

    monkeypatch.setattr(
        replay.subprocess,
        "run",
        lambda *_a, **_kw: subprocess.CompletedProcess([], 1, b"", b"namespace refused"),
    )
    with pytest.raises(RuntimeError, match="namespace permission"):
        replay.check_isolation("/usr/bin/bwrap", time.monotonic() + 2)


def test_browser_launcher_alone_does_not_enable_replay(monkeypatch):
    """Distribution shell launchers need host services outside the sandbox."""
    monkeypatch.setattr(replay.sys, "platform", "linux")
    installed = {"/usr/bin/bwrap", "/usr/bin/chromium-browser", "/opt/google/chrome/chrome"}
    monkeypatch.setattr(replay.Path, "is_file", lambda path: str(path) in installed)
    with pytest.raises(RuntimeError, match="Debian-packaged Chromium"):
        replay._runtime()
