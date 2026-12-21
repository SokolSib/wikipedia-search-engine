"""Итог запуска обхода: что сохранено, восстановлено из PostgreSQL или пропущено — и почему."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum


class SkipReason(StrEnum):
    """Почему URL не стал новой строкой (логируется по каждому URL и считается в отчёте)."""

    LIMIT = "limit"  # достигнут max_pages
    ROBOTS = "robots"  # запрещено robots.txt
    DUPLICATE = "duplicate"  # тот же канонический URL уже сохранён или занят в этом запуске (вики-редирект, алиас)
    NOT_ARTICLE = "not_article"  # canonical-ссылка / HTTP-редирект ведёт за пределы статей (namespace, другой хост)
    HTTP_ERROR = "http_error"  # не 2xx после retry, слишком много редиректов
    NOT_HTML = "not_html"  # Content-Type — не text/html
    TOO_LARGE = "too_large"  # тело больше http.max_html_bytes
    OFF_HOST = "off_host"  # HTTP-редирект увёл с разрешённого хоста
    NETWORK = "network"  # таймаут / ошибка соединения после retry


@dataclass(frozen=True, slots=True)
class VisitedPage:
    url: str
    depth: int
    title: str | None


@dataclass(slots=True)
class CrawlReport:
    seed: str
    saved: list[VisitedPage] = field(default_factory=list)  # новые строки этого запуска, в порядке вставки
    restored: list[VisitedPage] = field(default_factory=list)  # уже сохранённые: ссылки взяты из PostgreSQL
    skipped: Counter[SkipReason] = field(default_factory=Counter)
    filtered_links: int = 0  # ссылки, отброшенные нормализацией (namespace, другой хост, query, ...)
    requests: int = 0  # скачанные URL статей (по одному на URL: retry, редиректы и robots.txt не считаются)
    stored_total: int = 0  # строк в pages после запуска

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
