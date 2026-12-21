"""``/ready``: Elasticsearch and the index (``/search``) plus embedding-service (``/semantic``, ``/hybrid``).

Owner decision D-go5-5 B: search-api starts without waiting for embedding-service; until it answers ``/ready`` is 503
and names it, ``/semantic`` and ``/hybrid`` answer 503, ``/search`` keeps working.
"""

from __future__ import annotations

from wse_search_api.domain.result import Readiness
from wse_search_api.integration.abstractions import EmbeddingClient, SearchIndex


class WikiReadinessService:
    def __init__(self, index: SearchIndex, embedder: EmbeddingClient) -> None:
        self._index = index
        self._embedder = embedder

    async def readiness(self) -> Readiness:
        index = await self._index.readiness()
        return Readiness(checks={**index.checks, "embedding": await self._embedder.readiness()})
