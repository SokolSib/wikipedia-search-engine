"""Итог прогона индексатора: что прочитано, проиндексировано, пропущено (и почему), какой индекс сейчас за alias."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum

from wse_indexer.domain.page import BulkFailure

MAX_FAILURES_IN_SUMMARY = 10


class SkipReason(StrEnum):
    """Почему сохранённая страница не стала документом (пишется в лог по странице, считается в отчёте)."""

    NO_CONTENT = "no_content"  # body.content_selector не найден в HTML
    EMPTY_BODY = "empty_body"  # после очистки ничего не осталось
    NO_TITLE = "no_title"  # нет ни h1#firstHeading, ни pages.title


@dataclass(slots=True)
class IndexReport:
    alias: str
    index: str = ""  # физический индекс, построенный этим прогоном: <alias>_v<N>
    previous: list[str] = field(default_factory=list)  # индексы, на которые alias указывал раньше
    read: int = 0
    indexed: int = 0
    skipped: Counter[SkipReason] = field(default_factory=Counter)
    failures: list[BulkFailure] = field(default_factory=list)
    bulk_requests: int = 0
    embedded: int = 0  # вызовы Embed к embedding-service (по одному на документ)
    embedded_from_body: int = 0  # страницы без вводного абзаца: вектор строится из начала body
    embedding_s: float = 0.0  # время ожидания векторов
    title_mismatches: int = 0  # h1 отличается от pages.title: парсеры краулера и индексатора разошлись
    deleted_versions: list[str] = field(default_factory=list)
    switch_sent: bool = False  # запрос _aliases ушёл: при прерывании с этого момента его исход неизвестен
    switched: bool = False
    duration_s: float = 0.0

    def summary(self) -> dict[str, object]:
        return {
            "alias": self.alias,
            "index": self.index,
            "previous": self.previous,
            "switched": self.switched,
            "read": self.read,
            "indexed": self.indexed,
            "skipped": {reason.value: count for reason, count in sorted(self.skipped.items())},
            "failed": len(self.failures),
            "failures": [{"id": f.doc_id, "reason": f.reason} for f in self.failures[:MAX_FAILURES_IN_SUMMARY]],
            "bulk_requests": self.bulk_requests,
            "embedded": self.embedded,
            "embedded_from_body": self.embedded_from_body,
            "embedding_s": round(self.embedding_s, 2),
            "title_mismatches": self.title_mismatches,
            "deleted_versions": self.deleted_versions,
            "duration_s": round(self.duration_s, 2),
        }
