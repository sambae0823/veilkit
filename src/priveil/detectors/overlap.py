"""Overlap resolution (owner: core)."""

from __future__ import annotations

from collections.abc import Iterable

from priveil.types import Span, type_rank


def resolve_overlaps(spans: Iterable[Span]) -> list[Span]:
    """Pick a non-overlapping subset of ``spans``, sorted by ``start``.

    Longest span wins; ties are broken by :data:`priveil.types.TYPE_PRIORITY`
    (earlier wins), then by earlier ``start``.
    """
    ordered = sorted(
        (s for s in spans if s.end > s.start),
        key=lambda s: (-(s.end - s.start), type_rank(s.type), s.start),
    )
    chosen: list[Span] = []
    for span in ordered:
        if not any(span.overlaps(c) for c in chosen):
            chosen.append(span)
    chosen.sort(key=lambda s: s.start)
    return chosen
