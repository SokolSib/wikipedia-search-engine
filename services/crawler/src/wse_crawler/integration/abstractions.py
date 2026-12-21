"""Что бизнес-слой знает о Википедии: страницу можно скачать, а robots.txt может это запретить."""

from __future__ import annotations

from typing import Protocol

from wse_crawler.domain.page import FetchedPage


class PageFetcher(Protocol):
    async def fetch(self, url: str) -> FetchedPage:
        """Скачать одну HTML-страницу (с rate limit, retry и ограничением размера); выбрасывает ``FetchError``."""
        ...


class RobotsPolicy(Protocol):
    def allowed(self, url: str) -> bool: ...
