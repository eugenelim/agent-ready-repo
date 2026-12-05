"""Parent article-reader behavior through its normal retrieve and CLI paths."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import ANY, Mock

import pytest

PACK = Path(__file__).resolve().parents[3]
SCRIPT = PACK / ".apm/skills/desk-research/scripts/article-retriever.py"
URL = "https://example.org/article"
FINAL = "https://example.org/final"


@pytest.fixture
def reader() -> ModuleType:
    """Load the entry point under a pack-qualified test name."""
    spec = importlib.util.spec_from_file_location("desk_research_test_article_reader", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_static_article_preserves_final_url_and_avoids_browser(reader: ModuleType, monkeypatch) -> None:
    """A static success is read once and carries its redirect destination."""
    monkeypatch.setattr(reader.transport, "fetch", Mock(return_value=(FINAL, "<article>body</article>", True)))
    monkeypatch.setattr(reader.extractor, "extract", Mock(return_value=("usable", "Article", "Evidence.")))
    render = Mock(side_effect=AssertionError("static article launched browser"))
    monkeypatch.setattr(reader.transport, "render", render)
    result = reader.retrieve(URL)
    assert set(result) == {"content", "citations", "shape"}
    assert result["content"] == "Evidence."
    assert result["shape"] == "raw"
    assert result["citations"][0]["url"] == FINAL
    assert result["citations"][0]["original_url"] == URL
    reader.transport.fetch.assert_called_once_with(URL, deadline=ANY)


def test_shell_renders_the_fetched_document_once(reader: ModuleType, monkeypatch) -> None:
    """Browser escalation receives the already downloaded HTML."""
    fetch = Mock(return_value=(FINAL, "<html>shell</html>", True))
    render = Mock(return_value="<article>rendered</article>")
    monkeypatch.setattr(reader.transport, "fetch", fetch)
    monkeypatch.setattr(reader.transport, "render", render)
    monkeypatch.setattr(reader.extractor, "extract", Mock(side_effect=[
        ("shell", "Article", ""), ("usable", "Article", "Rendered evidence."),
    ]))
    result = reader.retrieve(URL)
    assert result["content"] == "Rendered evidence."
    assert result["citations"][0]["transport"] == "browser"
    render.assert_called_once_with(FINAL, "<html>shell</html>", deadline=ANY)
    fetch.assert_called_once()
    assert fetch.call_args.kwargs["deadline"] == render.call_args.kwargs["deadline"]


@pytest.mark.parametrize("status", ["preview", "denied", "empty"])
def test_access_results_do_not_escalate(reader: ModuleType, monkeypatch, status: str) -> None:
    """A preview or denied result stays bounded to the evidence returned."""
    monkeypatch.setattr(reader.transport, "fetch", Mock(return_value=(URL, "<html></html>", True)))
    monkeypatch.setattr(reader.extractor, "extract", Mock(return_value=(status, "Title", "Preview.")))
    monkeypatch.setattr(reader.transport, "render", Mock(side_effect=AssertionError("unexpected renderer")))
    result = reader.retrieve(URL)
    assert result["shape"] == ("raw" if status == "preview" else "meta")
    assert result["citations"][0]["status"] == status


def test_no_browser_option_keeps_shell_result(reader: ModuleType, monkeypatch) -> None:
    """The HTTP-only option avoids trying a local executable."""
    monkeypatch.setattr(reader.transport, "fetch", Mock(return_value=(URL, "<html></html>", True)))
    monkeypatch.setattr(reader.extractor, "extract", Mock(return_value=("shell", "Title", "")))
    monkeypatch.setattr(reader.transport, "render", Mock(side_effect=AssertionError("unexpected renderer")))
    assert reader.retrieve(URL, browser=False)["citations"][0]["status"] == "shell"


def test_missing_renderer_is_a_metadata_result(reader: ModuleType, monkeypatch) -> None:
    """Unavailable optional Chrome does not discard the JSON contract."""
    monkeypatch.setattr(reader.transport, "fetch", Mock(return_value=(URL, "<html></html>", True)))
    monkeypatch.setattr(reader.extractor, "extract", Mock(return_value=("shell", "Title", "")))
    monkeypatch.setattr(reader.transport, "render", Mock(side_effect=reader.transport.ArticleTransportError("missing")))
    result = reader.retrieve(URL)
    assert result["shape"] == "meta"
    assert result["citations"][0]["status"] == "render-unavailable"


def test_cli_returns_json_for_rejected_local_url() -> None:
    """The actual subprocess entry point rejects local addresses before fetching."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--no-browser", "https://127.0.0.1/article"],
        capture_output=True, text=True, timeout=10, check=True,
    )
    envelope = json.loads(result.stdout)
    assert set(envelope) == {"content", "citations", "shape"}
    assert envelope["shape"] == "meta"
    assert envelope["citations"] == []
    assert "non-public address" in envelope["content"]


def test_origin_policy_prevents_offline_replay(reader, monkeypatch):
    monkeypatch.setattr(reader.transport, "fetch", Mock(return_value=(URL, "<script>load()</script>", False)))
    monkeypatch.setattr(reader.transport, "render", Mock(side_effect=AssertionError("unexpected renderer")))
    assert reader.retrieve(URL)["shape"] == "meta"


def test_browser_evidence_retains_the_static_title(reader: ModuleType, monkeypatch) -> None:
    """An offline rendered document can omit the original title."""
    monkeypatch.setattr(reader.transport, "fetch", Mock(return_value=(FINAL, "<html>shell</html>", True)))
    monkeypatch.setattr(reader.transport, "render", Mock(return_value="<article>rendered</article>"))
    monkeypatch.setattr(reader.extractor, "extract", Mock(side_effect=[
        ("shell", "Original article", ""), ("usable", "", "Rendered evidence."),
    ]))
    result = reader.retrieve(URL)
    assert result["content"] == "Rendered evidence."
    assert result["citations"][0]["title"] == "Original article"
    assert result["citations"][0]["url"] == FINAL


def test_malformed_html_still_returns_the_reader_envelope(reader: ModuleType, monkeypatch) -> None:
    """A real parser rejection cannot escape the retrieve entry point."""
    document = "<title>Result</title><article><p>First evidence.</p><![unknown[broken]]>"
    monkeypatch.setattr(reader.transport, "fetch", Mock(return_value=(FINAL, document, True)))
    monkeypatch.setattr(reader.transport, "render", Mock(side_effect=AssertionError("unexpected renderer")))
    result = reader.retrieve(URL)
    assert result["shape"] == "raw"
    assert "First evidence." in result["content"]
