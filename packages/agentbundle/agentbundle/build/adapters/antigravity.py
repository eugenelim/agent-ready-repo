"""Antigravity adapter — Google Antigravity CLI (`agy`), least-privilege.

Projects only two catalogue primitives:

  - `skill` → `direct-directory` → `.agents/skills/<name>/` (the shared cohort home).
  - `agent` → `direct-file` + `antigravity-agent-frontmatter` →
              `.agents/agents/<name>.md`. The install, upgrade and diff commands
              rewrite that path to `.gemini/config/agents/` at user scope.

`command`, `hook-body`, `hook-wiring` and `kiro-ide-hook` are dropped.

Agent frontmatter is read by a strict line grammar rather than a general YAML
parser. Antigravity reads the file with a real YAML parser, while agentbundle's
bounded parser disagrees with YAML on several layouts (quoted keys, one-space
indents, comments inside values, lone CR line breaks). On any of those, a
declared `tools` restriction could vanish and the projected agent would get
every default tool. The grammar therefore accepts only a layout on which both
readers agree and skips the agent otherwise, logging one line naming it.

A declared `tools` list is mapped only to tool names Google documents; an
unmapped name is dropped and logged. When nothing maps, the agent is skipped,
because an omitted `tools` key means "all default tools" to Antigravity.
Distribution-only: not in SELF_HOST_ADAPTERS.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path
from typing import Any

from agentbundle.bounded_metadata import BoundedMetadataError, parse_bounded_metadata
from agentbundle.build.projections.direct_directory import (
    ignore_absolute_symlinks,
    sweep_orphans,
)

_ADAPTER = "antigravity"

# The only frontmatter keys an Antigravity agent receives. A rename target
# added to `antigravity-agent-frontmatter` must also be listed here.
_AGENT_FIELDS = ("name", "description", "tools", "model")

# Keys a source agent may carry. Any other column-0 key skips the agent, so a
# restriction Antigravity would honour (`permissionMode`, `disallowedTools`,
# `hooks`) can never be silently lost.
_SOURCE_KEYS = frozenset({"name", "description", "tools", "model", "skills", "metadata", "color"})
_NESTING_KEYS = frozenset({"skills", "metadata"})

_YAML_INDICATORS = frozenset("-?:,[]{}#&*!|>'\"%@`")
# YAML 1.1 null and boolean words, plus every number form a letter-first word
# can take. Digit-, sign- and dot-led numbers are refused by the first-character rule.
_IMPLICIT_WORD = re.compile(
    r"~|null|Null|NULL|y|Y|yes|Yes|YES|n|N|no|No|NO|true|True|TRUE|false|False|FALSE"
    r"|on|On|ON|off|Off|OFF"
)
_TOOL_WORD = r"[A-Za-z][A-Za-z0-9_-]*"
_TOOL_LIST = re.compile(rf"{_TOOL_WORD}(?: *, *{_TOOL_WORD})*")
_PLAIN_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_.-]*")
_ROOT_LINE = re.compile(r"([A-Za-z][A-Za-z0-9_-]*):(?: (.*))?")
_NESTED_KEY_LINE = re.compile(r"  ([A-Za-z][A-Za-z0-9_-]*):(?: (.+))?")
_NESTED_ITEM_LINE = re.compile(r"  - (.+)")
# Tab, CR, NEL, line/paragraph separators, BOM, and anything outside YAML's
# printable set. LF never appears: the block is split on it first.
_FORBIDDEN_CHAR = re.compile(
    "[\t\r\u0085\u2028\u2029\ufeff]"
    "|[^\x20-\x7e\xa0-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]"
)

_DQ_ESCAPES = {
    "0": "\0", "a": "\a", "b": "\b", "t": "\t", "n": "\n", "v": "\v", "f": "\f",
    "r": "\r", "e": "\x1b", " ": " ", '"': '"', "/": "/", "\\": "\\",
    "N": "\x85", "_": "\xa0", "L": "\u2028", "P": "\u2029",
}
_DQ_HEX_WIDTH = {"x": 2, "u": 4, "U": 8}
# Line/paragraph separators, BOM and noncharacters: written escaped so no
# reader can treat them as a line break or drop them.
_ESCAPED_CODEPOINTS = frozenset({0x2028, 0x2029, 0xFEFF, 0xFFFE, 0xFFFF})


class _Refused(ValueError):
    """The source frontmatter is outside the accepted grammar."""


def project(
    pack_path: Path,
    contract: dict,
    output_root: Path,
    *,
    preserve_existing_metadata: bool = False,
) -> None:
    """Single-pack convenience wrapper. Delegates to `project_packs`."""
    project_packs(
        [pack_path],
        contract,
        output_root,
        preserve_existing_metadata=preserve_existing_metadata,
    )


def project_packs(
    pack_paths: list[Path],
    contract: dict,
    output_root: Path,
    *,
    preserve_existing_metadata: bool = False,
) -> None:
    """Project every pack's skills and agents, then sweep orphaned skills.

    `preserve_existing_metadata` is accepted for registry uniformity. This
    adapter copies no direct file whose metadata it could preserve: skills are
    directory copies and agents are rewritten.
    """
    del preserve_existing_metadata
    for pack_path in pack_paths:
        _project_single(pack_path, contract, output_root)
    _sweep_skill_orphans(pack_paths, contract, output_root)


def _project_single(pack_path: Path, contract: dict, output_root: Path) -> None:
    for rule in contract["adapter"][_ADAPTER].get("projection", []):
        primitive_name = rule["primitive"]
        mode = rule["mode"]
        if mode == "dropped":
            continue
        source_dir = pack_path / contract["primitive"][primitive_name]["source-path"].rstrip("/")
        if not source_dir.exists():
            continue
        if primitive_name == "skill" and mode == "direct-directory":
            _project_direct_directory(source_dir, output_root / rule["target-path"].rstrip("/"))
        elif primitive_name == "agent" and mode == "direct-file":
            _project_agents(source_dir, output_root, rule, contract)
        else:
            raise ValueError(f"{_ADAPTER}: unhandled mode {mode!r} for {primitive_name}")


# ---------------------------------------------------------------------------
# skills — symlink-hardened directory copies (mirrors gemini.py)
# ---------------------------------------------------------------------------


def _project_direct_directory(source_dir: Path, target_dir: Path) -> None:
    for entry in sorted(source_dir.iterdir()):
        if entry.is_symlink() or not entry.is_dir():
            continue
        destination = target_dir / entry.name
        if destination.is_symlink():
            destination.unlink()
        elif destination.exists():
            shutil.rmtree(destination)
        # `symlinks=True` keeps a relative link a link instead of copying its
        # target's bytes.
        shutil.copytree(entry, destination, symlinks=True, ignore=ignore_absolute_symlinks)


def _sweep_skill_orphans(pack_paths: list[Path], contract: dict, output_root: Path) -> None:
    rule = next(
        (
            entry
            for entry in contract["adapter"][_ADAPTER].get("projection", [])
            if entry.get("primitive") == "skill" and entry.get("mode") == "direct-directory"
        ),
        None,
    )
    if rule is None:
        return
    target_dir = output_root / rule["target-path"].rstrip("/")
    skill_source_path = contract["primitive"]["skill"]["source-path"].rstrip("/")
    expected_names: set[str] = set()
    for pack_path in pack_paths:
        source_dir = pack_path / skill_source_path
        if source_dir.exists():
            expected_names.update(entry.name for entry in source_dir.iterdir() if entry.is_dir())
    # Skills another install put in the shared folder are never swept; an
    # unreadable state file refuses rather than sweeping.
    from agentbundle.build.adapters._sweep_guard import installed_skill_names

    expected_names |= installed_skill_names(output_root, target_dir, adapter=_ADAPTER)
    sweep_orphans(target_dir, expected_names)


# ---------------------------------------------------------------------------
# agents — strict read, allowlisted mapping, double-quoted write
# ---------------------------------------------------------------------------


def _project_agents(source_dir: Path, output_root: Path, rule: dict, contract: dict) -> None:
    """Project each `.apm/agents/<name>.md` that passes the grammar and maps."""
    target_dir = output_root / rule["target-path"].rstrip("/")
    mapping = contract["frontmatter-mapping"][rule["frontmatter-mapping"]]
    for entry in sorted(source_dir.iterdir()):
        if entry.is_symlink() or not (entry.is_file() and entry.suffix == ".md"):
            continue
        projected = _project_agent(entry.read_bytes(), entry.stem, mapping)
        if projected is None:
            continue
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / entry.name).write_bytes(projected)


def _project_agent(data: bytes, stem: str, mapping: dict[str, Any]) -> bytes | None:
    """Return the projected agent file, or None after logging why it is skipped."""
    try:
        parse_bounded_metadata(data, label=f"{stem}.md", allowed_top_level_keys=_SOURCE_KEYS)
        text = data.decode("utf-8")
        fields, body = _read_frontmatter(text)
    except (BoundedMetadataError, UnicodeDecodeError, _Refused) as exc:
        _skip(stem, str(exc))
        return None

    out: dict[str, Any] = {
        "name": fields.get("name", stem),
        "description": fields["description"],
    }
    if "tools" in fields:
        tools = _map_tools(fields["tools"], mapping["tools"]["values"], stem)
        if not tools:
            _skip(stem, "no declared tool has an Antigravity equivalent")
            return None
        out["tools"] = tools
    model = mapping["model"]["values"].get(fields.get("model"))
    if model is not None:
        out["model"] = model
    return (_serialize_frontmatter(out) + body).encode("utf-8")


def _skip(stem: str, reason: str) -> None:
    print(f"{_ADAPTER}: skipping agent {stem!r}: {reason}", file=sys.stderr)


def _map_tools(tokens: list[str], values: dict[str, str], stem: str) -> list[str]:
    """Map source tool names in order, collapsing duplicates, logging each drop."""
    mapped: list[str] = []
    for token in tokens:
        translated = values.get(token)
        if translated is None:
            print(
                f"{_ADAPTER}: agent {stem!r}: dropping tool {token!r} — "
                "no documented Antigravity equivalent",
                file=sys.stderr,
            )
        elif translated not in mapped:
            mapped.append(translated)
    return mapped


def _read_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Split `text` into accepted frontmatter fields and the verbatim body.

    Raises `_Refused` naming the first rule the block breaks.
    """
    first_newline = text.find("\n")
    if text[: first_newline + 1] not in ("---\n", "---\r\n"):
        raise _Refused("file does not open with a `---` line")
    lines: list[str] = []
    position = first_newline + 1
    while True:
        end = text.find("\n", position)
        if end == -1:
            raise _Refused("frontmatter has no closing `---` line")
        line = text[position:end]
        position = end + 1
        if line.endswith("\r"):
            line = line[:-1]
        if line == "---":
            break
        lines.append(line)

    for line in lines:
        if _FORBIDDEN_CHAR.search(line):
            raise _Refused("frontmatter holds a tab, lone CR, or non-printable character")
    return _read_lines(lines), text[position:]


