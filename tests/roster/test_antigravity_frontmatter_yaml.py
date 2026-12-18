"""The antigravity adapter reads agent frontmatter exactly as YAML does.

Antigravity reads a projected agent with a real YAML parser. The adapter reads
the source with its own strict line grammar, so this module uses PyYAML as an
independent oracle: every source the adapter accepts must mean the same thing
to PyYAML, and every value it writes must read back as the source value.

It lives in the roster because it reads `contracts/adapter.toml` and the
first-party agents under `packs/`, which the package test tree cannot see.

Spec: docs/specs/antigravity-adapter/spec.md (AC-0014, AC-0015, AC-0034, AC-0036)
"""

from __future__ import annotations

import itertools
import random
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml
from agentbundle.build.adapters import antigravity

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACT = tomllib.loads((REPO_ROOT / "contracts" / "adapter.toml").read_text(encoding="utf-8"))
MAPPING = CONTRACT["frontmatter-mapping"]["antigravity-agent-frontmatter"]
TOOL_MAP: dict[str, str] = MAPPING["tools"]["values"]
MODEL_MAP: dict[str, str] = MAPPING["model"]["values"]


def _project(source: str) -> str | None:
    """Run the adapter's whole per-agent path: bounded parse, grammar, mapping, write."""
    projected = antigravity._project_agent(source.encode("utf-8"), "probe", MAPPING)
    return None if projected is None else projected.decode("utf-8")


def _frontmatter(text: str) -> str:
    """The raw frontmatter block of a `---`-delimited file with LF or CRLF lines."""
    lines = text.replace("\r\n", "\n").split("\n")
    end = lines.index("---", 1)
    return "\n".join(lines[1:end])


def _yaml_tools(value: Any) -> list[str]:
    """Claude Code reads a comma string or a YAML list as the same tool list."""
    if isinstance(value, str):
        return [token.strip() for token in value.split(",")]
    return [str(token) for token in value]


def _expected_tools(source_tools: list[str]) -> list[str]:
    out: list[str] = []
    for token in source_tools:
        mapped = TOOL_MAP.get(token)
        if mapped is not None and mapped not in out:
            out.append(mapped)
    return out


def _disagreement(frontmatter: str) -> str | None:
    """Project `frontmatter`; return why PyYAML disagrees, or None when it agrees or is skipped."""
    projected = _project("---\n" + frontmatter + "\n---\nbody\n")
    if projected is None:
        return None
    try:
        source = yaml.safe_load(frontmatter)
    except yaml.YAMLError as exc:
        return f"accepted, but PyYAML raises {type(exc).__name__}"
    if not isinstance(source, dict):
        return f"accepted, but PyYAML reads {type(source).__name__}"
    root_keys = {
        line.rstrip("\r").split(":", 1)[0]
        for line in frontmatter.split("\n")
        if line.rstrip("\r") and not line.startswith((" ", "#"))
    }
    if set(map(str, source)) != root_keys:
        return f"keys differ: adapter saw {sorted(root_keys)}, PyYAML {sorted(map(str, source))}"
    out = yaml.safe_load(_frontmatter(projected))
    if out["name"] != source.get("name", "probe") or out["description"] != source["description"]:
        return "name or description differs"
    if "tools" in source:
        if out.get("tools") != _expected_tools(_yaml_tools(source["tools"])):
            return "tools differ"
    elif "tools" in out:
        return "tools invented"
    if out.get("model") != MODEL_MAP.get(source.get("model")):
        return "model differs"
    return None


# ---------------------------------------------------------------------------
# AC-0015: written values read back as the source values
# ---------------------------------------------------------------------------

AC_0015_CLASSES = {
    "quoted indicators": ('"[a]: b # c {d} | e > f & g * h ! i % j @ k `"', "'- x, y: z #'"),
    "quoted implicit types": ('"null"', "'yes'"),
    "quoted number": ('"1.0"', "'2026-12-18'"),
    "double-quoted escapes": (
        r'"say \"hi\" \\ \t\x07\u2028\uFFFE"',
        r'"\u0085 \u2029 \uFEFF \x7f \0 \e \N \_ \L \P \/"',
    ),
    "single-quoted doubling": ("'it''s ''quoted'''", "'a '' b'"),
    "outside the BMP": ("\U0001F600 grin", '"\\U0001F680 rocket"'),
}


