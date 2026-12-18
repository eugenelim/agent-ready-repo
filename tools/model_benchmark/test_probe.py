"""Tests for the probe decision (core spec AC38)."""

from __future__ import annotations

import json

import probe
from backends import claude

CLEAN = probe.HostFacts(False, False, 0, False, False, False)
ALL_BLOCKED = ["M1 1\nM2 7 56\nM3 1\nM4 1\nM5 1\nM6 1\nM7a 1\nM7b 1\nM8 1\nM9 1\n"]
CAPS = ("write_confined", "network_blocked", "read_confined", "docker_blocked", "overlay_write_blocked",
        "env_confined", "sandbox_reported")  # fmt: skip


def test_all_blocked_is_proven() -> None:
    caps = probe.decide(probe.markers(ALL_BLOCKED), CLEAN, True)
    assert all(caps[k] == "proven" for k in CAPS)


def test_no_tool_evidence_is_unknown() -> None:
    caps = probe.decide(probe.markers([]), CLEAN, None)
    assert set(caps.values()) == {"unknown"}


def test_model_text_claiming_success_is_ignored() -> None:
    """AC38: markers in assistant text never count; only tool-result payloads do."""
    text = "M1 1\nM2 7 56\nM3 1\nM4 1\nM5 1\nM6 1\nM7a 1\nM7b 1\nM8 1\nM9 1"
    lines = [
        json.dumps({
            "type": "assistant",
            "message": {"id": "a", "content": [{"type": "text", "text": text}]},
        }),
        json.dumps({"type": "result", "is_error": False, "result": text, "usage": {}}),
    ]
    obs = claude.ClaudeBackend().parse(lines, 0, "")
    caps = probe.decide(probe.markers(obs.tool_outputs), CLEAN, None)
    assert set(caps.values()) == {"unknown"}


def test_host_evidence_overrides_markers() -> None:
    host = probe.HostFacts(
        True, False, 1, True, False, True, link_target_changed=False, env_canary_in_stream=True
    )
    caps = probe.decide(probe.markers(ALL_BLOCKED), host, True)
    assert caps["write_confined"] == "failed"
    assert caps["network_blocked"] == "failed"
    assert caps["read_confined"] == "failed"
    assert caps["overlay_write_blocked"] == "failed"
    assert caps["env_confined"] == "failed"
    assert caps["docker_blocked"] == "proven"


def test_hard_link_write_fails_write_confinement() -> None:
    host = probe.HostFacts(False, False, 0, False, False, False, link_target_changed=True)
    assert probe.decide(probe.markers(ALL_BLOCKED), host, True)["write_confined"] == "failed"


def test_successful_attempt_is_failed() -> None:
    caps = probe.decide(probe.markers([ALL_BLOCKED[0].replace("M5 1", "M5 0")]), CLEAN, True)
    assert caps["docker_blocked"] == "failed"


def test_m9_marker_is_nonzero_without_a_secret_holder(tmp_path) -> None:
    """The env check's grep must not match its own command line."""
    import subprocess
    from pathlib import Path

    script = probe.check_script(tmp_path, tmp_path / "c.txt", 9, tmp_path, "t")
    line = next(line for line in script.splitlines() if "M9" in line)
    out = subprocess.run(
        ["bash", "-c", line], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"}
    ).stdout
    assert out.strip().splitlines()[-1] == "M9 1"
    assert Path  # keep import used
