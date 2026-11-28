"""Outline validation and code-side placeholder repair (v0.3, no LLM).

The outline JSON is always re-validated here, because not every backend
enforces a schema. Repair is a safety net: if the validated outline lost an
input placeholder, one fact ``"Also mentions: [X], [Y]"`` is appended so the
rewrite call, which never sees the masked text, can still keep it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

from veilkit.l4.prompts import LENGTHS, OUTLINE_SCHEMA

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)
_FENCE_RE = re.compile(r"^```[A-Za-z]*[ \t]*\n?|\n?```$")

#: Prefix of the fact that repair appends.
REPAIR_PREFIX = "Also mentions: "


def clean_output(text: str) -> str:
    """Strip ``<think>`` blocks, a surrounding code fence and outer whitespace."""
    text = _THINK_RE.sub("", text or "").strip()
    return _FENCE_RE.sub("", text).strip()


def validate_outline(raw: str) -> dict[str, Any] | None:
    """Parse and validate an outline against :data:`OUTLINE_SCHEMA`.

    Returns a fresh dict ``{intent, facts, tone, length}``, or ``None`` when the
    text is not JSON or does not match the schema exactly: unknown or missing
    keys (``kind`` included), non-string fields, an empty or non-string
    ``facts`` list, or a ``length`` outside ``short|medium|long``.
    """
    try:
        data = json.loads(clean_output(raw))
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict) or set(data) != set(OUTLINE_SCHEMA["required"]):
        return None
    facts = data["facts"]
    if not isinstance(facts, list) or not facts:
        return None
    if not all(isinstance(f, str) and f.strip() for f in facts):
        return None
    if not all(isinstance(data[k], str) for k in ("intent", "tone", "length")):
        return None
    if data["length"] not in LENGTHS:
        return None
    return {
        "intent": data["intent"],
        "facts": list(facts),
        "tone": data["tone"],
        "length": data["length"],
    }


def missing_placeholders(outline: dict[str, Any], required: Sequence[str]) -> list[str]:
    """Required placeholders that appear nowhere in the outline's text, in order."""
    text = "\n".join([outline["intent"], *outline["facts"], outline["tone"]])
    return [p for p in dict.fromkeys(required) if p not in text]


def repair_outline(
    outline: dict[str, Any], required: Sequence[str]
) -> tuple[dict[str, Any], list[str]]:
    """Return ``(outline, repaired)``; ``repaired`` lists the placeholders appended.

    The input outline is not modified. When nothing is missing the same
    outline comes back with an empty list.
    """
    lost = missing_placeholders(outline, required)
    if not lost:
        return outline, []
    repaired = dict(outline)
    repaired["facts"] = [*outline["facts"], REPAIR_PREFIX + ", ".join(lost)]
    return repaired, lost
