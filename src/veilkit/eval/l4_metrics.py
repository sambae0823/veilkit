"""L4 (local-LLM rewrite) eval metrics (owner: eval). Pure functions, no I/O, no network.

Everything here works on the original record texts plus the
:class:`veilkit.l4.types.L4Result` list the pipeline returns, so the metrics can
be tested with hand-built results. :func:`l4_summary` produces every
``report.json["summary"]`` key of ACCEPTANCE v0.3 item 7:

Rewritten records are those that passed the guards (``result.rewritten``); the
all-records variants include fallback records, whose text is the L3 output and
keeps the original wording, so corpus-level copy metrics mostly measure the
fallback rate. Words are compared lower-cased with punctuation stripped.

``l4_fallback_rate``, ``l4_rewritten_records``, ``l4_fallback_records``
    Share and counts of records that fell back to L3 or were rewritten.
``l4_fallback_reason_<reason>``
    Records carrying each reason (a record may carry several).
``l4_copy_rate`` / ``l4_copy_rate_all``
    Mean share of the **original** text's distinct 8-word sequences that
    survive in the **final output** (records with fewer than 8 words have no
    share and are skipped), over rewritten / all records.
``l4_longest_copy_p95``, ``l4_longest_copy_max`` (and ``_all``)
    Longest run of words shared by the original text and the final output,
    where detected values (placeholders in the masked input) and refilled
    values (placeholders in ``rewrite_masked``) break runs, exactly as in the
    copy guard. Computed as masked input vs ``rewrite_masked`` (vs the masked
    input itself for fallback records), which is that comparison: the final
    output is ``rewrite_masked`` with its placeholders refilled. A refilled
    L1 fake can share words with the original value (a shifted date keeps its
    year), which must not join two copied runs into one.
``l4_longest_copy_p95_unbroken``, ``l4_longest_copy_max_unbroken`` (and ``_all``)
    The same over the raw original and final texts, where refilled values do
    not break runs (the v0.3 M2c definition). Reported, never gated.
``l4_share8``
    Mean 8-gram share between the masked input and the guarded rewrite
    (``rewrite_masked``), placeholders breaking runs as in the copy guard.
    Reported only.
``l4_placeholder_integrity``
    Share of records whose final state keeps every placeholder: a fallback
    output equals its masked input exactly; a rewrite keeps every input
    placeholder, adds no placeholder beyond the ones re-scan introduced, and
    leaves no placeholder unfilled in the output. Invariant 1.0.
``l4_placeholder_integrity_attempt1``
    Share of records whose first rewrite attempt kept placeholder integrity,
    over records where the model was asked at least once (an attempt that
    produced no rewrite counts as a failure).
``l4_invented_identifiers``
    veilkit detector hits that are not placeholders, left in ``rewrite_masked``
    after re-scan. Invariant 0.
``l4_invented_identifiers_heuristic``, ``l4_rescan_replacements``
    Identifier-looking values in ``rewrite_masked`` that are absent from the
    masked input, found by an independent dictionary heuristic (a diagnostic
    that needs human review), and the identifiers re-scan replaced.
``l4_meaning_similarity_mean`` / ``_p10``, ``l4_retrieval_top1``
    Embedding cosine between masked input and ``rewrite_masked`` over
    rewritten records, and the share of rewrites closest to their own source
    among all masked inputs. Present only when an embedder is given.

A key whose value is undefined (no rewritten records, no 8-word record) is
omitted rather than set to ``None``, because ``--fail-if`` compares numbers.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from veilkit.l4.types import FALLBACK_REASONS, L4Result
from veilkit.llm.base import LLMError
from veilkit.types import EntityType

if TYPE_CHECKING:
    from veilkit.types import Span

#: Word n used by the copy rate and ``l4_share8``.
NGRAM_N = 8

PLACEHOLDER_RE = re.compile(r"\[([A-Z][A-Z_]*?)_(\d+)\]")
_TOKEN_RE = re.compile(r"\[[A-Z][A-Z_]*_\d+\]|[^\W_]+(?:'[^\W_]+)?")

#: Without an embedder these keys are omitted; this is the reason the report gives.
NO_EMBEDDER_NOTE = (
    "Meaning similarity and retrieval were not measured: no embedding model was given "
    "(nomic-embed-text is recommended). The l4_meaning_similarity_* and "
    "l4_retrieval_top1 keys are omitted."
)


# --------------------------------------------------------------------------- text helpers


def tokens(text: str) -> list[str]:
    """Words lower-cased with punctuation stripped; placeholders stay one token."""
    return [t if t.startswith("[") else t.lower() for t in _TOKEN_RE.findall(text or "")]


def tokens_ph_break(text: str, side: str) -> list[str]:
    """:func:`tokens` with every placeholder made unique, so placeholders break runs."""
    return [f"\x00{side}{i}" if t.startswith("[") else t for i, t in enumerate(tokens(text))]


def placeholders(text: str) -> list[str]:
    """Placeholder tokens such as ``[PERSON_1]`` in order of appearance."""
    return [m.group(0) for m in PLACEHOLDER_RE.finditer(text or "")]


def longest_common_run(a: Sequence[str], b: Sequence[str]) -> int:
    """Length of the longest run of consecutive tokens shared by ``a`` and ``b``."""
    best = 0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0] * (len(b) + 1)
        for j, y in enumerate(b, 1):
            if x == y:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best = cur[j]
        prev = cur
    return best


def ngram_share(a: Sequence[str], b: Sequence[str], n: int = NGRAM_N) -> float | None:
    """Share of ``a``'s distinct n-grams that also occur in ``b`` (None if ``a`` is too short)."""
    grams_a = {tuple(a[i : i + n]) for i in range(len(a) - n + 1)}
    if not grams_a:
        return None
    grams_b = {tuple(b[i : i + n]) for i in range(len(b) - n + 1)}
    return len(grams_a & grams_b) / len(grams_a)


