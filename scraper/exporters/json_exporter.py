"""JSON exporter."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from scraper.exporters.base import Exporter

logger = logging.getLogger(__name__)


class JSONExporter(Exporter):
    """Buffered JSON exporter — writes items as JSON lines or a single array.

    Usage::

        exp = JSONExporter("output.json", mode="array")
        await exp.export([{"title": "..."}])
        await exp.flush()
    """

    def __init__(self, path: str, mode: str = "lines", indent: int | None = None) -> None:
        """
        :param path: Output file path.
        :param mode: ``"lines"`` (JSONL, append-friendly) or ``"array"`` (single JSON array).
        :param indent: Pretty-print indent (None = compact).
        """
        self.path = Path(path)
        self.mode = mode
        self.indent = indent
        self._buffer: list[dict[str, Any]] = []
        self._file = None

    async def export(self, items: list[dict[str, Any]]) -> None:
        if self.mode == "lines":
            await self._write_lines(items)
        else:
            self._buffer.extend(items)

    async def flush(self) -> None:
        if self.mode == "array" and self._buffer:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump(self._buffer, fh, ensure_ascii=False, indent=self.indent)
            self._buffer.clear()
            logger.info("wrote %s (array mode)", self.path)

    async def _write_lines(self, items: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as fh:
            for item in items:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
