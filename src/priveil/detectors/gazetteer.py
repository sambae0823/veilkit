"""Gazetteer file support (owner: core).

File format: one term per line, optionally ``TYPE<TAB>term``; the default
type is ``CUSTOM``. Blank lines are ignored.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from priveil.types import EntityType, Span


def load_gazetteer(path: str | Path) -> list[tuple[EntityType, str]]:
    """Parse a gazetteer file into ``(type, term)`` pairs."""
    raise NotImplementedError("load_gazetteer is implemented by the core task")


def detect_gazetteer(text: str, terms: Sequence[tuple[EntityType, str]]) -> list[Span]:
    """Return spans for gazetteer terms in ``text`` (``source="gazetteer"``)."""
    raise NotImplementedError("detect_gazetteer is implemented by the core task")