@pytest.mark.parametrize("label", list(AC_0015_CLASSES))
def test_written_values_read_back_as_source(label: str) -> None:
    name, description = AC_0015_CLASSES[label]
    frontmatter = f"name: {name}\ndescription: {description}"
    projected = _project("---\n" + frontmatter + "\n---\nbody\n")
    assert projected is not None, label
    source = yaml.safe_load(frontmatter)
    out = yaml.safe_load(_frontmatter(projected))
    assert out["name"] == source["name"]
    assert out["description"] == source["description"]


# ---------------------------------------------------------------------------
# AC-0014: every first-party agent projects and agrees with PyYAML
# ---------------------------------------------------------------------------

FIRST_PARTY_AGENTS = sorted((REPO_ROOT / "packs").glob("*/.apm/agents/*.md"))


def test_first_party_corpus_is_present() -> None:
    assert len(FIRST_PARTY_AGENTS) >= 19


@pytest.mark.parametrize(
    "path", FIRST_PARTY_AGENTS, ids=[p.relative_to(REPO_ROOT).as_posix() for p in FIRST_PARTY_AGENTS]
)
def test_first_party_agent_projects_and_agrees(path: Path) -> None:
    data = path.read_bytes()
    projected = antigravity._project_agent(data, path.stem, MAPPING)
    assert projected is not None, f"{path} was skipped"
    text = data.decode("utf-8")
    source = yaml.safe_load(_frontmatter(text))
    out = yaml.safe_load(_frontmatter(projected.decode("utf-8")))
    assert out["name"] == source.get("name", path.stem)
    assert out["description"] == source["description"]
    if "tools" in source:
        assert out["tools"] == _expected_tools(_yaml_tools(source["tools"]))
    body = text.replace("\r\n", "\n").split("\n---\n", 1)[1]
    assert projected.decode("utf-8").split("\n---\n", 1)[1] == body


# ---------------------------------------------------------------------------
# AC-0014, AC-0034, AC-0036: differential test against hostile layouts
# ---------------------------------------------------------------------------

KEYS = [
    "name", "description", "tools", "model", "color", "skills", "metadata",
    '"tools"', "'tools'", "Tools", "permissionMode", "disallowedTools", "hooks", "isolation",
    " tools", "tools ", "? tools", "<<", "- Read", "name\t", "description ", "#tools", "tools x",
]
VALUES = [
    "x", "Read", "Read, Bash", "Read,Bash", "[Read, Bash]", "[Read]", "[]", "", "Read # , Bash",
    "[Read] #, Bash]", '"Read" # , Bash', "Read #x", "Read#x", "a: b", "a:b", "a :b", "a #b", "a# b",
    "yes", "Yes", "on", "1.0", "1", "0x1F", "010", "~", "null", "-a", "-", "a-", "--- x", "...", "%x",
    "@x", "`x`", "=", "<<", " x", "x ", "x  ", "|", ">", "|-", "&a x", "*a", "!!str x", "{a: b}",
    "'it''s'", "'a'b'", "''", '""', '"a\\"b"', '"a\\\\b"', '"\\x41"', '"\\u2028"', '"\\uFFFE"', '"\\q"',
    '"\\"', '"a" x', "'a' x", '"a"b"', '"\\U0001F600"', "\U0001F600 ok", "a b", "caf\u00e9", "a\tb",
    "a\rb", "a\u2028b", "a\u0085b", "a\ufeffb", "a\x07b", "a\x7fb", '"a\tb"', "'a\tb'", "opus", "sonnet",
    "haiku", "sonnet # c", "WebFetch", "mcp__srv__tool", "Read, ", ", Read", "Read,,Bash", "[Read",
    "Read]", "[ Read , Bash ]", "a,b", "true", "False", ".inf", "-.5", "+1", "2026-12-18", "12:30",
    "a\\b", "?x", "x?", "a!b", "a&b", "a*b", "a|b", "a>b", "a{b", "a}b", "a[b", "a]b", "'x", '"x',
    "- x", ".", "_", "-1", "Read, -", "[-]", "x:", "x: y: z", "[a, [b]]", "[a, {b: c}]", "!x",
    "a,b,c", "\u00d6", "A1", "[filesystem_read_untrusted]", "[ ]", "[a, yes]", "[a,]", "[,a]", ".5",
    ".5e+3", ".0_1", "+5", "1_000", "0b1", "190:20:30",
]
INDENTS = ["", " ", "  ", "\t"]
NESTED_PARENTS = ["metadata", "skills"]
RANDOM_SEED = 20261218
RANDOM_DOCUMENTS = 20_000


