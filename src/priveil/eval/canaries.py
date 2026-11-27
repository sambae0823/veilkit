"""Canary insertion and survival (owner: eval).

One canary kind per type: EMAIL, PHONE, SSN, CREDIT_CARD, IP_ADDRESS, API_KEY,
URL, PERSON_COMMON (in the detector dictionary), PERSON_RARE (curated, absent
from the dictionary) and CODENAME (unknown, absent from the gazetteer).
PERSON_RARE and CODENAME are reported as "expected limitations".
"""

from __future__ import annotations

import random
from dataclasses import dataclass

CANARY_KINDS: tuple[str, ...] = (
    "EMAIL",
    "PHONE",
    "SSN",
    "CREDIT_CARD",
    "IP_ADDRESS",
    "API_KEY",
    "URL",
    "PERSON_COMMON",
    "PERSON_RARE",
    "CODENAME",
)

EXPECTED_LIMITATIONS: frozenset[str] = frozenset({"PERSON_RARE", "CODENAME"})

NUMERIC_KINDS: frozenset[str] = frozenset({"PHONE", "SSN", "CREDIT_CARD"})


@dataclass(frozen=True)
class Canary:
    """A planted fake secret: ``value`` was inserted into record ``record_index``."""

    kind: str
    value: str
    record_index: int


def make_canary(kind: str, rng: random.Random) -> str:
    """Return a fresh fake secret of ``kind``."""
    raise NotImplementedError("implemented by the eval task")


def insert_canaries(
    records: list[dict],
    per_record: int = 1,
    *,
    field: str = "text",
    seed: int = 0,
) -> tuple[list[dict], list[Canary]]:
    """Return copies of ``records`` with canaries inserted, plus what was planted."""
    raise NotImplementedError("implemented by the eval task")


def canary_survived(canary: Canary, output: str) -> bool:
    """Exact case-insensitive match; numeric kinds also match digits-only."""
    raise NotImplementedError("implemented by the eval task")


def canary_partially_survived(canary: Canary, output: str) -> bool:
    """For name kinds: any token of >= 3 chars still appears as a whole word."""
    raise NotImplementedError("implemented by the eval task")
