"""Extract bounded, visible article evidence using Python's HTML parser.

This heuristic reader keeps table context and explicit omission notices.
It cannot interpret external CSS. A browser can supply rendered HTML when
static extraction identifies a JavaScript shell.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

MAX_INPUT_CHARS = 2 * 1024 * 1024
MAX_CONTENT_CHARS = 24_000
_SKIP_TAGS = {
    "script",
    "style",
    "noscript",
    "nav",
    "aside",
    "footer",
    "form",
    "template",
    "iframe",
    "svg",
    "canvas",
    "button",
}
_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
_BLOCK_TAGS = {
    "p",
    "div",
    "section",
    "article",
    "main",
    "body",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "li",
    "blockquote",
    "table",
    "caption",
    "tr",
    "pre",
}
_AD_CLASSES = {
    "ad",
    "ads",
    "advert",
    "advertisement",
    "advertising",
    "social-share",
    "share-tools",
    "cookie-banner",
    "cookie-consent",
    "related-articles",
}
_GATE_CLASSES = {
    "paywall",
    "subscription-wall",
    "subscription-gate",
    "login-wall",
    "registration-wall",
    "subscriber-only",
}
_CHALLENGES = {
    "access denied",
    "403 forbidden",
    "forbidden",
    "just a moment...",
    "checking your browser",
    "verify you are human",
    "robot check",
}
_GATE_TEXT = re.compile(
    r"\b(?:subscribe|sign in|log in|register) to (?:continue|read|access)|"
    r"\b(?:subscribers|subscription) only\b",
    re.I,
)


def _clean(text: str) -> str:
    """Normalize insignificant HTML whitespace."""
    return " ".join(text.split())


@dataclass
class _Node:
    """A small HTML tree retaining only text and element structure."""

    tag: str
    children: list[_Node | str] = field(default_factory=list)
    excluded: bool = False
    selectors: frozenset[str] = frozenset()


def _text(node: _Node, *, headings: bool = True) -> str:
    """Flatten visible text while preserving structural boundaries."""
    if (
        node.excluded
        or node.tag == "title"
        or (not headings and node.tag in {"h1", "h2", "h3", "h4", "h5", "h6"})
    ):
        return ""
    values = [
        _text(child, headings=headings) if isinstance(child, _Node) else child
        for child in node.children
    ]
    if node.tag == "tr":
        cells = [_clean(value) for value in values if value.strip()]
        return "\n\n" + " | ".join(cells) + "\n\n"
    body = "".join(values)
    if node.tag == "br":
        return "\n"
    if node.tag in _BLOCK_TAGS:
        return "\n\n" + body + "\n\n"
    return body


class _ArticleParser(HTMLParser):
    """Collect visible content and flags needed to classify a response."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("document")
        self.stack = [self.root]
        self.articles: list[_Node] = []
        self.mains: list[_Node] = []
        self.titles: list[_Node] = []
        self.has_scripts = False
        self.has_gate = False
        self.truncated = False
        self.node_count = 0
        self.hidden_selectors: set[str] = set()
        self.nodes: list[_Node] = []
        self.has_restricted_schema = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Ignore known boilerplate and hidden subtrees before extraction."""
        if self.truncated:
            return
        self.node_count += 1
        if len(self.stack) >= 128 or self.node_count > 50_000:
            self.truncated = True
            return
        attributes = dict(attrs)
        classes = set((attributes.get("class") or "").lower().split())
        identity = (attributes.get("id") or "").lower()
        classes.add(identity)
        style = re.sub(r"\s+", "", attributes.get("style") or "").lower()
        hidden = (
            "hidden" in attributes
            or (attributes.get("aria-hidden") or "").lower() == "true"
            or "display:none" in style
            or "visibility:hidden" in style
            or "hidden" in classes
        )
        gate = bool(classes & _GATE_CLASSES)
        self.has_scripts |= tag == "script"
        self.has_gate |= gate and not hidden and not self.stack[-1].excluded
        excluded = (
            self.stack[-1].excluded
            or hidden
            or gate
            or tag in _SKIP_TAGS
            or bool(classes & _AD_CLASSES)
        )
        selectors = frozenset({tag, "#" + identity} | {"." + item for item in classes if item})
        node = _Node(tag, excluded=excluded, selectors=selectors)
        self.nodes.append(node)
        self.stack[-1].children.append(node)
        if not excluded:
            if tag == "article":
                self.articles.append(node)
            if tag == "main" or attributes.get("role") == "main":
                self.mains.append(node)
            if tag == "title":
                self.titles.append(node)
        if tag not in _VOID_TAGS:
            self.stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        """Recover mismatched closing tags without exposing excluded descendants."""
        if self.truncated:
            return
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Handle XML-style empty tags without changing nesting."""
        self.handle_starttag(tag, attrs)
        if tag not in _VOID_TAGS:
            self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        """Keep text from visible nodes only."""
        if self.stack[-1].tag == "style":
            for rule in data.split("}"):
                selector, separator, declarations = rule.rpartition("{")
                if separator and re.search(
                    r"(?:display\s*:\s*none|visibility\s*:\s*hidden)\b", declarations, re.I
                ):
                    self.hidden_selectors.update(
                        part.strip().lower() for part in selector.split(",")
                    )
        if self.stack[-1].tag == "script" and re.search(
            r'"isAccessibleForFree"\s*:\s*(?:false|"false")', data, re.I
        ):
            self.has_restricted_schema = True
        if not self.truncated and not self.stack[-1].excluded:
            self.stack[-1].children.append(data)


