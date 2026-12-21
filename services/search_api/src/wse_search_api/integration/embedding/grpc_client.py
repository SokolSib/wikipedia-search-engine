"""``EmbeddingClient`` в search-api: общий клиент из ``wse_contracts.embedding.client`` (D-go5-4 B), чьи ошибки
переведены в доменные ошибки search-api, так что ``business`` никогда не видит gRPC.

Один канал на процесс, создаётся в ``host``. У каждого вызова deadline ``embedding.timeout_ms`` (урок 5: весь
поиск вместе с embedding укладывается в ~200-300 мс); без ретраев между сервисами (architecture.md §4).
Размерность возвращённого вектора сверяется с ``EMBEDDING_DIMS`` из контракта (384): другая модель за сервисом
уронила бы kNN в Elasticsearch с 400 — вместо этого это сообщается как нарушенный контракт (502). ``/ready``
сверяет то же число с ``dims`` в mapping индекса (``EsSearchIndex.readiness``), так что индекс, собранный с другой
размерностью, ловит проба, а не каждый вызов ``/semantic``.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from wse_contracts.embedding.client import (
    EmbeddingServiceClient,
    EmbeddingServiceRejectedError,
    EmbeddingServiceTimeoutError,
    EmbeddingServiceUnavailableError,
)

from wse_search_api.domain.errors import EmbeddingBackendError, EmbeddingTimeoutError, EmbeddingUnavailableError

_log = logging.getLogger(__name__)


class GrpcEmbeddingClient:
    def __init__(self, client: EmbeddingServiceClient, *, dims: int, ready_timeout_s: float) -> None:
        self._client = client
        self._dims = dims
        self._ready_timeout_s = ready_timeout_s

    async def embed(self, text: str) -> Sequence[float]:
        try:
            vector = await self._client.embed(text)
        except EmbeddingServiceTimeoutError as exc:
            _log.warning("embedding timeout", extra={"error": str(exc)})
            raise EmbeddingTimeoutError("embedding-service did not answer in time") from exc
        except EmbeddingServiceUnavailableError as exc:
            _log.warning("embedding unavailable", extra={"error": str(exc)})  # называет адрес: в лог, не клиенту
            raise EmbeddingUnavailableError("embedding-service is unavailable") from exc
        except EmbeddingServiceRejectedError as exc:
            _log.warning("embedding failed", extra={"error": str(exc)})
            raise EmbeddingBackendError("embedding-service failed to embed the query") from exc
        if len(vector) != self._dims:
            raise EmbeddingBackendError(
                f"embedding-service returned {len(vector)} dimensions, the index has {self._dims}"
            )
        return vector

    async def readiness(self) -> str:
        try:
            await self._client.wait_ready(self._ready_timeout_s)
        except EmbeddingServiceUnavailableError:
            return f"not ready after {self._ready_timeout_s:g} s"
        return "ok"
