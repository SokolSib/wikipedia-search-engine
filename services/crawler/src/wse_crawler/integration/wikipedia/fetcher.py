"""Скачивает одну страницу Википедии через httpx (анализ D-go1-8).

- Каждая попытка сначала ждёт общий rate limiter.
- Retry с экспоненциальным backoff + jitter только для 429, 5xx, таймаутов и ошибок соединения; ``Retry-After``
  соблюдается до ``max_backoff_s``. Прочие 4xx, не-HTML, слишком большие ответы и ответы с чужого хоста падают сразу.
- ``Retry-After`` у 429/503 также ставит на паузу общий rate limiter: замедляется каждый воркер, а не только этот.
- Тело читается потоком и обрезается на ``max_html_bytes`` (сначала проверяется ``Content-Length``, если он есть).
- HTTP-редиректы проходятся здесь, по одному шагу (``max_redirects``): каждая цель проверяется на разрешённый хост
  и robots.txt **до** запроса; каждый шаг ждёт rate limiter.
- Неизвестная кодировка откатывается на UTF-8; некорректный ``Location`` — сбой одного URL, а не падение запуска.
- Символы NUL выкидываются из декодированного HTML: PostgreSQL ``text`` не может их хранить (psycopg ``DataError``),
  и одна такая страница иначе остановила бы весь запуск. HTML и так запрещает NUL, браузеры игнорируют или заменяют его.
"""

from __future__ import annotations

import asyncio
import codecs
import logging
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from wse_crawler.domain.errors import FetchError
from wse_crawler.domain.page import FetchedPage
from wse_crawler.domain.report import SkipReason
from wse_crawler.integration.abstractions import RobotsPolicy
from wse_crawler.integration.wikipedia.rate_limiter import RateLimiter

_log = logging.getLogger(__name__)

_TOO_MANY_REQUESTS = 429
_SERVER_ERROR = 500
_HTML_TYPES = ("text/html", "application/xhtml+xml")


@dataclass(frozen=True, slots=True)
class FetchOptions:
    allowed_host: str
    max_retries: int
    backoff_base_s: float
    max_backoff_s: float
    max_html_bytes: int
    max_redirects: int


class _RetryableError(Exception):
    def __init__(self, reason: SkipReason, detail: str, retry_after_s: float | None = None) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail
        self.retry_after_s = retry_after_s


