"""Date and time replacement: the L1 shift and the L2 generalization (owner: core).

L1 (:func:`shift_date`)
    Every date in the corpus moves by one :class:`DateShift`, derived from
    the salt with HMAC (``Mapper.date_shift``): ``days`` is never 0 and lies
    in ``±1..364``, so intervals between dates are preserved and a date
    never comes out unchanged. Each date is re-rendered in its original
    format: separators, zero padding, 2- or 4-digit year, month-name style
    (full / abbreviated, Title / UPPER / lower) and trailing dots are kept,
    the ordinal suffix is recomputed (21st -> 3rd), and a weekday prefix is
    recomputed to match the new date.

    * Dates without a year (``Feb 21st``, ``2/21``) are shifted inside a
      non-leap reference year (a leap year for Feb 29); a weekday prefix
      moves by ``days`` mod 7.
    * Quarters move by whole quarters: ``days / 91.3125`` rounded, and at
      least one quarter in the direction of the shift (``Q1 2025`` with
      +40 days -> ``Q2 2025``).
    * Times move by ``hours`` (1..23, never 0) modulo 24 h; 12-hour times
      keep their am/pm style with the marker recomputed, 24-hour times keep
      their padding. The time of an ISO timestamp moves the same way, and
      its date moves by ``days`` (no carry across midnight, so a timestamp
      and the same date written alone shift alike).
    * A date-shaped but impossible date (``2025-02-30``) is clamped to the
      last day of its month before shifting. Anything else that cannot be
      parsed gets a consistent shape-preserving fake (every digit rotated by
      a nonzero step, month and weekday names rotated), never the original.

L2 (:func:`generalize_date`)
    Dates with a year -> ``"Month YYYY"``; dates without a year -> the month
    name (``"February"``); quarters -> the year (``"2025"``); times -> the
    part of the day (``"morning"`` 05-11, ``"afternoon"`` 12-16,
    ``"evening"`` 17-20, ``"night"`` 21-04).
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

from veilkit.detectors._words import MONTHS, WEEKDAYS
from veilkit.detectors.dates import (
    MONTH_NUMBERS,
    TIME_KINDS,
    WEEKDAY_NUMBERS,
    DateMatch,
    match_date,
    slash_order,
)

#: Largest L1 shift in days; below 365 so a year-less date always changes.
MAX_SHIFT_DAYS = 364
#: Reference years for dates written without a year.
NO_YEAR_REFERENCE = 2023
LEAP_REFERENCE = 2024
_DAYS_PER_QUARTER = 365.25 / 4

_FULL_MONTHS = frozenset(m.lower() for m in MONTHS)
_FULL_WEEKDAYS = frozenset(w.lower() for w in WEEKDAYS)
_NAME_RE = re.compile(r"[A-Za-z]+")


@dataclass(frozen=True)
class DateShift:
    """One corpus-wide L1 shift: ``days`` (nonzero) and ``hours`` (1..23)."""

    days: int
    hours: int

    def __post_init__(self) -> None:
        if not (1 <= abs(self.days) <= MAX_SHIFT_DAYS):
            raise ValueError(f"days must be in ±1..{MAX_SHIFT_DAYS}, got {self.days}")
        if not 1 <= self.hours <= 23:
            raise ValueError(f"hours must be in 1..23, got {self.hours}")

    @classmethod
    def from_seed(cls, seed: int) -> DateShift:
        """Derive a shift from a 64-bit keyed seed (``HMAC(salt, ...)``)."""
        days = seed % MAX_SHIFT_DAYS + 1
        if (seed >> 32) & 1:
            days = -days
        return cls(days=days, hours=(seed >> 40) % 23 + 1)

    @property
    def quarters(self) -> int:
        """Whole quarters a quarter value moves by (never 0)."""
        q = round(self.days / _DAYS_PER_QUARTER)
        return q or (1 if self.days > 0 else -1)


# --- small renderers ------------------------------------------------------------


def _case(template: str, word: str) -> str:
    letters = [c for c in template if c.isalpha()]
    if len(letters) > 1 and all(c.isupper() for c in letters):
        return word.upper()
    if letters and all(c.islower() for c in letters):
        return word.lower()
    return word


def _month_name(template: str, month: int) -> str:
    full = MONTHS[month - 1]
    low = template.lower()
    if low in _FULL_MONTHS:
        name = full
    elif low == "sept" and month == 9:
        name = "Sept"
    else:
        name = full[:3]
    return _case(template, name)


def _weekday_name(template: str, weekday: int) -> str:
    full = WEEKDAYS[weekday]
    return _case(template, full if template.lower() in _FULL_WEEKDAYS else full[:3])


def _ordinal(template: str, day: int) -> str:
    teen = 11 <= day % 100 <= 13
    suffix = "th" if teen else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return suffix.upper() if template.isupper() else suffix


def _num(template: str, n: int, padded: bool) -> str:
    return f"{n:02d}" if len(template) == 2 and (padded or template.startswith("0")) else str(n)


def _year_text(template: str, year: int) -> str:
    return f"{year % 100:02d}" if len(template) == 2 else f"{year:04d}"


def _full_year(raw: str) -> int:
    y = int(raw)
    if len(raw) == 2:
        y += 2000 if y < 70 else 1900
    return y


def _splice(dm: DateMatch, edits: dict[str, str], weekday: str | None = None) -> str:
    m = dm.match
    body = m.string
    out, pos = [], 0
    for start, end, new in sorted((*m.span(g), v) for g, v in edits.items()):
        out.append(body[pos:start])
        out.append(new)
        pos = end
    out.append(body[pos:])
    prefix = dm.prefix
    if weekday is not None and dm.weekday:
        prefix = weekday + prefix[len(dm.weekday) :]
    return prefix + "".join(out)


# --- parsing ----------------------------------------------------------------------


@dataclass(frozen=True)
class _Parts:
    year: int | None
    month: int
    day: int
    # (group name, original text) for each rendered component
    year_group: str | None
    month_group: str
    day_group: str


def _parts(dm: DateMatch) -> _Parts | None:
    m, kind = dm.match, dm.kind
    groups = m.groupdict()
    if kind == "slash":
        a, b = int(groups["a"]), int(groups["b"])
        order = slash_order(a, b)
        if order is None:
            return None
        mg, dg = ("a", "b") if order == "mdy" else ("b", "a")
        return _Parts(_full_year(groups["y"]), int(groups[mg]), int(groups[dg]), "y", mg, dg)
    year = _full_year(groups["y"]) if groups.get("y") else None
    if groups.get("mn"):
        month = MONTH_NUMBERS[groups["mn"].lower()]
        return _Parts(year, month, int(groups["d"]), "y" if year else None, "mn", "d")
    if groups.get("m"):
        return _Parts(year, int(groups["m"]), int(groups["d"]), "y" if year else None, "m", "d")
    return None


def _safe_date(year: int, month: int, day: int) -> date | None:
    if not (1 <= year <= 9999 and 1 <= month <= 12 and day >= 1):
        return None
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _quarter(dm: DateMatch) -> tuple[int, int, str, str]:
    """(year, quarter, year group, quarter group) of a quarter match."""
    g = dm.match.groupdict()
    for q, y in (("q", "y"), ("q2", "y2"), ("q3", "y3")):
        if g.get(q):
            return _full_year(g[y]), int(g[q]), y, q
    raise ValueError("not a quarter")  # pragma: no cover


def _hour24(dm: DateMatch) -> int:
    h = int(dm.match.group("h"))
    if dm.kind == "time12":
        return h % 12 + (12 if dm.match.group("ap")[0] in "Pp" else 0)
    return h


# --- L1 -----------------------------------------------------------------------------


def _shift_time(dm: DateMatch, hours: int) -> dict[str, str]:
    m = dm.match
    new = (_hour24(dm) + hours) % 24
    h_orig = m.group("h")
    if dm.kind == "time12":
        ap = m.group("ap")
        letter = "a" if new < 12 else "p"
        return {
            "h": _num(h_orig, new % 12 or 12, padded=False),
            "ap": (letter.upper() if ap[0].isupper() else letter) + ap[1:],
        }
    return {"h": _num(h_orig, new, padded=True)}


def _scramble(value: str, shift: DateShift) -> str:
    """Shape-preserving fallback: rotate digits and month/weekday names (never identity)."""
    step = abs(shift.days) % 9 + 1
    out = re.sub(r"\d", lambda m: str((int(m.group(0)) + step) % 10), value)

    def name(m: re.Match[str]) -> str:
        word, low = m.group(0), m.group(0).lower()
        if low in MONTH_NUMBERS:
            return _month_name(word, (MONTH_NUMBERS[low] - 1 + shift.quarters * 3 + 1) % 12 + 1)
        if low in WEEKDAY_NUMBERS:
            return _weekday_name(word, (WEEKDAY_NUMBERS[low] + 1 + abs(shift.days) % 6) % 7)
        return word

    out = _NAME_RE.sub(name, out)
    return out if out != value else "[DATE]"


def shift_date(value: str, shift: DateShift) -> str:
    """Return ``value`` moved by ``shift`` and rendered in its original format."""
    dm = match_date(value)
    if dm is None:
        return _scramble(value, shift)
    if dm.kind in TIME_KINDS:
        return _splice(dm, _shift_time(dm, shift.hours))
    if dm.kind == "quarter":
        year, quarter, yg, qg = _quarter(dm)
        total = year * 4 + quarter - 1 + shift.quarters
        if not 1 <= total // 4 <= 9999:
            return _scramble(value, shift)
        m = dm.match
        return _splice(dm, {qg: str(total % 4 + 1), yg: _year_text(m.group(yg), total // 4)})
    parts = _parts(dm)
    if parts is None:
        return _scramble(value, shift)
    has_year = parts.year is not None
    ref = parts.year
    if ref is None:
        ref = LEAP_REFERENCE if (parts.month, parts.day) == (2, 29) else NO_YEAR_REFERENCE
    base = _safe_date(ref, parts.month, parts.day)
    try:
        new = base + timedelta(days=shift.days) if base else None
    except OverflowError:
        new = None
    if new is None:
        return _scramble(value, shift)
    m = dm.match
    numeric = [m.group(g) for g in (parts.month_group, parts.day_group) if g != "mn"]
    padded = dm.kind == "iso" or any(t.startswith("0") for t in numeric)
    edits = {parts.day_group: _num(m.group(parts.day_group), new.day, padded)}
    if parts.month_group == "mn":
        edits["mn"] = _month_name(m.group("mn"), new.month)
    else:
        edits[parts.month_group] = _num(m.group(parts.month_group), new.month, padded)
    if parts.year_group:
        edits[parts.year_group] = _year_text(m.group(parts.year_group), new.year)
    if m.groupdict().get("o"):
        edits["o"] = _ordinal(m.group("o"), new.day)
    if m.groupdict().get("h"):
        edits.update(_shift_time(dm, shift.hours))
    weekday = None
    if dm.weekday:
        # A year-less date has no calendar weekday: move the written one by ``days``.
        wd = new.weekday() if has_year else (WEEKDAY_NUMBERS[dm.weekday.lower()] + shift.days) % 7
        weekday = _weekday_name(dm.weekday, wd)
    return _splice(dm, edits, weekday)


# --- L2 -----------------------------------------------------------------------------


def _part_of_day(hour: int) -> str:
    if 5 <= hour <= 11:
        return "morning"
    if 12 <= hour <= 16:
        return "afternoon"
    if 17 <= hour <= 20:
        return "evening"
    return "night"


def generalize_date(value: str) -> str | None:
    """L2 output for any detected date/time format, or ``None`` if it cannot be parsed."""
    dm = match_date(value.strip())
    if dm is None:
        return None
    if dm.kind in TIME_KINDS:
        return _part_of_day(_hour24(dm))
    if dm.kind == "quarter":
        return str(_quarter(dm)[0])
    parts = _parts(dm)
    if parts is None or not 1 <= parts.month <= 12:
        return None
    month = MONTHS[parts.month - 1]
    return f"{month} {parts.year}" if parts.year is not None else month


__all__ = ["MAX_SHIFT_DAYS", "DateShift", "generalize_date", "shift_date"]
