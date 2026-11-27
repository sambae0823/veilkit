"""Labeled and utility metrics (owner: eval).

Gold labels are ``record["entities"] = [{"start", "end", "type"}]``.
"""

from __future__ import annotations

from collections.abc import Sequence

from priveil.types import Span


def detection_metrics(
    gold: Sequence[dict], predicted: Sequence[Span]
) -> dict:
    """Per-type recall and false-positive (over-redaction) span counts for one record."""
    raise NotImplementedError("implemented by the eval task")


def leaked_values(text: str, gold: Sequence[dict], output: str) -> list[dict]:
    """Gold entities whose original value still appears verbatim in ``output``."""
    raise NotImplementedError("implemented by the eval task")


def text_retention(original: str, output: str) -> float:
    """Token-level ``difflib.SequenceMatcher`` ratio between original and output."""
    raise NotImplementedError("implemented by the eval task")


def length_ratio(original: str, output: str) -> float:
    """``len(output) / len(original)`` (1.0 for two empty strings)."""
    raise NotImplementedError("implemented by the eval task")


def consistency(mapping_observations: Sequence[tuple[str, str, str]]) -> float:
    """Share of ``(type, original)`` values that always map to the same replacement.

    Each observation is ``(type, original, replacement)``.
    """
    raise NotImplementedError("implemented by the eval task")
