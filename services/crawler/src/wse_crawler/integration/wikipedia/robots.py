"""robots.txt разрешённого хоста через protego (RFC 9309: побеждает самое длинное совпадение, ``*`` / ``$``, %-кодирование).

Скачивается один раз за запуск. RFC 9309 §2.3.1: 4xx -> правил нет (разрешено всё); 429, 5xx или недоступен ->
запрещено всё, поэтому обход останавливается с ``RobotsUnavailableError``, а не гадает.
"""

from __future__ import annotations

import logging

import httpx
from protego import Protego

from wse_crawler.domain.errors import RobotsUnavailableError

_log = logging.getLogger(__name__)
_TOO_MANY_REQUESTS = 429
_CLIENT_ERROR = frozenset(range(400, 500)) - {_TOO_MANY_REQUESTS}  # 429 = недоступен, как 5xx


class AllowAllRobots:
    """``http.respect_robots: false`` — только для тестов против локальной заглушки; для Википедии никогда."""

    def allowed(self, url: str) -> bool:
        return True


class ProtegoRobotsPolicy:
    def __init__(self, rules: Protego | None, user_agent: str) -> None:
        self._rules = rules
        self._user_agent = user_agent

    @classmethod
    async def load(cls, client: httpx.AsyncClient, robots_url: str, user_agent: str) -> ProtegoRobotsPolicy:
        try:
            response = await client.get(robots_url)
        except httpx.HTTPError as exc:
            raise RobotsUnavailableError(f"{robots_url}: {type(exc).__name__}: {exc}") from exc
        if response.status_code in _CLIENT_ERROR:
            _log.warning(
                "robots.txt not found, no restrictions", extra={"url": robots_url, "status": response.status_code}
            )
            return cls(None, user_agent)
        if not response.is_success:
            raise RobotsUnavailableError(f"{robots_url}: HTTP {response.status_code}")
        rules = Protego.parse(response.text)
        _log.info("robots.txt loaded", extra={"url": robots_url, "crawl_delay": rules.crawl_delay(user_agent)})
        return cls(rules, user_agent)

    def allowed(self, url: str) -> bool:
        return self._rules is None or self._rules.can_fetch(url, self._user_agent)
