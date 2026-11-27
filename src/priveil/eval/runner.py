"""Evaluation orchestration (owner: eval)."""

from __future__ import annotations

from pathlib import Path


def run_eval(
    records: list[dict],
    level: int,
    *,
    field: str = "text",
    canaries_per_record: int = 1,
    salt: str | None = None,
    gazetteer: str | Path | None = None,
    detector: str = "regex",
    show_examples: bool = False,
    seed: int = 0,
) -> dict:
    """Anonymize ``records`` (with canaries) at ``level`` and measure the result.

    Returns the report dict. ``report["summary"]`` is a flat
    ``{metric_name: number}`` mapping; its keys are the metric names accepted
    by ``--fail-if``. Original text appears in the report only when
    ``show_examples`` is true.
    """
    raise NotImplementedError("run_eval is implemented by the eval task")
