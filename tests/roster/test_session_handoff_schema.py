"""The handoff schema and the acceptance script agree (AC-0035); helper drift (AC-0036).

It lives here, not in the pack tree, because it reads the published schema and the
agentbundle helper, and a pack test may not read above its own pack.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CORE_ROOT = REPO_ROOT / "packs/core"
SCRIPT = CORE_ROOT / ".apm/skills/session-handoff/scripts/accept_handoff.py"
SCHEMA = json.loads((REPO_ROOT / "contracts/jsonschema/session-handoff.v1.schema.json").read_text())
HELPER = CORE_ROOT / ".apm/skills/session-handoff/scripts/file_safety.py"
CANONICAL = REPO_ROOT / "packages/agentbundle/agentbundle/catalogue_tooling/file_safety.py"

VALID: dict[str, Any] = {
    "schema": "session-handoff/v1",
    "base": "a" * 40,
    "head": "b" * 64,
    "changed_paths": ["src/x.py", "dir/.hidden", "a/.../b"],
    "artifacts": [{"path": "report.md", "sha256": "c" * 64}],
    "gates": {"lint": {"exit_code": 0, "log": "logs/lint.log"}, "t.e_s-t": {"exit_code": 255}},
}


def _set(path: list[Any], value: Any) -> Callable[[dict[str, Any]], None]:
    def apply(doc: dict[str, Any]) -> None:
        target: Any = doc
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
    return apply


def _drop(key: str) -> Callable[[dict[str, Any]], None]:
    return lambda doc: doc.pop(key)


# Keyword exercised -> mutation. Each yields a schema-invalid document.
INVALID: dict[str, Callable[[dict[str, Any]], None]] = {
    "type-top": lambda d: d.clear() or d.update({"x": 1}) and None,
    "required": _drop("gates"),
    "additionalProperties-top": _set(["extra"], 1),
    "const": _set(["schema"], "session-handoff/v2"),
    "pattern-commit": _set(["base"], "A" * 40),
    "pattern-commit-trailing-newline": _set(["base"], "a" * 40 + "\n"),
    "pattern-sha256-trailing-newline": _set(["artifacts"], [{"path": "r", "sha256": "c" * 64 + "\n"}]),
    "propertyNames-trailing-newline": _set(["gates"], {"lint\n": {"exit_code": 0}}),
    "not-control-char": _set(["changed_paths"], ["a/..\n"]),
    "not-tab": _set(["changed_paths"], ["a\tb"]),
    "type-changed_paths": _set(["changed_paths"], "src/x.py"),
    "maxItems-changed_paths": _set(["changed_paths"], [f"p{i}" for i in range(5001)]),
    "uniqueItems": _set(["changed_paths"], ["a", "a"]),
    "items-type": _set(["changed_paths"], [1]),
    "minLength": _set(["changed_paths"], [""]),
    "maxLength": _set(["changed_paths"], ["a" * 4097]),
    "not-absolute": _set(["changed_paths"], ["/etc/passwd"]),
    "not-dotdot": _set(["changed_paths"], ["a/../b"]),
    "not-dot": _set(["changed_paths"], ["./a"]),
    "not-empty-segment": _set(["changed_paths"], ["a//b"]),
    "not-backslash": _set(["changed_paths"], ["a\\b"]),
    "not-drive": _set(["changed_paths"], ["C:x"]),
    "not-nul": _set(["changed_paths"], ["a\u0000b"]),
    "maxItems-artifacts": _set(["artifacts"], [{"path": "r", "sha256": "c" * 64}] * 1001),
    "required-artifact": _set(["artifacts"], [{"path": "r"}]),
    "additionalProperties-artifact": _set(["artifacts"], [{"path": "r", "sha256": "c" * 64, "x": 1}]),
    "pattern-sha256": _set(["artifacts"], [{"path": "r", "sha256": "C" * 64}]),
    "type-gates": _set(["gates"], []),
    "maxProperties": _set(["gates"], {f"g{i}": {"exit_code": 0} for i in range(101)}),
    "propertyNames": _set(["gates"], {"Lint": {"exit_code": 0}}),
    "required-gate": _set(["gates"], {"lint": {"log": "x"}}),
    "additionalProperties-gate": _set(["gates"], {"lint": {"exit_code": 0, "command": "rm -rf /"}}),
    "type-exit_code": _set(["gates"], {"lint": {"exit_code": "0"}}),
    "type-exit_code-bool": _set(["gates"], {"lint": {"exit_code": True}}),
    "minimum": _set(["gates"], {"lint": {"exit_code": -1}}),
    "maximum": _set(["gates"], {"lint": {"exit_code": 256}}),
    "ref-log": _set(["gates"], {"lint": {"exit_code": 0, "log": "../x"}}),
}

VALID_VARIANTS: dict[str, Callable[[dict[str, Any]], None]] = {
    "as-is": lambda d: None,
    "empty-lists": lambda d: d.update(changed_paths=[], artifacts=[], gates={}),
    "integral-float-exit": _set(["gates"], {"lint": {"exit_code": 1.0}}),
}


def fixtures() -> list[tuple[str, dict[str, Any]]]:
    out = []
    for name, mutate in {**VALID_VARIANTS, **INVALID}.items():
        doc = copy.deepcopy(VALID)
        mutate(doc)
        out.append((name, doc))
    return out


def schema_accepts(doc: Any) -> bool:
    jsonschema = pytest.importorskip("jsonschema")
    return bool(jsonschema.Draft202012Validator(SCHEMA).is_valid(doc))


def test_schema_is_a_valid_draft_2020_12_schema() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


def test_fixture_set_covers_every_keyword_the_schema_uses() -> None:
    used: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key not in {"$schema", "$id", "title", "description", "x-spec", "$defs", "properties"}:
                    used.add(key)
                if key in ("properties", "$defs"):
                    for sub in value.values():
                        walk(sub)
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(SCHEMA)
    covered = {name.split("-")[0] for name in INVALID} | {"$ref"}
    assert used - covered == set(), f"keywords without an invalid fixture: {used - covered}"


@pytest.mark.parametrize("name,doc", fixtures(), ids=[n for n, _ in fixtures()])
def test_script_refuses_exactly_what_the_schema_rejects(name: str, doc: dict[str, Any], tmp_path: Path) -> None:
    expected_invalid = name in INVALID
    assert schema_accepts(doc) is (not expected_invalid), name
    path = tmp_path / "handoff.json"
    path.write_text(json.dumps(doc))
    plain = tmp_path / "not-a-repo"
    plain.mkdir()
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path), "--repo", str(plain)],
        capture_output=True, text=True, timeout=60, check=False,
        env={"PATH": "/usr/bin:/bin", "GIT_CEILING_DIRECTORIES": str(tmp_path)},
    )
    refused_handoff = result.returncode == 2 and result.stderr.startswith("refused: handoff") or (
        result.returncode == 2 and any(w in result.stderr for w in ("changed_paths", "artifact", "gate", "each"))
    )
    # A schema-valid handoff passes validation and reaches the --repo check, which refuses differently.
    assert refused_handoff is expected_invalid, result.stderr


def test_vendored_helper_is_byte_identical() -> None:
    assert HELPER.read_bytes() == CANONICAL.read_bytes()
