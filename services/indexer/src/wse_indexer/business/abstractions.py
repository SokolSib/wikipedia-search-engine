"""Бизнес-сервисы индексатора. ``Indexer.Run(ctx) error`` из задания соответствует ``run()``:
ошибка — исключение (``IndexerError``), результат — отчёт."""

from __future__ import annotations

from typing import Protocol

from wse_indexer.domain.report import IndexReport


class IndexerService(Protocol):
    async def run(self, report: IndexReport | None = None) -> IndexReport: ...
