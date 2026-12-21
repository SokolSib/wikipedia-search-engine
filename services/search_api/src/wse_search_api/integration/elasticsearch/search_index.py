"""``SearchIndex`` on Elasticsearch 9 (``AsyncElasticsearch``, one client per process, created in ``host``).

Two time limits (analysis D-go3-6): ``timeout`` inside the body bounds the search on the shards (Elasticsearch then
answers ``timed_out: true`` with partial hits — rejected here as a timeout, partial ranking is not served), and the
client ``request_timeout`` bounds the whole HTTP call. No retries between services (architecture.md §4, integration).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from elasticsearch import ApiError, AsyncElasticsearch, ConnectionTimeout, NotFoundError, TransportError
from wse_contracts.index_schema import SCHEMA_VERSION

from wse_search_api.domain.errors import (
    IndexUnavailableError,
    SearchBackendError,
    SearchTimeoutError,
    SearchUnavailableError,
)
from wse_search_api.domain.result import Readiness, SearchHit, SearchPage

# JSON keys of the _search body that are Python keywords or reserved in the client signature.
_CLIENT_ARGUMENTS = {"from": "from_", "_source": "source"}


class EsSearchIndex:
    def __init__(self, client: AsyncElasticsearch, *, alias: str, request_timeout_s: float) -> None:
        self._es = client
        self._alias = alias
        self._request_timeout_s = request_timeout_s

    @property
    def alias(self) -> str:
        return self._alias

    async def ping(self) -> str:
        """Warmup: the cluster answers; returns its version."""
        try:
            info = await self._es.info()
        except (TransportError, ApiError) as exc:
            raise SearchUnavailableError(f"Elasticsearch is unreachable: {exc}") from exc
        return str(info["version"]["number"])

    async def search(self, body: Mapping[str, Any]) -> SearchPage:
        arguments = {_CLIENT_ARGUMENTS.get(key, key): value for key, value in body.items()}
        try:
            response = await self._es.options(request_timeout=self._request_timeout_s).search(
                index=self._alias, **arguments
            )
        except NotFoundError as exc:
            raise IndexUnavailableError(f"index '{self._alias}' does not exist: run the indexer") from exc
        except ConnectionTimeout as exc:
            raise SearchTimeoutError(f"Elasticsearch did not answer in {self._request_timeout_s:g} s") from exc
        except TransportError as exc:
            raise SearchUnavailableError(f"Elasticsearch is unreachable: {exc}") from exc
        except ApiError as exc:
            raise SearchBackendError(f"Elasticsearch rejected the search: {exc.meta.status} {exc.message}") from exc
        if response.get("timed_out"):
            raise SearchTimeoutError(f"the search exceeded {body.get('timeout')} on the shards")
        hits = response["hits"]
        return SearchPage(
            hits=tuple(_hit(hit) for hit in hits["hits"]),
            total=int(hits["total"]["value"]),
            took_ms=int(response["took"]),
        )

    async def readiness(self) -> Readiness:
        checks = {"elasticsearch": "ok", "index": "ok"}
        try:
            mappings = await self._es.indices.get_mapping(index=self._alias)
        except NotFoundError:
            checks["index"] = f"alias '{self._alias}' does not exist (run the indexer)"
        except (TransportError, ApiError) as exc:
            checks["elasticsearch"] = f"unreachable: {exc}"
            checks["index"] = "unknown"
        else:
            versions = {
                name: mapping.get("mappings", {}).get("_meta", {}).get("schema_version")
                for name, mapping in mappings.body.items()
            }
            if wrong := sorted(name for name, version in versions.items() if version != SCHEMA_VERSION):
                checks["index"] = f"schema_version != {SCHEMA_VERSION} in {', '.join(wrong)}"
        return Readiness(checks=checks)


def _hit(hit: Mapping[str, Any]) -> SearchHit:
    source = hit.get("_source", {})
    return SearchHit(
        title=str(source.get("title", "")),
        url=str(source.get("url", "")),
        score=float(hit["_score"]),
        explanation=hit.get("_explanation"),
    )