def percentile(values: Iterable[float], q: float) -> float | None:
    """Linear-interpolated percentile (``q`` in [0, 1]); None for no values."""
    xs = sorted(values)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity (0.0 when either vector is all zeros)."""
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _r(value: float | None) -> float | None:
    return None if value is None else round(value, 6)


# --------------------------------------------------------------------------- per record


def copy_stats(original: str, output: str) -> tuple[float | None, int]:
    """``(8-gram share, longest shared run)`` of ``original`` words surviving in ``output``."""
    a, b = tokens_ph_break(original, "a"), tokens_ph_break(output, "b")
    return ngram_share(a, b), longest_common_run(a, b)


def longest_copy_broken(result: L4Result) -> int:
    """Longest shared run, original vs final, with detected and refilled values breaking runs.

    The final output is ``rewrite_masked`` with every placeholder refilled, and the
    masked input is the original with every detected value masked, so this is the
    run between the masked input and ``rewrite_masked`` (the masked input itself
    for a fallback record, whose output is that text), placeholders breaking runs.
    """
    final_masked = result.rewrite_masked if result.rewritten else result.masked
    return longest_common_run(
        tokens_ph_break(result.masked, "a"), tokens_ph_break(final_masked or "", "b")
    )


def share8(masked: str, rewrite_masked: str) -> float | None:
    """8-gram share between masked input and rewrite, placeholders breaking runs."""
    return ngram_share(tokens_ph_break(masked, "a"), tokens_ph_break(rewrite_masked, "b"))


def placeholder_integrity_ok(result: L4Result) -> bool:
    """True when the record's final state keeps every placeholder (see module docs)."""
    if not result.rewritten:
        return result.output == result.masked
    if result.rewrite_masked is None:
        return False
    want = set(placeholders(result.masked))
    got = set(placeholders(result.rewrite_masked))
    if not want <= got:
        return False
    if len(got - want) > max(0, result.rescan_replacements):
        return False
    return not placeholders(result.output)


