"""Date and time detection (owner: core).

Every match is an :class:`~veilkit.types.EntityType` ``DATE`` span. Times are a
TIME sub-kind (``kind`` ``"time12"`` / ``"time24"``) that is still reported as
``DATE``, so the type set and the ``[DATE_n]`` placeholders stay unchanged.

Detected formats (month names are matched in Title or UPPER case):

==============  ====================================================
kind            examples
==============  ====================================================
``iso``         ``2025-02-21``, ``2025-02-21T15:30:00Z``, ``2025-02-21 15:30``
``ymd``         ``2025/02/21``
``slash``       ``02/21/2025``, ``2/21/25`` (US M/D/Y), ``21/02/2025`` (D/M/Y
                when the first field cannot be a month)
``dotted``      ``21.02.2025`` (European D.M.YYYY)
``mdy``         ``Feb 21, 2025``, ``February 21st 2025``, ``Feb 21st``, ``Feb 21``
``dmy``         ``21 February 2025``, ``3rd June 2025``, ``21st of Feb``, ``21 Feb``
``md``          ``2/21`` (numeric M/D without a year)
``quarter``     ``Q1 2025``, ``Q1-2025``, ``Q1 FY2025``, ``Q1 '25``, ``2025-Q1``
``time12``      ``3pm``, ``3 PM``, ``3:15 pm``, ``11:05:30 a.m.``
``time24``      ``15:30``, ``9:30``, ``15:30:45``
==============  ====================================================

A weekday directly before any calendar date (not a quarter or a time) joins
the span: ``Friday, February 21, 2025`` and ``Fri 2/21`` are one span each.

False-positive guards: ``md`` is not taken next to other digits, dots,
slashes, currency signs, ``:``, ``+``, ``-`` or ``#`` (so not inside larger
numbers, versions, IPs/CIDRs, phones or money), not as the fraction part of
a mixed number (``3 1/2``), and not for common fractions and ratings
(``1/2``, ``3/4``, ``4/5``, ``7/10``: a denominator of 2, 3, 4, 5, 8, 10 or 16
above the numerator). Times are not taken inside IPs, MAC addresses or
timestamps (no ``:``, ``.`` or word character on either side), and a full ISO
timestamp is one ``iso`` span. Overlaps resolve to the longest span. Known
limitation: other ``H:MM`` uses, such as verse references (``3:16``), read as
times.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from veilkit.detectors._words import MONTHS, WEEKDAYS
from veilkit.types import EntityType, Span

#: Lower-case month name or abbreviation -> month number.
MONTH_NUMBERS: dict[str, int] = {}
for _i, _name in enumerate(MONTHS, start=1):
    MONTH_NUMBERS[_name.lower()] = _i
    MONTH_NUMBERS[_name[:3].lower()] = _i
MONTH_NUMBERS["sept"] = 9

#: Lower-case weekday name or abbreviation -> weekday number (Monday = 0).
WEEKDAY_NUMBERS: dict[str, int] = {}
for _i, _name in enumerate(WEEKDAYS):
    WEEKDAY_NUMBERS[_name.lower()] = _i
    WEEKDAY_NUMBERS[_name[:3].lower()] = _i
WEEKDAY_NUMBERS.update({"tues": 1, "thur": 3, "thurs": 3})


def _alt(names: list[str]) -> str:
    forms = {f for n in names for f in (n[:1].upper() + n[1:], n.upper())}
    return "(?:" + "|".join(sorted(forms, key=lambda s: (-len(s), s))) + ")"


_MONTH = _alt(list(MONTH_NUMBERS))
_WEEKDAY = _alt(list(WEEKDAY_NUMBERS))
_ORD = r"(?:st|nd|rd|th|ST|ND|RD|TH)"
_D = r"(?:0?[1-9]|[12]\d|3[01])"
_M = r"(?:0?[1-9]|1[0-2])"

#: Date/time kinds in matching order; each pattern names its components:
#: ``y`` year, ``m`` month number, ``mn`` month name, ``d`` day, ``o`` ordinal,
#: ``a``/``b`` ambiguous slash fields, ``q`` quarter, ``h``/``mi``/``s`` time,
#: ``ap`` the am/pm marker.
PATTERNS: dict[str, re.Pattern[str]] = {
    "iso": re.compile(
        r"(?<![\d-])(?P<y>\d{4})-(?P<m>0[1-9]|1[0-2])-(?P<d>0[1-9]|[12]\d|3[01])"
        r"(?:[T ](?P<h>[01]\d|2[0-3]):(?P<mi>[0-5]\d)"
        r"(?::(?P<s>[0-5]\d)(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?|Z)?)?(?![\d:])"
    ),
    "ymd": re.compile(rf"(?<![\d/.])(?P<y>\d{{4}})/(?P<m>{_M})/(?P<d>{_D})(?![\d/])"),
    "slash": re.compile(r"(?<![\d/])(?P<a>\d{1,2})/(?P<b>\d{1,2})/(?P<y>\d{4}|\d{2})(?![\d/])"),
    "dotted": re.compile(rf"(?<![\w.])(?P<d>{_D})\.(?P<m>{_M})\.(?P<y>\d{{4}})(?!\w|\.\d)"),
    "mdy": re.compile(
        rf"(?<!\w)(?P<mn>{_MONTH})\.?\s+(?P<d>{_D})(?P<o>{_ORD})?"
        rf"(?:,?\s+(?P<y>\d{{4}}))?(?!\w)"
    ),
    "dmy": re.compile(
        rf"(?<![\w.,/:$€£-])(?P<d>{_D})(?P<o>{_ORD})?(?:\s+of)?\s+(?P<mn>{_MONTH})\.?"
        rf"(?:,?\s+(?P<y>\d{{4}}))?(?!\w)"
    ),
    "md": re.compile(
        rf"(?<![\w./$€£:+#-])(?<!\d\s)(?P<m>{_M})/(?P<d>{_D})(?![\w/%]|[.,]\d)"
    ),
    "quarter": re.compile(
        r"(?<!\w)[Qq](?P<q>[1-4])(?:[ /-]?FY ?|[ /-])(?P<y>\d{4})(?!\d)"
        r"|(?<!\w)[Qq](?P<q2>[1-4]) ?'(?P<y2>\d{2})(?!\d)"
        r"|(?<![\w-])(?P<y3>\d{4})[ -][Qq](?P<q3>[1-4])(?!\w)"
    ),
    "time12": re.compile(
        r"(?<![\w:.$€£])(?P<h>1[0-2]|0?[1-9])(?::(?P<mi>[0-5]\d)(?::(?P<s>[0-5]\d))?)?"
        r"\s?(?P<ap>[AaPp]\.[Mm]\.|[AaPp][Mm])(?!\w)"
    ),
    "time24": re.compile(
        r"(?<![\w:.$€£/])(?P<h>[01]?\d|2[0-3]):(?P<mi>[0-5]\d)"
        r"(?::(?P<s>[0-5]\d)(?:[.,]\d+)?)?(?![\w:]|[.,]\d)"
    ),
}

#: Kinds that are times of day (no calendar component).
TIME_KINDS = frozenset({"time12", "time24"})
#: Kinds without a year.
NO_YEAR_KINDS = frozenset({"md"})

_WEEKDAY_PREFIX_RE = re.compile(rf"(?<!\w)(?P<wd>{_WEEKDAY})\.?,?\s+$")
_WEEKDAY_HEAD_RE = re.compile(rf"(?P<wd>{_WEEKDAY})\.?,?\s+")
#: Common fractions and ratings ("1/2", "3/4", "4/5", "7/10") are not dates.
_FRACTION_DENOMINATORS = frozenset({2, 3, 4, 5, 8, 10, 16})


@dataclass(frozen=True)
class DateMatch:
    """A full parse of one date/time value.

    ``match`` covers the value after the optional weekday ``prefix``
    (``"Friday, "``); ``weekday`` is the weekday token at the start of the
    prefix, or ``None``.
    """

    kind: str
    match: re.Match[str]
    prefix: str = ""
    weekday: str | None = None


def slash_order(a: int, b: int) -> str | None:
    """``"mdy"`` (preferred), ``"dmy"`` or ``None`` for slash fields ``a/b``."""
    if 1 <= a <= 12 and 1 <= b <= 31:
        return "mdy"
    if 1 <= a <= 31 and 1 <= b <= 12:
        return "dmy"
    return None


def _valid(kind: str, m: re.Match[str]) -> bool:
    if kind == "slash":
        return slash_order(int(m.group("a")), int(m.group("b"))) is not None
    if kind == "md":
        month, day = int(m.group("m")), int(m.group("d"))
        return not (day in _FRACTION_DENOMINATORS and month < day)
    return True


def _date_spans(text: str) -> Iterator[Span]:
    for kind, regex in PATTERNS.items():
        for m in regex.finditer(text):
            if not _valid(kind, m):
                continue
            start, end = m.start(), m.end()
            if kind not in TIME_KINDS and kind != "quarter":
                prefix = _WEEKDAY_PREFIX_RE.search(text, max(0, start - 16), start)
                if prefix:
                    start = prefix.start()
            yield Span(start, end, EntityType.DATE, text[start:end], source="regex")


def detect_dates(text: str) -> list[Span]:
    """Return every date/time match in ``text`` (may overlap; ``source="regex"``)."""
    return list(_date_spans(text))


def match_date(value: str) -> DateMatch | None:
    """Parse a whole date/time value (as detected), or ``None`` if no format fits."""
    prefix, weekday, body = "", None, value
    head = _WEEKDAY_HEAD_RE.match(value)
    if head:
        prefix, weekday, body = head.group(0), head.group("wd"), value[head.end() :]
    for kind, regex in PATTERNS.items():
        if prefix and (kind in TIME_KINDS or kind == "quarter"):
            continue
        m = regex.fullmatch(body)
        if m and _valid(kind, m):
            return DateMatch(kind, m, prefix, weekday)
    return None


__all__ = [
    "MONTH_NUMBERS",
    "NO_YEAR_KINDS",
    "PATTERNS",
    "TIME_KINDS",
    "WEEKDAY_NUMBERS",
    "DateMatch",
    "detect_dates",
    "match_date",
    "slash_order",
]
