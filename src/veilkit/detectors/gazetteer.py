"""Gazetteer file support (owner: core).

File format: one term per line, optionally ``TYPE<TAB>term``; the default
type is ``CUSTOM``. Blank lines are ignored.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from veilkit.types import EntityType, Span


def load_gazetteer(path: str | Path) -> list[tuple[EntityType, str]]:
    """Parse a gazetteer file into ``(type, term)`` pairs.

    Raises:
        ValueError: when a ``TYPE<TAB>term`` line names an unknown type or has
            an empty term.
    """
    path = Path(path)
    terms: list[tuple[EntityType, str]] = []
    content = path.read_text(encoding="utf-8")
    for lineno, raw in enumerate(content.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if "\t" in line:
            type_name, _, term = line.partition("\t")
            type_name, term = type_name.strip().upper(), term.strip()
            try:
                etype = EntityType(type_name)
            except ValueError:
                valid = ", ".join(t.value for t in EntityType)
                raise ValueError(
                    f"{path}:{lineno}: unknown entity type {type_name!r} (expected one of {valid})"
                ) from None
            if not term:
                raise ValueError(f"{path}:{lineno}: empty term after type {type_name}")
        else:
            etype, term = EntityType.CUSTOM, line
        terms.append((etype, term))
    return terms


def _term_pattern(term: str) -> str:
    return r"\s+".join(re.escape(w) for w in term.split())


def detect_gazetteer(text: str, terms: Sequence[tuple[EntityType, str]]) -> list[Span]:
    """Return spans for gazetteer terms in ``text`` (``source="gazetteer"``).

    Terms match case-insensitively as whole words; longer terms are tried first.
    """
    spans: list[Span] = []
    ordered = sorted(
        ((EntityType(t), term) for t, term in terms if term.strip()),
        key=lambda pair: len(pair[1]),
        reverse=True,
    )
    for etype, term in ordered:
        regex = re.compile(rf"(?<!\w){_term_pattern(term)}(?!\w)", re.IGNORECASE)
        for m in regex.finditer(text):
            spans.append(Span(m.start(), m.end(), etype, m.group(0), source="gazetteer"))
    spans.sort(key=lambda s: (s.start, s.end))
    return spans