def detector_hits(text: str, detect: Callable[[str], Sequence[Span]]) -> list[Span]:
    """Detector spans in ``text`` that do not overlap a placeholder."""
    ph = [(m.start(), m.end()) for m in PLACEHOLDER_RE.finditer(text)]
    return [
        s for s in detect(text) if not any(s.start < end and start < s.end for start, end in ph)
    ]


# --------------------------------------------------------------------------- heuristic

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL_RE = re.compile(r"\b(?:https?://|www\.)\S+")
_HANDLE_RE = re.compile(r"(?<![\w@])@[A-Za-z][\w.]+")
_DIGITS_RE = re.compile(r"(?<![\w\[])\d[\d\-/.:,() ]*\d(?![\w\]])")
_CODE_RE = re.compile(r"\b[A-Z]{2,}[-_]?\d+\b")
_CAP_RE = re.compile(r"(?<![\w\[])([A-Z][a-zA-Z]{2,})(?![\w\]])")
_INFLECT = ("s", "es", "ed", "ing", "'s", "ly", "er")
_SYSTEM_WORD_LISTS = ("/usr/share/dict/words", "/usr/share/dict/web2a")
_ENTITY_NAMES = frozenset(t.value for t in EntityType)


def system_dictionary(paths: Sequence[str] = _SYSTEM_WORD_LISTS) -> set[str]:
    """Lower-case entries of the system word lists that exist (empty when none do)."""
    words: set[str] = set()
    for name in paths:
        path = Path(name)
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            for w in line.split():
                if w[:1].islower():
                    words.add(w.lower())
    return words


def corpus_dictionary(texts: Iterable[str]) -> set[str]:
    """Words that appear lower-case somewhere in ``texts`` (ordinary vocabulary)."""
    return {w for t in texts for w in re.findall(r"[a-z][a-z']+", t or "")}


def _common(word: str, dictionary: set[str]) -> bool:
    w = word.lower()
    if w in dictionary:
        return True
    return any(w.endswith(suf) and w[: -len(suf)] in dictionary for suf in _INFLECT)


def heuristic_identifiers(source: str, output: str, dictionary: set[str]) -> list[dict]:
    """Identifier-looking values in ``output`` that do not occur in ``source``.

    Independent of veilkit's detectors (so it can see what re-scan misses):
    emails, URLs, @handles, digit strings with >= 3 digits, ``CODE-123`` IDs,
    and capitalized words that are neither in ``source`` nor in ``dictionary``.
    Placeholders are ignored. Each hit is ``{"kind", "value"}``.
    """
    src_low = (source or "").lower()
    src_words = {t.lower() for t in re.findall(r"[A-Za-z]+", source or "")}
    found: list[dict] = []
    seen: set[str] = set()

    def add(kind: str, value: str) -> None:
        key = value.lower()
        if key in seen or key in src_low:
            return
        seen.add(key)
        found.append({"kind": kind, "value": value})

    scrub = PLACEHOLDER_RE.sub(" ", output or "")
    for rx, kind in (
        (_EMAIL_RE, "email"),
        (_URL_RE, "url"),
        (_HANDLE_RE, "handle"),
        (_CODE_RE, "code"),
    ):
        for m in rx.finditer(scrub):
            add(kind, m.group(0))
    for m in _DIGITS_RE.finditer(scrub):
        if sum(c.isdigit() for c in m.group(0)) >= 3:
            add("number", m.group(0).strip())
    for m in _CAP_RE.finditer(scrub):
        w = m.group(1)
        if w.lower() in src_words or w.upper() in _ENTITY_NAMES or _common(w, dictionary):
            continue
        add("capitalized", w)
    return found


# --------------------------------------------------------------------------- canaries


def canary_split(
    planted: Sequence[Any],
    outputs: Sequence[str],
    results: Sequence[L4Result],
    kinds: Sequence[str],
    survived: Callable[[Any, str], bool],
) -> dict[str, dict[str, int]]:
    """Per canary kind: planted and surviving canaries in rewritten vs fallback records."""
    split: dict[str, dict[str, int]] = {}
    for kind in kinds:
        row = {"rewritten": 0, "rewritten_survived": 0, "fallback": 0, "fallback_survived": 0}
        for c in planted:
            if c.kind != kind:
                continue
            group = "rewritten" if results[c.record_index].rewritten else "fallback"
            row[group] += 1
            row[f"{group}_survived"] += int(survived(c, outputs[c.record_index]))
        split[kind] = row
    return split


