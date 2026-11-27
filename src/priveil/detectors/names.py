"""Dictionary name detector, no ML (owner: core).

First names come from Faker's locale name lists minus an exclusion list of
common words (months, weekdays, Will, May, Grace, Hope, Bill, Mark, ...). A
match extends to a following capitalized surname. Honorific cue:
``Mr|Mrs|Ms|Dr|Prof`` + a capitalized word.
"""

from __future__ import annotations

from priveil.types import Span


def detect_names(text: str) -> list[Span]:
    """Return PERSON spans found by the dictionary/honorific rules (``source="names"``)."""
    raise NotImplementedError("detect_names is implemented by the core task")