class HttpPageFetcher:
    def __init__(
        self,
        client: httpx.AsyncClient,
        limiter: RateLimiter,
        robots: RobotsPolicy,
        options: FetchOptions,
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        self._client = client
        self._limiter = limiter
        self._robots = robots
        self._options = options
        self._sleep = sleep
        self._jitter = jitter

    async def fetch(self, url: str) -> FetchedPage:
        attempts = self._options.max_retries + 1
        for attempt in range(attempts):
            try:
                return await self._attempt(url)
            except _RetryableError as exc:
                delay = self._delay(attempt, exc.retry_after_s)
                if exc.retry_after_s is not None:
                    # Пауза сервера касается каждого воркера, даже когда этот URL сдаётся (последняя попытка или
                    # max_retries = 0): acquire() любого воркера её выжидает, в том числе этого при retry.
                    self._limiter.defer(delay)
                if attempt == attempts - 1:
                    raise FetchError(url, exc.reason, f"{exc.detail} (after {attempts} attempts)") from None
                _log.warning(
                    "retrying",
                    extra={"url": url, "attempt": attempt + 1, "reason": exc.detail, "delay_s": round(delay, 2)},
                )
                if exc.retry_after_s is None:
                    await self._sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover — цикл либо возвращает, либо выбрасывает

    async def _attempt(self, url: str) -> FetchedPage:
        target = url
        try:
            for _ in range(self._options.max_redirects + 1):
                await self._limiter.acquire()
                async with self._client.stream("GET", target, follow_redirects=False) as response:
                    if response.is_redirect:
                        target = self._redirect_target(url, response)
                        continue
                    self._check_status(url, response)
                    self._check_headers(url, response)
                    body = await self._read_capped(url, response)
                    return FetchedPage(
                        requested_url=url,
                        final_url=str(response.url),
                        status=response.status_code,
                        html=_decode(body, response),
                    )
        except httpx.TransportError as exc:  # таймауты, ошибки соединения и протокола
            raise _RetryableError(SkipReason.NETWORK, f"{type(exc).__name__}: {exc}") from None
        except (httpx.RequestError, httpx.InvalidURL) as exc:  # напр. недекодируемое содержимое: retry не поможет
            raise FetchError(url, SkipReason.NETWORK, f"{type(exc).__name__}: {exc}") from None
        raise FetchError(url, SkipReason.HTTP_ERROR, f"too many redirects (> {self._options.max_redirects})")

    def _redirect_target(self, url: str, response: httpx.Response) -> str:
        location = response.headers.get("location")
        if not location:
            raise FetchError(url, SkipReason.HTTP_ERROR, f"HTTP {response.status_code} without Location")
        target = response.url.join(location)
        if target.host != self._options.allowed_host or target.scheme not in {"http", "https"}:
            raise FetchError(url, SkipReason.OFF_HOST, f"redirect to {target}")  # не запрашивается никогда
        if not self._robots.allowed(str(target)):
            raise FetchError(url, SkipReason.ROBOTS, f"redirect to {target} disallowed by robots.txt")
        return str(target)

    def _check_status(self, url: str, response: httpx.Response) -> None:
        status = response.status_code
        if status == _TOO_MANY_REQUESTS or status >= _SERVER_ERROR:
            raise _RetryableError(SkipReason.HTTP_ERROR, f"HTTP {status}", _retry_after(response))
        if not response.is_success:
            raise FetchError(url, SkipReason.HTTP_ERROR, f"HTTP {status}")

    def _check_headers(self, url: str, response: httpx.Response) -> None:
        content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type not in _HTML_TYPES:
            raise FetchError(url, SkipReason.NOT_HTML, f"content-type {content_type or 'missing'}")
        length = response.headers.get("content-length", "")
        if length.isdigit() and int(length) > self._options.max_html_bytes:
            raise FetchError(url, SkipReason.TOO_LARGE, f"content-length {length}")

    async def _read_capped(self, url: str, response: httpx.Response) -> bytes:
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body.extend(chunk)
            if len(body) > self._options.max_html_bytes:
                raise FetchError(url, SkipReason.TOO_LARGE, f"body above {self._options.max_html_bytes} bytes")
        return bytes(body)

    def _delay(self, attempt: int, retry_after_s: float | None) -> float:
        if retry_after_s is not None:
            return min(retry_after_s, self._options.max_backoff_s)
        backoff = min(self._options.backoff_base_s * 2**attempt, self._options.max_backoff_s)
        return backoff * (0.5 + self._jitter() / 2)  # "equal jitter": разнести retry, сохранив минимум половину backoff


def _decode(body: bytes, response: httpx.Response) -> str:
    encoding = response.charset_encoding or "utf-8"
    try:
        codecs.lookup(encoding)
    except LookupError:  # неизвестная кодировка в Content-Type
        encoding = "utf-8"
    return body.decode(encoding, errors="replace").replace("\x00", "")  # NUL: см. docstring модуля


def _retry_after(response: httpx.Response) -> float | None:
    """``Retry-After``: delta-seconds или HTTP-дата (RFC 9110 §10.2.3); не разобрать -> ``None``."""
    value = response.headers.get("retry-after", "").strip()
    if not value:
        return None
    if value.isdigit():
        return float(value)
    try:
        moment = parsedate_to_datetime(value)
    except TypeError, ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return max(0.0, (moment - datetime.now(UTC)).total_seconds())
