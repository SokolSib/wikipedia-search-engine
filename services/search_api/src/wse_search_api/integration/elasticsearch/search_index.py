"""``SearchIndex`` on Elasticsearch 9 (``AsyncElasticsearch``, one client per process, created in ``host``).

Two time limits (analysis D-go3-6): ``timeout`` inside the body bounds the search on the shards (Elasticsearch then
answers ``timed_out: true`` with partial hits — rejected here as a timeout, partial ranking is not served; failed shards
are rejected the same way), and the client ``request_timeout`` bounds the whole HTTP call. No retries between services
(architecture.md §4, integration).

``total`` is exact up to 10 000 hits (the Elasticsearch default ``track_total_hits``); beyond that it is a lower bound.
Counting exactly costs a full pass over the matches, not worth it for a search page (index of ~100 docs in go 3).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any, cast

from elasticsearch import ApiError, AsyncElasticsearch, ConnectionTimeout, NotFoundError, TransportError
from wse_contracts.index_schema import SCHEMA_VERSION

from wse_search_api.domain.errors import (
    IndexUnavailableError,
    SearchBackendError,
    SearchTimeoutError,
    SearchUnavailableError,
)
from wse_search_api.domain.result import Readiness, SearchHit, SearchPage
from wse_search_api.domain.suggestion import SuggestedArticle, SuggestPage, TermCorrection

# JSON keys of the _search body that are Python keywords or reserved in the client signature.
_CLIENT_ARGUMENTS = {"from": "from_", "_source": "source"}
# Elasticsearch is overloaded (rejected execution, circuit breaker) or not ready: retryable, not a bad request.
_UNAVAILABLE_STATUSES = frozenset({429, 503})
_EMBEDDING_FIELD = "embedding"  # dense_vector field of the contract (wse_contracts.index_schema.FIELDS)
_log = logging.getLogger(__name__)


class EsSearchIndex:
    def __init__(
        self, client: AsyncElasticsearch, *, alias: str, request_timeout_s: float, embedding_dims: int
    ) -> None:
        """``embedding_dims``: size of the query vectors search-api accepts from embedding-service; ``/ready`` compares
        it with ``dims`` of the index mapping, which the indexer writes from its own config (``vectors.dims``)."""
        self._es = client
        self._alias = alias
        self._request_timeout_s = request_timeout_s
        self._embedding_dims = embedding_dims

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
        response = await self._run(body)
        hits = response["hits"]
        return SearchPage(
            hits=tuple(_hit(hit) for hit in hits["hits"]),
            total=int(hits["total"]["value"]),
            took_ms=int(response["took"]),
        )

    async def suggest(self, body: Mapping[str, Any]) -> SuggestPage:
        response = await self._run(body)
        articles = tuple(
            SuggestedArticle(title=str(source.get("title", "")), url=str(source.get("url", "")))
            for source in (hit.get("_source", {}) for hit in response["hits"]["hits"])
        )
        corrections = tuple(
            TermCorrection(
                offset=int(entry["offset"]), length=int(entry["length"]), text=str(entry["options"][0]["text"])
            )
            for suggestion in response.get("suggest", {}).values()
            for entry in suggestion
            if entry.get("options")
        )
        return SuggestPage(articles=articles, corrections=corrections, took_ms=int(response["took"]))

    async def _run(self, body: Mapping[str, Any]) -> Mapping[str, Any]:
        """One ``_search`` against the alias; client and partial-result failures become ``SearchError`` subclasses."""
        arguments = {_CLIENT_ARGUMENTS.get(key, key): value for key, value in body.items()}
        try:
            response = await self._es.options(request_timeout=self._request_timeout_s).search(
                index=self._alias, **arguments
            )
        except NotFoundError as exc:
            raise IndexUnavailableError(f"index '{self._alias}' does not exist: run the indexer") from exc
        except ConnectionTimeout as exc:
            # Also a connect timeout or a wait for a free pooled connection: the client cannot tell them apart.
            _log.warning("elasticsearch timeout", extra={"error": str(exc)})
            raise SearchTimeoutError(f"Elasticsearch did not answer in {self._request_timeout_s:g} s") from exc
        except TransportError as exc:
            _log.warning("elasticsearch unreachable", extra={"error": str(exc)})  # may name hosts: log, not client
            raise SearchUnavailableError("Elasticsearch is unreachable") from exc
        except ApiError as exc:
            _log.warning("elasticsearch error", extra={"status": exc.meta.status, "error": str(exc)})
            if exc.meta.status in _UNAVAILABLE_STATUSES:
                raise SearchUnavailableError(f"Elasticsearch is overloaded ({exc.meta.status})") from exc
            raise SearchBackendError(f"Elasticsearch rejected the search ({exc.meta.status})") from exc
        if response.get("timed_out"):
            raise SearchTimeoutError(f"the search exceeded {body.get('timeout')} on the shards")
        if failed := int(response.get("_shards", {}).get("failed", 0)):
            raise SearchBackendError(f"the search failed on {failed} shard(s): partial results are not served")
        return cast("Mapping[str, Any]", response)  # ObjectApiResponse reads like the JSON body

    async def readiness(self) -> Readiness:
        checks = {"elasticsearch": "ok", "index": "ok"}
        try:
            # the search timeout, not the client default (10 s): a probe must not hang longer than a search
            mappings = await self._es.options(request_timeout=self._request_timeout_s).indices.get_mapping(
                index=self._alias
            )
        except NotFoundError:
            checks["index"] = f"alias '{self._alias}' does not exist (run the indexer)"
        except ApiError as exc:  # Elasticsearch answered: name the status, "unreachable" would mislead
            _log.warning("readiness: elasticsearch error", extra={"status": exc.meta.status, "error": str(exc)})
            checks["elasticsearch"] = f"error ({exc.meta.status})"
            checks["index"] = "unknown"
        except TransportError as exc:
            _log.warning("readiness: elasticsearch unreachable", extra={"error": str(exc)})
            checks["elasticsearch"] = "unreachable"
            checks["index"] = "unknown"
        else:
            checks["index"] = self._index_check(mappings.body)
        return Readiness(checks=checks)

    def _index_check(self, mappings: Mapping[str, Any]) -> str:
        """Schema version of the contract, then ``embedding.dims`` = the size of the query vectors: a mismatch would
        fail every ``/semantic`` and ``/hybrid`` call with 502, ``/ready`` names it instead."""
        versions = {
            name: mapping.get("mappings", {}).get("_meta", {}).get("schema_version")
            for name, mapping in mappings.items()
        }
        if wrong := sorted(name for name, version in versions.items() if version != SCHEMA_VERSION):
            return f"schema_version != {SCHEMA_VERSION} in {', '.join(wrong)}"
        for name, mapping in sorted(mappings.items()):
            dims = mapping.get("mappings", {}).get("properties", {}).get(_EMBEDDING_FIELD, {}).get("dims")
            if dims != self._embedding_dims:
                return f"index embedding dims {dims} in {name}, query vectors {self._embedding_dims}"
        return "ok"


def _hit(hit: Mapping[str, Any]) -> SearchHit:
    source = hit.get("_source", {})
    return SearchHit(
        title=str(source.get("title", "")),
        url=str(source.get("url", "")),
        score=float(hit["_score"]),
        explanation=hit.get("_explanation"),
    )