def _read_lines(lines: list[str]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    seen: set[str] = set()
    parent: str | None = None
    nested_shape: str | None = None
    nested_keys: set[str] = set()

    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        if line.startswith(" "):
            if parent is None:
                raise _Refused("indented line outside a `metadata:` or `skills:` block")
            nested_shape = _read_nested(line, parent, nested_shape, nested_keys)
            continue

        match = _ROOT_LINE.fullmatch(line)
        if match is None:
            raise _Refused(f"line is not a bare `key:` line: {line[:40]!r}")
        key, value = match.group(1), match.group(2) or ""
        if key not in _SOURCE_KEYS:
            raise _Refused(f"key {key!r} is not accepted")
        if key in seen:
            raise _Refused(f"key {key!r} appears twice")
        seen.add(key)
        if line != line.rstrip():
            raise _Refused(f"key {key!r} has trailing whitespace")
        parent = key if key in _NESTING_KEYS and not value else None
        nested_shape, nested_keys = None, set()

        if key in ("name", "description"):
            fields[key] = _read_scalar(value, key)
        elif key == "tools":
            fields[key] = _read_tool_list(value)
        elif key in ("model", "color"):
            if not _is_plain_word(value):
                raise _Refused(f"`{key}` is not one plain word")
            fields[key] = value
        elif value and not (_is_word_list(value) or _is_plain_word(value)):
            raise _Refused(f"inline `{key}` value is not a word or bracketed word list")

    if "description" not in fields:
        raise _Refused("source has no `description`")
    return fields


def _read_nested(line: str, parent: str, shape: str | None, keys: set[str]) -> str:
    """Check one two-space-indented line; return the block's shape."""
    key_match = _NESTED_KEY_LINE.fullmatch(line)
    item_match = _NESTED_ITEM_LINE.fullmatch(line)
    value: str | None
    if key_match is not None:
        line_shape = "key"
        if key_match.group(1) in keys:
            raise _Refused(f"nested key {key_match.group(1)!r} appears twice")
        keys.add(key_match.group(1))
        value = key_match.group(2)
    elif item_match is not None:
        line_shape = "item"
        value = item_match.group(1)
    else:
        raise _Refused(f"nested line under `{parent}` is malformed")
    if shape is not None and shape != line_shape:
        raise _Refused(f"nested lines under `{parent}` mix keys and list items")
    if value is None:
        if parent == "skills":
            raise _Refused("empty nested value under `skills`")
    elif not _is_word_list(value):
        _read_scalar(value, parent)
    return line_shape


def _read_tool_list(value: str) -> list[str]:
    inner = value[1:-1].strip() if value.startswith("[") and value.endswith("]") else value
    if not _TOOL_LIST.fullmatch(inner):
        raise _Refused("`tools` is not one line of comma-separated tool words")
    tokens = [token.strip() for token in inner.split(",")]
    if any(_IMPLICIT_WORD.fullmatch(token) for token in tokens):
        raise _Refused("`tools` holds a word YAML reads as null or boolean")
    return tokens


def _is_word_list(value: str) -> bool:
    if not (value.startswith("[") and value.endswith("]")):
        return False
    inner = value[1:-1].strip()
    if not inner:
        return True
    return bool(_TOOL_LIST.fullmatch(inner)) and not any(
        _IMPLICIT_WORD.fullmatch(token.strip()) for token in inner.split(",")
    )


def _is_plain_word(value: str) -> bool:
    return bool(_PLAIN_WORD.fullmatch(value)) and not _IMPLICIT_WORD.fullmatch(value)


def _read_scalar(value: str, key: str) -> str:
    """Decode a double-quoted, single-quoted or safe plain scalar."""
    if value.startswith('"'):
        return _read_double_quoted(value, key)
    if value.startswith("'"):
        return _read_single_quoted(value, key)
    if (
        not value
        or value[0] in _YAML_INDICATORS
        or value[0].isdigit()
        or value[0] in "+."
        or " #" in value
        or ": " in value
        or value.endswith(":")
        or value in ("=", "<<")
        or value != value.strip()
        or _IMPLICIT_WORD.fullmatch(value)
    ):
        raise _Refused(f"`{key}` is not a safe plain or quoted scalar")
    return value


def _read_double_quoted(value: str, key: str) -> str:
    if len(value) < 2 or not value.endswith('"'):
        raise _Refused(f"`{key}` has an unterminated double quote")
    body = value[1:-1]
    out: list[str] = []
    index = 0
    while index < len(body):
        char = body[index]
        if char == '"':
            raise _Refused(f"`{key}` has text after its closing double quote")
        if char != "\\":
            out.append(char)
            index += 1
            continue
        index += 1
        if index >= len(body):
            raise _Refused(f"`{key}` ends in a lone backslash")
        escape = body[index]
        if escape in _DQ_ESCAPES:
            out.append(_DQ_ESCAPES[escape])
            index += 1
        elif escape in _DQ_HEX_WIDTH:
            width = _DQ_HEX_WIDTH[escape]
            digits = body[index + 1 : index + 1 + width]
            if not re.fullmatch(rf"[0-9A-Fa-f]{{{width}}}", digits):
                raise _Refused(f"`{key}` has a malformed \\{escape} escape")
            codepoint = int(digits, 16)
            if 0xD800 <= codepoint <= 0xDFFF or codepoint > 0x10FFFF:
                raise _Refused(f"`{key}` escapes a surrogate or out-of-range code point")
            out.append(chr(codepoint))
            index += 1 + width
        else:
            raise _Refused(f"`{key}` uses an escape YAML does not define")
    return "".join(out)


def _read_single_quoted(value: str, key: str) -> str:
    if len(value) < 2 or not value.endswith("'"):
        raise _Refused(f"`{key}` has an unterminated single quote")
    body = value[1:-1]
    if "'" in body.replace("''", ""):
        raise _Refused(f"`{key}` has text after its closing single quote")
    return body.replace("''", "'")


# ---------------------------------------------------------------------------
# output
# ---------------------------------------------------------------------------


def _quote(value: str) -> str:
    """Render `value` as a YAML double-quoted scalar any YAML reader decodes exactly."""
    out: list[str] = []
    for char in value:
        codepoint = ord(char)
        if char in ('"', "\\"):
            out.append("\\" + char)
        elif codepoint < 0x20 or 0x7F <= codepoint <= 0x9F:
            out.append(f"\\x{codepoint:02x}")
        elif codepoint in _ESCAPED_CODEPOINTS or 0xD800 <= codepoint <= 0xDFFF:
            out.append(f"\\u{codepoint:04x}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def _serialize_frontmatter(fields: dict[str, Any]) -> str:
    lines = ["---"]
    for key in _AGENT_FIELDS:
        if key not in fields:
            continue
        value = fields[key]
        if isinstance(value, list):
            lines.append(f"{key}: [{', '.join(_quote(item) for item in value)}]")
        else:
            lines.append(f"{key}: {_quote(value)}")
    lines.append("---")
    return "\n".join(lines) + "\n"
