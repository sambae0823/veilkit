"""Luhn checksum (owner: core)."""

from __future__ import annotations


def luhn_valid(digits: str) -> bool:
    """Return True when ``digits`` (digits only, no separators) passes the Luhn check.

    Non-digit input or an empty string returns False.
    """
    if not digits or not digits.isascii() or not digits.isdigit():
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = ord(ch) - 48
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def luhn_check_digit(partial: str) -> str:
    """Return the digit that makes ``partial + digit`` Luhn-valid."""
    for d in "0123456789":
        if luhn_valid(partial + d):
            return d
    raise ValueError(f"not a digit string: {partial!r}")  # pragma: no cover
