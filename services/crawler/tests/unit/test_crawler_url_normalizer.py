"""Одна каноническая форма на статью до дедупликации (анализ D-go1-4)."""

from __future__ import annotations

import pytest
from wse_crawler.business.crawl.url_normalizer import UrlNormalizer

NAMESPACES = ["Special", "File", "Help", "Talk", "User", "Wikipedia", "Template", "Category", "Portal"]
BASE = "https://en.wikipedia.org/wiki/Elasticsearch"
N = UrlNormalizer("en.wikipedia.org", NAMESPACES)


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("https://en.wikipedia.org/wiki/Apache_Lucene", "https://en.wikipedia.org/wiki/Apache_Lucene"),
        ("/wiki/Apache_Lucene", "https://en.wikipedia.org/wiki/Apache_Lucene"),  # относительно корня
        ("./Apache_Lucene", "https://en.wikipedia.org/wiki/Apache_Lucene"),  # относительно страницы (HTML Parsoid)
        ("http://en.wikipedia.org/wiki/Lucene", "https://en.wikipedia.org/wiki/Lucene"),  # схема унифицирована
        ("/wiki/Search_engine#History", "https://en.wikipedia.org/wiki/Search_engine"),  # фрагмент отброшен
        ("/wiki/search_engine", "https://en.wikipedia.org/wiki/Search_engine"),  # первая буква заглавная
        ("/wiki/Search%20engine", "https://en.wikipedia.org/wiki/Search_engine"),  # пробел -> подчёркивание
        ("/wiki/Search__engine_", "https://en.wikipedia.org/wiki/Search_engine"),  # подчёркивания схлопнуты
        ("/wiki/Elastic_%28company%29", "https://en.wikipedia.org/wiki/Elastic_(company)"),  # кодирование MediaWiki
        ("/wiki/C%2B%2B", "https://en.wikipedia.org/wiki/C%2B%2B"),
        ("/wiki/Caf%C3%A9", "https://en.wikipedia.org/wiki/Caf%C3%A9"),
        ("/wiki/Café", "https://en.wikipedia.org/wiki/Caf%C3%A9"),  # декодируется и кодируется одинаково
        ("/wiki/Star_Wars:_Episode_IV", "https://en.wikipedia.org/wiki/Star_Wars:_Episode_IV"),  # двоеточие в статье
        ("/wiki/AC/DC", "https://en.wikipedia.org/wiki/AC/DC"),
    ],
)
def test_article_urls_are_normalised(href: str, expected: str) -> None:
    assert N.normalize(href, BASE) == expected


@pytest.mark.parametrize(
    "href",
    [
        "/wiki/Special:Random",
        "/wiki/Special%3ARandom",
        "/wiki/special:Random",  # namespace регистронезависимы
        "./Category:Search_engines",
        "/wiki/File:Logo.svg",
        "/wiki/Talk:Elasticsearch",
        "/wiki/User_talk:Someone",  # любой "<Namespace> talk"
        "/wiki/Wikipedia_talk:About",
        "/wiki/Template:Infobox",
        "/w/index.php?title=Elasticsearch&action=edit",
        "/wiki/Elasticsearch?action=history",  # query string
        "https://de.wikipedia.org/wiki/Elasticsearch",  # другой язык
        "https://www.elastic.co/",
        "mailto:someone@example.org",
        "/wiki/",
        "/wiki/%20",
        "javascript:void(0)",
        "http://[::1",  # некорректный
    ],
)
def test_non_articles_are_rejected(href: str) -> None:
    assert N.normalize(href, BASE) is None


def test_canonical_link_and_alias_link_meet_in_one_form() -> None:
    assert N.normalize("https://en.wikipedia.org/wiki/Elastic_(company)") == N.normalize(
        "/wiki/elastic_%28company%29", BASE
    )


def test_absolute_url_needs_no_base() -> None:
    assert N.normalize("https://en.wikipedia.org/wiki/Elasticsearch") == BASE
