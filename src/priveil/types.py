"""Shared data model: entity types and detected spans.

Every other module codes against these definitions, so changes here are
contract changes (see ``docs/INTERFACES.md``).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class EntityType(str, Enum):
    """The closed set of entity types priveil detects and replaces."""

    PERSON = "PERSON"
    ORG = "ORG"
    EMAIL = "EMAIL"
    PHONE = "PHONE"
    SSN = "SSN"
    CREDIT_CARD = "CREDIT_CARD"
    IP_ADDRESS = "IP_ADDRESS"
    URL = "URL"
    API_KEY = "API_KEY"
    HANDLE = "HANDLE"
    CUSTOM = "CUSTOM"
    DATE = "DATE"
    MONEY = "MONEY"
    NUMBER_ID = "NUMBER_ID"

    def __str__(self) -> str:
        return self.value


#: Overlap tie-breaking order, highest priority first. When two candidate
#: spans have the same length, the one whose type appears earlier wins.
#: Specific, high-risk structured types come before broad ones so that e.g.
#: an email is never split into a handle, and a card number beats a NUMBER_ID.
TYPE_PRIORITY: tuple[EntityType, ...] = (
    EntityType.API_KEY,
    EntityType.EMAIL,
    EntityType.URL,
    EntityType.CREDIT_CARD,
    EntityType.SSN,
    EntityType.IP_ADDRESS,
    EntityType.PHONE,
    EntityType.HANDLE,
    EntityType.CUSTOM,
    EntityType.PERSON,
    EntityType.ORG,
    EntityType.DATE,
    EntityType.MONEY,
    EntityType.NUMBER_ID,
)

#: Types whose values have a fixed machine format (as opposed to names,
#: organizations, custom terms, dates and amounts).
STRUCTURED_TYPES: frozenset[EntityType] = frozenset(
    {
        EntityType.EMAIL,
        EntityType.PHONE,
        EntityType.SSN,
        EntityType.CREDIT_CARD,
        EntityType.IP_ADDRESS,
        EntityType.URL,
        EntityType.API_KEY,
        EntityType.HANDLE,
        EntityType.NUMBER_ID,
    }
)


def type_rank(entity_type: EntityType) -> int:
    """Return the index of ``entity_type`` in :data:`TYPE_PRIORITY` (lower wins)."""
    return TYPE_PRIORITY.index(entity_type)


@dataclass(frozen=True)
class Span:
    """A detected entity: ``text == source_text[start:end]``.

    ``source`` names the detector that produced the span (``"regex"``,
    ``"names"``, ``"learned"``, ``"gazetteer"``, ``"presidio"``); ``score`` is
    the detector's confidence in ``[0, 1]``.
    """

    start: int
    end: int
    type: EntityType
    text: str
    source: str = "regex"
    score: float = 1.0

    def __post_init__(self) -> None:
        if self.start < 0 or self.end < self.start:
            raise ValueError(f"invalid span offsets: start={self.start}, end={self.end}")
        if len(self.text) != self.end - self.start:
            raise ValueError(
                f"span text length {len(self.text)} does not match offsets "
                f"{self.start}..{self.end}"
            )
        if not isinstance(self.type, EntityType):
            object.__setattr__(self, "type", EntityType(self.type))

    def __len__(self) -> int:
        return self.end - self.start

    def overlaps(self, other: Span) -> bool:
        """True when the two half-open ranges share at least one character."""
        return self.start < other.end and other.start < self.end
