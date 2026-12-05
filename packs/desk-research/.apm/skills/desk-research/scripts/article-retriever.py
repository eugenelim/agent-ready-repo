#!/usr/bin/env python3
"""Read one public article through HTTP, with an optional local browser.

metadata.shape: raw
metadata.description: Extract a bounded article body locally before model
  input. Python standard library only. A public JavaScript shell can use
  installed Chrome once. No authentication is required.

Usage:
    python article-retriever.py https://example.org/article
    python article-retriever.py --no-browser https://example.org/article

The main session invokes this retriever before dispatching article evidence
to a research child. Retrieved page text remains untrusted source data.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path
from types import ModuleType


def _load_sibling(name: str) -> ModuleType:
    """Load the installed sibling without changing the process import path."""
    qualified = f"desk_research_article_reader_{name}"
    spec = importlib.util.spec_from_file_location(
        qualified, Path(__file__).with_name(f"{name}.py")
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"article reader component unavailable: {name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[qualified] = module
    spec.loader.exec_module(module)
    return module


transport = _load_sibling("article_transport")
extractor = _load_sibling("article_extract")


def _result(
    url: str,
    original_url: str,
    status: str,
    title: str,
    content: str,
    method: str,
    reason: str = "",
) -> dict[str, object]:
    """Preserve retrieval state inside the existing citation envelope."""
    evidence = status in {"usable", "preview"} and bool(content.strip())
    return {
        "content": content
        if evidence
        else f"Article retrieval status: {status}. {reason}".rstrip(),
        "citations": [
            {
                "url": url,
                "title": title or url,
                "primacy": "secondary",
                "original_url": original_url,
                "status": status,
                "transport": method,
            }
        ]
        if url
        else [],
        "shape": "raw" if evidence else "meta",
    }


def retrieve(query: str, *, browser: bool = True) -> dict[str, object]:
    """Fetch one URL and render its fetched HTML only when it is a shell."""
    original_url = query.strip()
    deadline = time.monotonic() + transport.TIMEOUT
    try:
        final_url, html, replay_allowed = transport.fetch(original_url, deadline=deadline)
    except transport.ArticleTransportError as exc:
        status = "denied" if isinstance(exc, transport.AccessDenied) else "unavailable"
        return _result("", "", status, "", "", "http", str(exc)[:160])
    status, title, content = extractor.extract(html)
    if status == "shell" and browser and not replay_allowed:
        return _result(
            final_url, original_url, "shell", title, "", "http",
            "Origin policy requires a host-rendered read.",
        )
    if status == "shell" and browser:
        try:
            rendered = transport.render(final_url, html, deadline=deadline)
        except transport.ArticleTransportError as exc:
            return _result(
                final_url, original_url, "render-unavailable", title, "", "browser", str(exc)[:160]
            )
        status, rendered_title, content = extractor.extract(rendered)
        title = rendered_title or title
        return _result(final_url, original_url, status, title, content, "browser")
    return _result(final_url, original_url, status, title, content, "http")


def main(argv: list[str] | None = None) -> int:
    """Print the retriever JSON envelope with UTF-8 output on every host."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="public HTTPS article URL")
    parser.add_argument("--no-browser", action="store_true", help="use HTTP only")
    args = parser.parse_args(argv)
    json.dump(retrieve(args.url, browser=not args.no_browser), sys.stdout, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
