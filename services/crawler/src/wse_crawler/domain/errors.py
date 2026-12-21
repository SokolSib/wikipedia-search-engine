"""Ошибки crawler. ``CrawlError`` завершает запуск (код выхода 1); ``FetchError`` лишь пропускает один URL."""

from __future__ import annotations

from wse_crawler.domain.report import SkipReason


class CrawlError(Exception):
    """Запуск не может продолжаться (плохой seed, robots.txt недоступен, ...)."""


class InvalidSeedError(CrawlError):
    pass


class RobotsUnavailableError(CrawlError):
    """robots.txt ответил 5xx или не скачался: по RFC 9309 считаем, что запрещено всё."""


class FetchError(Exception):
    """Одну страницу не удалось скачать; обход продолжается."""

    def __init__(self, url: str, reason: SkipReason, detail: str) -> None:
        super().__init__(f"{url}: {reason.value}: {detail}")
        self.url = url
        self.reason = reason
        self.detail = detail
