"""Regex detectors (owner: core).

Covers EMAIL, URL, PHONE (US and international, >= 8 digits), SSN,
CREDIT_CARD (Luhn-validated), IP_ADDRESS (IPv4, octets <= 255), API_KEY
(known prefixes plus generic ``api_key=`` / ``token:`` / ``secret=`` values of
>= 20 chars, span on the value only), HANDLE (``@handle``), DATE, MONEY and
NUMBER_ID (>= 6 digits). See docs/ACCEPTANCE.md, "Detection".
"""

from __future__ import annotations

from priveil.types import Span


def detect_regex(text: str) -> list[Span]:
    """Return all regex matches in ``text`` (may overlap; ``source="regex"``)."""
    raise NotImplementedError("detect_regex is implemented by the core task")
