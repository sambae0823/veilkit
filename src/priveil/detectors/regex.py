"""Regex detectors (owner: core).

Covers EMAIL, URL, PHONE (US and international, >= 8 digits), SSN,
CREDIT_CARD (Luhn-validated), IP_ADDRESS (IPv4, octets <= 255), API_KEY
(known prefixes plus generic ``api_key=`` / ``token:`` / ``secret=`` values of
>= 20 chars, span on the value only), HANDLE (``@handle``), DATE, MONEY and
NUMBER_ID (>= 6 digits). See docs/ACCEPTANCE.md, "Detection".
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from priveil.detectors._words import NON_PERSON_HANDLES
from priveil.luhn import luhn_valid
from priveil.types import EntityType, Span

# --- building blocks -------------------------------------------------------

_MONTH_ALT = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_MONTH_NUM = r"(?:0?[1-9]|1[0-2])"
_ORDINAL = r"(?:st|nd|rd|th)?"
_AMOUNT = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s?[kKmM](?![A-Za-z]))?"
_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"

EMAIL_RE = re.compile(
    r"(?<![\w.%+-])[A-Za-z0-9](?:[A-Za-z0-9._%+-]*[A-Za-z0-9_])?"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}(?![\w-])"
)

URL_RE = re.compile(r"(?<![\w@/])(?:https?://|www\.)[^\s<>\"'`{}|\\^\[\]]+", re.IGNORECASE)
_URL_TRAILING = ".,;:!?)]}'\""

HANDLE_RE = re.compile(r"(?<![\w@./+-])@[A-Za-z][A-Za-z0-9._-]*[A-Za-z0-9]")

_PHONE_US_RE = re.compile(
    r"(?<![\w+])(?:\+?1[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}(?![\w])"
)
_PHONE_INTL_RE = re.compile(r"(?<![\w+])\+\d{1,3}(?:[\s.-]?\(?\d{1,5}\)?){1,6}(?![\w])")

SSN_RE = re.compile(r"(?<![\d-])\d{3}([- ])\d{2}\1\d{4}(?![\d-])")

_CARD_RES = (
    re.compile(r"(?<![\d-])\d{4}([ -]?)\d{4}\1\d{4}\1\d{4}(?:\1\d{3})?(?![\d])"),
    re.compile(r"(?<![\d-])\d{4}([ -]?)\d{6}\1\d{5}(?![\d])"),
    re.compile(r"(?<![\d-])\d{13,19}(?![\d])"),
)

IPV4_RE = re.compile(rf"(?<![\d.]){_OCTET}(?:\.{_OCTET}){{3}}(?!\.?\d)")

_API_KEY_RES = (
    re.compile(r"(?<![A-Za-z0-9_-])sk-(?:proj-|ant-)?[A-Za-z0-9_-]{16,}"),
    re.compile(r"(?<![A-Za-z0-9_])[sr]k_(?:live|test)_[A-Za-z0-9]{16,}"),
    re.compile(r"(?<![A-Za-z0-9_])gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"(?<![A-Za-z0-9_])github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![0-9A-Za-z])"),
    re.compile(r"(?<![A-Za-z0-9])xox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"(?<![A-Za-z0-9])AIza[0-9A-Za-z_-]{30,}"),
)
_GENERIC_KEY_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:api[_-]?key|apikey|access[_-]?key|secret[_-]?key|"
    r"client[_-]?secret|access[_-]?token|auth[_-]?token|refresh[_-]?token|"
    r"token|secret)[\"']?\s*[:=]\s*[\"']?(?P<value>[A-Za-z0-9_\-./+=]{20,})",
    re.IGNORECASE,
)

_DATE_RES = (
    re.compile(r"(?<![\d-])\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?![\d])"),
    re.compile(rf"(?<![\d/]){_MONTH_NUM}/{_DAY}/(?:\d{{4}}|\d{{2}})(?![\d/])"),
    re.compile(rf"\b{_MONTH_ALT}\.?\s+{_DAY}{_ORDINAL},?\s+\d{{4}}(?!\d)"),
    re.compile(rf"(?<!\d){_DAY}{_ORDINAL}\s+{_MONTH_ALT}\.?,?\s+\d{{4}}(?!\d)"),
)

_MONEY_RES = (
    re.compile(rf"(?<![\w$€£])[$€£]\s?{_AMOUNT}"),
    re.compile(rf"(?<![\w])(?:USD|EUR|GBP)\s?{_AMOUNT}"),
    re.compile(rf"(?<![\w.,]){_AMOUNT}\s?(?:USD|EUR|GBP|€|£)(?![A-Za-z])"),
)

NUMBER_ID_RE = re.compile(r"(?<![\d.,])\d{6,}(?!\d|[.,]\d)")


def _digits(s: str) -> str:
    return "".join(c for c in s if c.isdigit())


def _span(text: str, start: int, end: int, etype: EntityType) -> Span:
    return Span(start, end, etype, text[start:end], source="regex")


# --- individual detectors --------------------------------------------------


def _emails(text: str) -> Iterator[Span]:
    for m in EMAIL_RE.finditer(text):
        yield _span(text, m.start(), m.end(), EntityType.EMAIL)


def _urls(text: str) -> Iterator[Span]:
    for m in URL_RE.finditer(text):
        start, end = m.start(), m.end()
        # Strip trailing punctuation, keeping balanced closing parentheses.
        while end > start and text[end - 1] in _URL_TRAILING:
            if text[end - 1] == ")" and text[start:end].count("(") >= text[start:end].count(")"):
                break
            end -= 1
        if end - start > len("www."):
            yield _span(text, start, end, EntityType.URL)


def _handles(text: str) -> Iterator[Span]:
    for m in HANDLE_RE.finditer(text):
        if m.group(0)[1:].lower() in NON_PERSON_HANDLES:
            continue
        yield _span(text, m.start(), m.end(), EntityType.HANDLE)


def _phones(text: str) -> Iterator[Span]:
    for regex in (_PHONE_US_RE, _PHONE_INTL_RE):
        for m in regex.finditer(text):
            if 8 <= len(_digits(m.group(0))) <= 15:
                yield _span(text, m.start(), m.end(), EntityType.PHONE)


def _ssns(text: str) -> Iterator[Span]:
    for m in SSN_RE.finditer(text):
        yield _span(text, m.start(), m.end(), EntityType.SSN)


def _cards(text: str) -> Iterator[Span]:
    for regex in _CARD_RES:
        for m in regex.finditer(text):
            digits = _digits(m.group(0))
            if 13 <= len(digits) <= 19 and luhn_valid(digits):
                yield _span(text, m.start(), m.end(), EntityType.CREDIT_CARD)


def _ips(text: str) -> Iterator[Span]:
    for m in IPV4_RE.finditer(text):
        yield _span(text, m.start(), m.end(), EntityType.IP_ADDRESS)


def _api_keys(text: str) -> Iterator[Span]:
    for regex in _API_KEY_RES:
        for m in regex.finditer(text):
            yield _span(text, m.start(), m.end(), EntityType.API_KEY)
    for m in _GENERIC_KEY_RE.finditer(text):
        start, end = m.span("value")
        while end > start and text[end - 1] in "./=":
            end -= 1
        if end - start >= 20:
            yield _span(text, start, end, EntityType.API_KEY)


def _dates(text: str) -> Iterator[Span]:
    for regex in _DATE_RES:
        for m in regex.finditer(text):
            yield _span(text, m.start(), m.end(), EntityType.DATE)


def _money(text: str) -> Iterator[Span]:
    for regex in _MONEY_RES:
        for m in regex.finditer(text):
            yield _span(text, m.start(), m.end(), EntityType.MONEY)


def _number_ids(text: str) -> Iterator[Span]:
    for m in NUMBER_ID_RE.finditer(text):
        yield _span(text, m.start(), m.end(), EntityType.NUMBER_ID)


_DETECTORS = (
    _emails,
    _urls,
    _handles,
    _phones,
    _ssns,
    _cards,
    _ips,
    _api_keys,
    _dates,
    _money,
    _number_ids,
)


def detect_regex(text: str) -> list[Span]:
    """Return all regex matches in ``text`` (may overlap; ``source="regex"``)."""
    seen: set[tuple[int, int, EntityType]] = set()
    spans: list[Span] = []
    for detector in _DETECTORS:
        for span in detector(text):
            key = (span.start, span.end, span.type)
            if key not in seen:
                seen.add(key)
                spans.append(span)
    spans.sort(key=lambda s: (s.start, s.end))
    return spans
