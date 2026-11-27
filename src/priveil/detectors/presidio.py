"""Optional Presidio backend (owner: core).

Imported lazily; when ``presidio-analyzer`` is missing, :func:`detect_presidio`
must raise :class:`PresidioUnavailableError` with an install hint
(``pip install 'priveil[presidio]'``). Never downloads models at runtime.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from priveil.types import EntityType, Span

INSTALL_HINT = "Presidio is not installed. Install it with: pip install 'priveil[presidio]'"

MODEL_HINT = (
    "Presidio is installed but its spaCy model could not be loaded. "
    "Install one with: python -m spacy download en_core_web_lg"
)

#: Presidio entity names mapped onto priveil types; others are ignored.
PRESIDIO_TYPES: dict[str, EntityType] = {
    "PERSON": EntityType.PERSON,
    "ORGANIZATION": EntityType.ORG,
    "ORG": EntityType.ORG,
    "EMAIL_ADDRESS": EntityType.EMAIL,
    "PHONE_NUMBER": EntityType.PHONE,
    "US_SSN": EntityType.SSN,
    "CREDIT_CARD": EntityType.CREDIT_CARD,
    "IP_ADDRESS": EntityType.IP_ADDRESS,
    "URL": EntityType.URL,
    "DATE_TIME": EntityType.DATE,
    "US_BANK_NUMBER": EntityType.NUMBER_ID,
    "US_PASSPORT": EntityType.NUMBER_ID,
    "US_DRIVER_LICENSE": EntityType.NUMBER_ID,
    "IBAN_CODE": EntityType.NUMBER_ID,
}

#: Minimum Presidio score for a result to be kept.
MIN_SCORE = 0.5


class PresidioUnavailableError(RuntimeError):
    """Raised when ``--detector presidio`` is requested but the extra is missing."""


@lru_cache(maxsize=1)
def _engine() -> Any:
    try:
        from presidio_analyzer import AnalyzerEngine
    except ImportError:
        raise PresidioUnavailableError(INSTALL_HINT) from None
    try:
        return AnalyzerEngine()
    except (OSError, ImportError) as exc:  # missing spaCy model, never downloaded here
        raise PresidioUnavailableError(f"{MODEL_HINT} ({exc})") from None


def ensure_presidio() -> None:
    """Raise :class:`PresidioUnavailableError` unless Presidio can be used."""
    _engine()


def detect_presidio(text: str) -> list[Span]:
    """Return spans from Presidio mapped onto :class:`EntityType` (``source="presidio"``)."""
    engine = _engine()
    spans: list[Span] = []
    for result in engine.analyze(text=text, language="en"):
        etype = PRESIDIO_TYPES.get(result.entity_type)
        if etype is None or result.score < MIN_SCORE or result.end <= result.start:
            continue
        spans.append(
            Span(
                result.start,
                result.end,
                etype,
                text[result.start : result.end],
                source="presidio",
                score=float(result.score),
            )
        )
    spans.sort(key=lambda s: (s.start, s.end))
    return spans
