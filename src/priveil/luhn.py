"""Luhn checksum (owner: core)."""

from __future__ import annotations


def luhn_valid(digits: str) -> bool:
    """Return True when ``digits`` (digits only, no separators) passes the Luhn check.

    Non-digit input or an empty string returns False.
    """
    raise NotImplementedError("luhn_valid is implemented by the core task")