def extract(document: str) -> tuple[str, str, str]:
    """Return response status, title and bounded locally extracted evidence.

    Status is usable, preview, shell, denied or empty. A truncation marker
    distinguishes omitted evidence from a complete extracted response.
    """
    parser = _ArticleParser()
    source_truncated = len(document) > MAX_INPUT_CHARS
    try:
        parser.feed(document[:MAX_INPUT_CHARS])
        parser.close()
    except (AssertionError, ValueError):
        # HTMLParser rejects some malformed declarations on supported Python versions.
        # Preserve earlier evidence and signal that parsing stopped.
        parser.truncated = True
    title = (
        _clean("".join(child for child in parser.titles[0].children if isinstance(child, str)))[
            :500
        ]
        if parser.titles
        else ""
    )
    if parser.has_restricted_schema:
        return "preview", title, ""
    if parser.hidden_selectors:
        # Apply simple document styles even when their declarations follow the article.
        for node in parser.nodes:
            if not node.selectors.isdisjoint(parser.hidden_selectors):
                node.excluded = True
        # A candidate inside a CSS-hidden ancestor is hidden as well.
        pending = [parser.root]
        while pending:
            node = pending.pop()
            for child in node.children:
                if isinstance(child, _Node):
                    child.excluded |= node.excluded
                    pending.append(child)
    candidates = (
        [node for node in parser.articles if not node.excluded]
        or [node for node in parser.mains if not node.excluded]
        or [parser.root]
    )
    body, selected = max(
        ((_text(node), node) for node in candidates), key=lambda pair: len(pair[0])
    )
    lines = [_clean(line) for line in body.splitlines() if line.strip()]
    content = "\n\n".join(lines)
    # Title, navigation or loading text alone cannot stand in for article evidence.
    headline = (title or next(iter(lines), "")).casefold().rstrip(".… ")
    evidence = _clean(_text(selected, headings=False)).casefold()
    challenge = headline in {name.rstrip(".… ") for name in _CHALLENGES}
    if challenge and (not evidence or len(evidence) < 200 or not parser.articles):
        return "denied", title, ""
    gate_lines = [line for line in lines if len(line) < 120 and _GATE_TEXT.match(line)]
    gate_text = bool(gate_lines)
    if parser.has_gate or gate_text:
        content = "\n\n".join(line for line in lines if line not in gate_lines)
        status = "preview"
    elif parser.has_scripts and not parser.truncated and evidence in {
        "",
        "loading",
        "loading...",
        "please enable javascript.",
        "enable javascript",
        "you need to enable javascript to run this app.",
    }:
        return "shell", title, ""
    elif not evidence:
        return "empty", title, ""
    else:
        status = "usable"
    marker = "\n[Article text truncated.]"
    if source_truncated or parser.truncated or len(content) > MAX_CONTENT_CHARS:
        content = content[: MAX_CONTENT_CHARS - len(marker)].rstrip() + marker
    return status, title[:500], content
