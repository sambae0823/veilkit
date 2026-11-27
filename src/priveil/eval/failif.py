"""``--fail-if "metric>value"`` parsing and checking (owner: eval)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

#: Supported comparison operators.
OPERATORS: tuple[str, ...] = (">=", "<=", "==", "!=", ">", "<")


def parse_fail_if(expr: str) -> tuple[str, str, float]:
    """Parse ``"metric>value"`` into ``(metric, op, value)``; raise ValueError if malformed."""
    raise NotImplementedError("implemented by the eval task")


def check_fail_if(summary: Mapping[str, float], exprs: Iterable[str]) -> list[str]:
    """Return a human-readable message for every violated expression (empty = pass).

    An unknown metric name is reported as a violation.
    """
    raise NotImplementedError("implemented by the eval task")
