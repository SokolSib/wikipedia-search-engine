"""Crawler errors. ``CrawlError`` ends the run (exit code 1); ``FetchError`` only skips one URL."""

from __future__ import annotations

from wse_crawler.domain.report import SkipReason


class CrawlError(Exception):
    """The run cannot continue (bad seed, robots.txt unavailable, ...)."""


class InvalidSeedError(CrawlError):
    pass


class RobotsUnavailableError(CrawlError):
    """robots.txt answered 5xx or could not be fetched: RFC 9309 says assume complete disallow."""


class FetchError(Exception):
    """One page could not be downloaded; the crawl goes on."""

    def __init__(self, url: str, reason: SkipReason, detail: str) -> None:
        super().__init__(f"{url}: {reason.value}: {detail}")
        self.url = url
        self.reason = reason
        self.detail = detail
