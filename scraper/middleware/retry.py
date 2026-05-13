"""Retry logic for flaky operations."""

from __future__ import annotations

import asyncio
import functools
import logging
from collections.abc import Callable
from typing import Any, TypeVar

logger = logging.getLogger(__name__)

F = TypeVar("F", bound=Callable[..., Any])

DEFAULT_RETRY_EXCEPTIONS = (TimeoutError, ConnectionError, OSError)


class RetryConfig:
    """Configuration for retry behavior."""

    def __init__(
        self,
        max_retries: int = 3,
        base_delay: float = 1.0,
        max_delay: float = 30.0,
        backoff_factor: float = 2.0,
        retryable_exceptions: tuple[type[Exception], ...] = DEFAULT_RETRY_EXCEPTIONS,
    ) -> None:
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.backoff_factor = backoff_factor
        self.retryable_exceptions = retryable_exceptions


DEFAULT_RETRY = RetryConfig()


async def retry_call(
    coro_func: Callable[..., Any],
    *args: Any,
    retry_config: RetryConfig | None = None,
    **kwargs: Any,
) -> Any:
    """Call an async function with retry + exponential backoff.

    Usage::

        html = await retry_call(page.content, retry_config=RetryConfig(max_retries=5))
    """
    cfg = retry_config or DEFAULT_RETRY
    last_exc: Exception | None = None

    for attempt in range(cfg.max_retries + 1):
        try:
            return await coro_func(*args, **kwargs)
        except cfg.retryable_exceptions as e:
            last_exc = e
            if attempt == cfg.max_retries:
                logger.warning("retry exhausted after %d attempts: %s", attempt + 1, e)
                raise
            delay = min(cfg.base_delay * (cfg.backoff_factor ** attempt), cfg.max_delay)
            logger.debug("retry attempt %d/%d — waiting %.1fs: %s", attempt + 1, cfg.max_retries, delay, e)
            await asyncio.sleep(delay)

    raise last_exc  # type: ignore[misc]


def retry(config: RetryConfig | None = None):
    """Decorator for async functions that should be retried on failure."""
    cfg = config or DEFAULT_RETRY

    def decorator(func: F) -> F:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            return await retry_call(func, *args, retry_config=cfg, **kwargs)

        return wrapper  # type: ignore[return-value]

    return decorator
