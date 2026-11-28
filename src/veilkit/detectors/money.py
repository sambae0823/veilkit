"""Money amounts: one grammar for detection, L1 fakes and L2 ranges (owner: core).

An amount is a currency symbol or code before and/or after a number, with an
optional ``k``/``M`` suffix. The number may be US style (``1,234.56``),
European style (``1.234,56``), space-grouped (``1 234,56``) or plain
(``1234``, ``12.5``, ``12,50``). The whole amount is always one span, so no
part of it (such as the ``,56`` of ``€1.234,56``) is left behind.

A lone separator followed by exactly three digits is read by context:
``1,234`` groups thousands; ``1.234`` groups thousands for euros
(``€1.234``, ``1.234 EUR``) and is a decimal point otherwise (``$1.234``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from veilkit.types import EntityType, Span

_SP = "[   ]"
_NUMBER = (
    r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?"  # US grouped: 1,234,567.89
    r"|\d{1,3}(?:\.\d{3})+(?:,\d+)?"  # European grouped: 1.234.567,89
    rf"|\d{{1,3}}(?:{_SP}\d{{3}})+(?:[.,]\d+)?"  # space grouped: 1 234 567,89
    r"|\d+(?:[.,]\d+)?)"  # plain: 1234, 12.5, 12,50
)
_CODES = "USD|EUR|GBP"

#: The amount grammar. At least one of ``pre`` / ``post`` must be present
#: (checked by :func:`parse_money` and :func:`detect_money`).
MONEY_RE = re.compile(
    rf"(?:(?<![\w$€£])(?P<pre>[$€£]|(?:{_CODES})(?![A-Za-z]))(?P<sp1>{_SP}?))?"
    rf"(?(pre)|(?<![\w.,]))(?P<num>{_NUMBER})(?!\d|[.,]\d)"
    rf"(?:(?P<sp2>{_SP}?)(?P<mult>[kKmM])(?![A-Za-z]))?"
    rf"(?:(?P<sp3>{_SP}?)(?P<post>{_CODES}|[$€£])(?![A-Za-z]))?"
)

#: Currency symbol -> ISO code, so "$1,200" and "USD 1,200" are the same value.
CURRENCY_CODES = {"$": "USD", "€": "EUR", "£": "GBP"}
_MULTIPLIERS = {"k": Decimal(1000), "m": Decimal(1_000_000)}


@dataclass(frozen=True)
class MoneyAmount:
    """A parsed amount; every field is verbatim text from the original.

    ``number`` is the digits and separators as written, ``thousands`` and
    ``decimal`` are the separators it uses (``""`` when absent) and
    ``decimals`` is its decimal precision. ``mult`` is the ``k``/``M``
    suffix as written and ``sp1``/``sp2``/``sp3`` the spacing before the
    number, before ``mult`` and before ``post``.
    """

    pre: str
    sp1: str
    number: str
    thousands: str
    decimal: str
    decimals: int
    sp2: str
    mult: str
    sp3: str
    post: str

    @property
    def currency(self) -> str:
        """ISO code of the currency ("USD" for ``$``)."""
        sym = self.pre or self.post
        return CURRENCY_CODES.get(sym, sym)

    @property
    def shown(self) -> Decimal:
        """The number as written, without the ``k``/``M`` multiplier."""
        digits = self.number
        if self.thousands:
            digits = digits.replace(self.thousands, "")
        if self.decimal:
            digits = digits.replace(self.decimal, ".")
        return Decimal(digits)

    @property
    def value(self) -> Decimal:
        """The full amount in currency units ("$1.5M" -> 1500000)."""
        return self.shown * _MULTIPLIERS.get(self.mult.lower(), Decimal(1))

    @property
    def key(self) -> str:
        """Normalized value, e.g. ``"USD|1200"`` for "$1,200", "USD 1200" or "$1.2k"."""
        return f"{self.currency}|{money_key_number(self.value)}"

    def render(self, shown: Decimal) -> str:
        """Render ``shown`` (multiplier excluded) in this amount's exact format."""
        q = shown.quantize(Decimal(1).scaleb(-self.decimals))
        sign, digits_t, _exp = q.as_tuple()
        digits = "".join(map(str, digits_t)).rjust(self.decimals + 1, "0")
        int_part = digits[: len(digits) - self.decimals] if self.decimals else digits
        int_part = int_part.lstrip("0") or "0"
        frac = digits[len(digits) - self.decimals :] if self.decimals else ""
        if self.thousands:
            groups = []
            while len(int_part) > 3:
                groups.insert(0, int_part[-3:])
                int_part = int_part[:-3]
            int_part = self.thousands.join([int_part, *groups])
        number = int_part + (self.decimal + frac if self.decimals else "")
        return (
            f"{'-' if sign else ''}{self.pre}{self.sp1}{number}"
            f"{self.sp2}{self.mult}{self.sp3}{self.post}"
        )


def money_key_number(value: Decimal) -> str:
    """Canonical text for an amount: no exponent, no trailing zeros ("1200", "12.5")."""
    text = format(value.normalize(), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _separators(number: str, euro: bool) -> tuple[str, str]:
    """Return ``(thousands, decimal)`` separators used in ``number``."""
    seps = [c for c in number if not c.isdigit()]
    if not seps:
        return "", ""
    kinds = set(seps)
    if len(kinds) == 2:  # "1,234.56", "1.234,56", "1 234,56"
        return seps[0], seps[-1]
    sep = seps[0]
    if len(seps) > 1 or sep not in ".,":  # "1,234,567", "1 234"
        return sep, ""
    frac = number.rsplit(sep, 1)[1]
    if len(frac) == 3 and (sep == "," or euro):  # "1,234", "€1.234"
        return sep, ""
    return "", sep


def _amount(m: re.Match[str]) -> MoneyAmount | None:
    pre, post = m.group("pre") or "", m.group("post") or ""
    if not (pre or post):
        return None
    number = m.group("num")
    euro = "EUR" in (CURRENCY_CODES.get(pre, pre), CURRENCY_CODES.get(post, post))
    thousands, decimal = _separators(number, euro)
    return MoneyAmount(
        pre=pre,
        sp1=m.group("sp1") or "",
        number=number,
        thousands=thousands,
        decimal=decimal,
        decimals=len(number.rsplit(decimal, 1)[1]) if decimal else 0,
        sp2=m.group("sp2") or "",
        mult=m.group("mult") or "",
        sp3=m.group("sp3") or "",
        post=post,
    )


def parse_money(text: str) -> MoneyAmount | None:
    """Parse a whole amount ("€1.234,56"), or ``None`` if ``text`` is not one."""
    m = MONEY_RE.fullmatch(text.strip())
    return _amount(m) if m else None


def detect_money(text: str) -> list[Span]:
    """MONEY spans in ``text``, each covering a whole amount (``source="regex"``)."""
    spans = []
    for m in MONEY_RE.finditer(text):
        if _amount(m) is not None:
            spans.append(Span(m.start(), m.end(), EntityType.MONEY, m.group(0), source="regex"))
    return spans


__all__ = ["CURRENCY_CODES", "MONEY_RE", "MoneyAmount", "detect_money", "parse_money"]
