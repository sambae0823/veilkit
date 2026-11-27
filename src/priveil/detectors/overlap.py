"""Overlap resolution (owner: core)."""

from __future__ import annotations

from collections.abc import Iterable

from priveil.types import Span


def resolve_overlaps(spans: Iterable[Span]) -> list[Span]:
    """Pick a non-overlapping subset of ``spans``, sorted by ``start``.

    Longest span wins; ties are broken by :data:`priveil.types.TYPE_PRIORITY`
    (earlier wins), then by earlier ``start``.
    """
    raise NotImplementedError("resolve_overlaps is implemented by the core task")
