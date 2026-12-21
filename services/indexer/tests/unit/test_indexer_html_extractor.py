"""Steps 2-3 of the assignment: title from ``h1#firstHeading``; body without tags, script, style, in one line."""

from __future__ import annotations

import pytest
from wse_indexer.business.index.html_extractor import ExtractionRules, extract, normalize_text

RULES = ExtractionRules()


def page(content: str, h1: str = '<h1 id="firstHeading">Elasticsearch</h1>') -> str:
    return (
        f"<html><head><title>T</title><style>h1{{}}</style></head><body><nav>Main menu</nav>{h1}"
        f'<div id="mw-content-text">{content}</div><footer>Privacy policy</footer></body></html>'
    )


def test_example_of_the_assignment() -> None:
    html = page(
        "<p>\n\nElasticsearch is a search engine based on Apache Lucene.\n\n</p>",
        h1='<h1 id="firstHeading">\n\nElasticsearch\n\n</h1>',
    )

    extracted = extract(html, RULES)

    assert extracted.title == "Elasticsearch"
    assert extracted.body == "Elasticsearch is a search engine based on Apache Lucene."


def test_title_of_the_2026_markup_and_of_an_italic_title() -> None:
    modern = '<h1 id="firstHeading"><span dir="ltr"><span class="mw-page-title-main">C++</span></span></h1>'
    italic = '<h1 id="firstHeading" class="firstHeading"><i>Recode</i></h1>'

    assert extract(page("<p>x</p>", modern), RULES).title == "C++"
    assert extract(page("<p>x</p>", italic), RULES).title == "Recode"


def test_title_text_nodes_are_glued_like_the_crawler_does() -> None:
    # A separator between nodes gave "X -Men" and a false title mismatch with pages.title ("X-Men").
    x_men = '<h1 id="firstHeading"><i>X</i>-Men</h1>'
    spaced = '<h1 id="firstHeading">\n  <span>Apache</span>\n <span>Lucene</span>\n</h1>'

    assert extract(page("<p>x</p>", x_men), RULES).title == "X-Men"
    assert extract(page("<p>x</p>", spaced), RULES).title == "Apache Lucene"


def test_no_h1_gives_no_title() -> None:
    assert extract(page("<p>x</p>", h1=""), RULES).title is None


def test_script_and_style_are_removed_with_their_text() -> None:
    html = page(
        "<style>.mw-parser-output .hatnote{font-style:italic}</style><p>Kept <b>text</b>.</p>"
        "<script>var leak = 1;</script><div><style>x{}</style><p>More.</p></div>"
    )

    assert extract(html, RULES).body == "Kept text. More."


def test_no_tags_no_newlines_no_double_spaces() -> None:
    html = page("<h2>History</h2>\n<p>First   line.</p>\n\n<ul><li>one</li><li>two</li></ul>\t<p>Last.</p>")

    body = extract(html, RULES).body

    assert body == "History First line. one two Last."
    assert "<" not in (body or "") and "\n" not in (body or "") and "  " not in (body or "")


def test_cells_and_items_are_not_glued_and_inline_links_keep_punctuation() -> None:
    html = page(
        "<table><tr><td>Original author</td><td>Shay Banon</td></tr></table>"
        '<p>developed by <a href="/wiki/Elastic">Elastic</a>. It is (<i>schema-free</i>) JSON.</p>'
    )

    assert extract(html, RULES).body == "Original author Shay Banon developed by Elastic. It is (schema-free) JSON."


def test_only_the_article_container_is_taken() -> None:
    body = extract(page("<p>Article.</p>"), RULES).body

    assert body == "Article."  # no "Main menu", no footer, no <head>


def test_missing_container_gives_none_and_empty_container_empty_string() -> None:
    assert extract("<html><body><p>x</p></body></html>", RULES).body is None
    assert extract(page("<style>x{}</style>"), RULES).body == ""


def test_configured_selectors_and_nested_matches_are_removed_once() -> None:
    rules = ExtractionRules(exclude_selectors=("script", "style", ".navbox", "sup.reference", ".navbox a"))
    html = page('<p>Text<sup class="reference">[1]</sup>.</p><div class="navbox"><a>Nav</a><style>s{}</style></div>')

    assert extract(html, rules).body == "Text."


def test_tail_sections_are_cut_up_to_the_next_section() -> None:
    rules = ExtractionRules(exclude_sections=("See also", "References"))
    html = page(
        "<p>Intro.</p>"
        '<div class="mw-heading mw-heading2"><h2 id="History">History</h2></div><p>Past.</p>'
        '<div class="mw-heading mw-heading2"><h2 id="See_also">See also</h2></div><ul><li>Lucene</li></ul>'
        '<div class="mw-heading mw-heading2"><h2 id="References">References</h2></div><ol><li>Ref</li></ol>'
        '<div class="mw-heading mw-heading2"><h2 id="Legacy">Legacy</h2></div><p>Still here.</p>'
    )

    assert extract(html, rules).body == "Intro. History Past. Legacy Still here."


def test_sections_are_matched_by_the_h2_text_of_real_markup_with_edit_links() -> None:
    rules = ExtractionRules(exclude_selectors=("script", "style", ".mw-editsection"), exclude_sections=("See also",))
    html = page(
        "<p>Intro.</p>"
        '<div class="mw-heading mw-heading2"><h2 id="See_also">See also</h2>'
        '<span class="mw-editsection"><span>[</span><a>edit</a><span>]</span></span></div>'
        "<ul><li>Lucene</li></ul>"
        '<div class="mw-heading mw-heading2"><h2 id="History">History</h2>'
        '<span class="mw-editsection">[<a>edit</a>]</span></div><p>Past.</p>'
    )

    assert extract(html, rules).body == "Intro. History Past."


def test_bare_h2_sections_are_cut_too() -> None:
    rules = ExtractionRules(exclude_sections=("external links",))
    html = page("<p>Intro.</p><h2>External links</h2><ul><li>site</li></ul><h2>Other</h2><p>Kept.</p>")

    assert extract(html, rules).body == "Intro. Other Kept."


@pytest.mark.parametrize(
    ("limit", "expected"), [(0, "one two three"), (7, "one two"), (9, "one two"), (100, "one two three")]
)
def test_max_chars_cuts_on_a_word_boundary(limit: int, expected: str) -> None:
    assert extract(page("<p>one two three</p>"), ExtractionRules(max_chars=limit)).body == expected


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        (" a \n b\t", "a b"),
        ("Elastic .", "Elastic."),
        ("( x ) , y ; z !", "(x), y; z!"),
        ("[ 1 ]", "[1]"),
        ("the legacy .NET Framework", "the legacy .NET Framework"),  # a mark starting a word keeps its space
        ("files .java and .", "files .java and."),
    ],
)
def test_normalize_text(raw: str, clean: str) -> None:
    assert normalize_text(raw) == clean
