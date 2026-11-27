"""Fixed-seed labeled demo corpus (owner: demo).

About 300 synthetic support tickets, Slack messages and emails for the
fictional companies of "Acme". Every record is
``{"id", "kind", "text", "entities": [{"start", "end", "type"}]}``. No real
personal data: names come from :mod:`priveil.demo.names` and all structured
values come from reserved/test ranges.
"""

from __future__ import annotations

DEFAULT_SEED = 20251124


def generate_corpus(seed: int = DEFAULT_SEED, n: int = 300) -> list[dict]:
    """Return ``n`` labeled records, identical for the same ``seed``."""
    raise NotImplementedError("generate_corpus is implemented by the demo task")
