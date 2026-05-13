"""Base exporter interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class Exporter(ABC):
    """Abstract exporter — implement :meth:`export` and :meth:`flush`."""

    @abstractmethod
    async def export(self, items: list[dict[str, Any]]) -> None:
        ...

    async def flush(self) -> None:
        """Optional cleanup / final write."""
        pass
