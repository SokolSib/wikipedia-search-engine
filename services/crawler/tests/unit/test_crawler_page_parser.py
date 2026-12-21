"""Title, canonical URL and content links from Wikipedia-shaped HTML."""

from __future__ import annotations

from mini_wiki import BASE, article_html
from wse_crawler.business.crawl.page_parser import parse_page

SELECTOR = "#mw-content-text"


def test_title_canonical_and_content_links() -> None:
    parsed = parse_page(
        article_html("Elastic_NV", ["Lucene", "Search_engine"], canonical="Elastic_(company)"), SELECTOR
    )

    assert parsed.title == "Elastic NV"
    assert parsed.canonical_href == f"{BASE}/wiki/Elastic_(company)"
    assert parsed.hrefs[:2] == [f"{BASE}/wiki/Lucene", f"{BASE}/wiki/Search_engine"]
    assert "/wiki/Main_Page" not in parsed.hrefs  # navigation is outside the content area
    assert "/wiki/Wikipedia:About" not in parsed.hrefs  # footer too


def test_title_falls_back_to_html_title_without_suffix() -> None:
    parsed = parse_page("<html><head><title>Lucene - Wikipedia</title></head><body></body></html>", SELECTOR)

    assert parsed.title == "Lucene"
    assert parsed.canonical_href is None
    assert parsed.hrefs == []


def test_heading_whitespace_and_markup_are_squashed() -> None:
    html = '<h1 id="firstHeading"> <span>Elastic</span>\n <i>(company)</i> </h1>'

    assert parse_page(html, SELECTOR).title == "Elastic (company)"


def test_missing_title_is_none() -> None:
    assert parse_page("<html><body><p>x</p></body></html>", SELECTOR).title is None


def test_canonical_is_found_among_several_rel_values() -> None:
    html = '<link rel="alternate" href="/x"><link rel="Canonical" href="https://en.wikipedia.org/wiki/A">'

    assert parse_page(html, SELECTOR).canonical_href == "https://en.wikipedia.org/wiki/A"


def test_document_order_is_kept_and_empty_hrefs_skipped() -> None:
    html = '<div id="mw-content-text"><a href="/wiki/B">b</a><a href="">x</a><a>no</a><a href="/wiki/A">a</a></div>'

    assert parse_page(html, SELECTOR).hrefs == ["/wiki/B", "/wiki/A"]


def test_redirected_from_gives_the_alias_title() -> None:
    parsed = parse_page(article_html("Elastic_(company)", [], redirected_from="Elastic NV & Co"), SELECTOR)

    assert parsed.redirected_from == "Elastic NV & Co"


def test_page_not_served_through_an_alias_has_no_redirected_from() -> None:
    assert parse_page(article_html("Lucene", []), SELECTOR).redirected_from is None
    assert (
        parse_page('<span class="mw-redirectedfrom"><a href="/wiki/X">X</a></span>', SELECTOR).redirected_from is None
    )
