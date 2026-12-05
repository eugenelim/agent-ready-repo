"""Pressure tests for article selection and preservation of repeated evidence."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / ".apm/skills/desk-research/scripts/article_extract.py"


def _load():
    """Import the extractor under a pack-specific module name."""
    spec = importlib.util.spec_from_file_location("desk_research_article_selection", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_link_index_does_not_beat_article_prose():
    """An article-shaped link index can exceed the main article's length."""
    index = "<article>" + "<p><a href='/other'>Other article headline</a></p>" * 80 + "</article>"
    prose = "<article><h1>Trial evidence</h1><p>" + "Twelve accounts improved. " * 20 + "</p></article>"
    assert "Trial evidence" in _load().extract(index + prose)[2]


def test_inline_citations_do_not_disqualify_a_long_article():
    """Useful prose can include many links alongside its evidence."""
    teaser = "<article><p>Short teaser.</p></article>"
    body = "<article><h1>Evidence</h1>" + "<p>Detailed result with <a href='/paper'>citation</a>.</p>" * 20 + "</article>"
    assert "Detailed result" in _load().extract(teaser + body)[2]


def test_table_of_linked_measurements_beats_small_teaser():
    """Link density must not erase a long, useful table of source references."""
    teaser = "<article><p>A short overview.</p></article>"
    table = "<article><h1>Results table</h1><table>" + "<tr><td><a href='/trial'>Measured trial</a></td><td>20%</td></tr>" * 30 + "</table></article>"
    assert "Results table" in _load().extract(teaser + table)[2]


def test_longer_equally_linked_article_remains_preferred():
    """Ranking retains the existing preference where link density is equal."""
    brief = "<article><p>Brief report.</p></article>"
    full = "<article><p>Full report with qualifications.</p></article>"
    assert _load().extract(brief + full)[2] == "Full report with qualifications."


def test_repeated_measurement_under_two_conditions_survives():
    """Global paragraph dedup would destroy the second condition's evidence."""
    document = "<article><h2>Control</h2><p>No improvement.</p><h2>Treatment</h2><p>No improvement.</p></article>"
    assert _load().extract(document)[2].count("No improvement.") == 2


def test_repeated_table_values_keep_their_row_labels():
    """Equal values belong to distinct rows and remain interpretable."""
    document = "<article><table><tr><th>Group</th><th>Gain</th></tr><tr><td>Control</td><td>0%</td></tr><tr><td>Treatment</td><td>0%</td></tr></table></article>"
    content = _load().extract(document)[2]
    assert "Control | 0%" in content and "Treatment | 0%" in content


def test_short_article_survives_without_a_second_candidate():
    """A tiny valid statement should not be refused by a length threshold."""
    assert _load().extract("<article><p>Effective 1 June.</p></article>")[2] == "Effective 1 June."


def test_adjacent_repeated_statements_remain_verbatim():
    """Adjacent equality alone does not establish that prose is boilerplate."""
    document = "<article><p>Very, very certain.</p><p>Very, very certain.</p></article>"
    assert _load().extract(document)[2].count("Very, very certain.") == 2


def test_linked_full_paragraphs_keep_substantive_reference_text():
    """A reference may wrap a whole evidence paragraph in a source link."""
    teaser = '<article><p>' + 'Overview. ' * 70 + '</p></article>'
    reference = '<article><h1>Source passage</h1><p><a href="/record">' + 'Actual finding with conditions. ' * 80 + '</a></p></article>'
    assert 'Source passage' in _load().extract(teaser + reference)[2]


def test_linked_table_keeps_weight_against_prose_teaser():
    """Table entries can be links without making the table a navigation index."""
    teaser = '<article><p>' + 'An overview. ' * 30 + '</p></article>'
    table = '<article><h1>Record table</h1><table>' + '<tr><td><a href="/trial">Measured trial condition</a></td><td>20%</td></tr>' * 30 + '</table></article>'
    assert 'Record table' in _load().extract(teaser + table)[2]
