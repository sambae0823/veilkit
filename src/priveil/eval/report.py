"""Privacy report writer (owner: eval).

``report.html`` is a single self-contained file (no external assets) with
summary tiles, per-type tables with bars, a canary table and a "What this does
NOT guarantee" box, and works in light and dark mode. Reports say "measured",
never "guaranteed", and never include original text unless examples were
explicitly requested.
"""

from __future__ import annotations

from pathlib import Path


def render_html(report: dict) -> str:
    """Return the self-contained HTML for ``report``."""
    raise NotImplementedError("implemented by the eval task")


def write_report(report: dict, out_dir: str | Path) -> tuple[Path, Path]:
    """Write ``report.json`` and ``report.html`` into ``out_dir``; return both paths."""
    raise NotImplementedError("implemented by the eval task")
