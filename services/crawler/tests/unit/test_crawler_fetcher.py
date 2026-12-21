"""HTTP fetcher on ``httpx.MockTransport``: retries, Retry-After, size cap, content type, redirects (D-go1-8)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from typing import Any

import httpx
import pytest
from mini_wiki import BASE, HOST, MiniWiki, url
from wse_crawler.domain.errors import FetchError
from wse_crawler.domain.report import SkipReason
from wse_crawler.host.container import user_agent
from wse_crawler.integration.wikipedia.fetcher import FetchOptions, HttpPageFetcher
from wse_crawler.integration.wikipedia.rate_limiter import RateLimiter
from wse_crawler.integration.wikipedia.robots import AllowAllRobots

OPTIONS = FetchOptions(
    allowed_host=HOST, max_retries=3, backoff_base_s=0.5, max_backoff_s=30, max_html_bytes=100_000, max_redirects=3
)
HTML = {"content-type": "text/html; charset=UTF-8"}


class DenyAll:
    def __init__(self, marker: str) -> None:
        self._marker = marker

    def allowed(self, page_url: str) -> bool:
        return self._marker not in page_url


class FakeClock:
    """Rate limiter time: ``sleep`` advances the clock and is recorded."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, delay: float) -> None:
        self.sleeps.append(round(delay, 6))
        self.now += delay

    def limiter(self) -> RateLimiter:
        return RateLimiter(1_000_000, clock=self, sleep=self.sleep)


class Sleeps(list[float]):
    async def __call__(self, delay: float) -> None:
        self.append(delay)


@pytest.fixture
def sleeps() -> Sleeps:
    return Sleeps()


@pytest.fixture
async def make() -> AsyncIterator[Callable[..., HttpPageFetcher]]:
    clients: list[httpx.AsyncClient] = []

    def factory(handler: Callable[[httpx.Request], httpx.Response], sleeps: Sleeps, **options: Any) -> HttpPageFetcher:
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            follow_redirects=True,
            max_redirects=3,
            headers={"User-Agent": user_agent("wse-test/1 (+https://example.org)")},
        )
        clients.append(client)
        robots = options.pop("robots", AllowAllRobots())
        limiter = options.pop("limiter", RateLimiter(1000))
        opts = replace(OPTIONS, **options)
        return HttpPageFetcher(client, limiter, robots, opts, sleep=sleeps, jitter=lambda: 1.0)

    yield factory
    for client in clients:
        await client.aclose()


def sequence(*responses: httpx.Response) -> Callable[[httpx.Request], httpx.Response]:
    queue = list(responses)
    return lambda request: queue.pop(0)


async def test_page_is_returned_with_user_agent(make: Callable[..., HttpPageFetcher], sleeps: Sleeps) -> None:
    seen: list[httpx.Request] = []
    wiki = MiniWiki().article("Lucene")

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return wiki.handler(request)

    page = await make(handler, sleeps).fetch(url("Lucene"))

    assert (page.status, page.final_url) == (200, url("Lucene"))
    assert "<h1" in page.html
    agent = seen[0].headers["user-agent"]
    assert agent.startswith("wse-test/1 (+https://example.org) httpx/")


async def test_5xx_and_429_are_retried_with_backoff_and_retry_after(
    make: Callable[..., HttpPageFetcher], sleeps: Sleeps
) -> None:
    clock = FakeClock()
    handler = sequence(
        httpx.Response(503),
        httpx.Response(429, headers={"retry-after": "7"}),
        httpx.Response(502),
        httpx.Response(200, text="<html>ok</html>", headers=HTML),
    )

    page = await make(handler, sleeps, limiter=clock.limiter()).fetch(url("A"))

    assert page.html == "<html>ok</html>"
    assert sleeps == [0.5, 2.0]  # own backoff: 0.5 * 2**0, 0.5 * 2**2 (jitter = 1 keeps the full backoff)
    assert max(clock.sleeps) == pytest.approx(7.0, abs=0.01)  # Retry-After is waited out by the shared limiter


async def test_retry_after_is_capped(make: Callable[..., HttpPageFetcher], sleeps: Sleeps) -> None:
    clock = FakeClock()
    handler = sequence(
        httpx.Response(429, headers={"retry-after": "3600"}), httpx.Response(200, text="x", headers=HTML)
    )

    await make(handler, sleeps, limiter=clock.limiter()).fetch(url("A"))

    assert max(clock.sleeps) == pytest.approx(30, abs=0.01)
    assert sleeps == []


async def test_retries_are_limited(make: Callable[..., HttpPageFetcher], sleeps: Sleeps) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(500)

    with pytest.raises(FetchError) as error:
        await make(handler, sleeps).fetch(url("A"))

    assert calls == 4  # 1 + max_retries
    assert error.value.reason is SkipReason.HTTP_ERROR


async def test_network_errors_are_retried(make: Callable[..., HttpPageFetcher], sleeps: Sleeps) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise httpx.ConnectTimeout("slow", request=request)
        return httpx.Response(200, text="ok", headers=HTML)

    assert (await make(handler, sleeps).fetch(url("A"))).html == "ok"
    assert attempts == 3


async def test_network_error_after_retries_is_network_reason(
    make: Callable[..., HttpPageFetcher], sleeps: Sleeps
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(FetchError) as error:
        await make(handler, sleeps, max_retries=1).fetch(url("A"))

    assert error.value.reason is SkipReason.NETWORK


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (httpx.Response(404, text="no", headers=HTML), SkipReason.HTTP_ERROR),
        (httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"}), SkipReason.NOT_HTML),
        (httpx.Response(200, text="x" * 100_001, headers=HTML), SkipReason.TOO_LARGE),
        (httpx.Response(200, text="x", headers={**HTML, "content-length": "999999999"}), SkipReason.TOO_LARGE),
    ],
)
async def test_permanent_failures_are_not_retried(
    make: Callable[..., HttpPageFetcher], sleeps: Sleeps, response: httpx.Response, reason: SkipReason
) -> None:
    with pytest.raises(FetchError) as error:
        await make(lambda request: response, sleeps).fetch(url("A"))

    assert error.value.reason is reason
    assert sleeps == []


