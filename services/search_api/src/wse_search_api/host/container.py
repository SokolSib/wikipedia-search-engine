"""Composition root: the only place that knows the implementations and wires them (architecture.md §4, host).

Lifetime: one Elasticsearch client (connection pool) and one gRPC channel to embedding-service per process, closed on
shutdown.
Warmup: Elasticsearch must answer, otherwise the service does not start. A missing alias does not stop the start
(the indexer may still be running in docker compose): ``/ready`` reports it and ``/search`` answers 503 (D-go3-5 B).
embedding-service is not waited for either (D-go5-5 B): ``/ready`` and ``/semantic``/``/hybrid`` report it, ``/search``
works without it.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

from elasticsearch import AsyncElasticsearch
from wse_contracts.embedding.client import EmbeddingServiceClient, open_channel
from wse_contracts.index_schema import EMBEDDING_DIMS

from wse_search_api.api.application import Services
from wse_search_api.business.health.readiness_service import WikiReadinessService
from wse_search_api.business.hybrid.hybrid_service import HybridDefaults, WikiHybridService
from wse_search_api.business.search.search_service import SearchLimits, WikiSearchService
from wse_search_api.business.semantic.semantic_service import RankedLimits, WikiSemanticService
from wse_search_api.business.suggest.suggest_service import SuggestLimits, WikiSuggestService
from wse_search_api.domain.query import Bm25Params, HybridParams, KnnParams
from wse_search_api.domain.suggestion import SuggestParams
from wse_search_api.host.settings import SearchApiSettings
from wse_search_api.integration.elasticsearch.search_index import EsSearchIndex
from wse_search_api.integration.embedding.grpc_client import GrpcEmbeddingClient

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


def knn_defaults(settings: SearchApiSettings) -> KnnParams:
    knn = settings.knn
    return KnnParams(
        num_candidates_factor=knn.num_candidates_factor,
        min_num_candidates=knn.min_num_candidates,
        similarity=knn.similarity,
    )


def hybrid_defaults(settings: SearchApiSettings) -> HybridParams:
    hybrid = settings.hybrid
    return HybridParams(
        rank_constant=hybrid.rank_constant,
        window=hybrid.window,
        bm25_weight=hybrid.bm25_weight,
        knn_weight=hybrid.knn_weight,
    )


def ranked_limits(settings: SearchApiSettings) -> RankedLimits:
    return RankedLimits(
        max_query_chars=settings.query.max_len,
        max_query_terms=settings.query.max_terms,
        default_k=settings.knn.default_k,
        max_k=settings.knn.max_k,
        timeout_ms=settings.search.timeout_ms,
    )


def suggest_limits(settings: SearchApiSettings) -> SuggestLimits:
    suggest = settings.suggest
    return SuggestLimits(
        max_query_chars=settings.query.max_len,
        max_query_terms=settings.query.max_terms,
        min_chars=suggest.min_chars,
        default_size=suggest.default_size,
        max_size=suggest.max_size,
        timeout_ms=settings.search.timeout_ms,
    )


def suggest_params(settings: SearchApiSettings) -> SuggestParams:
    return SuggestParams(correction_field=settings.suggest.correction_field, max_edits=settings.suggest.max_edits)


@asynccontextmanager
async def build_services(settings: SearchApiSettings) -> AsyncIterator[Services]:
    async with AsyncExitStack() as stack:
        client = AsyncElasticsearch(
            settings.elasticsearch.url,
            request_timeout=settings.elasticsearch.request_timeout_s,  # warmup and /ready
            max_retries=0,  # no retries between services (architecture.md §4 integration)
            connections_per_node=settings.search.connections_per_node,
        )
        stack.push_async_callback(client.close)
        index = EsSearchIndex(
            client,
            alias=settings.index.alias,
            request_timeout_s=settings.search.request_timeout_ms / 1000,
            embedding_dims=EMBEDDING_DIMS,  # /ready compares it with the dims of the index mapping
        )
        version = await index.ping()  # warmup: raises SearchUnavailableError, the start fails
        embedding = settings.embedding
        channel = open_channel(embedding.address, max_message_mb=embedding.max_message_mb)
        stack.push_async_callback(channel.close)
        embedder = GrpcEmbeddingClient(
            EmbeddingServiceClient(channel, address=embedding.address, timeout_s=embedding.timeout_ms / 1000),
            dims=EMBEDDING_DIMS,
            ready_timeout_s=embedding.ready_timeout_ms / 1000,
        )
        allow = settings.debug.allow_param_overrides
        bm25 = bm25_defaults(settings)
        knn = knn_defaults(settings)
        services = Services(
            search=WikiSearchService(index, limits=search_limits(settings), defaults=bm25, allow_param_overrides=allow),
            semantic=WikiSemanticService(
                index, embedder, limits=ranked_limits(settings), defaults=knn, allow_param_overrides=allow
            ),
            hybrid=WikiHybridService(
                index,
                embedder,
                limits=ranked_limits(settings),
                defaults=HybridDefaults(bm25=bm25, knn=knn, hybrid=hybrid_defaults(settings)),
                allow_param_overrides=allow,
            ),
            suggest=WikiSuggestService(index, limits=suggest_limits(settings), params=suggest_params(settings)),
            readiness=WikiReadinessService(index, embedder),
        )
        readiness = await services.readiness.readiness()
        _log.info(
            "search-api ready" if readiness.ready else "search-api started, not ready",
            extra={
                "elasticsearch_version": version,
                "alias": index.alias,
                "embedding": embedding.address,
                "checks": readiness.checks,
            },
        )
        if allow:
            _log.warning("debug.allow_param_overrides is on: search parameters and explain are accepted in requests")
        yield services
