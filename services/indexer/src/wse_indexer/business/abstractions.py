"""Business services of the indexer. ``Indexer.Run(ctx) error`` of the assignment maps to ``run()``:
the error is an exception (``IndexerError``), the result is a report."""

from __future__ import annotations

from typing import Protocol

from wse_indexer.domain.report import IndexReport


class IndexerService(Protocol):
    async def run(self, report: IndexReport | None = None) -> IndexReport: ...
