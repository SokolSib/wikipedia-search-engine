"""Pages: what the fetcher returns and what is stored in ``pages``."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FetchedPage:
    """A successful (2xx, HTML) response.

    ``final_url`` differs from ``requested_url`` after an HTTP redirect (e.g. lower-case title -> 301). A wiki redirect
    is not an HTTP redirect: Wikipedia answers 200 at the alias URL, the target is only in ``<link rel="canonical">``.
    """

    requested_url: str
    final_url: str
    status: int
    html: str


@dataclass(frozen=True, slots=True)
class Page:
    """A row of ``pages``: ``url`` is the canonical article URL."""

    url: str
    title: str | None
    html: str
    status: int


@dataclass(frozen=True, slots=True)
class CrawlLimits:
    """BFS limits of the assignment: seed has depth 0; pages of depth ``max_depth`` are stored, their links are not
    followed. ``max_pages`` bounds the number of rows in ``pages`` (a resumed crawl continues up to the same total)."""

    max_depth: int
    max_pages: int
    concurrency: int

    def __post_init__(self) -> None:
        if self.max_depth < 0 or self.max_pages < 1 or self.concurrency < 1:
            raise ValueError(f"invalid crawl limits: {self}")
