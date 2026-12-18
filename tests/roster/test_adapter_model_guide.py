"""The adapter-support guide's model tables must match the adapter contract.

`guides/_shared/reference/adapter-support.md` tells adopters which model each
source tier gets on each tool. `contracts/adapter.toml` is the source of those
values, so this roster test parses both and compares them cell by cell. It
reads repository paths, which is why it lives in `tests/roster/` and not in the
package suite (see `tests/AGENTS.md`).
"""

from __future__ import annotations

import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
GUIDE = REPO_ROOT / "guides" / "_shared" / "reference" / "adapter-support.md"
CONTRACT = REPO_ROOT / "contracts" / "adapter.toml"
TIERS = ("opus", "sonnet", "haiku")

# Guide column header → contract frontmatter-mapping table name.
_COLUMN_TABLES = {
    "Gemini CLI": "gemini-agent-frontmatter",
    "Antigravity CLI": "antigravity-agent-frontmatter",
    "Kiro IDE": "kiro-ide-agent-frontmatter-v0.9",
    "Kiro CLI": "kiro-cli-agent-frontmatter-v1.0",
    "Copilot": "copilot-agent-frontmatter-v0.10",
}
_CODEX_TABLE = "codex-agent-frontmatter-v0.8"


def _model_rule(contract: dict, table: str) -> dict:
    """Return the `model` rule of one frontmatter-mapping table."""
    return contract["frontmatter-mapping"][table]["model"]


def _tables(text: str) -> list[list[list[str]]]:
    """Return every Markdown table in `text` as rows of stripped cells."""
    tables: list[list[list[str]]] = []
    current: list[list[str]] = []
    for line in text.splitlines():
        if line.startswith("|"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if not all(set(cell) <= set("-: ") for cell in cells):
                current.append(cells)
        elif current:
            tables.append(current)
            current = []
    if current:
        tables.append(current)
    return tables


def _table_with_header(first_cells: tuple[str, ...]) -> dict[str, list[str]]:
    """Find the guide table whose header starts with `first_cells`.

    Returns a map from source tier to the row's remaining cells, with
    backticks removed.
    """
    matches = [
        table
        for table in _tables(GUIDE.read_text(encoding="utf-8"))
        if tuple(table[0][: len(first_cells)]) == first_cells
    ]
    assert len(matches) == 1, f"expected one guide table headed {first_cells}"
    header, *rows = matches[0]
    assert len(header) == len(first_cells), f"unexpected columns: {header}"
    by_tier = {row[0].strip("`"): [cell.strip("`") for cell in row[1:]] for row in rows}
    assert tuple(by_tier) == TIERS, f"rows must be {TIERS}, got {tuple(by_tier)}"
    return by_tier


def _contract() -> dict:
    return tomllib.loads(CONTRACT.read_text(encoding="utf-8"))


def test_codex_table_matches_contract_models_and_effort() -> None:
    rule = _model_rule(_contract(), _CODEX_TABLE)
    effort = rule["related-values"]["model_reasoning_effort"]
    table = _table_with_header(("Source tier", "Codex model", "Reasoning effort"))
    for tier in TIERS:
        assert table[tier] == [rule["values"][tier], effort[tier]], tier


def test_other_adapter_table_matches_contract_models() -> None:
    contract = _contract()
    columns = tuple(_COLUMN_TABLES)
    table = _table_with_header(("Source tier", *columns))
    for tier in TIERS:
        # A tier outside a map writes no model, which the guide shows as inheriting.
        expected = [
            _model_rule(contract, _COLUMN_TABLES[c])["values"].get(tier, "none (inherits)")
            for c in columns
        ]
        assert table[tier] == expected, tier
