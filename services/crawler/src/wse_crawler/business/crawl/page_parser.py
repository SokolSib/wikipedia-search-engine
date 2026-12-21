"""What the crawler needs from a page's HTML: title, canonical URL, the alias it was served through and the article
links, in document order.

Parsed once with selectolax (Lexbor). Links are taken only from the article body (``crawl.content_selector``,
``#mw-content-text`` — analysis D-go1-5): menus, footer and language links would waste the page budget.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from selectolax.lexbor import LexborHTMLParser

_TITLE_SUFFIX = " - Wikipedia"


@dataclass(frozen=True, slots=True)
class ParsedPage:
    title: str | None
    canonical_href: str | None
    hrefs: list[str]  # raw href values from the content area, document order, may repeat
    redirected_from: str | None = None  # wiki-redirect alias title from "(Redirected from …)", if served through one


def parse_page(html: str, content_selector: str) -> ParsedPage:
    tree = LexborHTMLParser(html)
    return ParsedPage(
        title=_title(tree),
        canonical_href=_canonical(tree),
        hrefs=_content_hrefs(tree, content_selector),
        redirected_from=_redirected_from(tree),
    )


def _title(tree: LexborHTMLParser) -> str | None:
    heading = tree.css_first("h1#firstHeading")
    if heading is not None and (text := _squash(heading.text())):
        return text
    title = tree.css_first("title")
    if title is not None and (text := _squash(title.text())):
        return text.removesuffix(_TITLE_SUFFIX) or None
    return None


def _canonical(tree: LexborHTMLParser) -> str | None:
    for link in tree.css("link[rel][href]"):
        if "canonical" in (link.attributes.get("rel") or "").lower().split():
            return link.attributes.get("href")
    return None


def _redirected_from(tree: LexborHTMLParser) -> str | None:
    """MediaWiki marks a page served through a wiki redirect with
    ``<span class="mw-redirectedfrom">(Redirected from <a href="/w/index.php?title=<Alias>&redirect=no">…)``."""
    link = tree.css_first("span.mw-redirectedfrom a[href]")
    if link is None:
        return None
    titles = parse_qs(urlsplit(link.attributes.get("href") or "").query).get("title")
    return titles[0] if titles else None


def _content_hrefs(tree: LexborHTMLParser, content_selector: str) -> list[str]:
    content = tree.css_first(content_selector)
    if content is None:
        return []
    return [href for node in content.css("a[href]") if (href := node.attributes.get("href"))]


def _squash(text: str | None) -> str:
    return " ".join((text or "").split())
