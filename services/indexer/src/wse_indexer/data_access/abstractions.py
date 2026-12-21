"""Чтение таблицы ``pages``. DAO никогда не делает commit: транзакции — дело бизнес-слоя (architecture.md §4)."""

from __future__ import annotations

from typing import Protocol

from wse_indexer.domain.page import SourcePage


class PageDao(Protocol):
    async def try_lock_run(self) -> bool:
        """Advisory lock индексатора уровня транзакции: ``False``, если его держит другой прогон."""
        ...

    async def read_batch(self, after_id: int, limit: int) -> list[SourcePage]:
        """Страницы со ``status`` 2xx и ``id > after_id`` в порядке ``id`` (keyset pagination)."""
        ...
