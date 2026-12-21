"""Протоколы внешних систем, видимые ``business`` (реализации: ``integration.elasticsearch``,
``integration.embedding``)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from wse_search_api.domain.result import Readiness, SearchPage
from wse_search_api.domain.suggestion import SuggestPage


class SearchIndex(Protocol):
    async def search(self, body: Mapping[str, Any]) -> SearchPage:
        """Выполняет тело ``_search`` по alias. Бросает подклассы ``SearchError`` (никогда исключения клиента)."""
        ...

    async def suggest(self, body: Mapping[str, Any]) -> SuggestPage:
        """Выполняет тело ``_search`` с секцией ``suggest``; ошибки те же, что у ``search``."""
        ...

    async def readiness(self) -> Readiness:
        """Elasticsearch отвечает, alias существует, его индексы несут версию схемы из контракта."""
        ...


class EmbeddingClient(Protocol):
    async def embed(self, text: str) -> Sequence[float]:
        """Вектор запроса от embedding-service (та же модель, что у документов, ограничение курса 4).

        Бросает ``EmbeddingUnavailableError`` (503), ``EmbeddingTimeoutError`` (504) или ``EmbeddingBackendError``
        (502, в том числе для вектора, чья размерность не совпадает с индексом). Без ретраев между сервисами.
        """
        ...

    async def readiness(self) -> str:
        """``"ok"``, когда embedding-service принимает вызовы, иначе причина."""
        ...