def canary_split_summary(split: dict[str, dict[str, int]]) -> dict[str, float]:
    """``canary_survival_<KIND>_rewritten`` / ``_fallback`` for every measured group."""
    out: dict[str, float] = {}
    for kind, row in split.items():
        for group in ("rewritten", "fallback"):
            if row[group]:
                out[f"canary_survival_{kind}_{group}"] = round(
                    row[f"{group}_survived"] / row[group], 6
                )
    return out


# --------------------------------------------------------------------------- corpus


def l4_details(
    originals: Sequence[str],
    results: Sequence[L4Result],
    *,
    detect: Callable[[str], Sequence[Span]] | None = None,
    embedder: Any = None,
    dictionary: set[str] | None = None,
) -> dict:
    """Compute the L4 metrics; returns ``{"summary": {...}, "detail": {...}}``.

    ``detect`` returns veilkit spans for a text (default: the regex detector
    with no gazetteer). ``embedder`` is an ``EmbeddingBackend`` (``embed(texts)
    -> vectors``) or None. ``dictionary`` is the heuristic's word list (default:
    system word lists plus the masked corpus's lower-case vocabulary).
    """
    if len(originals) != len(results):
        raise ValueError(f"{len(originals)} originals but {len(results)} L4 results")
    if detect is None:
        from veilkit.detectors import detect as _detect_default

        detect = _detect_default
    dictionary_source = "given"
    if dictionary is None:
        system = system_dictionary()
        dictionary = system | corpus_dictionary(r.masked for r in results)
        dictionary_source = (
            "system word list + corpus vocabulary" if system else "corpus vocabulary only"
        )

    n = len(results)
    rewritten_idx = [i for i, r in enumerate(results) if r.rewritten]
    k = len(rewritten_idx)
    summary: dict[str, float] = {
        "l4_records": n,
        "l4_rewritten_records": k,
        "l4_fallback_records": n - k,
    }
    if n:
        summary["l4_fallback_rate"] = round((n - k) / n, 6)

    reasons: Counter[str] = Counter()
    for r in results:
        if not r.rewritten:
            reasons.update(set(r.fallback_reasons) or {"unspecified"})
    for reason in FALLBACK_REASONS:
        summary[f"l4_fallback_reason_{reason}"] = reasons.get(reason, 0)

    # Copy metrics: original text vs final output. Longest runs: refilled and
    # detected values break runs (gated); the unbroken variant is reported only.
    copies = [copy_stats(o, r.output) for o, r in zip(originals, results, strict=True)]
    broken = [longest_copy_broken(r) for r in results]
    rw = set(rewritten_idx)
    for suffix, idx in (("", rewritten_idx), ("_all", range(n))):
        shares = [copies[i][0] for i in idx if copies[i][0] is not None]
        unbroken = [copies[i][1] for i in idx]
        runs = [broken[i] for i in idx]
        if shares:
            summary[f"l4_copy_rate{suffix}"] = _r(_mean(shares))
        if runs:
            summary[f"l4_longest_copy_p95{suffix}"] = _r(percentile(runs, 0.95))
            summary[f"l4_longest_copy_max{suffix}"] = max(runs)
            summary[f"l4_longest_copy_p95{suffix}_unbroken"] = _r(percentile(unbroken, 0.95))
            summary[f"l4_longest_copy_max{suffix}_unbroken"] = max(unbroken)

    s8 = [
        v
        for i in rewritten_idx
        if (v := share8(results[i].masked, results[i].rewrite_masked or "")) is not None
    ]
    if s8:
        summary["l4_share8"] = _r(_mean(s8))

    # Placeholder integrity.
    integrity = [placeholder_integrity_ok(r) for r in results]
    if n:
        summary["l4_placeholder_integrity"] = round(sum(integrity) / n, 6)
    asked = [r for r in results if r.attempts >= 1]
    if asked:
        summary["l4_placeholder_integrity_attempt1"] = round(
            sum(r.attempt1_integrity_ok is True for r in asked) / len(asked), 6
        )

    # Invented identifiers left after re-scan.
    hits_by_type: Counter[str] = Counter()
    heuristic_kinds: Counter[str] = Counter()
    invented = heuristic = 0
    for i in rewritten_idx:
        r = results[i]
        text = r.rewrite_masked or ""
        hits = detector_hits(text, detect)
        invented += len(hits)
        hits_by_type.update(str(s.type) for s in hits)
        found = heuristic_identifiers(r.masked, text, dictionary)
        heuristic += len(found)
        heuristic_kinds.update(h["kind"] for h in found)
    summary["l4_invented_identifiers"] = invented
    summary["l4_invented_identifiers_heuristic"] = heuristic
    summary["l4_rescan_replacements"] = sum(results[i].rescan_replacements for i in rw)

    # Meaning similarity (needs an embedder).
    similarity_note = NO_EMBEDDER_NOTE
    if embedder is not None and not k:
        similarity_note = "No record was rewritten, so meaning similarity has no values."
    elif embedder is not None:
        similarity_note = ""
        try:
            masked_vecs = embedder.embed([r.masked for r in results])
            rewrite_vecs = embedder.embed([results[i].rewrite_masked or "" for i in rewritten_idx])
        except LLMError as exc:
            # A failed embedding call must not lose a long L4 run: omit the keys, say why.
            similarity_note = (
                f"Meaning similarity was not measured: the embedding call failed ({exc})."
            )
        else:
            sims = [
                cosine(masked_vecs[i], v) for i, v in zip(rewritten_idx, rewrite_vecs, strict=True)
            ]
            summary["l4_meaning_similarity_mean"] = _r(_mean(sims))
            summary["l4_meaning_similarity_p10"] = _r(percentile(sims, 0.10))
            if n >= 2:
                top1 = 0
                for i, v in zip(rewritten_idx, rewrite_vecs, strict=True):
                    own = cosine(masked_vecs[i], v)
                    best_other = max(cosine(mv, v) for j, mv in enumerate(masked_vecs) if j != i)
                    top1 += own > best_other
                summary["l4_retrieval_top1"] = round(top1 / k, 6)

    detail = {
        "records": n,
        "rewritten": k,
        "fallback": n - k,
        "fallback_reasons": {
            **{reason: reasons.get(reason, 0) for reason in FALLBACK_REASONS},
            **({"unspecified": reasons["unspecified"]} if reasons.get("unspecified") else {}),
        },
        "repaired_outlines": sum(r.repaired for r in results),
        "retried_records": sum(r.attempts >= 2 for r in results),
        "placeholder_integrity_failures": n - sum(integrity),
        "invented_identifiers_by_type": dict(sorted(hits_by_type.items())),
        "heuristic": {
            "hits": heuristic,
            "by_kind": dict(sorted(heuristic_kinds.items())),
            "dictionary": dictionary_source,
            "note": (
                "Computed on the rewrite after re-scan (placeholders intact); the rewrite "
                "before re-scan is not kept, so re-scan's own replacements are reported "
                "separately as l4_rescan_replacements. Needs human review."
            ),
        },
        "similarity": {
            "measured": "l4_meaning_similarity_mean" in summary,
            "note": similarity_note,
        },
    }
    return {"summary": summary, "detail": detail}


def l4_summary(
    originals: Sequence[str],
    results: Sequence[L4Result],
    **kwargs: Any,
) -> dict[str, float]:
    """The item-7 summary keys only (see :func:`l4_details` for the arguments)."""
    return l4_details(originals, results, **kwargs)["summary"]


__all__ = [
    "NO_EMBEDDER_NOTE",
    "canary_split",
    "canary_split_summary",
    "copy_stats",
    "corpus_dictionary",
    "heuristic_identifiers",
    "l4_details",
    "l4_summary",
    "placeholder_integrity_ok",
    "system_dictionary",
]
