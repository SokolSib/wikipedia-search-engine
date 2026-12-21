"""Глобальный лимит частоты запросов, общий для всех воркеров (``http.rate_limit_rps``): вежливость к Википедии."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable


class RateLimiter:
    """Старты запросов разнесены на ``1 / rps`` секунд, сколько бы ни было параллельных воркеров."""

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
        """Сервер просит замедлиться (429 + Retry-After): ни один запрос не стартует раньше ``now + delay_s``."""
        self._next_start = max(self._next_start, self._clock() + delay_s)

    async def acquire(self) -> None:
        async with self._lock:  # FIFO: ждущие воркеры получают очередь по порядку
            # Цикл: defer(), сделанный пока этот воркер спит, отодвигает _next_start дальше; досыпаем и этот остаток.
            while (delay := self._next_start - self._clock()) > 0:
                await self._sleep(delay)
            self._next_start = max(self._clock(), self._next_start) + self._interval
