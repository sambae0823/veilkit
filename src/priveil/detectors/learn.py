"""Corpus-learning pre-pass (owner: core).

Learns person names from email local parts and handles (``dana.kim@...``,
``@dana.kim`` -> "Dana", "Kim", "Dana Kim") and organizations from email
domains (``globex.example`` -> "Globex", skipping webmail providers). Learned
terms are kept in memory only and matched case-insensitively as whole words.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from priveil.types import Span


@dataclass
class LearnedTerms:
    """Terms learned from a corpus. Never persisted to disk."""

    names: set[str] = field(default_factory=set)
    orgs: set[str] = field(default_factory=set)

    def __bool__(self) -> bool:
        return bool(self.names or self.orgs)


def learn_from_corpus(texts: Iterable[str]) -> LearnedTerms:
    """Scan ``texts`` for emails/handles and return the learned names and orgs."""
    raise NotImplementedError("learn_from_corpus is implemented by the core task")


def detect_learned(text: str, learned: LearnedTerms) -> list[Span]:
    """Return PERSON/ORG spans for learned terms in ``text`` (``source="learned"``)."""
    raise NotImplementedError("detect_learned is implemented by the core task")