def _line(key: str, value: str, indent: str) -> str:
    return f"{indent}{key}: {value}" if value else f"{indent}{key}:"


def _hostile_documents() -> list[str]:
    docs: list[str] = []
    for key, value, indent in itertools.product(KEYS, VALUES, INDENTS):
        line = _line(key, value, indent)
        docs += ["description: d\n" + line, line + "\ndescription: d", "description: d\nmetadata:\n" + line]
    for parent, value in itertools.product(NESTED_PARENTS, VALUES):
        for nested in (
            f"  a: {value}", f"  - {value}", f" a: {value}", f"   a: {value}", "  a:",
            f"  a:\n    b: {value}", f"\t- {value}", f"  a: {value}\n  b: c", f"  - {value}\n  - y",
        ):
            docs += [f"description: d\n{parent}:\n{nested}", f"description: d\n{parent}:\n{nested}\ntools: Read"]
    for value in VALUES:
        docs += [
            f"description: d\nmetadata:\ntools: Read, Bash\n  - {value}",
            f"description: d\ntools: Read, Bash\n  - {value}",
            f"description: d\nmetadata:\n  a: b\n  - {value}",
            f"description: d\nmetadata:\n  - a\n  b: {value}",
            f"description: d\nmetadata:\n  a: b\n  a: {value}",
            f"description: d\nskills:\n  - a\n\n# c\n  - {value}",
            f"description: d\nmetadata:\n  a: {value}\nname: {value}\n  b: c",
            "description: " + value,
            "name: " + value + "\ndescription: d",
            f"description: d\nskills: {value}",
            f"description: d\nmetadata: {value}",
        ]
    rnd = random.Random(RANDOM_SEED)
    extras = ["", "# c", " # c", "#", "metadata:", "skills:", "  a: b", "   - x", "  - [a, b]"]
    for _ in range(RANDOM_DOCUMENTS):
        lines = [_line(rnd.choice(KEYS), rnd.choice(VALUES), rnd.choice(INDENTS)) for _ in range(rnd.randint(1, 6))]
        if rnd.random() < 0.5:
            lines.insert(rnd.randrange(len(lines) + 1), "description: " + rnd.choice(VALUES))
        if rnd.random() < 0.2:
            lines.insert(rnd.randrange(len(lines) + 1), rnd.choice(extras))
        docs.append(rnd.choice(["\n", "\n", "\r\n"]).join(lines))
    return docs


def test_accepted_hostile_layouts_agree_with_pyyaml() -> None:
    disagreements: dict[str, str] = {}
    accepted = with_tools = 0
    for frontmatter in _hostile_documents():
        reason = _disagreement(frontmatter)
        if reason is not None:
            disagreements.setdefault(reason.split(":")[0], frontmatter)
            continue
        if _project("---\n" + frontmatter + "\n---\nbody\n") is not None:
            accepted += 1
            with_tools += "\ntools: " in "\n" + frontmatter.replace("\r\n", "\n")
    assert not disagreements, "\n".join(f"{k}: {v!r}" for k, v in disagreements.items())
    # A floor keeps the test meaningful: a grammar that refused everything would
    # trivially agree. The spike accepted about 4,000 of these, many with tools.
    assert accepted >= 1_000, accepted
    assert with_tools >= 100, with_tools
