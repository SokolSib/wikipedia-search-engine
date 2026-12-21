"""Composition root: the only place that knows the implementations and wires them (architecture.md §4, host).

Lifetime: one PostgreSQL pool and one Elasticsearch client per run, both closed when the context exits.
Warmup: PostgreSQL and Elasticsearch must answer before anything is read or created.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass

from elasticsearch import AsyncElasticsearch
from wse_common.db import DbExecutor
from wse_contracts.index_schema import IndexOptions

from wse_indexer.business.index.html_extractor import ExtractionRules
from wse_indexer.business.index.indexer_service import IndexerOptions, WikiIndexerService
from wse_indexer.data_access.postgres.page_dao import PgPageDao
from wse_indexer.host.settings import IndexerSettings
from wse_indexer.integration.elasticsearch.search_index import BulkOptions, EsSearchIndex

APPLICATION_NAME = "wse-indexer"
_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Container:
    indexer: WikiIndexerService
    search_index: EsSearchIndex


def indexer_options(settings: IndexerSettings) -> IndexerOptions:
    index, bulk, body = settings.index, settings.bulk, settings.body
    return IndexerOptions(
        alias=index.alias,
        index=IndexOptions(
            analyzer=index.analyzer,
            synonyms=tuple(index.synonyms),
            bm25_k1=index.bm25_k1,
            bm25_b=index.bm25_b,
            title_bm25_b=index.title_bm25_b,
            shards=index.shards,
            replicas=index.replicas,
            refresh_interval=index.refresh_interval,
            meta={"created_by": APPLICATION_NAME},
        ),
        extraction=ExtractionRules(
            content_selector=body.content_selector,
            exclude_selectors=tuple(body.exclude_selectors),
            exclude_sections=tuple(body.exclude_sections),
            max_chars=body.max_chars,
        ),
        read_batch_size=settings.read.batch_size,
        bulk_batch_docs=bulk.batch_docs,
        refresh_interval_during_load=bulk.refresh_interval_during_load,
        max_failed_docs=bulk.max_failed_docs,
        keep_previous=index.keep_previous,
        wait_for_status=index.wait_for_status.value,
    )


@asynccontextmanager
async def build_container(settings: IndexerSettings) -> AsyncIterator[Container]:
    async with AsyncExitStack() as stack:
        executor = await DbExecutor.open(settings.postgres, application_name=APPLICATION_NAME)  # warmup: PG
        stack.push_async_callback(executor.close)
        client = AsyncElasticsearch(
            settings.elasticsearch.url,
            request_timeout=settings.elasticsearch.request_timeout_s,
            max_retries=0,  # no transport retries between services (architecture.md §4 integration); bulk 429 only
        )
        stack.push_async_callback(client.close)
        search_index = EsSearchIndex(
            client,
            BulkOptions(
                max_bytes=settings.bulk.max_bytes,
                max_retries=settings.bulk.max_retries,
                initial_backoff_s=settings.bulk.initial_backoff_s,
                max_backoff_s=settings.bulk.max_backoff_s,
                ready_timeout_s=settings.index.ready_timeout_s,
                request_timeout_s=settings.bulk.request_timeout_s,
            ),
        )
        version = await search_index.ping()  # warmup: ES
        _log.info("elasticsearch reachable", extra={"version": version})
        indexer = WikiIndexerService(
            pages=PgPageDao(executor), uow=executor, index=search_index, options=indexer_options(settings)
        )
        yield Container(indexer=indexer, search_index=search_index)
