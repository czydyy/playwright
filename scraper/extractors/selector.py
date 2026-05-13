"""Schema-based data extraction from Playwright pages / locators."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from playwright.async_api import Locator, Page

logger = logging.getLogger(__name__)


@dataclass
class Field:
    """Describes a single field to extract.

    ``selector``: CSS or XPath selector.
    ``attr``: If given, extract this DOM attribute instead of text content.
    ``many``: If True, extract all matching elements as a list.
    ``strip``: Strip whitespace from extracted text.
    ``fallback``: Value to use when extraction fails.
    """

    name: str
    selector: str
    attr: str | None = None
    many: bool = False
    strip: bool = True
    fallback: Any = None
    transform: Any = None  # callable(value) -> Any


class Selector:
    """Declarative extraction schema.

    Usage::

        schema = Selector(
            item=".product-item",
            fields=[
                Field("title", ".product-title"),
                Field("price", ".price", transform=lambda v: float(v.replace("$", ""))),
                Field("link", "a.product-link", attr="href"),
                Field("images", "img", attr="src", many=True),
            ],
        )
        results = await schema.extract_all(page)
    """

    def __init__(
        self,
        item: str,
        fields: list[Field],
        base_selector: str = "",
        max_items: int = 0,
    ) -> None:
        self.item = item
        self.fields = fields
        self.base_selector = base_selector
        self.max_items = max_items

    # ------------------------------------------------------------------
    # single-item extraction
    # ------------------------------------------------------------------

    async def extract_one(self, source: Page | Locator) -> dict[str, Any]:
        """Extract a single record from *source* (Page or a Locator scoped to one item)."""
        record: dict[str, Any] = {}
        for f in self.fields:
            try:
                if f.many:
                    record[f.name] = await self._extract_many(source, f)
                else:
                    record[f.name] = await self._extract_single(source, f)
            except Exception:
                logger.debug("extraction failed for field=%s selector=%s", f.name, f.selector, exc_info=True)
                record[f.name] = f.fallback
        return record

    async def extract_all(self, page_or_loc: Page | Locator) -> list[dict[str, Any]]:
        """Extract all items matching ``self.item`` from the page / locator."""
        base = page_or_loc
        full_item_sel = (self.base_selector + " " + self.item).strip()
        items = base.locator(full_item_sel)
        count = await items.count()
        if self.max_items and count > self.max_items:
            count = self.max_items

        results: list[dict[str, Any]] = []
        for i in range(count):
            record = await self.extract_one(items.nth(i))
            results.append(record)
        return results

    # ------------------------------------------------------------------
    # internals
    # ------------------------------------------------------------------

    async def _extract_single(self, source: Page | Locator, field: Field) -> Any:
        loc = source.locator(field.selector).first
        value = await self._read_from_locator(loc, field)
        if field.transform and callable(field.transform):
            value = field.transform(value)
        return value

    async def _extract_many(self, source: Page | Locator, field: Field) -> list[Any]:
        locs = source.locator(field.selector)
        count = await locs.count()
        values: list[Any] = []
        for i in range(count):
            value = await self._read_from_locator(locs.nth(i), field)
            if field.transform and callable(field.transform):
                value = field.transform(value)
            values.append(value)
        return values

    async def _read_from_locator(self, loc: Locator, field: Field) -> Any:
        if field.attr:
            value = await loc.get_attribute(field.attr, timeout=5_000)
        else:
            value = await loc.text_content(timeout=5_000)
        if isinstance(value, str) and field.strip:
            value = value.strip()
        return value if value is not None else field.fallback


# ------------------------------------------------------------------
# quick helpers
# ------------------------------------------------------------------

async def extract_table(page: Page, table_selector: str, headers: list[str] | None = None) -> list[dict[str, Any]]:
    """Extract all rows from a table into dicts.

    If *headers* is omitted, reads them from ``<th>`` elements.
    """
    if headers is None:
        ths = page.locator(f"{table_selector} thead th, {table_selector} th")
        count = await ths.count()
        headers = [await ths.nth(i).text_content() or f"col_{i}" for i in range(count)]

    rows = page.locator(f"{table_selector} tbody tr, {table_selector} tr")
    row_count = await rows.count()
    results: list[dict[str, Any]] = []
    for i in range(row_count):
        cells = rows.nth(i).locator("td, th")
        cell_count = await cells.count()
        record: dict[str, Any] = {}
        for j, h in enumerate(headers):
            if j < cell_count:
                record[h] = (await cells.nth(j).text_content() or "").strip()
            else:
                record[h] = ""
        results.append(record)
    return results
