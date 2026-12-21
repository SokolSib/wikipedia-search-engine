"""Страницы: что возвращает fetcher и что хранится в ``pages``."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FetchedPage:
    """Успешный ответ (2xx, HTML).

    ``final_url`` отличается от ``requested_url`` после HTTP-редиректа (напр. заголовок в нижнем регистре -> 301).
    Вики-редирект — не HTTP-редирект: Википедия отвечает 200 по URL алиаса, цель есть только
    в ``<link rel="canonical">``.
    """

    requested_url: str
    final_url: str
    status: int
    html: str


@dataclass(frozen=True, slots=True)
class Page:
    """Строка ``pages``: ``url`` — канонический URL статьи."""

    url: str
    title: str | None
    html: str
    status: int


@dataclass(frozen=True, slots=True)
class CrawlLimits:
    """Лимиты BFS из задания: у seed глубина 0; страницы глубины ``max_depth`` сохраняются, их ссылки не обходятся.
    ``max_pages`` ограничивает число строк в ``pages`` (возобновлённый обход продолжается до того же общего числа)."""

    max_depth: int
    max_pages: int
    concurrency: int

    def __post_init__(self) -> None:
        if self.max_depth < 0 or self.max_pages < 1 or self.concurrency < 1:
            raise ValueError(f"invalid crawl limits: {self}")
