"""L4 guards: plain code, no AI (docs/ACCEPTANCE.md, v0.3 item 3).

Calibrated in M0. Words are compared case-insensitively after stripping
punctuation. Each failing check adds one reason from
:data:`veilkit.l4.types.FALLBACK_REASONS`: ``integrity``, ``copy``, ``shape``,
``refusal`` or ``json_output``. The 8-gram share is computed and reported
only; it is never a guard.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass

from veilkit.anonymizer import PLACEHOLDER_RE
from veilkit.l4.types import DEFAULT_COPY_N
from veilkit.types import EntityType

#: Any bracketed token, e.g. ``[PERSON_1]``, ``[Your Name]``, ``[COLLEAGUE_2]``.
BRACKET_RE = re.compile(r"\[[^\[\]\n]*\]")
#: A placeholder-shaped token or a word (letters/digits, inner apostrophes).
_TOKEN_RE = re.compile(PLACEHOLDER_RE.pattern + r"|[^\W_]+(?:['’][^\W_]+)*")
#: A whole word shaped like a mangled placeholder: ``URL7``, ``PERSON_3``.
_NEAR_MISS_RE = re.compile(r"(?<![\w\[])([A-Z]+(?:_[A-Z]+)*?)_?(\d+)(?![\w\]])")
_TYPE_NAMES = frozenset(t.value for t in EntityType)

#: Refusal and "As an AI…" text. Kept narrow on purpose: support messages say
#: "I can't log in" or "sorry for the delay", which are not refusals.
REFUSAL_RE = re.compile(
    r"\bas an ai\b"
    r"|\bas an? (?:large )?language model\b"
    r"|\bi(?:'m|’m| am) (?:sorry|afraid),? but i (?:can(?:not|'t|’t)|can not|won(?:'t|’t)"
    r"|will not|am unable|(?:'m|’m) unable|am not able)"
    r"|\bi (?:can(?:not|'t|’t)|can not|won(?:'t|’t)|will not|am unable to|(?:'m|’m) unable to"
    r"|am not able to) (?:help|assist|comply|fulfil|fulfill|complete|process|rewrite|do)"
    r"(?: you)?(?: with)? (?:that|this|the request|your request|the task|this task)\b",
    re.IGNORECASE,
)

#: Output length must stay within this multiple of the masked input's length.
LENGTH_RANGE = (0.3, 3.0)


def placeholders(text: str) -> list[str]:
    """Placeholder tokens in ``text``, in order of first appearance, without repeats."""
    return list(dict.fromkeys(m.group(0) for m in PLACEHOLDER_RE.finditer(text)))


def tokens(text: str) -> list[str]:
    """Words, lower-cased with punctuation stripped; placeholders kept verbatim."""
    found = (m.group(0) for m in _TOKEN_RE.finditer(text))
    return [t if t.startswith("[") else t.casefold() for t in found]


def _run_tokens(text: str, side: str) -> list[str]:
    # Each placeholder becomes a unique sentinel, so placeholders break runs
    # and never count as matching words.
    return [f"\x00{side}{i}" if t.startswith("[") else t for i, t in enumerate(tokens(text))]


def longest_common_run(a: Sequence[str], b: Sequence[str]) -> int:
    """Length of the longest run of consecutive equal tokens shared by ``a`` and ``b``."""
    best = 0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0] * (len(b) + 1)
        for j, y in enumerate(b, 1):
            if x == y:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def longest_copy(masked: str, rewrite: str) -> int:
    """Longest run of non-placeholder words the rewrite shares with the masked input."""
    return longest_common_run(_run_tokens(masked, "a"), _run_tokens(rewrite, "b"))


def ngram_share(a: Sequence[str], b: Sequence[str], n: int = 8) -> float | None:
    """Share of ``a``'s distinct ``n``-grams found in ``b`` (``None`` if ``a`` is too short)."""
    grams_a = {tuple(a[i : i + n]) for i in range(len(a) - n + 1)}
    if not grams_a:
        return None
    grams_b = {tuple(b[i : i + n]) for i in range(len(b) - n + 1)}
    return len(grams_a & grams_b) / len(grams_a)


