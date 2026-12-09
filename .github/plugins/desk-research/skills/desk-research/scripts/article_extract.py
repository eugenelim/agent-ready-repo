"""Extract bounded, visible article evidence using Python's HTML parser.

This heuristic reader keeps table context and explicit omission notices.
It cannot interpret external CSS. A browser can supply rendered HTML when
static extraction identifies a JavaScript shell.
"""

from __future__ import annotations

import json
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
_PREVIEW_CLASSES = {"public-preview", "standfirst", "dek"}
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
    exact_selectors: frozenset[str] = frozenset()
    boilerplate: bool = False
    public_preview: bool = False
    json_script: bool = False


def _text(
    node: _Node, *, headings: bool = True, blocked_ids: set[int] | None = None
) -> str:
    """Flatten visible text while preserving structural boundaries."""
    if (
        node.excluded
        or (blocked_ids is not None and id(node) in blocked_ids)
        or node.tag == "title"
        or (not headings and node.tag in {"h1", "h2", "h3", "h4", "h5", "h6"})
    ):
        return ""
    values = [
        _text(child, headings=headings, blocked_ids=blocked_ids)
        if isinstance(child, _Node) else child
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
        self.restricted_documents: list[tuple[bool, str]] = []
        self.descriptions: list[tuple[_Node, str]] = []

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
        node = _Node(
            tag,
            excluded=excluded,
            selectors=selectors,
            exact_selectors=frozenset(
                {"#" + (attributes.get("id") or "")}
                | {"." + value for value in (attributes.get("class") or "").split()}
            ),
            boilerplate=tag in {"aside", "nav", "footer"} or bool(classes & _AD_CLASSES),
            public_preview=bool(classes & _PREVIEW_CLASSES)
            or attributes.get("itemprop") in {"description", "abstract"}
            or attributes.get("data-preview") == "true",
            json_script=attributes.get("type") == "application/ld+json",
        )
        if (
            tag == "meta"
            and self.stack[-1].tag == "head"
            and not excluded
            and (attributes.get("name") or attributes.get("property") or "").lower()
            in {"description", "og:description", "twitter:description"}
            and attributes.get("content")
        ):
            self.descriptions.append((node, _clean(attributes["content"] or "")))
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
        if self.stack[-1].tag == "script":
            restricted = bool(re.search(
                r'"isAccessibleForFree"\s*:\s*(?:false|"false")', data, re.I
            ))
            self.has_restricted_schema |= restricted
            if restricted or self.stack[-1].json_script:
                self.restricted_documents.append((self.stack[-1].json_script, data))
        if not self.truncated and not self.stack[-1].excluded:
            self.stack[-1].children.append(data)


def _subtree(node: _Node) -> list[_Node]:
    """Visit a bounded parsed subtree without recursive schema traversal."""
    pending = [node]
    result = []
    while pending:
        current = pending.pop()
        result.append(current)
        pending.extend(child for child in current.children if isinstance(child, _Node))
    return result


def _restriction_scope(parser: _ArticleParser, selected: _Node) -> tuple[bool, set[int]]:
    """Find protected subtrees and retain ambiguous restrictions conservatively."""
    scopes: set[str] = set()
    ambiguous = False
    ambiguous_scope = False
    for is_json, text in parser.restricted_documents:
        if not is_json:
            ambiguous = True
            ambiguous_scope |= "cssSelector" in text
            continue
        try:
            pending = [json.loads(text)]
        except (ValueError, RecursionError):
            ambiguous |= parser.has_restricted_schema
            ambiguous_scope |= "cssSelector" in text
            continue
        while pending:
            item = pending.pop()
            if isinstance(item, list):
                pending.extend(item)
            elif isinstance(item, dict):
                value = item.get("isAccessibleForFree")
                if value is False or (isinstance(value, str) and value.casefold() == "false"):
                    selector = item.get("cssSelector")
                    if (
                        item.get("@type") == "WebPageElement"
                        and isinstance(selector, str)
                        and re.fullmatch(r"[.#][a-zA-Z_][a-zA-Z0-9_-]*", selector)
                    ):
                        scopes.add(selector)
                    else:
                        ambiguous = True
                        ambiguous_scope |= selector is not None
                pending.extend(item.values())
    if len(scopes) > 16:
        return True, {id(node) for node in parser.nodes}
    blocked_ids: set[int] = set()
    matched: set[str] = set()
    overlaps = False
    nodes = [(parser.root, False, False, False)]
    while nodes:
        node, protected, in_article, boilerplate = nodes.pop()
        matches = scopes.intersection(node.exact_selectors)
        matched.update(matches)
        protected |= bool(matches)
        in_article |= node is selected
        boilerplate |= node.boilerplate
        if matches and not in_article and not boilerplate:
            ambiguous_scope = True
        if protected:
            blocked_ids.add(id(node))
            overlaps |= in_article
        nodes.extend(
            (child, protected, in_article, boilerplate)
            for child in node.children if isinstance(child, _Node)
        )
    ambiguous_scope |= matched != scopes
    if ambiguous_scope:
        blocked_ids.update(id(node) for node in _subtree(selected))
        blocked_ids.update(id(node) for node, _ in parser.descriptions)
    return ambiguous or ambiguous_scope or overlaps, blocked_ids


def _public_preview(
    parser: _ArticleParser, selected: _Node, blocked_ids: set[int]
) -> str:
    """Keep explicitly public summaries while withholding an ambiguous body."""
    pending = [selected]
    parts: list[str] = []
    while pending:
        node = pending.pop()
        if node.excluded or id(node) in blocked_ids:
            continue
        if node.public_preview:
            parts.append(_text(node, blocked_ids=blocked_ids))
        else:
            pending.extend(
                child for child in reversed(node.children) if isinstance(child, _Node)
            )
    candidates = parts or [
        text for node, text in parser.descriptions
        if not node.excluded and id(node) not in blocked_ids
    ]
    public: list[str] = []
    for text in candidates:
        normalized = _clean(text).casefold()
        if not _GATE_TEXT.match(normalized) and not any(
            normalized.startswith(challenge.rstrip(".… ")) for challenge in _CHALLENGES
        ):
            public.append(text)
    return "\n\n".join(public) if parts else next(iter(public), "")


def _candidate_score(node: _Node) -> tuple[float, int]:
    """Favor article prose over link indexes while retaining linked data tables.

    Readability's link-density pattern helps reject an article-shaped index.
    Long linked passages and table cells retain their weight as evidence.
    A nonzero floor lets long linked reference material beat a small teaser.
    """
    length = len(_clean(_text(node)))
    linked = 0
    pending = [node]
    while pending:
        current = pending.pop()
        if current.excluded or current.tag == "table":
            continue
        if current.tag == "a":
            link_length = len(_clean(_text(current)))
            if link_length < 160:
                linked += link_length
        else:
            pending.extend(child for child in current.children if isinstance(child, _Node))
    density = min(linked / max(length, 1), 1.0)
    return length * max(1.0 - density, 0.2), length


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
    selected = max(candidates, key=_candidate_score) if len(candidates) > 1 else candidates[0]
    body = _text(selected)
    restricted, blocked_ids = _restriction_scope(parser, selected)
    if restricted:
        body = _public_preview(parser, selected, blocked_ids)
        if not body.strip():
            return "preview", title, ""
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
    if restricted or parser.has_gate or gate_text:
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
