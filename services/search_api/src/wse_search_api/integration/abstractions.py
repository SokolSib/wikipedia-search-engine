"""Protocols of external systems seen by ``business`` (implementations: ``integration.elasticsearch``)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from wse_search_api.domain.result import Readiness, SearchPage


class SearchIndex(Protocol):
    async def search(self, body: Mapping[str, Any]) -> SearchPage:
        """Runs a ``_search`` body against the alias. Raises ``SearchError`` subclasses (never client exceptions)."""
        ...

    async def readiness(self) -> Readiness:
        """Elasticsearch answers, the alias exists, its indices carry the schema version of the contract."""
        ...