def share8(masked: str, rewrite: str) -> float | None:
    """8-gram share between the masked input and the rewrite (reported, never a guard)."""
    return ngram_share(_run_tokens(masked, "a"), _run_tokens(rewrite, "b"), 8)


def near_misses(text: str) -> list[str]:
    """Whole words outside brackets that look like mangled placeholders.

    A word matching ``[A-Z]+_?\\d+`` (the letter part may contain ``_``, as in
    ``IP_ADDRESS``) whose letter part is a veilkit entity type name, such as
    ``URL7`` or a bare ``PERSON_3``.
    """
    outside = BRACKET_RE.sub(" ", text)
    return list(
        dict.fromkeys(
            m.group(0) for m in _NEAR_MISS_RE.finditer(outside) if m.group(1) in _TYPE_NAMES
        )
    )


def looks_like_json(text: str) -> bool:
    """True when ``text`` is (or starts like) a JSON object, or parses as JSON array/object."""
    stripped = text.strip()
    if stripped.startswith("{"):
        return True
    try:
        return isinstance(json.loads(stripped), (dict, list))
    except (json.JSONDecodeError, ValueError):
        return False


@dataclass(frozen=True)
class GuardReport:
    """Outcome of :func:`check_rewrite` for one rewrite.

    ``reasons`` is empty when every guard passed. ``share8`` is reported only.
    """

    reasons: tuple[str, ...]
    integrity_ok: bool
    missing: tuple[str, ...]
    unexpected: tuple[str, ...]
    near_misses: tuple[str, ...]
    longest_copy: int
    share8: float | None
    length_ratio: float | None

    @property
    def passed(self) -> bool:
        return not self.reasons


def check_integrity(
    masked: str, rewrite: str, required: Sequence[str] | None = None
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Return ``(missing, unexpected, near_misses)``; all empty means integrity holds.

    ``required`` is the masked input's placeholders (default: every
    placeholder token in ``masked``). ``unexpected`` lists bracket tokens that
    are not input placeholders; ``near_misses`` lists mangled-placeholder words
    that do not appear (outside brackets) in ``masked``.
    """
    want = list(dict.fromkeys(required if required is not None else placeholders(masked)))
    have = set(BRACKET_RE.findall(rewrite))
    missing = tuple(p for p in want if p not in have)
    unexpected = tuple(sorted(have - set(want)))
    allowed = set(near_misses(masked))
    near = tuple(w for w in near_misses(rewrite) if w not in allowed)
    return missing, unexpected, near


def check_rewrite(
    masked: str,
    rewrite: str,
    required: Sequence[str] | None = None,
    copy_n: int = DEFAULT_COPY_N,
) -> GuardReport:
    """Run every guard on ``rewrite`` against the record's ``masked`` (L3) text."""
    missing, unexpected, near = check_integrity(masked, rewrite, required)
    integrity_ok = not (missing or unexpected or near)
    run = longest_copy(masked, rewrite)
    ratio = len(rewrite) / len(masked) if masked else None
    reasons: list[str] = []
    if not integrity_ok:
        reasons.append("integrity")
    if run >= copy_n:
        reasons.append("copy")
    lo, hi = LENGTH_RANGE
    if not rewrite.strip() or (ratio is not None and not lo <= ratio <= hi):
        reasons.append("shape")
    if REFUSAL_RE.search(rewrite):
        reasons.append("refusal")
    if looks_like_json(rewrite):
        reasons.append("json_output")
    return GuardReport(
        reasons=tuple(reasons),
        integrity_ok=integrity_ok,
        missing=missing,
        unexpected=unexpected,
        near_misses=near,
        longest_copy=run,
        share8=share8(masked, rewrite),
        length_ratio=ratio,
    )
