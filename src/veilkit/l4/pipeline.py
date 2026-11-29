"""The L4 pipeline: mask, outline, repair, rewrite, guards, re-scan, refill (v0.3).

docs/ACCEPTANCE.md, v0.3 items 2-4. Per record, in this order:

1. **Mask** the whole corpus at L3 with the given :class:`~veilkit.Anonymizer`
   (``fit`` first), so placeholders are numbered as in an L3 run. The L1 fakes
   are produced in the same pass, in L1 order, so refill matches an L1 run.
2. **Outline** (LLM call 1): masked text in, fixed-schema JSON out, re-validated
   in code (``invalid_outline`` on failure). ``kind`` is never taken from the
   model; it comes from ``kinds`` (record metadata) or is left out.
3. **Repair** (code): placeholders the outline lost are appended as one fact.
4. **Rewrite** (LLM call 2) from the outline, the required placeholders and a
   target word count only; this call never sees the masked text.
5. **Guards** (:mod:`veilkit.l4.guards`). Any failure retries once with
   seed + 1 (from the outline step); a second failure falls back.
6. **Re-scan** the guarded rewrite with veilkit's detectors; a hit outside a
   placeholder (an identifier the model invented) becomes a placeholder, as L3
   would replace it.
7. **Refill** every placeholder with its corpus-consistent L1 fake.
8. **Fallback**: the output is exactly the record's L3 text, never the
   original, with the reasons in ``fallback_reasons``.

In ``paraphrase`` mode steps 2-4 are one call that rewrites the masked text
directly, under the same guards, retry and fallback.

The model only ever receives masked text. Backend errors (``LLMError``) become
fallbacks with ``err.reason`` and are not retried; they never propagate.
Only public :class:`~veilkit.Anonymizer` methods are used.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from veilkit.anonymizer import Anonymizer
from veilkit.l4 import guards, outline, prompts
from veilkit.l4.types import FALLBACK_REASONS, L4Result, L4Settings
from veilkit.llm.base import ChatRequest, LLMBackend, LLMError
from veilkit.types import Span

MODES = ("outline", "paraphrase")


@dataclass
class Attempt:
    """What one attempt (outline + rewrite, or one paraphrase call) produced.

    ``responded`` is true once the backend answered the attempt's first call.
    ``rewrite`` is the cleaned model rewrite (``None`` if none was produced).
    """

    seed: int
    responded: bool = False
    rewrite: str | None = None
    repaired: list[str] = field(default_factory=list)
    report: guards.GuardReport | None = None
    reasons: list[str] = field(default_factory=list)
    backend_error: bool = False


def _request(
    messages: tuple[dict[str, str], ...], settings: L4Settings, seed: int, schema=None
) -> ChatRequest:
    return ChatRequest(
        messages=messages,
        schema=schema,
        seed=seed,
        temperature=settings.temperature,
        think=settings.think,
    )


def run_attempt(
    masked: str,
    required: Sequence[str],
    kind: str | None,
    *,
    backend: LLMBackend,
    settings: L4Settings,
    seed: int,
) -> Attempt:
    """Run one attempt for one record and guard its rewrite. Never raises ``LLMError``."""
    att = Attempt(seed=seed)
    words = prompts.target_words(masked)
    try:
        if settings.mode == "paraphrase":
            raw = backend.chat(
                _request(prompts.paraphrase_messages(masked, required, words, kind), settings, seed)
            )
            att.responded = True
        else:
            raw_outline = backend.chat(
                _request(
                    prompts.outline_messages(masked, required),
                    settings,
                    seed,
                    schema=prompts.OUTLINE_SCHEMA,
                )
            )
            att.responded = True
            parsed = outline.validate_outline(raw_outline)
            if parsed is None:
                att.reasons.append("invalid_outline")
                return att
            parsed, att.repaired = outline.repair_outline(parsed, required)
            raw = backend.chat(
                _request(prompts.rewrite_messages(parsed, required, words, kind), settings, seed)
            )
    except LLMError as err:
        att.backend_error = True
        att.reasons.append(err.reason if err.reason in FALLBACK_REASONS else "unreachable")
        return att
    att.rewrite = outline.clean_output(raw)
    att.report = guards.check_rewrite(masked, att.rewrite, required, settings.copy_n)
    att.reasons.extend(att.report.reasons)
    return att


def _ordered(reasons: Sequence[str]) -> tuple[str, ...]:
    seen = set(reasons)
    return tuple(r for r in FALLBACK_REASONS if r in seen)


def rescan(rewrite: str, anonymizer: Anonymizer) -> tuple[str, int]:
    """Replace detector hits outside placeholders with placeholders, as L3 would.

    Returns ``(text, replaced)``. Bracketed placeholders are left untouched.
    """
    taken = [(m.start(), m.end()) for m in guards.BRACKET_RE.finditer(rewrite)]
    hits = [
        span
        for span in anonymizer.detect(rewrite)
        if not any(span.start < end and start < span.end for start, end in taken)
    ]
    if not hits:
        return rewrite, 0
    return anonymizer.replace_spans(rewrite, hits, 3), len(hits)


def rewrite_record(
    masked: str,
    required: Sequence[str],
    kind: str | None,
    *,
    anonymizer: Anonymizer,
    backend: LLMBackend,
    settings: L4Settings,
) -> L4Result:
    """Rewrite one already-masked record; on any failure return its L3 text."""
    if not masked.strip():
        return L4Result(masked=masked, output=masked, rewritten=False, fallback_reasons=("shape",))
    reasons: list[str] = []
    attempts = 0
    attempt1_integrity: bool | None = None
    repaired = False
    for k in range(2):
        att = run_attempt(
            masked, required, kind, backend=backend, settings=settings, seed=settings.seed + k
        )
        attempts += att.responded
        repaired = repaired or bool(att.repaired)
        if k == 0 and att.report is not None:
            attempt1_integrity = att.report.integrity_ok
        if att.rewrite is not None and not att.reasons:
            rewrite_masked, replaced = rescan(att.rewrite, anonymizer)
            return L4Result(
                masked=masked,
                output=anonymizer.refill(rewrite_masked),
                rewritten=True,
                attempts=attempts,
                attempt1_integrity_ok=attempt1_integrity,
                repaired=repaired,
                rewrite_masked=rewrite_masked,
                rescan_replacements=replaced,
            )
        reasons.extend(att.reasons)
        if att.backend_error:
            break
    return L4Result(
        masked=masked,
        output=masked,
        rewritten=False,
        fallback_reasons=_ordered(reasons),
        attempts=attempts,
        attempt1_integrity_ok=attempt1_integrity,
        repaired=repaired,
    )


def mask_corpus(texts: Sequence[str], anonymizer: Anonymizer) -> list[tuple[str, list[str]]]:
    """Step 1: fit, then mask every text at L3; returns ``(masked, required)`` per text.

    ``required`` lists the placeholders veilkit put in that text, in order.
    Each text's L1 fakes are produced right after its mask, in L1 order, so
    :meth:`Anonymizer.refill` later gives the same fakes as an L1 run.
    """
    anonymizer.fit(texts)
    return [mask_record(text, anonymizer)[:2] for text in texts]


def mask_record(text: str, anonymizer: Anonymizer) -> tuple[str, list[str], list[Span]]:
    """Mask one text at L3 on an already fitted ``anonymizer``.

    Returns ``(masked, required, spans)``: the L3 text, the placeholders veilkit
    put in it (in order) and the spans detected in ``text``. The text's L1 fakes
    are produced right after its mask, in L1 order, so refill matches L1.
    """
    masked, spans = anonymizer.anonymize_at(text, 3)
    anonymizer.anonymize_at(text, 1)
    issued = anonymizer.issued_placeholders()
    return masked, [p for p in guards.placeholders(masked) if p in issued], spans


def rewrite_corpus(
    texts: list[str],
    *,
    anonymizer: Anonymizer,
    backend: LLMBackend,
    settings: L4Settings = L4Settings(),  # noqa: B008 - frozen dataclass, safe default
    kinds: list[str | None] | None = None,
) -> list[L4Result]:
    """Rewrite ``texts`` at L4; one :class:`L4Result` per input, in order.

    ``anonymizer`` is configured (salt, gazetteer, detector) and is fitted on
    ``texts`` here (refitting on the same texts changes nothing). ``kinds``
    gives each record's kind from metadata (``email``, ``slack``, ``ticket``
    ...); the model's own idea of the kind is never used.
    """
    texts = list(texts)
    if settings.mode not in MODES:
        raise ValueError(f"unknown L4 mode {settings.mode!r} (expected one of {MODES})")
    if kinds is not None and len(kinds) != len(texts):
        raise ValueError(f"kinds has {len(kinds)} entries for {len(texts)} texts")
    record_kinds = kinds if kinds is not None else [None] * len(texts)
    masked_corpus = mask_corpus(texts, anonymizer)
    return [
        rewrite_record(
            masked,
            required,
            kind,
            anonymizer=anonymizer,
            backend=backend,
            settings=settings,
        )
        for (masked, required), kind in zip(masked_corpus, record_kinds, strict=True)
    ]
