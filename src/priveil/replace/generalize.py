"""L2 generalizations: dates -> "Month YYYY", money -> ranges, IDs masked (owner: core)."""

from __future__ import annotations

import math
import re

from priveil.detectors._words import MONTHS

_MONTH_INDEX: dict[str, int] = {}
for _i, _name in enumerate(MONTHS, start=1):
    _MONTH_INDEX[_name.lower()] = _i
    _MONTH_INDEX[_name[:3].lower()] = _i
_MONTH_INDEX["sept"] = 9

_ISO_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_US_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})")
_MDY_RE = re.compile(r"([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})")
_DMY_RE = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\.?,?\s+(\d{4})")


def _year(raw: str) -> int:
    y = int(raw)
    if len(raw) == 2:
        y += 2000 if y < 70 else 1900
    return y


def generalize_date(value: str) -> str | None:
    """Return "Month YYYY" for a detected date, or ``None`` if it cannot be parsed."""
    value = value.strip()
    month = year = None
    if m := _ISO_RE.fullmatch(value):
        year, month = int(m.group(1)), int(m.group(2))
    elif m := _US_RE.fullmatch(value):
        month, year = int(m.group(1)), _year(m.group(3))
    elif m := _MDY_RE.fullmatch(value):
        month, year = _MONTH_INDEX.get(m.group(1).lower()), int(m.group(3))
    elif m := _DMY_RE.fullmatch(value):
        month, year = _MONTH_INDEX.get(m.group(2).lower()), int(m.group(3))
    if not month or not 1 <= month <= 12 or year is None:
        return None
    return f"{MONTHS[month - 1]} {year}"


_MONEY_RE = re.compile(
    r"(?P<pre>[$€£]|USD|EUR|GBP)?\s?"
    r"(?P<num>\d{1,3}(?:,\d{3})+|\d+)(?P<frac>\.\d+)?"
    r"(?:\s?(?P<mult>[kKmM]))?"
    r"\s?(?P<post>USD|EUR|GBP|€|£)?"
)


def _short(n: float) -> str:
    for size, unit in ((10**9, "B"), (10**6, "M"), (10**3, "k")):
        if n >= size:
            return f"{n / size:g}{unit}"
    return f"{n:g}"


def money_range(value: str) -> str | None:
    """Return an order-of-magnitude range for an amount: "$12,500" -> "$10k–$100k"."""
    m = _MONEY_RE.fullmatch(value.strip())
    if not m or not (m.group("pre") or m.group("post")):
        return None
    amount = float(m.group("num").replace(",", "") + (m.group("frac") or ""))
    mult = (m.group("mult") or "").lower()
    amount *= {"k": 10**3, "m": 10**6}.get(mult, 1)
    if amount < 1:
        lo, hi = 0.0, 1.0
    else:
        lo = 10.0 ** math.floor(math.log10(amount))
        hi = lo * 10
    lo_s, hi_s = _short(lo), _short(hi)
    pre, post = m.group("pre"), m.group("post")
    if pre in ("$", "€", "£"):
        return f"{pre}{lo_s}–{pre}{hi_s}"
    if pre:
        return f"{pre} {lo_s}–{hi_s}"
    return f"{lo_s}–{hi_s} {post}"


def mask_digits(value: str, keep: int = 2) -> str:
    """Mask every digit except the last ``keep``: "48213377" -> "******77"."""
    total = sum(c.isdigit() for c in value)
    out, seen = [], 0
    for ch in value:
        if ch.isdigit():
            seen += 1
            out.append(ch if seen > total - keep else "*")
        else:
            out.append(ch)
    return "".join(out)
