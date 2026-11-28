"""Money amounts: one grammar for detection, L1 fakes and L2 ranges (owner: core).

An amount is a currency symbol (``$ € £ ¥ ₹ ₩ ₽ ₺ ₪ ₱ ₴`` and prefixed dollars
such as ``R$``, ``C$``, ``A$``, ``HK$``) or an ISO 4217 code (``USD``, ``JPY``,
``CHF``, ...) before and/or after a number, with an optional ``k``/``M``
suffix. Codes are upper case and only count next to a number, with or
without a space. The number may be US style (``1,234.56``), European style
(``1.234,56``), space-grouped (``1 234,56``), Swiss apostrophe-grouped
(``1’250.50`` or ``1'250.50``), Indian lakh-grouped (``1,25,000``) or plain
(``1234``, ``12.5``, ``12,50``). The whole amount is always one span, so no
part of it (such as the ``,56`` of ``€1.234,56``) is left behind.

A lone separator followed by exactly three digits is read by context:
``1,234`` groups thousands; ``1.234`` groups thousands for currencies that
group with dots or have no minor unit (``€1.234``, ``1.234 EUR``,
``R$ 1.234``, ``¥1.234``) and is a decimal point otherwise (``$1.234``).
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
    r"|\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?"  # Indian lakh grouped: 12,34,567.89
    r"|\d{1,3}(?:['’]\d{3})+(?:[.,]\d+)?"  # Swiss grouped: 1’234’567.89, 1'250.50
    r"|\d+(?:[.,]\d+)?)"  # plain: 1234, 12.5, 12,50
)

#: Currency symbol -> ISO code, so "$1,200" and "USD 1,200" are the same value.
CURRENCY_CODES = {
    "US$": "USD", "R$": "BRL", "C$": "CAD", "CA$": "CAD", "A$": "AUD", "AU$": "AUD",
    "NZ$": "NZD", "HK$": "HKD", "S$": "SGD", "MX$": "MXN",
    "$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY", "￥": "JPY", "₹": "INR",
    "₩": "KRW", "₽": "RUB", "₺": "TRY", "₪": "ILS", "₱": "PHP", "₴": "UAH",
}  # fmt: skip
#: ISO 4217 codes recognized next to a number.
ISO_CODES = (
    "USD", "EUR", "GBP", "JPY", "CNY", "RMB", "INR", "CHF", "CAD", "AUD", "NZD", "SEK",
    "NOK", "DKK", "ISK", "BRL", "KRW", "HKD", "SGD", "MXN", "ZAR", "PLN", "CZK", "HUF",
    "RON", "TRY", "RUB", "UAH", "ILS", "AED", "SAR", "THB", "IDR", "MYR", "TWD",
    "VND", "ARS", "CLP", "COP",
)  # fmt: skip
#: Codes that are also English words: not money in all-caps text ("PLEASE TRY 5 TIMES").
_WORD_CODES = frozenset({"TRY", "CAD", "COP", "SAR", "RON"})
_CAPS_WORD = re.compile(r"[A-Z]{2,}")
#: Currencies whose amounts group thousands with "." ("R$ 1.234") or that have
#: no minor unit ("¥1.234" is 1234 yen), so a lone "." + 3 digits groups.
_DOT_GROUPED = frozenset(
    {"EUR", "BRL", "TRY", "DKK", "ISK", "IDR", "VND", "ARS", "CLP", "COP",
     "JPY", "KRW", "HUF"}
)  # fmt: skip
# Longest first, so the regex prefers "R$" and "HK$" over "$".
_SYMBOLS = "|".join(re.escape(s) for s in sorted(CURRENCY_CODES, key=len, reverse=True))
_CODES = "|".join(ISO_CODES)
_CURRENCY = rf"(?:{_SYMBOLS}|(?:{_CODES})(?![A-Za-z]))"

#: The amount grammar. At least one of ``pre`` / ``post`` must be present
#: (checked by :func:`parse_money` and :func:`detect_money`).
MONEY_RE = re.compile(
    rf"(?:(?<![\w$€£¥￥₹₩₽₺₪₱₴])(?P<pre>{_CURRENCY})(?P<sp1>{_SP}?))?"
    rf"(?(pre)|(?<![\w.,]))(?P<num>{_NUMBER})(?!\d|[.,'’]\d)"
    rf"(?:(?P<sp2>{_SP}?)(?P<mult>[kKmM])(?![A-Za-z]))?"
    rf"(?:(?P<sp3>{_SP}?)(?P<post>{_CODES}|{_SYMBOLS})(?![A-Za-z]))?"
)
_MULTIPLIERS = {"k": Decimal(1000), "m": Decimal(1_000_000)}
_LAKH_RE = re.compile(r"\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?")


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
    def lakh(self) -> bool:
        """True for Indian grouping ("12,34,567": groups of two above the thousands)."""
        return self.thousands == "," and _LAKH_RE.fullmatch(self.number) is not None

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
            size = 3
            while len(int_part) > size:
                groups.insert(0, int_part[-size:])
                int_part = int_part[:-size]
                size = 2 if self.lakh else 3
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


def _separators(number: str, dot_grouped: bool) -> tuple[str, str]:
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
    if len(frac) == 3 and (sep == "," or dot_grouped):  # "1,234", "€1.234"
        return sep, ""
    return "", sep


def _shouting(m: re.Match[str]) -> bool:
    """True when a word next to the match is all caps, as in "PLEASE TRY 5 TIMES"."""
    before = m.string[: m.start()].rstrip(" ").rsplit(" ", 1)[-1]
    after = m.string[m.end() :].lstrip(" ").split(" ", 1)[0]
    return any(_CAPS_WORD.fullmatch(w) for w in (before, after))


def _amount(m: re.Match[str]) -> MoneyAmount | None:
    pre, post = m.group("pre") or "", m.group("post") or ""
    if not (pre or post):
        return None
    if pre[-1:].isalpha() and m.string[m.end() : m.end() + 1].isalpha():
        return None  # "CAD 3D model", "TRY 2x": a code is only money before a number
    if (pre or post) in _WORD_CODES and _shouting(m):
        return None
    number = m.group("num")
    codes = {CURRENCY_CODES.get(pre, pre), CURRENCY_CODES.get(post, post)}
    thousands, decimal = _separators(number, bool(codes & _DOT_GROUPED))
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


__all__ = ["CURRENCY_CODES", "ISO_CODES", "MONEY_RE", "MoneyAmount", "detect_money", "parse_money"]
