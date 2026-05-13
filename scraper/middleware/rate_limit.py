"""Rate limiter to avoid overwhelming target servers."""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager

logger = logging.getLogger(__name__)


class RateLimiter:
    """Token-bucket rate limiter.

    Usage::

        limiter = RateLimiter(requests_per_second=2)
        async with limiter:
            await page.goto(url)  # guaranteed to respect rate limit
    """

    def __init__(self, requests_per_second: float = 2.0) -> None:
        self._rate = requests_per_second
        self._min_interval = 1.0 / requests_per_second if requests_per_second > 0 else 0
        self._last_request: float = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        """Wait until it is safe to make the next request."""
        async with self._lock:
            now = time.monotonic()
            wait_time = self._last_request + self._min_interval - now
            if wait_time > 0:
                logger.debug("rate limiting — waiting %.2fs", wait_time)
                await asyncio.sleep(wait_time)
            self._last_request = time.monotonic()

    async def __aenter__(self) -> "RateLimiter":
        await self.wait()
        return self

    async def __aexit__(self, *args: object) -> None:
        pass

    @asynccontextmanager
    async def limit(self, delay: float | None = None):
        """Context manager that optionally overrides the per-request delay.

        Usage::

            async with limiter.limit(2.0):
                await process_item()
        """
        async with self._lock:
            now = time.monotonic()
            min_interval = 1.0 / self._rate if delay is None else delay
            wait_time = self._last_request + min_interval - now
            if wait_time > 0:
                await asyncio.sleep(wait_time)
            self._last_request = time.monotonic()
        yield