async def test_streamed_body_above_cap_is_cut(make: Callable[..., HttpPageFetcher], sleeps: Sleeps) -> None:
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(20):
            yield b"x" * 10_000

    response = httpx.Response(200, headers=HTML, content=chunks())

    with pytest.raises(FetchError) as error:
        await make(lambda request: response, sleeps).fetch(url("A"))

    assert error.value.reason is SkipReason.TOO_LARGE


async def test_http_redirect_is_followed(make: Callable[..., HttpPageFetcher], sleeps: Sleeps) -> None:
    wiki = MiniWiki().article("Elasticsearch")
    wiki.http_redirects["elasticsearch"] = "Elasticsearch"

    page = await make(wiki.handler, sleeps).fetch(f"{BASE}/wiki/elasticsearch")

    assert page.final_url == url("Elasticsearch")


async def test_redirect_to_another_host_is_rejected_before_request(
    make: Callable[..., HttpPageFetcher], sleeps: Sleeps
) -> None:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.host == HOST:
            return httpx.Response(302, headers={"location": "https://evil.example/wiki/A"})
        return httpx.Response(200, text="x", headers=HTML)

    with pytest.raises(FetchError) as error:
        await make(handler, sleeps).fetch(url("A"))

    assert error.value.reason is SkipReason.OFF_HOST
    assert hosts == [HOST]  # the foreign host is never contacted


async def test_redirect_disallowed_by_robots_is_not_requested(
    make: Callable[..., HttpPageFetcher], sleeps: Sleeps
) -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(301, headers={"location": "/wiki/Special:Random"})

    robots = DenyAll("Special:")
    with pytest.raises(FetchError) as error:
        await make(handler, sleeps, robots=robots).fetch(url("A"))

    assert error.value.reason is SkipReason.ROBOTS
    assert paths == ["/wiki/A"]


async def test_unknown_charset_falls_back_to_utf8(make: Callable[..., HttpPageFetcher], sleeps: Sleeps) -> None:
    response = httpx.Response(200, content="Café".encode(), headers={"content-type": "text/html; charset=foo"})

    assert (await make(lambda request: response, sleeps).fetch(url("A"))).html == "Café"


async def test_malformed_location_is_a_per_url_failure(make: Callable[..., HttpPageFetcher], sleeps: Sleeps) -> None:
    response = httpx.Response(301, headers={"location": "http://[::1"})

    with pytest.raises(FetchError):
        await make(lambda request: response, sleeps).fetch(url("A"))


async def test_retry_after_pauses_every_worker(make: Callable[..., HttpPageFetcher], sleeps: Sleeps) -> None:
    clock = FakeClock()
    limiter = clock.limiter()
    handler = sequence(httpx.Response(429, headers={"retry-after": "5"}), httpx.Response(200, text="x", headers=HTML))
    assert (await make(handler, sleeps, limiter=limiter).fetch(url("A"))).html == "x"
    assert sleeps == []  # the pause is the shared limiter's, not this fetcher's own backoff
    clock.sleeps.clear()
    clock.now -= 5  # rewind: another worker asks right after the 429, before the 5 s are over

    await limiter.acquire()

    assert clock.sleeps == [pytest.approx(5, abs=0.01)]


@pytest.mark.parametrize("max_retries", [0, 1])
async def test_retry_after_on_the_last_attempt_still_pauses_every_worker(
    make: Callable[..., HttpPageFetcher], sleeps: Sleeps, max_retries: int
) -> None:
    clock = FakeClock()
    limiter = clock.limiter()
    fetcher = make(
        lambda request: httpx.Response(429, headers={"retry-after": "5"}),
        sleeps,
        limiter=limiter,
        max_retries=max_retries,
    )
    with pytest.raises(FetchError):
        await fetcher.fetch(url("A"))  # the URL gives up, the server's pause must still hold for the others
    clock.sleeps.clear()

    await limiter.acquire()

    assert clock.sleeps == [pytest.approx(5, abs=0.01)]


async def test_nul_characters_are_dropped_from_the_page(make: Callable[..., HttpPageFetcher], sleeps: Sleeps) -> None:
    response = httpx.Response(200, content=b"<p>a\x00b</p>", headers=HTML)

    assert (await make(lambda request: response, sleeps).fetch(url("A"))).html == "<p>ab</p>"


async def test_redirect_loop_is_cut(make: Callable[..., HttpPageFetcher], sleeps: Sleeps) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(301, headers={"location": url("A") if request.url.path.endswith("/B") else url("B")})

    with pytest.raises(FetchError) as error:
        await make(handler, sleeps).fetch(url("A"))

    assert error.value.reason is SkipReason.HTTP_ERROR
    assert "redirects" in error.value.detail


async def test_retry_after_http_date_in_the_past_means_no_wait(
    make: Callable[..., HttpPageFetcher], sleeps: Sleeps
) -> None:
    clock = FakeClock()
    handler = sequence(
        httpx.Response(503, headers={"retry-after": "Wed, 21 Oct 2015 07:28:00 GMT"}),
        httpx.Response(200, text="x", headers=HTML),
    )

    await make(handler, sleeps, limiter=clock.limiter()).fetch(url("A"))

    assert sleeps == []
    assert max(clock.sleeps, default=0.0) < 0.01
