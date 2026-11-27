"""Optional Presidio backend (owner: core).

Imported lazily; when ``presidio-analyzer`` is missing, :func:`detect_presidio`
must raise :class:`PresidioUnavailableError` with an install hint
(``pip install 'priveil[presidio]'``). Never downloads models at runtime.
"""

from __future__ import annotations

from priveil.types import Span

INSTALL_HINT = "Presidio is not installed. Install it with: pip install 'priveil[presidio]'"


class PresidioUnavailableError(RuntimeError):
    """Raised when ``--detector presidio`` is requested but the extra is missing."""


def detect_presidio(text: str) -> list[Span]:
    """Return spans from Presidio mapped onto :class:`EntityType` (``source="presidio"``)."""
    raise NotImplementedError("detect_presidio is implemented by the core task")
