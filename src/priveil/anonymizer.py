"""Public anonymization API (owner: core)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

from priveil.types import EntityType, Span

#: A gazetteer argument: a path to a gazetteer file, or pre-parsed pairs.
GazetteerArg = str | Path | Sequence[tuple[EntityType, str]] | None


class Anonymizer:
    """Anonymize a corpus consistently at one privacy level.

    Args:
        level: 1 (pseudonymize), 2 (generalize) or 3 (mask).
        salt: Key for deterministic fakes. ``None`` means a random per-instance
            salt that is never written to disk.
        gazetteer: Path to a gazetteer file or ``(type, term)`` pairs.
        detector: ``"regex"`` or ``"presidio"``.

    Typical use::

        anon = Anonymizer(level=1, salt="s")
        anon.fit(texts)            # optional corpus-learning pre-pass
        outputs = [anon.anonymize(t) for t in texts]
    """

    def __init__(
        self,
        level: int = 1,
        salt: str | None = None,
        gazetteer: GazetteerArg = None,
        detector: str = "regex",
    ) -> None:
        raise NotImplementedError("Anonymizer is implemented by the core task")

    def fit(self, texts: Iterable[str]) -> Anonymizer:
        """Learn names/orgs from ``texts`` (emails, handles); returns ``self``."""
        raise NotImplementedError

    def anonymize(self, text: str) -> str:
        """Return the anonymized ``text``."""
        raise NotImplementedError

    def anonymize_with_spans(self, text: str) -> tuple[str, list[Span]]:
        """Return the anonymized text and the spans detected in the *original* text."""
        raise NotImplementedError

    def mapping(self) -> dict[str, dict[str, str]]:
        """Return ``{type: {original: replacement}}`` accumulated so far."""
        raise NotImplementedError


def anonymize(
    text: str,
    level: int = 1,
    salt: str | None = None,
    gazetteer: GazetteerArg = None,
) -> str:
    """One-shot convenience wrapper: ``Anonymizer(...).fit([text]).anonymize(text)``."""
    raise NotImplementedError("anonymize is implemented by the core task")
