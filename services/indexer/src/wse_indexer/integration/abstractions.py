"""Внешние системы за протоколами: поисковый индекс (``EsSearchIndex``) и embedding-сервис
(``GrpcEmbeddingClient``). Индексатор не знает ни модели, ни библиотеки за векторами (ограничение курса 4).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from wse_contracts.index_schema import IndexOptions

from wse_indexer.domain.page import BulkResult, IndexDocument


class SearchIndex(Protocol):
    async def alias_targets(self, alias: str) -> list[str]:
        """Индексы, на которые указывает alias (пусто: alias нет). ``AliasTakenError``, если это имя индекса."""
        ...

    async def list_indices(self, pattern: str) -> list[str]: ...

    async def create_index(self, name: str, options: IndexOptions, *, refresh_interval: str) -> None:
        """Индекс со схемой из ``wse_contracts.index_schema`` и заданным ``refresh_interval``."""
        ...

    async def schema_version(self, name: str) -> int | None:
        """``_meta.schema_version`` индекса; ``None``, если его нет (индекс автосоздан записью)."""
        ...

    async def bulk_index(self, name: str, documents: Sequence[IndexDocument]) -> BulkResult:
        """Один запрос ``_bulk`` (дробится только сверх ``bulk.max_bytes``); сбои по документам возвращаются."""
        ...

    async def finish_load(self, name: str, *, refresh_interval: str, wait_for_status: str) -> None:
        """Восстановить ``refresh_interval``, refresh, дождаться health-статуса; ``IndexBuildError`` по timeout."""
        ...

    async def count(self, name: str) -> int: ...

    async def switch_alias(self, alias: str, *, to: str, remove_from: Sequence[str]) -> None:
        """Один атомарный запрос ``_aliases``: поиск видит либо старый индекс, либо новый, но не ни одного и не оба.
        ``AliasSwitchRejectedError``, если Elasticsearch его отклонил (ничего не изменилось); другие ошибки: состояние
        неизвестно."""
        ...

    async def delete_index(self, name: str) -> None: ...


class EmbeddingClient(Protocol):
    async def wait_ready(self, timeout_s: float) -> None:
        """Ждать, пока сервис начнёт принимать вызовы (он слушает только после загрузки модели);
        ``EmbeddingUnavailableError`` по истечении ``timeout_s``."""
        ...

    async def embed(self, text: str) -> Sequence[float]:
        """``embedding.EmbeddingService/Embed``. ``EmbeddingUnavailableError`` (недоступен, timeout) или
        ``EmbeddingError`` (отклонил, упал). Без retry между сервисами (architecture.md §4 integration)."""
        ...
