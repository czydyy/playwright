"""Built-in pipeline steps for common scraping operations."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from scraper.extractors.selector import Selector
from scraper.exporters.base import Exporter
from scraper.pipeline.base import CTX_DATA, CTX_ITEMS, CTX_PAGE, CTX_URL, LambdaStep, Step

logger = logging.getLogger(__name__)


class NavigateStep(Step):
    """Navigate to *url* (or use CTX_URL) and optionally wait for a selector."""

    def __init__(
        self,
        url: str = "",
        wait_selector: str = "",
        wait_state: str = "visible",
        timeout: int = 30_000,
        name: str = "",
    ) -> None:
        super().__init__(name or "navigate")
        self.url = url
        self.wait_selector = wait_selector
        self.wait_state = wait_state
        self.timeout = timeout

    async def run(self, ctx: dict[str, Any]) -> dict[str, Any]:
        page = ctx[CTX_PAGE]
        target = self.url or ctx.get(CTX_URL, "")
        if target:
            await page.goto(target, wait_until="domcontentloaded", timeout=self.timeout)
            ctx[CTX_URL] = target
        if self.wait_selector:
            await page.wait_for_selector(self.wait_selector, state=self.wait_state, timeout=self.timeout)
        return ctx


class ExtractStep(Step):
    """Run a :class:`Selector` against the current page and store results."""

    def __init__(
        self,
        selector: Selector,
        output_key: str = CTX_ITEMS,
        merge: bool = True,
        name: str = "",
    ) -> None:
        super().__init__(name or "extract")
        self.selector = selector
        self.output_key = output_key
        self.merge = merge

    async def run(self, ctx: dict[str, Any]) -> dict[str, Any]:
        page = ctx[CTX_PAGE]
        items = await self.selector.extract_all(page)
        if self.merge:
            ctx[self.output_key] = ctx.get(self.output_key, []) + items
        else:
            ctx[self.output_key] = items
        ctx.setdefault("_step_counts", {})[self.name] = len(items)
        logger.info("extracted %d items", len(items))
        return ctx


class ClickStep(Step):
    """Click an element.

    Supports: CSS selector, text match, or nth occurrence.

    Usage::

        ClickStep(".btn-primary")                  # by CSS selector
        ClickStep(text="下一页")                    # by visible text
        ClickStep(".item", nth=2)                  # 3rd matching element
        ClickStep(text="确定", after_delay=1.0)    # click then wait 1s
    """

    def __init__(
        self,
        selector: str = "",
        text: str = "",
        nth: int = 0,
        before_delay: float = 0,
        after_delay: float = 0,
        timeout: int = 10_000,
        force: bool = False,
        name: str = "",
    ) -> None:
        label = f"text:{text}" if text else f"nth({nth}):{selector}" if nth else selector
        super().__init__(name or f"click:{label}")
        self.selector = selector
        self.text = text
        self.nth = nth
        self.before_delay = before_delay
        self.after_delay = after_delay
        self.timeout = timeout
        self.force = force

    async def run(self, ctx: dict[str, Any]) -> dict[str, Any]:
        page = ctx[CTX_PAGE]
        if self.before_delay:
            await asyncio.sleep(self.before_delay)

        if self.text:
            loc = page.get_by_text(self.text, exact=False)
            if self.nth:
                loc = loc.nth(self.nth)
            await loc.first.wait_for(state="visible", timeout=self.timeout)
            await loc.first.click(timeout=self.timeout, force=self.force)
        elif self.nth:
            loc = page.locator(self.selector).nth(self.nth)
            await loc.wait_for(state="visible", timeout=self.timeout)
            await loc.click(timeout=self.timeout, force=self.force)
        else:
            await page.wait_for_selector(self.selector, state="visible", timeout=self.timeout)
            await page.click(self.selector, timeout=self.timeout, force=self.force)

        if self.after_delay:
            await asyncio.sleep(self.after_delay)
        return ctx


class ClickAndWaitStep(Step):
    """Click an element, then wait for a resulting selector to appear.

    The most common interactive pattern: click a button, wait for
    the next page / modal / lazy-loaded content to arrive.

    Usage::

        ClickAndWaitStep(text="登录", wait_selector=".dashboard")
        ClickAndWaitStep(".pagination .next", wait_selector=".page-loaded")
    """

    def __init__(
        self,
        selector: str = "",
        text: str = "",
        wait_selector: str = "",
        wait_state: str = "visible",
        timeout: int = 30_000,
        name: str = "",
    ) -> None:
        label = text or selector
        super().__init__(name or f"click+wait:{label}")
        self.selector = selector
        self.text = text
        self.wait_selector = wait_selector
        self.wait_state = wait_state
        self.timeout = timeout

    async def run(self, ctx: dict[str, Any]) -> dict[str, Any]:
        page = ctx[CTX_PAGE]

        if self.text:
            await page.get_by_text(self.text, exact=False).first.click(timeout=self.timeout)
        else:
            await page.wait_for_selector(self.selector, state="visible", timeout=self.timeout)
            await page.click(self.selector, timeout=self.timeout)

        if self.wait_selector:
            await page.wait_for_selector(self.wait_selector, state=self.wait_state, timeout=self.timeout)
        return ctx


class FormStep(Step):
    """Fill form fields on the page.

    Usage::

        FormStep(fields={
            "#username": "admin",
            "input[name=password]": "123456",
        })
        FormStep(fields={"#search": "keyword"}, submit="#submit-btn")
    """

    def __init__(
        self,
        fields: dict[str, str],
        submit: str = "",
        clear_first: bool = True,
        delay_ms: int = 30,
        name: str = "",
    ) -> None:
        super().__init__(name or "fill-form")
        self.fields = fields
        self.submit = submit
        self.clear_first = clear_first
        self.delay_ms = delay_ms

    async def run(self, ctx: dict[str, Any]) -> dict[str, Any]:
        page = ctx[CTX_PAGE]
        for selector, value in self.fields.items():
            await page.wait_for_selector(selector, state="visible", timeout=10_000)
            if self.clear_first:
                await page.fill(selector, "")
            await page.type(selector, value, delay=self.delay_ms)

        if self.submit:
            await page.wait_for_selector(self.submit, state="visible", timeout=10_000)
            await page.click(self.submit)

        return ctx


class HoverStep(Step):
    """Hover over an element (trigger dropdowns, tooltips, etc.)."""

    def __init__(self, selector: str, timeout: int = 10_000, name: str = "") -> None:
        super().__init__(name or f"hover:{selector}")
        self.selector = selector
        self.timeout = timeout

    async def run(self, ctx: dict[str, Any]) -> dict[str, Any]:
        page = ctx[CTX_PAGE]
        await page.wait_for_selector(self.selector, state="visible", timeout=self.timeout)
        await page.hover(self.selector, timeout=self.timeout)
        return ctx


class SelectStep(Step):
    """Select an option from a <select> element."""

    def __init__(self, selector: str, value: str = "", label: str = "", name: str = "") -> None:
        super().__init__(name or f"select:{selector}")
        self.selector = selector
        self.value = value
        self.label = label

    async def run(self, ctx: dict[str, Any]) -> dict[str, Any]:
        page = ctx[CTX_PAGE]
        await page.wait_for_selector(self.selector, state="visible", timeout=10_000)
        if self.label:
            await page.select_option(self.selector, label=self.label)
        else:
            await page.select_option(self.selector, value=self.value)
        return ctx


class ScrollStep(Step):
    """Scroll the page."""

    def __init__(
        self,
        direction: str = "bottom",  # bottom | infinite
        steps: int = 5,
        delay_ms: int = 500,
        check_selector: str = "",
        name: str = "",
    ) -> None:
        super().__init__(name or f"scroll:{direction}")
        self.direction = direction
        self.steps = steps
        self.delay_ms = delay_ms
        self.check_selector = check_selector

    async def run(self, ctx: dict[str, Any]) -> dict[str, Any]:
        page = ctx[CTX_PAGE]
        if self.direction == "infinite" and self.check_selector:
            await page.scroll_infinite(check_selector=self.check_selector, delay_ms=self.delay_ms)
        else:
            await page.scroll_to_bottom(steps=self.steps, delay_ms=self.delay_ms)
        return ctx


class WaitStep(Step):
    """Wait for a selector or a fixed duration."""

    def __init__(
        self,
        selector: str = "",
        state: str = "visible",
        duration_ms: int = 0,
        timeout: int = 30_000,
        name: str = "",
    ) -> None:
        super().__init__(name or "wait")
        self.selector = selector
        self.state = state
        self.duration_ms = duration_ms
        self.timeout = timeout

    async def run(self, ctx: dict[str, Any]) -> dict[str, Any]:
        page = ctx[CTX_PAGE]
        if self.selector:
            await page.wait_for_selector(self.selector, state=self.state, timeout=self.timeout)
        if self.duration_ms:
            await asyncio.sleep(self.duration_ms / 1000)
        return ctx


class ExportStep(Step):
    """Write accumulated items to an :class:`Exporter`."""

    def __init__(self, exporter: Exporter, source_key: str = CTX_ITEMS, name: str = "") -> None:
        super().__init__(name or "export")
        self.exporter = exporter
        self.source_key = source_key

    async def run(self, ctx: dict[str, Any]) -> dict[str, Any]:
        items = ctx.get(self.source_key, [])
        await self.exporter.export(items)
        return ctx


class LambdaStepAdapter(LambdaStep):
    """Alias kept for backwards convenience."""
    pass
