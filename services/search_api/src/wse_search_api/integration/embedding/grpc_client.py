"""``EmbeddingClient`` of search-api: the shared client of ``wse_contracts.embedding.client`` (D-go5-4 B) with its
errors translated into search-api domain errors, so ``business`` never sees gRPC.

One channel per process, created in ``host``. Every call has the deadline ``embedding.timeout_ms`` (lesson 5: the
whole search, embedding included, fits in ~200-300 ms); no retries between services (architecture.md §4).
The size of the returned vector is checked against ``EMBEDDING_DIMS`` of the contract (384): another model behind the
service would make kNN fail in Elasticsearch with a 400 — it is reported as a broken contract (502) instead. ``/ready``
compares the same number with ``dims`` of the index mapping (``EsSearchIndex.readiness``), so an index built with other
dims is caught by the probe, not by every ``/semantic`` call.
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
            _log.warning("embedding unavailable", extra={"error": str(exc)})  # names the address: log, not client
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
