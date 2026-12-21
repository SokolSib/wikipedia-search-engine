"""A synthetic Wikipedia for tests: no network, same HTML shape as en.wikipedia.org in 2026 (analysis §4).

- Article links are absolute ``https://en.wikipedia.org/wiki/<Title>`` with ``rel="mw:WikiLink"`` inside
  ``#mw-content-text``; navigation and footer links live outside it; anchors and ``./Category:`` links inside.
- A wiki redirect answers **200** at the alias URL with ``<link rel="canonical">`` of the target.
- ``http_redirects`` answer 301 (like a lower-case title), ``scripted`` returns given responses in order (429, 5xx ...).

Real Wikipedia pages are not stored in the repository: their text is CC BY-SA and needs attribution.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from html import escape
from urllib.parse import quote, unquote, urlsplit

import httpx
from wse_crawler.domain.errors import FetchError
from wse_crawler.domain.page import FetchedPage, Page
from wse_crawler.domain.report import SkipReason

HOST = "en.wikipedia.org"
BASE = f"https://{HOST}"
WIKI_ROBOTS = "User-agent: *\nDisallow: /w/\nDisallow: /wiki/Special:\nDisallow: /wiki/Special%3A\n"


def url(title: str) -> str:
    return f"{BASE}/wiki/{quote(title, safe=';@$!*(),/~:')}"


def article_html(
    title: str, links: Iterable[str], canonical: str | None = None, redirected_from: str | None = None
) -> str:
    anchors = "\n".join(
        f'<a rel="mw:WikiLink" href="{escape(url(t))}" title="{escape(t)}">{escape(t)}</a>' for t in links
    )
    mark = (
        f'<span class="mw-redirectedfrom">(Redirected from <a href="/w/index.php?title={quote(redirected_from)}'
        f'&amp;redirect=no" class="mw-redirect">{escape(redirected_from)}</a>)</span>'
        if redirected_from
        else ""
    )
    return f"""<!DOCTYPE html>
<html><head><title>{escape(title.replace("_", " "))} - Wikipedia</title>
<link rel="canonical" href="{escape(url(canonical or title))}"></head>
<body>
<nav><a href="/wiki/Main_Page">Main page</a> <a href="{BASE}/wiki/Special:Random">Random</a></nav>
<h1 id="firstHeading" class="firstHeading"><span>{escape(title.replace("_", " "))}</span></h1>
<div id="contentSub">{mark}</div>
<div id="mw-content-text"><div class="mw-parser-output">
<p>{anchors}</p>
<a href="#cite_note-1">[1]</a> <a href="./Category:Test_pages">Category</a>
<a href="{BASE}/wiki/File:Logo.svg">logo</a> <a href="https://example.org/">external</a>
</div></div>
<footer><a href="/wiki/Wikipedia:About">About</a></footer>
</body></html>"""


@dataclass
class MiniWiki:
    pages: dict[str, str] = field(default_factory=dict)  # title -> html (200)
    http_redirects: dict[str, str] = field(default_factory=dict)  # title -> target title (301)
    scripted: dict[str, list[httpx.Response]] = field(default_factory=dict)  # title -> responses in order
    robots: str | None = WIKI_ROBOTS  # None -> 404
    robots_status: int = 200  # e.g. 503: robots.txt unavailable
    requests: list[str] = field(default_factory=list)  # every page request (robots.txt excluded)

    def article(self, title: str, *links: str) -> MiniWiki:
        self.pages[title] = article_html(title, links)
        return self

    def alias(self, alias: str, target: str) -> MiniWiki:
        """Wiki redirect: 200 at the alias URL, same content as the target, canonical = target, "Redirected from"."""
        links = self._links_of(target)
        self.pages[alias] = article_html(target, links, canonical=target, redirected_from=alias)
        return self

    def tree(self, root: str, fanout: int, depth: int) -> MiniWiki:
        """``root`` -> ``root.1`` … ``root.<fanout>`` -> … down to ``depth`` levels below the root."""
        children = [f"{root}.{i}" for i in range(1, fanout + 1)] if depth > 0 else []
        self.article(root, *children)
        for child in children:
            self.tree(child, fanout, depth - 1)
        return self

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/robots.txt":
            return self._robots_response()
        self.requests.append(str(request.url))
        title = unquote(path.removeprefix("/wiki/"))
        if script := self.scripted.get(title):
            return script.pop(0)
        if title in self.http_redirects:
            return httpx.Response(301, headers={"location": url(self.http_redirects[title])})
        if title in self.pages:
            return httpx.Response(200, text=self.pages[title], headers={"content-type": "text/html; charset=UTF-8"})
        return httpx.Response(404, text="not found", headers={"content-type": "text/html"})

    def _robots_response(self) -> httpx.Response:
        if self.robots_status != 200:
            return httpx.Response(self.robots_status)
        if self.robots is None:
            return httpx.Response(404)
        return httpx.Response(200, text=self.robots, headers={"content-type": "text/plain"})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def _links_of(self, title: str) -> list[str]:
        html = self.pages[title]
        return [unquote(part.split('"', 1)[0]) for part in html.split(f'rel="mw:WikiLink" href="{BASE}/wiki/')[1:]]


class FakeFetcher:
    """``PageFetcher`` over a ``MiniWiki`` without httpx: business tests see only the protocol.

    Follows one 301, maps non-2xx to ``FetchError``; ``max_delay_s`` shuffles completion order of concurrent fetches.
    """

    def __init__(self, wiki: MiniWiki, *, max_delay_s: float = 0.0, seed: int = 0) -> None:
        self._wiki = wiki
        self._max_delay_s = max_delay_s
        self._random = random.Random(seed)  # noqa: S311 — test timing only

    async def fetch(self, page_url: str) -> FetchedPage:
        if self._max_delay_s:
            await asyncio.sleep(self._random.uniform(0, self._max_delay_s))
        response = self._wiki.handler(httpx.Request("GET", page_url))
        final = page_url
        if response.status_code == 301:
            final = response.headers["location"]
            response = self._wiki.handler(httpx.Request("GET", final))
        if response.status_code != 200:
            raise FetchError(page_url, SkipReason.HTTP_ERROR, f"HTTP {response.status_code}")
        return FetchedPage(requested_url=page_url, final_url=final, status=200, html=response.text)

    @property
    def requested_titles(self) -> list[str]:
        return [unquote(urlsplit(u).path.removeprefix("/wiki/")) for u in self._wiki.requests]


class InMemoryPageDao:
    def __init__(self) -> None:
        self.rows: dict[str, Page] = {}

    async def list_urls(self) -> set[str]:
        return set(self.rows)

    async def get_html(self, page_url: str) -> str | None:
        page = self.rows.get(page_url)
        return None if page is None else page.html

    async def insert(self, page: Page) -> bool:
        if page.url in self.rows:
            return False
        self.rows[page.url] = page
        return True

    async def count(self) -> int:
        return len(self.rows)


class NoTransaction:
    def transaction(self) -> AbstractAsyncContextManager[None]:
        return _nothing()


@asynccontextmanager
async def _nothing() -> AsyncIterator[None]:
    yield


class DenyRobots:
    def __init__(self, predicate: Callable[[str], bool]) -> None:
        self._deny = predicate

    def allowed(self, page_url: str) -> bool:
        return not self._deny(page_url)
