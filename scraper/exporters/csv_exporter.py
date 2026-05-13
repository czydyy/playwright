"""CSV exporter."""

from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Any

from scraper.exporters.base import Exporter

logger = logging.getLogger(__name__)


class CSVExporter(Exporter):
    """Write items as CSV, auto-detecting headers from the first batch.

    Usage::

        exp = CSVExporter("output.csv")
        await exp.export(items)
        await exp.flush()
    """

    def __init__(self, path: str, delimiter: str = ",", headers: list[str] | None = None) -> None:
        self.path = Path(path)
        self.delimiter = delimiter
        self._headers: list[str] | None = headers
        self._writer: csv.DictWriter | None = None
        self._fh = None

    async def export(self, items: list[dict[str, Any]]) -> None:
        if not items:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)

        if self._fh is None:
            self._fh = open(self.path, "w", newline="", encoding="utf-8")

        if self._headers is None:
            self._headers = list(items[0].keys())
            self._writer = csv.DictWriter(self._fh, fieldnames=self._headers, delimiter=self.delimiter)
            self._writer.writeheader()

        if self._writer is None:
            self._writer = csv.DictWriter(self._fh, fieldnames=self._headers, delimiter=self.delimiter)

        for item in items:
            self._writer.writerow(item)

    async def flush(self) -> None:
        if self._fh:
            self._fh.close()
            self._fh = None
            self._writer = None
            logger.info("wrote %s", self.path)
