"""Labeled and utility metrics (owner: eval).

Gold labels are ``record["entities"] = [{"start", "end", "type"}]``.

* **Detection recall**: a gold entity counts as detected when any predicted
  span overlaps it (whatever the predicted type: it was transformed).
* **False-positive spans** (over-redaction): predicted spans that overlap no
  gold entity.
* **Leaks**: gold original values still present verbatim (case-sensitive,
  whole-word) in the output.
* **Text retention**: token-level :class:`difflib.SequenceMatcher` ratio.
* **Consistency**: share of ``(type, original)`` values (case-folded) that
  always map to the same replacement.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from difflib import SequenceMatcher

from priveil.types import Span

_TOKEN = re.compile(r"\w+|[^\w\s]")


def _gold_type(entity: dict) -> str:
    return str(entity["type"]).upper()


def _overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def detection_metrics(gold: Sequence[dict], predicted: Sequence[Span]) -> dict:
    """Per-type recall and false-positive (over-redaction) span counts for one record.

    Returns ``{"gold": {type: n}, "detected": {type: n}, "recall": {type: r},
    "predicted": n, "false_positives": {type: n}, "false_positive_spans": n}``.
    Types in ``detected``/``recall`` are gold types; ``false_positives`` is keyed
    by predicted type.
    """
    gold_counts: Counter[str] = Counter()
    detected: Counter[str] = Counter()
    for entity in gold:
        etype = _gold_type(entity)
        gold_counts[etype] += 1
        start, end = int(entity["start"]), int(entity["end"])
        if any(_overlaps(start, end, s.start, s.end) for s in predicted):
            detected[etype] += 1

    false_positives: Counter[str] = Counter()
    for span in predicted:
        if not any(
            _overlaps(span.start, span.end, int(e["start"]), int(e["end"])) for e in gold
        ):
            false_positives[str(span.type)] += 1

    return {
        "gold": dict(gold_counts),
        "detected": {t: detected.get(t, 0) for t in gold_counts},
        "recall": {t: detected.get(t, 0) / n for t, n in gold_counts.items()},
        "predicted": len(predicted),
        "false_positives": dict(false_positives),
        "false_positive_spans": sum(false_positives.values()),
    }


def _contains_word(haystack: str, needle: str) -> bool:
    """``needle`` occurs in ``haystack`` not flanked by word characters."""
    if not needle:
        return False
    return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack) is not None


def leaked_values(text: str, gold: Sequence[dict], output: str) -> list[dict]:
    """Gold entities whose original value still appears verbatim in ``output``.

    Each result is ``{"start", "end", "type"}`` (offsets into ``text``); the
    original value itself is deliberately not returned.
    """
    leaks = []
    for entity in gold:
        start, end = int(entity["start"]), int(entity["end"])
        value = text[start:end]
        if value.strip() and _contains_word(output, value):
            leaks.append({"start": start, "end": end, "type": _gold_type(entity)})
    return leaks


def text_retention(original: str, output: str) -> float:
    """Token-level ``difflib.SequenceMatcher`` ratio between original and output."""
    a = _TOKEN.findall(original)
    b = _TOKEN.findall(output)
    if not a and not b:
        return 1.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def length_ratio(original: str, output: str) -> float:
    """``len(output) / len(original)`` (1.0 for two empty strings)."""
    if not original:
        return 1.0 if not output else float(len(output))
    return len(output) / len(original)


def consistency(mapping_observations: Sequence[tuple[str, str, str]]) -> float:
    """Share of ``(type, original)`` values that always map to the same replacement.

    Each observation is ``(type, original, replacement)``. Originals and
    replacements are compared case-folded, because case style is preserved on
    purpose ("DANA" -> "MAYA", "Dana" -> "Maya"). No observations -> 1.0.
    """
    seen: dict[tuple[str, str], set[str]] = defaultdict(set)
    for etype, original, replacement in mapping_observations:
        seen[(str(etype), original.casefold())].add(replacement.casefold())
    if not seen:
        return 1.0
    return sum(1 for reps in seen.values() if len(reps) == 1) / len(seen)


def align_replacements(
    original: str,
    spans: Sequence[Span],
    output: str,
    hints: dict[str, dict[str, str]] | None = None,
) -> list[tuple[str, str, str]] | None:
    """Recover ``(type, original, replacement)`` for every span from ``output``.

    Text outside the (non-overlapping) spans is copied verbatim by every level,
    so the output is ``gap0 r0 gap1 r1 ... gapN``. ``hints`` (the anonymizer's
    ``{type: {original: replacement}}`` mapping) disambiguate when a gap also
    occurs inside a replacement; the hint is only used when the output really
    has it at that position. Returns ``None`` when the output cannot be aligned.
    """
    ordered = sorted(spans, key=lambda s: s.start)
    gaps = []
    cursor = 0
    for span in ordered:
        if span.start < cursor:
            return None  # overlapping spans: alignment undefined
        gaps.append(original[cursor : span.start])
        cursor = span.end
    gaps.append(original[cursor:])
    if not ordered:
        return [] if output == original else None

    if not output.startswith(gaps[0]) or not output.endswith(gaps[-1]):
        return None
    limit = len(output) - len(gaps[-1])
    pos = len(gaps[0])
    observations = []
    for i, span in enumerate(ordered):
        nxt = gaps[i + 1]
        last = i == len(ordered) - 1
        end = None
        hint = (hints or {}).get(str(span.type), {}).get(span.text)
        if hint is not None:
            cand = pos + len(hint)
            if (
                output[pos:cand].casefold() == hint.casefold()
                and cand <= limit
                and (output.startswith(nxt, cand) if not last else cand == limit)
            ):
                end = cand
        if end is None:
            if last:
                end = limit
            elif nxt:
                found = output.find(nxt, pos, limit + len(gaps[-1]))
                if found < 0:
                    return None
                end = found
            else:
                return None  # adjacent spans without a hint: ambiguous
        if end < pos or end > limit:
            return None
        observations.append((str(span.type), span.text, output[pos:end]))
        pos = end + len(nxt)
    if pos != len(output):
        return None
    return observations
