"""Entity detection (owner: core).

:func:`detect` is the single entry point used by the anonymizer and eval. It
runs the regex detectors, the dictionary name detector, corpus-learned terms,
the optional gazetteer and (for ``detector="presidio"``) the Presidio backend,
then resolves overlaps with :func:`priveil.detectors.overlap.resolve_overlaps`.
"""

from __future__ import annotations

from collections.abc import Sequence

from priveil.detectors.learn import LearnedTerms
from priveil.types import EntityType, Span

DETECTORS: tuple[str, ...] = ("regex", "presidio")


def detect(
    text: str,
    *,
    gazetteer: Sequence[tuple[EntityType, str]] | None = None,
    learned: LearnedTerms | None = None,
    detector: str = "regex",
) -> list[Span]:
    """Detect entities in ``text``.

    Args:
        text: The document.
        gazetteer: ``(type, term)`` pairs from :func:`load_gazetteer`.
        learned: Terms from :func:`learn_from_corpus` (names and orgs).
        detector: ``"regex"`` (built-in detectors only) or ``"presidio"``
            (built-in detectors merged with Presidio results).

    Returns:
        Non-overlapping spans sorted by ``start``.
    """
    raise NotImplementedError("detect is implemented by the core task")


__all__ = ["DETECTORS", "detect"]
