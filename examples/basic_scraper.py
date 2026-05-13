"""Example: scrape book listings from books.toscrape.com (a demo site for scraping).

Usage:
    python -m examples.basic_scraper           # quick scrape
    python -m examples.basic_scraper pipeline  # pipeline mode
    python -m examples.basic_scraper callback  # callback + export mode
"""

from __future__ import annotations

import asyncio

from scraper import (
    CSVExporter,
    Field,
    JSONExporter,
    NavigateStep,
    Pipeline,
    Scraper,
    Selector,
    scrape,
)
from scraper.pipeline import ExportStep, ExtractStep, ScrollStep


# ---- schema definition --------------------------------------------------

product_selector = Selector(
    item="article.product_pod",
    fields=[
        Field("title", "h3 a", attr="title"),
        Field("price", "p.price_color", transform=lambda v: float(v.replace("£", ""))),
        Field("availability", "p.instock", transform=lambda v: v.strip() if v else ""),
        Field("link", "h3 a", attr="href"),
        Field("image", "img.thumbnail", attr="src"),
    ],
)

# ---- mode 1: quick one-shot ---------------------------------------------

async def quick_scrape():
    """Simplest possible usage."""
    items = await scrape(
        "https://books.toscrape.com/index.html",
        product_selector,
        wait_selector=".product_pod",
        output_json="output/books.json",
    )
    print(f"[quick] scraped {len(items)} books")


# ---- mode 2: pipeline flow ----------------------------------------------

async def pipeline_scrape():
    """Build a pipeline with multiple steps: navigate → scroll → extract → export."""
    exporter = JSONExporter("output/books.json", mode="array", indent=2)

    pipeline = (
        Pipeline("book-scraper")
        .add(NavigateStep(wait_selector=".product_pod"))
        .add(ScrollStep(direction="bottom", steps=3, delay_ms=500))
        .add(ExtractStep(product_selector))
        .add(ExportStep(exporter))
    )

    async with Scraper() as scraper:
        items = await scraper.run(
            "https://books.toscrape.com/index.html",
            pipeline,
        )
        await exporter.flush()
        print(f"[pipeline] scraped {len(items)} books")


# ---- mode 3: multi-page pagination --------------------------------------

async def pagination_scrape():
    """Scrape multiple pages using run() on a list of URLs."""
    base = "https://books.toscrape.com/catalogue/page-{}.html"
    urls = [base.format(i) for i in range(1, 4)]  # pages 1-3

    pipeline = (
        Pipeline("multi-page")
        .add(NavigateStep(wait_selector=".product_pod"))
        .add(ExtractStep(product_selector))
    )

    json_exporter = JSONExporter("output/books_multi.json", mode="lines")

    async with Scraper() as scraper:
        items = await scraper.run_with_callback(
            urls=urls,
            pipeline=pipeline,
            exporter=json_exporter,
            on_page_done=lambda url, page_items: print(f"  {url}: {len(page_items)} items"),
        )
        print(f"[pagination] total: {len(items)} books")


# ---- mode 4: using callbacks --------------------------------------------

async def callback_scrape():
    """Use callbacks to process items on-the-fly."""
    csv_exp = CSVExporter("output/books.csv")
    total_price = 0.0

    async def on_each(item: dict):
        nonlocal total_price
        total_price += item.get("price", 0)

    pipeline = (
        Pipeline("callback-demo")
        .add(NavigateStep(wait_selector=".product_pod"))
        .add(ExtractStep(product_selector))
    )

    async with Scraper() as scraper:
        items = await scraper.run_with_callback(
            urls="https://books.toscrape.com/index.html",
            pipeline=pipeline,
            exporter=csv_exp,
            on_item=on_each,
        )
        print(f"[callback] {len(items)} books, total price: £{total_price:.2f}")


# ---- mode 5: complex flow (click + wait + extract) -----------------------

async def complex_scrape():
    """Demonstrate a more complex pipeline with clicks and waits."""
    pipeline = (
        Pipeline("complex")
        .add(NavigateStep(url="https://books.toscrape.com/index.html", wait_selector=".product_pod"))
        .add(ExtractStep(product_selector))
    )

    async with Scraper() as scraper:
        items = await scraper.run("https://books.toscrape.com/index.html", pipeline)
        print(f"[complex] scraped {len(items)} books")


# -------------------------------------------------------------------------

if __name__ == "__main__":
    asyncio.run(quick_scrape())
    # asyncio.run(pagination_scrape())
    # asyncio.run(callback_scrape())
