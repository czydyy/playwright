"""Browser lifecycle management."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import AsyncIterator

from playwright.async_api import Browser, BrowserContext, Playwright, async_playwright

logger = logging.getLogger(__name__)


@dataclass
class BrowserConfig:
    headless: bool = True
    browser_type: str = "chromium"  # chromium | firefox | webkit
    viewport: dict = field(default_factory=lambda: {"width": 1920, "height": 1080})
    locale: str = "zh-CN"
    timezone_id: str = "Asia/Shanghai"
    user_agent: str | None = None
    extra_launch_args: list[str] = field(default_factory=list)
    proxy: dict | None = None  # {"server": "http://proxy:8080"}
    ignore_https_errors: bool = True
    block_images: bool = False
    block_media: bool = True
    timeout: int = 30_000


class BrowserManager:
    """Manages Playwright browser lifecycle.

    Usage::

        async with BrowserManager(BrowserConfig(headless=False)) as mgr:
            page = await mgr.new_page()
            await page.goto("https://example.com")
    """

    def __init__(self, config: BrowserConfig | None = None) -> None:
        self._config = config or BrowserConfig()
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._default_context: BrowserContext | None = None

    # ------------------------------------------------------------------
    # async context manager
    # ------------------------------------------------------------------

    async def __aenter__(self) -> "BrowserManager":
        await self.start()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.stop()

    # ------------------------------------------------------------------
    # start / stop
    # ------------------------------------------------------------------

    async def start(self) -> None:
        self._playwright = await async_playwright().start()
        launcher = getattr(self._playwright, self._config.browser_type)
        args = self._config.extra_launch_args or []

        self._browser = await launcher.launch(
            headless=self._config.headless,
            args=args,
            proxy=self._config.proxy,
        )

        self._default_context = await self._browser.new_context(
            viewport=self._config.viewport,
            locale=self._config.locale,
            timezone_id=self._config.timezone_id,
            user_agent=self._config.user_agent,
            ignore_https_errors=self._config.ignore_https_errors,
        )
        logger.info("BrowserManager started (type=%s headless=%s)", self._config.browser_type, self._config.headless)

    async def stop(self) -> None:
        if self._default_context:
            await self._default_context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        logger.info("BrowserManager stopped")

    # ------------------------------------------------------------------
    # page / context factories
    # ------------------------------------------------------------------

    async def new_context(self, **kwargs: object) -> BrowserContext:
        ctx = await self._browser.new_context(
            viewport=self._config.viewport,
            locale=self._config.locale,
            timezone_id=self._config.timezone_id,
            ignore_https_errors=self._config.ignore_https_errors,
            **kwargs,
        )
        if self._config.block_images or self._config.block_media:
            await self._apply_block_rules(ctx)
        return ctx

    async def new_page(self, context: BrowserContext | None = None) -> "PageManager":
        ctx = context or self._default_context
        page = await ctx.new_page()
        return PageManager(page, default_timeout=self._config.timeout)

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    async def _apply_block_rules(self, context: BrowserContext) -> None:
        blocked: list[str] = []
        if self._config.block_images:
            blocked.extend(["image", "stylesheet", "font"])
        if self._config.block_media:
            blocked.extend(["media"])
        if blocked:
            await context.route(
                "**/*",
                lambda route: (
                    route.abort()
                    if route.request.resource_type in blocked
                    else route.continue_()
                ),
            )

    @property
    def browser(self) -> Browser:
        assert self._browser, "BrowserManager not started"
        return self._browser


class PageManager:
    """Thin wrapper around Playwright Page with convenience helpers."""

    def __init__(self, page, default_timeout: int = 30_000) -> None:
        self._page = page
        self._timeout = default_timeout

    def __getattr__(self, name: str):
        """Delegate unknown attrs directly to the Playwright page."""
        return getattr(self._page, name)

    @property
    def raw(self):
        return self._page

    # ------------------------------------------------------------------
    # navigation
    # ------------------------------------------------------------------

    async def goto_safe(self, url: str, wait_until: str = "domcontentloaded", timeout: int | None = None) -> None:
        """Navigate with built-in timeout handling."""
        t = timeout or self._timeout
        await self._page.goto(url, wait_until=wait_until, timeout=t)

    async def wait_for_selector_safe(self, selector: str, state: str = "visible", timeout: int | None = None) -> None:
        """Wait for a selector with timeout."""
        t = timeout or self._timeout
        await self._page.wait_for_selector(selector, state=state, timeout=t)

    async def click_safe(self, selector: str, timeout: int | None = None, force: bool = False) -> None:
        """Click with auto-wait for visibility then click."""
        t = timeout or self._timeout
        await self._page.wait_for_selector(selector, state="visible", timeout=t)
        await self._page.click(selector, timeout=t, force=force)

    async def click_by_text(self, text: str, exact: bool = False, timeout: int | None = None) -> None:
        """Click the first element whose visible text matches."""
        t = timeout or self._timeout
        loc = self._page.get_by_text(text, exact=exact).first
        await loc.wait_for(state="visible", timeout=t)
        await loc.click(timeout=t)

    async def click_nth(self, selector: str, nth: int, timeout: int | None = None) -> None:
        """Click the nth matching element (0-indexed)."""
        t = timeout or self._timeout
        loc = self._page.locator(selector).nth(nth)
        await loc.wait_for(state="visible", timeout=t)
        await loc.click(timeout=t)

    async def hover_safe(self, selector: str, timeout: int | None = None) -> None:
        """Hover over an element (for dropdowns, tooltips)."""
        t = timeout or self._timeout
        await self._page.wait_for_selector(selector, state="visible", timeout=t)
        await self._page.hover(selector, timeout=t)

    async def type_safe(self, selector: str, text: str, delay: int = 50, timeout: int | None = None) -> None:
        """Type with human-like delay."""
        t = timeout or self._timeout
        await self._page.wait_for_selector(selector, state="visible", timeout=t)
        await self._page.fill(selector, "")
        await self._page.type(selector, text, delay=delay, timeout=t)

    async def fill_safe(self, selector: str, value: str, timeout: int | None = None) -> None:
        """Fill an input field (instant, no delay)."""
        t = timeout or self._timeout
        await self._page.wait_for_selector(selector, state="visible", timeout=t)
        await self._page.fill(selector, value, timeout=t)

    async def press_safe(self, selector: str, key: str, timeout: int | None = None) -> None:
        """Focus element and press a key (e.g. 'Enter', 'ArrowDown')."""
        t = timeout or self._timeout
        await self._page.wait_for_selector(selector, state="visible", timeout=t)
        await self._page.press(selector, key, timeout=t)

    async def upload_file_safe(self, selector: str, file_path: str, timeout: int | None = None) -> None:
        """Upload a file via <input type=file>."""
        t = timeout or self._timeout
        await self._page.wait_for_selector(selector, state="attached", timeout=t)
        await self._page.set_input_files(selector, file_path, timeout=t)

    async def scroll_to_bottom(self, steps: int = 5, delay_ms: int = 500) -> None:
        """Gradually scroll to the bottom of the page."""
        for _ in range(steps):
            await self._page.evaluate("window.scrollBy(0, document.body.scrollHeight / arguments[0])", steps)
            await asyncio.sleep(delay_ms / 1000)

    async def scroll_infinite(self, check_selector: str, max_scrolls: int = 50, delay_ms: int = 1000) -> None:
        """Scroll until no more of *check_selector* appears (infinite scroll)."""
        prev_count = 0
        for _ in range(max_scrolls):
            await self._page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(delay_ms / 1000)
            count = await self._page.locator(check_selector).count()
            if count == prev_count:
                break
            prev_count = count

    # ------------------------------------------------------------------
    # data extraction helpers
    # ------------------------------------------------------------------

    async def text(self, selector: str) -> str | None:
        try:
            return await self._page.text_content(selector, timeout=5_000)
        except Exception:
            return None

    async def texts(self, selector: str) -> list[str]:
        try:
            loc = self._page.locator(selector)
            count = await loc.count()
            return [await loc.nth(i).text_content() or "" for i in range(count)]
        except Exception:
            return []

    async def attribute(self, selector: str, attr: str) -> str | None:
        try:
            return await self._page.get_attribute(selector, attr, timeout=5_000)
        except Exception:
            return None

    async def attributes(self, selector: str, attr: str) -> list[str | None]:
        try:
            loc = self._page.locator(selector)
            count = await loc.count()
            result: list[str | None] = []
            for i in range(count):
                val = await loc.nth(i).get_attribute(attr)
                result.append(val)
            return result
        except Exception:
            return []

    async def evaluate_js(self, expr: str):
        """Run arbitrary JS — useful for complex extraction."""
        return await self._page.evaluate(expr)

    # ------------------------------------------------------------------
    # screenshot / pdf
    # ------------------------------------------------------------------

    async def screenshot(self, path: str | None = None, full_page: bool = True) -> bytes:
        return await self._page.screenshot(path=path, full_page=full_page)

    async def pdf(self, path: str) -> None:
        await self._page.pdf(path=path)
