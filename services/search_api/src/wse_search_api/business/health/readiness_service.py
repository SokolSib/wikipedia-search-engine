"""``/ready``: Elasticsearch и индекс (``/search``) плюс embedding-service (``/semantic``, ``/hybrid``).

Решение владельца D-go5-5 B: search-api стартует, не дожидаясь embedding-service; пока тот не отвечает, ``/ready``
отдаёт 503 и называет его, ``/semantic`` и ``/hybrid`` отвечают 503, ``/search`` продолжает работать.
"""

from __future__ import annotations

import asyncio

from wse_search_api.domain.result import Readiness
from wse_search_api.integration.abstractions import EmbeddingClient, SearchIndex


class WikiReadinessService:
    def __init__(self, index: SearchIndex, embedder: EmbeddingClient) -> None:
        self._index = index
        self._embedder = embedder

    async def readiness(self) -> Readiness:
        # параллельно: проба ждёт самую медленную проверку, а не сумму обеих
        index, embedding = await asyncio.gather(self._index.readiness(), self._embedder.readiness())
        return Readiness(checks={**index.checks, "embedding": embedding})
