"""Text for the vector (D-go4-1 B): title + lead paragraphs from the HTML, the body as the fallback."""

from __future__ import annotations

import pytest
from wse_indexer.business.index.embedding_text import EmbeddingTextRules, TextSource, embedding_text
from wse_indexer.business.index.html_extractor import ExtractionRules, extract

# Parsoid HTML as Wikipedia serves it: one <section> per heading, the first one is the lead; infobox before the text.
PARSOID = """<html><body><h1 id="firstHeading">Elasticsearch</h1><div id="mw-content-text">
<div class="mw-content-ltr mw-parser-output">
<section><p class="mw-empty-elt"></p>
<table class="infobox"><tr><td>Original author Shay Banon</td></tr><tr><td><p>Developer Elastic NV</p></td></tr></table>
<p><b>Elasticsearch</b> is a search engine<sup class="reference"><a>[1]</a></sup> based on Lucene.</p>
<p>It is developed in Java.</p></section>
<section><div class="mw-heading mw-heading2"><h2>History</h2></div><p>Shay Banon created Compass in 2004.</p></section>
</div></div></body></html>"""

CLASSIC = """<html><body><h1 id="firstHeading">Lucene</h1><div id="mw-content-text"><div class="mw-parser-output">
<p>Apache Lucene is a search library.</p><h2>History</h2><p>Doug Cutting wrote Lucene in 1999.</p>
</div></div></body></html>"""


def test_parsoid_lead_is_the_first_section_without_infobox_and_footnotes() -> None:
    extracted = extract(PARSOID, ExtractionRules())

    assert extracted.lead == "Elasticsearch is a search engine based on Lucene. It is developed in Java."
    assert "[1]" in (extracted.body or "")  # the body keeps everything but script/style (D-go2-4 A)
    assert "Original author" in (extracted.body or "")


def test_classic_lead_stops_at_the_first_heading() -> None:
    assert extract(CLASSIC, ExtractionRules()).lead == "Apache Lucene is a search library."


def test_no_paragraph_before_a_heading_means_no_lead() -> None:
    html = '<h1 id="firstHeading">T</h1><div id="mw-content-text"><h2>Only</h2><p>section text</p></div>'

    assert extract(html, ExtractionRules()).lead is None


def test_title_and_lead_by_default() -> None:
    text = embedding_text("Lucene", "Apache Lucene is a search library.", "infobox ... body", EmbeddingTextRules())

    assert (text.text, text.from_body) == ("Lucene. Apache Lucene is a search library.", False)


@pytest.mark.parametrize(
    ("source", "lead", "expected", "from_body"),
    [
        (TextSource.LEAD, None, "Lucene. infobox body", True),  # fallback, counted in the report
        (TextSource.BODY, "the lead", "Lucene. infobox body", False),
    ],
)
def test_body_as_source_or_fallback(source: TextSource, lead: str | None, expected: str, from_body: bool) -> None:
    text = embedding_text("Lucene", lead, "infobox body", EmbeddingTextRules(source=source))

    assert (text.text, text.from_body) == (expected, from_body)


def test_text_is_cut_at_a_word_boundary() -> None:
    text = embedding_text("Title", "one two three four", "", EmbeddingTextRules(max_chars=16))

    assert text.text == "Title. one two"


def test_inline_markup_keeps_words_whole_and_drops_maintenance_tags() -> None:
    html = (
        '<h1 id="firstHeading">T</h1><div id="mw-content-text"><div class="mw-parser-output"><section>'
        '<p><b>Wiki</b>pedia is <a>open</a>-source, <a>Python</a>\'s friend.<sup class="reference">[1]</sup> '
        'Line<br>two.<sup class="noprint Inline-Template">[<i>citation needed</i>]</sup>'
        '<span id="coordinates">51°N 0°W</span></p></section></div></div>'
    )

    assert extract(html, ExtractionRules()).lead == "Wikipedia is open-source, Python's friend. Line two."


def test_a_title_ending_with_a_period_is_not_doubled() -> None:
    text = embedding_text("Washington, D.C.", "Washington is the capital.", "body", EmbeddingTextRules())

    assert text.text == "Washington, D.C. Washington is the capital."
