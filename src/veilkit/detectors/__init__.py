"""Entity detection (owner: core).

:func:`detect` is the single entry point used by the anonymizer and eval. It
runs the regex detectors, the dictionary name detector, the standalone org
detector, corpus-learned terms,
the optional gazetteer and (for ``detector="presidio"``) the Presidio backend,
then resolves overlaps with :func:`veilkit.detectors.overlap.resolve_overlaps`.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from veilkit.detectors._words import COMMON_WORDS, SURNAME_WORDS
from veilkit.detectors.gazetteer import detect_gazetteer
from veilkit.detectors.learn import LearnedTerms, detect_learned
from veilkit.detectors.names import detect_names, is_title_case
from veilkit.detectors.orgs import detect_orgs
from veilkit.detectors.overlap import resolve_overlaps
from veilkit.detectors.regex import detect_regex
from veilkit.types import EntityType, Span

DETECTORS: tuple[str, ...] = ("regex", "presidio")

_NEXT_WORD_RE = re.compile(r" ([^\W\d_]+(?:['’-][^\W\d_]+)*)")
_PREV_WORD_RE = re.compile(r"([^\W\d_]+(?:['’-][^\W\d_]+)*) $")


def _name_word(word: str) -> bool:
    low = word.lower()
    return is_title_case(word) and (low not in COMMON_WORDS or low in SURNAME_WORDS)


def _sentence_initial(text: str, start: int) -> bool:
    before = text[:start].rstrip(" \t")
    return not before or before[-1] in ".!?:;\n\"'(*-–—•>"


def _free(spans: list[Span], start: int, end: int) -> bool:
    return not any(s.start < end and start < s.end for s in spans)


def _extend_people(text: str, spans: list[Span]) -> list[Span]:
    """Grow PERSON spans over one adjacent capitalized name word on each side.

    Covers rare first names before a learned or honorific surname ("Zephyrine
    Okafor") and surnames after a learned first name. A preceding word is only
    taken when it is not sentence-initial, since capitalized sentence starts
    are ambiguous. Adjacent PERSON spans separated by one space are merged.
    """
    out = list(spans)
    for idx, span in enumerate(out):
        if span.type is not EntityType.PERSON:
            continue
        start, end = span.start, span.end
        others = out[:idx] + out[idx + 1 :]
        m = _NEXT_WORD_RE.match(text, end)
        if (
            m
            and len(span.text.split()) < 3
            and _name_word(m.group(1))
            and _free(others, m.start(1), m.end(1))
        ):
            end = m.end(1)
        lo = max(0, start - 64)
        m = _PREV_WORD_RE.search(text[lo:start])
        if (
            m
            and len(text[start:end].split()) < 3
            and _name_word(m.group(1))
            and not _sentence_initial(text, lo + m.start(1))
            and _free(others, lo + m.start(1), lo + m.end(1))
        ):
            start = lo + m.start(1)
        if (start, end) != (span.start, span.end):
            out[idx] = Span(start, end, EntityType.PERSON, text[start:end], source=span.source)
    merged: list[Span] = []
    for span in sorted(out, key=lambda s: s.start):
        prev = merged[-1] if merged else None
        if (
            prev is not None
            and prev.type is EntityType.PERSON
            and span.type is EntityType.PERSON
            and (text[prev.end : span.start] == " " or prev.end > span.start)
        ):
            end = max(prev.end, span.end)
            merged[-1] = Span(
                prev.start, end, EntityType.PERSON, text[prev.start : end], source=prev.source
            )
        else:
            merged.append(span)
    return merged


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
    if detector not in DETECTORS:
        raise ValueError(f"unknown detector {detector!r} (expected one of {', '.join(DETECTORS)})")
    candidates: list[Span] = []
    if detector == "presidio":
        from veilkit.detectors.presidio import detect_presidio

        candidates.extend(detect_presidio(text))
    candidates.extend(detect_regex(text))
    candidates.extend(detect_names(text))
    candidates.extend(detect_orgs(text))
    if learned:
        candidates.extend(detect_learned(text, learned))
    if gazetteer:
        candidates.extend(detect_gazetteer(text, gazetteer))
    return _extend_people(text, resolve_overlaps(candidates))


__all__ = ["DETECTORS", "detect"]
