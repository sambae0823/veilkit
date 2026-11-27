"""Consistent original -> fake mapping (owner: core).

Deterministic given ``salt``: ``HMAC(salt, type|normalized value)`` seeds the
fake generator. The default salt is random per instance and never written to
disk. Person names map token by token so "Dana Kim", "Dana", "@dana.kim" and
"dana.kim@globex.example" all become the same fake person. Case style
(Title / UPPER / lower) is preserved. Different originals never share a fake,
and no fake equals its original.
"""

from __future__ import annotations

from priveil.types import EntityType


class Mapper:
    """Stateful, salted mapper shared across a corpus."""

    def __init__(self, salt: str | None = None) -> None:
        raise NotImplementedError("Mapper is implemented by the core task")

    def fake(self, entity_type: EntityType, original: str) -> str:
        """Return the consistent fake for ``original`` of ``entity_type``."""
        raise NotImplementedError

    def placeholder(self, entity_type: EntityType, original: str) -> str:
        """Return the consistently numbered L3 placeholder, e.g. ``[PERSON_3]``."""
        raise NotImplementedError

    def mapping(self) -> dict[str, dict[str, str]]:
        """Return ``{type: {original: fake}}`` for everything mapped so far.

        This is a re-identification key; callers must warn before writing it.
        """
        raise NotImplementedError
