"""Outcome of a crawl run: what was stored, restored from PostgreSQL or skipped — and why."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum


class SkipReason(StrEnum):
    """Why a URL did not become a new row (logged per URL and counted in the report)."""

    LIMIT = "limit"  # max_pages reached
    ROBOTS = "robots"  # disallowed by robots.txt
    DUPLICATE = "duplicate"  # same canonical URL already stored or claimed in this run (wiki redirect, alias)
    NOT_ARTICLE = "not_article"  # canonical link / HTTP redirect leads outside the articles (namespace, other host)
    HTTP_ERROR = "http_error"  # non-2xx after retries, too many redirects
    NOT_HTML = "not_html"  # Content-Type is not text/html
    TOO_LARGE = "too_large"  # body above http.max_html_bytes
    OFF_HOST = "off_host"  # an HTTP redirect left the allowed host
    NETWORK = "network"  # timeout / connection error after retries


@dataclass(frozen=True, slots=True)
class VisitedPage:
    url: str
    depth: int
    title: str | None


@dataclass(slots=True)
class CrawlReport:
    seed: str
    saved: list[VisitedPage] = field(default_factory=list)  # new rows of this run, in order of insertion
    restored: list[VisitedPage] = field(default_factory=list)  # already stored: links taken from PostgreSQL
    skipped: Counter[SkipReason] = field(default_factory=Counter)
    filtered_links: int = 0  # links dropped by normalisation (namespace, other host, query, ...)
    requests: int = 0  # article URLs downloaded (one per URL: retries, redirects and robots.txt not counted)
    stored_total: int = 0  # rows in pages after the run

    @property
    def max_depth_seen(self) -> int:
        depths = [p.depth for p in (*self.saved, *self.restored)]
        return max(depths, default=0)

    def summary(self) -> dict[str, object]:
        return {
            "seed": self.seed,
            "saved": len(self.saved),
            "restored": len(self.restored),
            "requests": self.requests,
            "stored_total": self.stored_total,
            "max_depth_seen": self.max_depth_seen,
            "filtered_links": self.filtered_links,
            "skipped": {reason.value: count for reason, count in sorted(self.skipped.items())},
        }
