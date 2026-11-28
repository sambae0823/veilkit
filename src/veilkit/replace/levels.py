"""Privacy levels L1-L3 (owner: core).

* L1 pseudonymize: direct identifiers -> consistent fakes; amounts -> consistent
  jittered fakes in the same format; dates shifted by one per-salt offset
  (``replace/dates.py``).
* L2 generalize: L1 + dates -> "Month YYYY", money -> ranges ("$10k–$100k"),
  long numeric IDs masked.
* L3 mask: every detected entity -> typed numbered placeholder (``[EMAIL_1]``).
"""

from __future__ import annotations

from collections.abc import Sequence

from veilkit.replace.generalize import generalize_date, mask_digits, money_range
from veilkit.replace.mapping import Mapper
from veilkit.types import EntityType, Span

LEVELS: dict[int, str] = {1: "pseudonymize", 2: "generalize", 3: "mask"}

#: Types kept verbatim at L1 (they are not direct identifiers).
KEPT_AT_L1: frozenset[EntityType] = frozenset()


def _l2(span: Span, mapper: Mapper) -> str | None:
    """L2 replacement for generalized types, or ``None`` to fall back to L1."""
    if span.type is EntityType.DATE:
        out = generalize_date(span.text)
    elif span.type is EntityType.MONEY:
        out = money_range(span.text)
    elif span.type is EntityType.NUMBER_ID:
        out = mask_digits(mapper.fake(span.type, span.text))
    else:
        return None
    if out is not None:
        mapper.record(span.type, span.text, out)
    return out


def replacement(span: Span, level: int, mapper: Mapper) -> str:
    """Return the replacement text for one span at ``level``."""
    if level == 3:
        return mapper.placeholder(span.type, span.text)
    if level == 2:
        out = _l2(span, mapper)
        if out is not None:
            return out
    if span.type in KEPT_AT_L1:
        return span.text
    return mapper.fake(span.type, span.text)


def apply_level(text: str, spans: Sequence[Span], level: int, mapper: Mapper) -> str:
    """Return ``text`` with non-overlapping ``spans`` transformed per ``level``."""
    if level not in LEVELS:
        raise ValueError(f"unknown level {level!r} (expected one of {sorted(LEVELS)})")
    pieces: list[str] = []
    pos = 0
    for span in sorted(spans, key=lambda s: s.start):
        if span.start < pos:
            continue  # defensive: skip a span overlapping one already replaced
        if text[span.start : span.end] != span.text:
            raise ValueError(f"span {span.start}..{span.end} does not match the text")
        pieces.append(text[pos : span.start])
        pieces.append(replacement(span, level, mapper))
        pos = span.end
    pieces.append(text[pos:])
    return "".join(pieces)
