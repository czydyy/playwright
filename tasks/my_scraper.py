"""
在这里写你的爬取逻辑。

用法：
    python tasks/my_scraper.py
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from scraper import (
    ClickAndWaitStep,
    ClickStep,
    CSVExporter,
    ExtractStep,
    Field,
    FormStep,
    HoverStep,
    JSONExporter,
    NavigateStep,
    Pipeline,
    Scraper,
    ScrollStep,
    SelectStep,
    Selector,
    WaitStep,
    scrape,
)

OUTPUT_DIR = Path(__file__).parent.parent / "output"

# =========================================================================
# 1. 定义数据结构 —— 告诉框架从页面上取什么
# =========================================================================

# 每个 Field 描述页面上的一个字段
#   name     → 输出的 key
#   selector → CSS / XPath 选择器
#   attr     → 提取属性（默认提取文本内容）
#   many     → True 时提取所有匹配项，返回列表
#   transform→ 对提取到的值做转换（可选）
#   fallback → 提取失败时的默认值（可选）

product_schema = Selector(
    item="article.product_pod",          # 每一项的容器选择器
    base_selector="",                    # 可选：限定在某个区域内查找
    max_items=0,                         # 可选：最多取几条（0 = 不限）
    fields=[
        Field("title", "h3 a", attr="title"),
        Field("price", "p.price_color",
              transform=lambda v: float(v.replace("£", ""))),
        Field("link", "h3 a", attr="href"),
        Field("image", "img.thumbnail", attr="src"),
    ],
)


# =========================================================================
# 2. 编写抓取流程 —— 选择下面任意一种方式
# =========================================================================

# ---- 方式A：一行式（最简单，适合单页） --------------------------------

async def a_quick():
    """打开页面 → 等元素出现 → 提取 → 存 JSON"""
    items = await scrape(
        "https://books.toscrape.com",
        product_schema,
        wait_selector=".product_pod",
        output_json=str(OUTPUT_DIR / "quick.json"),
    )
    print(f"A. 抓到 {len(items)} 条")
    return items


# ---- 方式B：Pipeline（灵活组合，适合多步骤流程） -----------------------

async def b_pipeline():
    """导航 → 滚动 → 提取 → 点下一页 → 再提取 → 导出"""
    pipeline = (
        Pipeline("my-flow")
        # 步骤1：打开页面，等待商品列表出现
        .add(NavigateStep(url="https://books.toscrape.com",
                          wait_selector=".product_pod"))
        # 步骤2：向下滚动 3 次
        .add(ScrollStep(direction="bottom", steps=3, delay_ms=500))
        # 步骤3：提取数据
        .add(ExtractStep(product_schema))
    )

    async with Scraper() as scraper:
        items = await scraper.run("https://books.toscrape.com", pipeline)
        print(f"B. 抓到 {len(items)} 条")

        # 手动导出
        exp = JSONExporter(str(OUTPUT_DIR / "pipeline.json"), mode="array", indent=2)
        await exp.export(items)
        await exp.flush()
    return items


# ---- 方式C：多页批量抓取 -------------------------------------------------

async def c_batch():
    """同一个 Pipeline 对不同 URL 执行，自动限速"""
    urls = [
        "https://books.toscrape.com/catalogue/page-1.html",
        "https://books.toscrape.com/catalogue/page-2.html",
        "https://books.toscrape.com/catalogue/page-3.html",
    ]

    pipeline = (
        Pipeline("batch")
        .add(NavigateStep(wait_selector=".product_pod"))
        .add(ExtractStep(product_schema))
    )

    async with Scraper() as scraper:
        items = await scraper.run_with_callback(
            urls=urls,
            pipeline=pipeline,
            exporter=CSVExporter(str(OUTPUT_DIR / "batch.csv")),
            on_page_done=lambda url, its: print(f"  {url}: {len(its)} 条"),
        )
        print(f"C. 共 {len(items)} 条")
    return items


# ---- 方式D：带交互的复杂流程 --------------------------------------------

async def d_interactive():
    """模拟用户操作：搜索 → 点击 → 翻页 → 提取"""
    pipeline = (
        Pipeline("interactive")

        # 打开页面
        .add(NavigateStep(url="https://example.com/search",
                          wait_selector=".search-form"))

        # 填入搜索表单并提交
        .add(FormStep(
            fields={
                "input[name='q']": "playwright",
                "select[name='category']": "books",
            },
            submit="button[type=submit]",
        ))

        # 等待结果加载
        .add(WaitStep(selector=".search-results .item", duration_ms=500))

        # 提取第一页
        .add(ExtractStep(product_schema))

        # 点"下一页"并等待新内容
        .add(ClickAndWaitStep(text="下一页", wait_selector=".search-results"))

        # 提取第二页
        .add(ExtractStep(product_schema))
    )

    async with Scraper() as scraper:
        items = await scraper.run("https://example.com/search", pipeline)
        print(f"D. 抓到 {len(items)} 条")
    return items


# ---- 方式E：自定义 Step（有特殊需求时）----------------------------------

class MyLogStep:
    """自定义 Step：打印当前进度和 URL"""
    def __init__(self, name: str = "log"):
        self.name = name

    async def run(self, ctx: dict) -> dict:
        items = ctx.get("items", [])
        url = ctx.get("url", "")
        print(f"  [{self.name}] url={url}, items_so_far={len(items)}")
        return ctx


async def e_custom_step():
    from scraper.pipeline import Pipeline, NavigateStep, ExtractStep
    from scraper import Scraper

    pipeline = (
        Pipeline("custom")
        .add(NavigateStep(wait_selector=".product_pod"))
        .add(ExtractStep(product_schema))
        .add(MyLogStep())   # ← 自定义 step
    )

    async with Scraper() as scraper:
        items = await scraper.run("https://books.toscrape.com", pipeline)
        print(f"E. 抓到 {len(items)} 条")
    return items


# =========================================================================
# 3. 运行
# =========================================================================

if __name__ == "__main__":
    OUTPUT_DIR.mkdir(exist_ok=True)
    asyncio.run(a_quick())
    # 取消注释来试试其他方式：
    # asyncio.run(b_pipeline())
    # asyncio.run(c_batch())
    # asyncio.run(e_custom_step())
