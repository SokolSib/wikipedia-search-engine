"""Global request rate limit shared by all workers (``http.rate_limit_rps``): politeness towards Wikipedia."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable


class RateLimiter:
    """Request starts are spaced by ``1 / rps`` seconds, whatever the number of concurrent workers."""

    def __init__(
        self,
        rps: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if rps <= 0:
            raise ValueError("rps must be positive")
        self._interval = 1.0 / rps
        self._clock = clock
        self._sleep = sleep
        self._next_start = 0.0
        self._lock = asyncio.Lock()

    def defer(self, delay_s: float) -> None:
        """Server asked to slow down (429 + Retry-After): no worker starts a request before ``now + delay_s``."""
        self._next_start = max(self._next_start, self._clock() + delay_s)

    async def acquire(self) -> None:
        async with self._lock:  # FIFO: waiting workers get their turn in order
            now = self._clock()
            delay = self._next_start - now
            if delay > 0:
                await self._sleep(delay)
            self._next_start = max(now, self._next_start) + self._interval
