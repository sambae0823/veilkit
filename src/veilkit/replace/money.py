"""L1 money fakes: consistent, jittered, same format (owner: core).

The same normalized value (currency and amount, see
:attr:`veilkit.detectors.money.MoneyAmount.key`) gets the same jitter factor,
drawn from ``HMAC(salt, MONEY|key)`` in ``[0.85, 0.98] ∪ [1.02, 1.15]`` (about
±15%, never close to 1). The fake keeps the currency symbol or code and its
position, the thousands and decimal separators, the spacing, the decimal
precision and the ``k``/``M`` suffix: ``€1.234,56`` -> ``€1.097,30``.

A fake never equals its original. When rounding to the original precision
collapses the jitter (``$5`` * 1.04 -> ``$5``), the fake moves one unit of the
last digit away. A fake also never equals another observed original amount,
never contains one as a whole word, and never repeats the fake of a
different value.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from decimal import Decimal

from veilkit.detectors.money import MoneyAmount, parse_money

#: Jitter bounds: the factor lies in [1 - JITTER, 1 - MIN_JITTER] or
#: [1 + MIN_JITTER, 1 + JITTER].
JITTER = Decimal("0.15")
MIN_JITTER = Decimal("0.02")
#: Random factors tried before walking unit by unit away from the first fake.
_RANDOM_ATTEMPTS = 32
_MAX_STEPS = 100_000
_SCALE = 2**64


def jitter_factor(salt: bytes, key: str, attempt: int = 0) -> Decimal:
    """Deterministic factor for a normalized amount ``key`` (e.g. ``"USD|1200"``)."""
    msg = f"MONEY|{key}" if attempt == 0 else f"MONEY|{key}|{attempt}"
    digest = hmac.new(salt, msg.encode("utf-8"), hashlib.sha256).digest()
    u = Decimal(int.from_bytes(digest[:8], "big")) / _SCALE  # [0, 1)
    width = JITTER - MIN_JITTER
    offset = MIN_JITTER + 2 * width * u  # [MIN_JITTER, 2 * JITTER - MIN_JITTER)
    if offset < JITTER:
        return 1 - offset  # down: (0.85, 0.98]
    return 1 + MIN_JITTER + (offset - JITTER)  # up: [1.02, 1.15)


def _whole_word(haystack: str, needle: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack) is not None


class MoneyFaker:
    """Salted, stateful money faker shared across a corpus (used by ``Mapper``)."""

    def __init__(self, salt: bytes) -> None:
        self._salt = salt
        self._cache: dict[str, str] = {}
        #: normalized fake value -> the normalized original value that owns it
        self._owner: dict[str, str] = {}
        #: normalized values and texts of every original amount seen
        self._seen_keys: set[str] = set()
        self._seen_texts: set[str] = set()

    def observe(self, original: str) -> None:
        """Register an original amount so no fake equals or contains it."""
        amount = parse_money(original)
        if amount is not None:
            self._seen_keys.add(amount.key)
            self._seen_texts.add(original.strip())

    def _ok(self, amount: MoneyAmount, shown: Decimal) -> str | None:
        """The rendered fake for ``shown`` if it is acceptable, else ``None``."""
        if shown <= 0:
            return None
        text = amount.render(shown)
        fake = parse_money(text)
        if fake is None or fake.value == amount.value:
            return None
        key = fake.key
        if key in self._seen_keys or self._owner.get(key, amount.key) != amount.key:
            return None
        if any(seen in text and _whole_word(text, seen) for seen in self._seen_texts):
            return None
        return text

    def fake(self, original: str) -> str | None:
        """The consistent fake for ``original``, or ``None`` if it is not an amount."""
        norm = original.strip()
        if norm in self._cache:
            return self._cache[norm]
        amount = parse_money(norm)
        if amount is None:
            return None
        self.observe(norm)
        unit = Decimal(1).scaleb(-amount.decimals)
        shown = amount.shown
        text = None
        first = None
        for attempt in range(_RANDOM_ATTEMPTS):
            factor = jitter_factor(self._salt, amount.key, attempt)
            target = (shown * factor).quantize(unit)
            if target == shown:  # rounding collapsed the jitter: one unit away
                target = shown + (unit if factor > 1 else -unit)
            first = target if first is None else first
            text = self._ok(amount, target)
            if text is not None:
                break
        else:
            # Walk outward from the first fake, one unit at a time.
            for step in range(1, _MAX_STEPS):
                delta = unit * ((step + 1) // 2) * (1 if step % 2 else -1)
                text = self._ok(amount, first + delta)
                if text is not None:
                    break
            else:  # pragma: no cover - needs ~100k amounts packed around one value
                text = amount.render(shown + unit * _MAX_STEPS)
        fake = parse_money(text)
        if fake is not None:
            self._owner.setdefault(fake.key, amount.key)
        self._cache[norm] = text
        return text


__all__ = ["JITTER", "MIN_JITTER", "MoneyFaker", "jitter_factor"]
