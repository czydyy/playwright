"""Anti-detection / stealth helpers.

These make the browser look more like a real user agent by patching
navigator properties and removing automation traces.
"""

from __future__ import annotations

import logging

from playwright.async_api import Page

logger = logging.getLogger(__name__)

# Typical stealth scripts injected on every page to mask automation fingerprints.
_STEALTH_JS = """
// Override the navigator.webdriver flag
Object.defineProperty(navigator, 'webdriver', { get: () => false });

// Override chrome.runtime
window.chrome = { runtime: {} };

// Override permissions
const originalQuery = window.navigator.permissions.query;
window.navigator.permissions.query = (parameters) => (
    parameters.name === 'notifications'
        ? Promise.resolve({ state: Notification.permission })
        : originalQuery(parameters)
);

// Override plugins
Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });

// Override languages
Object.defineProperty(navigator, 'languages', { get: () => ['zh-CN', 'zh', 'en-US', 'en'] });
"""


async def apply_stealth(page: Page) -> None:
    """Apply basic stealth patches to a single page.

    Call this after ``context.new_page()`` but before navigating.
    """
    await page.add_init_script(_STEALTH_JS)
    logger.debug("stealth init-script applied to page")


async def apply_stealth_context(context) -> None:
    """Apply stealth to a browser context so every new page gets it automatically."""
    await context.add_init_script(_STEALTH_JS)
    logger.debug("stealth init-script applied to context")
