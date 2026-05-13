"""Miscellaneous utility helpers."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Iterable
from typing import TypeVar
from urllib.parse import urljoin, urlparse

T = TypeVar("T")


def chunk(iterable: Iterable[T], size: int) -> list[list[T]]:
    """Split *iterable* into chunks of *size*."""
    items = list(iterable)
    return [items[i : i + size] for i in range(0, len(items), size)]


def normalize_url(url: str, base: str = "") -> str:
    """Normalize a possibly-relative URL using *base* and strip fragments."""
    if base and not urlparse(url).netloc:
        url = urljoin(base, url)
    parsed = urlparse(url)
    return parsed._replace(fragment="").geturl()


url_join = urljoin


async def random_delay(min_ms: int = 500, max_ms: int = 2000) -> None:
    """Sleep for a random duration to mimic human behavior."""
    await asyncio.sleep(random.uniform(min_ms / 1000, max_ms / 1000))
