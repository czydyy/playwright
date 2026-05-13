"""Main Scraper facade — the recommended entry point for most use cases."""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import Any

from scraper.core import BrowserConfig, BrowserManager, PageManager
from scraper.exporters import CSVExporter, JSONExporter
from scraper.extractors import Field, Selector
from scraper.middleware import RateLimiter, apply_stealth_context
from scraper.pipeline import (
    CTX_ITEMS,
    CTX_PAGE,
    CTX_URL,
    ClickStep,
    ExportStep,
    ExtractStep,
    NavigateStep,
    Pipeline,
    ScrollStep,
    Step,
    WaitStep,
)

logger = logging.getLogger(__name__)


class Scraper:
    """High-level scraper combining browser management + pipeline execution.

    Basic usage::

        async with Scraper() as scraper:
            items = await scraper.run(
                urls=["https://example.com/page/1", ...],
                pipeline=Pipeline()
                    .add(NavigateStep(wait_selector=".product-grid"))
                    .add(ScrollStep(direction="bottom", steps=3))
                    .add(ExtractStep(Selector(...))),
            )
            # items is a list[dict]

    For long-running jobs, use callback mode::

        async with Scraper() as scraper:
            await scraper.run_with_callback(
                urls=urls,
                pipeline=pipeline,
                exporter=JSONExporter("output.json"),
            )
    """

    def __init__(
        self,
        config: BrowserConfig | None = None,
        rate_limiter: RateLimiter | None = None,
        stealth: bool = True,
        log_level: int = logging.INFO,
    ) -> None:
        logging.basicConfig(level=log_level, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        self.config = config or BrowserConfig()
        self.rate_limiter = rate_limiter or RateLimiter(requests_per_second=2)
        self.stealth = stealth
        self._mgr: BrowserManager | None = None
        self._started = False

    # ------------------------------------------------------------------
    # context manager
    # ------------------------------------------------------------------

    async def __aenter__(self) -> "Scraper":
        await self.start()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.stop()

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------

    async def start(self) -> None:
        self._mgr = BrowserManager(self.config)
        await self._mgr.start()
        if self.stealth:
            await apply_stealth_context(self._mgr._default_context)
        self._started = True
        logger.info("Scraper started")

    async def stop(self) -> None:
        if self._mgr:
            await self._mgr.stop()
        self._started = False

    @property
    def browser(self):
        return self._mgr.browser if self._mgr else None

    # ------------------------------------------------------------------
    # page factory
    # ------------------------------------------------------------------

    async def new_page(self) -> PageManager:
        if not self._mgr:
            raise RuntimeError("Scraper not started")
        return await self._mgr.new_page()

    # ------------------------------------------------------------------
    # unified run
    # ------------------------------------------------------------------

    async def run(
        self,
        urls: str | list[str],
        pipeline: Pipeline,
        context: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Run *pipeline* against one or more URLs and return collected items.

        Returns ``ctx[CTX_ITEMS]`` — a list of extracted dicts.
        """
        url_list = [urls] if isinstance(urls, str) else urls
        all_items: list[dict[str, Any]] = []

        for url in url_list:
            await self.rate_limiter.wait()
            page = await self._mgr.new_page()
            try:
                ctx = {CTX_PAGE: page, CTX_URL: url, CTX_ITEMS: [], **(context or {})}
                ctx = await pipeline.run(ctx)
                all_items.extend(ctx.get(CTX_ITEMS, []))
            finally:
                await page.close()

        return all_items

    async def run_with_callback(
        self,
        urls: str | list[str],
        pipeline: Pipeline,
        exporter: JSONExporter | CSVExporter | None = None,
        context: dict[str, Any] | None = None,
        on_item: Any = None,
        on_page_done: Any = None,
    ) -> list[dict[str, Any]]:
        """Run pipeline with per-page callbacks and optional exporter.

        :param on_item: ``async callable(item: dict)`` — called for each extracted item.
        :param on_page_done: ``async callable(url: str, items: list[dict])`` — called after each URL.
        """
        url_list = [urls] if isinstance(urls, str) else urls
        all_items: list[dict[str, Any]] = []

        for url in url_list:
            await self.rate_limiter.wait()
            page = await self._mgr.new_page()
            page_items: list[dict[str, Any]] = []
            try:
                ctx = {CTX_PAGE: page, CTX_URL: url, CTX_ITEMS: [], **(context or {})}
                ctx = await pipeline.run(ctx)
                page_items = ctx.get(CTX_ITEMS, [])
                all_items.extend(page_items)

                if on_item:
                    for item in page_items:
                        await on_item(item)
                if on_page_done:
                    await on_page_done(url, page_items)
                if exporter:
                    await exporter.export(page_items)
            finally:
                await page.close()

        if exporter:
            await exporter.flush()
        return all_items

    # ------------------------------------------------------------------
    # quick single-page scrape
    # ------------------------------------------------------------------

    async def scrape_one(
        self,
        url: str,
        selector: Selector,
        wait_selector: str = "",
        scroll: bool = False,
        scroll_steps: int = 5,
    ) -> list[dict[str, Any]]:
        """Quick one-page scrape without building a full pipeline."""
        pipeline = Pipeline("quick")
        pipeline.add(NavigateStep(url=url, wait_selector=wait_selector))
        if scroll:
            pipeline.add(ScrollStep(direction="bottom", steps=scroll_steps))
        pipeline.add(ExtractStep(selector))
        return await self.run(url, pipeline)


# ------------------------------------------------------------------
# convenience top-level API
# ------------------------------------------------------------------

async def scrape(
    urls: str | list[str],
    selector: Selector,
    *,
    headless: bool = True,
    stealth: bool = True,
    rate: float = 2.0,
    output_json: str = "",
    output_csv: str = "",
    wait_selector: str = "",
) -> list[dict[str, Any]]:
    """One-shot scrape — no need to manage Scraper lifecycle yourself.

    Usage::

        items = await scrape(
            ["https://example.com"],
            Selector(item=".card", fields=[Field("title", "h2")]),
            output_json="results.json",
        )
    """
    config = BrowserConfig(headless=headless)
    limiter = RateLimiter(requests_per_second=rate)

    async with Scraper(config=config, rate_limiter=limiter, stealth=stealth) as s:
        pipeline = Pipeline("quick")
        pipeline.add(NavigateStep(wait_selector=wait_selector))
        pipeline.add(ExtractStep(selector))

        exporter = None
        if output_json:
            exporter = JSONExporter(output_json)
        elif output_csv:
            exporter = CSVExporter(output_csv)

        if exporter:
            return await s.run_with_callback(urls, pipeline, exporter=exporter)
        else:
            return await s.run(urls, pipeline)
