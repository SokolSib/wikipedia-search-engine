"""``SearchIndex`` на Elasticsearch 9 (``AsyncElasticsearch``, один клиент на процесс, создаётся в ``host``).

Два лимита времени (analysis D-go3-6): ``timeout`` внутри тела ограничивает поиск на шардах (Elasticsearch тогда
отвечает ``timed_out: true`` с частью хитов — здесь это отклоняется как таймаут, частичное ранжирование не отдаём;
сбойные шарды отклоняются так же), а ``request_timeout`` клиента ограничивает весь HTTP-вызов. Без ретраев между
сервисами (architecture.md §4, integration).

``total`` точен до 10 000 хитов (умолчание Elasticsearch ``track_total_hits``); дальше это нижняя граница.
Точный подсчёт стоит полного прохода по совпадениям, для страницы поиска оно того не стоит (индекс ~100 документов
в go 3).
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

# JSON-ключи тела _search, которые являются ключевыми словами Python или заняты в сигнатуре клиента.
_CLIENT_ARGUMENTS = {"from": "from_", "_source": "source"}
# Elasticsearch перегружен (rejected execution, circuit breaker) или не готов: можно повторить, запрос не плохой.
_UNAVAILABLE_STATUSES = frozenset({429, 503})
_EMBEDDING_FIELD = "embedding"  # поле dense_vector из контракта (wse_contracts.index_schema.FIELDS)
_log = logging.getLogger(__name__)


class EsSearchIndex:
    def __init__(
        self, client: AsyncElasticsearch, *, alias: str, request_timeout_s: float, embedding_dims: int
    ) -> None:
        """``embedding_dims``: размерность векторов запроса, которые search-api принимает от embedding-service;
        ``/ready`` сверяет её с ``dims`` в mapping индекса, которые индексатор пишет из своего конфига
        (``vectors.dims``)."""
        self._es = client
        self._alias = alias
        self._request_timeout_s = request_timeout_s
        self._embedding_dims = embedding_dims

    @property
    def alias(self) -> str:
        return self._alias

    async def ping(self) -> str:
        """Warmup: кластер отвечает; возвращает его версию."""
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
        """Один ``_search`` по alias; сбои клиента и частичные результаты превращаются в подклассы ``SearchError``."""
        arguments = {_CLIENT_ARGUMENTS.get(key, key): value for key, value in body.items()}
        try:
            response = await self._es.options(request_timeout=self._request_timeout_s).search(
                index=self._alias, **arguments
            )
        except NotFoundError as exc:
            raise IndexUnavailableError(f"index '{self._alias}' does not exist: run the indexer") from exc
        except ConnectionTimeout as exc:
            # Это и таймаут соединения, и ожидание свободного соединения из пула: клиент их не различает.
            _log.warning("elasticsearch timeout", extra={"error": str(exc)})
            raise SearchTimeoutError(f"Elasticsearch did not answer in {self._request_timeout_s:g} s") from exc
        except TransportError as exc:
            _log.warning("elasticsearch unreachable", extra={"error": str(exc)})  # возможны хосты: в лог, не клиенту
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
        return cast("Mapping[str, Any]", response)  # ObjectApiResponse читается как JSON-тело

    async def readiness(self) -> Readiness:
        checks = {"elasticsearch": "ok", "index": "ok"}
        try:
            # таймаут поиска, а не умолчание клиента (10 s): проба не должна висеть дольше поиска
            mappings = await self._es.options(request_timeout=self._request_timeout_s).indices.get_mapping(
                index=self._alias
            )
        except NotFoundError:
            checks["index"] = f"alias '{self._alias}' does not exist (run the indexer)"
        except ApiError as exc:  # Elasticsearch ответил: называем статус, "unreachable" ввёл бы в заблуждение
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
        """Версия схемы из контракта, затем ``embedding.dims`` = размерность векторов запроса: расхождение уронило бы
        каждый вызов ``/semantic`` и ``/hybrid`` с 502, вместо этого его называет ``/ready``."""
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
