"""``--fail-if "metric>value"`` parsing and checking (owner: eval).

An expression is ``<metric><op><number>``, e.g. ``leak_rate_EMAIL>0`` or
``consistency < 1``. Whitespace around the parts is ignored. Metric names are
the keys of ``report["summary"]`` (see :mod:`priveil.eval.runner`). The check
*fails* when the comparison holds.
"""

from __future__ import annotations

import math
import operator
import re
from collections.abc import Callable, Iterable, Mapping

#: Supported comparison operators.
OPERATORS: tuple[str, ...] = (">=", "<=", "==", "!=", ">", "<")

_COMPARE: dict[str, Callable[[float, float], bool]] = {
    ">=": operator.ge,
    "<=": operator.le,
    "==": operator.eq,
    "!=": operator.ne,
    ">": operator.gt,
    "<": operator.lt,
}

_EXPR = re.compile(r"^\s*([A-Za-z_][\w.\-]*)\s*(>=|<=|==|!=|>|<)\s*(\S+)\s*$")


def parse_fail_if(expr: str) -> tuple[str, str, float]:
    """Parse ``"metric>value"`` into ``(metric, op, value)``; raise ValueError if malformed."""
    match = _EXPR.match(expr or "")
    if not match:
        raise ValueError(
            f"invalid --fail-if expression {expr!r}: expected METRIC OP NUMBER "
            f"with OP one of {' '.join(OPERATORS)} (e.g. 'leak_rate_EMAIL>0')"
        )
    metric, op, raw = match.groups()
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(
            f"invalid --fail-if expression {expr!r}: {raw!r} is not a number"
        ) from None
    if math.isnan(value):
        raise ValueError(f"invalid --fail-if expression {expr!r}: NaN is not comparable")
    return metric, op, value


def _fmt(value: float) -> str:
    return f"{value:.6g}"


def check_fail_if(summary: Mapping[str, float], exprs: Iterable[str]) -> list[str]:
    """Return a human-readable message for every violated expression (empty = pass).

    An unknown metric name is reported as a violation.
    """
    violations = []
    for expr in exprs:
        metric, op, threshold = parse_fail_if(expr)
        if metric not in summary:
            known = ", ".join(sorted(summary)[:12])
            more = ", ..." if len(summary) > 12 else ""
            violations.append(
                f"{expr}: unknown metric {metric!r} (not in report summary; known: {known}{more})"
            )
            continue
        actual = float(summary[metric])
        if _COMPARE[op](actual, threshold):
            violations.append(f"{expr}: {metric} = {_fmt(actual)} ({op} {_fmt(threshold)})")
    return violations
