"""Privacy levels L1-L3 (owner: core).

* L1 pseudonymize: direct identifiers -> consistent fakes; dates and amounts kept.
* L2 generalize: L1 + dates -> "Month YYYY", money -> ranges ("$10k–$100k"),
  long numeric IDs masked.
* L3 mask: every detected entity -> typed numbered placeholder (``[EMAIL_1]``).
"""

from __future__ import annotations

from collections.abc import Sequence

from priveil.replace.mapping import Mapper
from priveil.types import Span

LEVELS: dict[int, str] = {1: "pseudonymize", 2: "generalize", 3: "mask"}


def apply_level(text: str, spans: Sequence[Span], level: int, mapper: Mapper) -> str:
    """Return ``text`` with non-overlapping ``spans`` transformed per ``level``."""
    raise NotImplementedError("apply_level is implemented by the core task")
