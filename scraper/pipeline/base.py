"""Pipeline orchestration — chainable processing steps."""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from collections.abc import Callable, Coroutine
from typing import Any

logger = logging.getLogger(__name__)

# Shared context keys passed through the pipeline
CTX_PAGE = "page"
CTX_DATA = "data"
CTX_ITEMS = "items"
CTX_URL = "url"


class Step(ABC):
    """A single pipeline step — override :meth:`run`."""

    def __init__(self, name: str = "") -> None:
        self.name = name or self.__class__.__name__

    @abstractmethod
    async def run(self, ctx: dict[str, Any]) -> dict[str, Any]:
        """Execute this step and return updated context."""
        ...


class LambdaStep(Step):
    """Ad-hoc step from a callable."""

    def __init__(self, fn: Callable[[dict[str, Any]], Coroutine[None, None, dict[str, Any]]], name: str = "") -> None:
        super().__init__(name=name or "lambda")
        self._fn = fn

    async def run(self, ctx: dict[str, Any]) -> dict[str, Any]:
        return await self._fn(ctx)


class Pipeline:
    """A linear chain of :class:`Step` instances.

    Usage::

        pipeline = Pipeline("product-scraper")
        pipeline.add(NavigateStep(url))
        pipeline.add(ExtractStep(Selector(...)))
        pipeline.add(ExportStep(JSONExporter("output.json")))

        async with BrowserManager() as mgr:
            page = await mgr.new_page()
            results = await pipeline.run({"page": page})
    """

    def __init__(self, name: str = "pipeline") -> None:
        self.name = name
        self._steps: list[Step] = []

    def add(self, step: Step) -> "Pipeline":
        self._steps.append(step)
        return self

    def extend(self, steps: list[Step]) -> "Pipeline":
        self._steps.extend(steps)
        return self

    async def run(self, ctx: dict[str, Any] | None = None) -> dict[str, Any]:
        ctx = dict(ctx or {})
        ctx.setdefault(CTX_ITEMS, [])
        ctx.setdefault(CTX_DATA, {})

        for step in self._steps:
            logger.info("[%s] running step: %s", self.name, step.name)
            try:
                ctx = await step.run(ctx)
            except Exception:
                logger.exception("[%s] step '%s' failed", self.name, step.name)
                raise
        return ctx

    async def run_many(
        self,
        urls: list[str],
        browser_mgr,
        rate_limiter=None,
    ) -> list[dict[str, Any]]:
        """Run this pipeline against *urls*, collecting all items into one list."""
        all_items: list[dict[str, Any]] = []
        for url in urls:
            if rate_limiter:
                await rate_limiter.wait()
            page = await browser_mgr.new_page()
            try:
                ctx = await self.run({CTX_PAGE: page, CTX_URL: url, CTX_ITEMS: [], CTX_DATA: {}})
                all_items.extend(ctx.get(CTX_ITEMS, []))
            finally:
                await page.close()
        return all_items
