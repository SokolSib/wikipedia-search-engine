"""robots.txt (RFC 9309 via protego) and the global rate limiter."""

from __future__ import annotations

import httpx
import pytest
from mini_wiki import WIKI_ROBOTS, url
from wse_crawler.domain.errors import RobotsUnavailableError
from wse_crawler.integration.wikipedia.rate_limiter import RateLimiter
from wse_crawler.integration.wikipedia.robots import ProtegoRobotsPolicy

ROBOTS_URL = "https://en.wikipedia.org/robots.txt"
AGENT = "wikipedia-search-engine/0.1.0 (+https://github.com/SokolSib/wikipedia-search-engine) httpx/0.28.1"


async def load(response: httpx.Response | Exception) -> ProtegoRobotsPolicy:
    def handler(request: httpx.Request) -> httpx.Response:
        if isinstance(response, Exception):
            raise response
        return response

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        return await ProtegoRobotsPolicy.load(client, ROBOTS_URL, AGENT)


async def test_wikipedia_rules_allow_articles_and_deny_special_pages() -> None:
    policy = await load(httpx.Response(200, text=WIKI_ROBOTS))

    assert policy.allowed(url("Elasticsearch"))
    assert not policy.allowed(url("Special:Random"))
    assert not policy.allowed("https://en.wikipedia.org/wiki/Special%3ARandom")
    assert not policy.allowed("https://en.wikipedia.org/w/index.php?title=A")


async def test_longest_match_wins_over_order() -> None:
    policy = await load(httpx.Response(200, text="User-agent: *\nDisallow: /wiki/\nAllow: /wiki/Lucene\n"))

    assert policy.allowed(url("Lucene"))
    assert not policy.allowed(url("Elasticsearch"))


async def test_missing_robots_allows_everything() -> None:
    assert (await load(httpx.Response(404))).allowed(url("Special:Random"))


@pytest.mark.parametrize(
    "response", [httpx.Response(503), httpx.Response(429), httpx.ConnectError("refused")], ids=["503", "429", "network"]
)
async def test_unavailable_robots_stops_the_crawl(response: httpx.Response | Exception) -> None:
    with pytest.raises(RobotsUnavailableError):
        await load(response)


async def test_rate_limiter_spaces_request_starts() -> None:
    now = 100.0
    sleeps: list[float] = []

    async def sleep(delay: float) -> None:
        nonlocal now
        sleeps.append(round(delay, 6))
        now += delay

    limiter = RateLimiter(2, clock=lambda: now, sleep=sleep)
    for _ in range(4):
        await limiter.acquire()

    assert sleeps == [0.5, 0.5, 0.5]  # 2 rps: the first start is immediate


async def test_rate_limiter_does_not_bank_idle_time() -> None:
    now = 0.0

    async def sleep(delay: float) -> None:
        nonlocal now
        now += delay

    limiter = RateLimiter(1, clock=lambda: now, sleep=sleep)
    await limiter.acquire()
    now = 10.0  # long idle period
    await limiter.acquire()
    started = now
    await limiter.acquire()

    assert now - started == pytest.approx(1.0)  # no burst after idling


async def test_rate_limiter_waits_out_a_defer_made_while_sleeping() -> None:
    now = 0.0
    sleeps: list[float] = []

    async def sleep(delay: float) -> None:
        nonlocal now
        sleeps.append(delay)
        now += delay
        if len(sleeps) == 1:
            limiter.defer(10)  # another worker got 429 + Retry-After while this one sleeps

    limiter = RateLimiter(1, clock=lambda: now, sleep=sleep)
    await limiter.acquire()
    await limiter.acquire()

    assert sleeps == [1.0, 10.0]
    assert now == 11.0


def test_rate_must_be_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        RateLimiter(0)
