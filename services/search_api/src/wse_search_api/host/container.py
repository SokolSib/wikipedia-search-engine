"""Composition root: the only place that knows the implementations and wires them (architecture.md §4, host).

Lifetime: one Elasticsearch client per process (connection pool), closed on shutdown.
Warmup: Elasticsearch must answer, otherwise the service does not start. A missing alias does not stop the start
(the indexer may still be running in docker compose): ``/ready`` reports it and ``/search`` answers 503 (D-go3-5 B).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from elasticsearch import AsyncElasticsearch

from wse_search_api.business.search.search_service import SearchLimits, WikiSearchService
from wse_search_api.domain.query import Bm25Params
from wse_search_api.host.settings import SearchApiSettings
from wse_search_api.integration.elasticsearch.search_index import EsSearchIndex

_log = logging.getLogger(__name__)


def bm25_defaults(settings: SearchApiSettings) -> Bm25Params:
    bm25 = settings.bm25
    return Bm25Params(
        title_boost=bm25.title_boost,
        body_boost=bm25.body_boost,
        type=bm25.multi_match_type,
        tie_breaker=bm25.tie_breaker,
        operator=bm25.operator,
        minimum_should_match=bm25.minimum_should_match,
        fuzziness=bm25.fuzziness,
        fuzziness_max_terms=bm25.fuzziness_max_terms,
        phrase_boost=bm25.phrase_boost,
    )


def search_limits(settings: SearchApiSettings) -> SearchLimits:
    return SearchLimits(
        max_query_chars=settings.query.max_len,
        max_query_terms=settings.query.max_terms,
        default_size=settings.paging.default_size,
        max_size=settings.paging.max_size,
        max_window=settings.paging.max_window,
        timeout_ms=settings.search.timeout_ms,
    )


@asynccontextmanager
async def build_search_service(settings: SearchApiSettings) -> AsyncIterator[WikiSearchService]:
    async with AsyncExitStack() as stack:
        client = AsyncElasticsearch(
            settings.elasticsearch.url,
            request_timeout=settings.elasticsearch.request_timeout_s,  # warmup and /ready
            max_retries=0,  # no retries between services (architecture.md §4 integration)
            connections_per_node=settings.search.connections_per_node,
        )
        stack.push_async_callback(client.close)
        index = EsSearchIndex(
            client, alias=settings.index.alias, request_timeout_s=settings.search.request_timeout_ms / 1000
        )
        version = await index.ping()  # warmup: raises SearchUnavailableError, the start fails
        service = WikiSearchService(
            index,
            limits=search_limits(settings),
            defaults=bm25_defaults(settings),
            allow_param_overrides=settings.debug.allow_param_overrides,
        )
        readiness = await service.readiness()
        _log.info(
            "search-api ready" if readiness.ready else "search-api started, not ready",
            extra={"elasticsearch_version": version, "alias": index.alias, "checks": readiness.checks},
        )
        if settings.debug.allow_param_overrides:
            _log.warning("debug.allow_param_overrides is on: BM25 parameters and explain are accepted in requests")
        yield service
