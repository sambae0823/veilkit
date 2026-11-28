"""Public anonymization API (owner: core)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from veilkit.detectors import DETECTORS, detect
from veilkit.detectors.gazetteer import load_gazetteer
from veilkit.detectors.learn import LearnedTerms, learn_from_corpus
from veilkit.detectors.orgs import learnable_org, org_core
from veilkit.replace.levels import LEVELS, apply_level, replacement
from veilkit.replace.mapping import Mapper
from veilkit.types import EntityType, Span

if TYPE_CHECKING:
    from veilkit.l4.types import L4Result, L4Settings
    from veilkit.llm.base import LLMBackend

#: The local-LLM rewrite level (v0.3). It is not in ``LEVELS``: it is built on
#: top of levels 1 and 3 and needs an LLM backend.
REWRITE_LEVEL = 4

#: A gazetteer argument: a path to a gazetteer file, or pre-parsed pairs.
GazetteerArg = str | Path | Sequence[tuple[EntityType, str]] | None

#: An L3 placeholder token such as ``[PERSON_3]`` or ``[IP_ADDRESS_1]``.
PLACEHOLDER_RE = re.compile(
    r"\[(" + "|".join(sorted((t.value for t in EntityType), key=len, reverse=True)) + r")_(\d+)\]"
)


def _load(gazetteer: GazetteerArg) -> list[tuple[EntityType, str]]:
    if gazetteer is None:
        return []
    if isinstance(gazetteer, (str, Path)):
        return load_gazetteer(gazetteer)
    return [(EntityType(t), term) for t, term in gazetteer]


class Anonymizer:
    """Anonymize a corpus consistently at one privacy level.

    Args:
        level: 1 (pseudonymize), 2 (generalize), 3 (mask) or 4 (rewrite with a
            local LLM; needs ``llm``).
        salt: Key for deterministic fakes. ``None`` means a random per-instance
            salt that is never written to disk.
        gazetteer: Path to a gazetteer file or ``(type, term)`` pairs.
        detector: ``"regex"`` or ``"presidio"``.
        llm: Level 4 only: an ``LLMBackend`` such as
            ``veilkit.llm.OllamaBackend("qwen3:8b")``. The model only ever sees
            L3-masked text; any failure returns that text (see :meth:`rewrite`).
        l4_settings: Level 4 only: an ``L4Settings`` (mode, seed, temperature).

    Typical use::

        anon = Anonymizer(level=1, salt="s")
        anon.fit(texts)            # optional corpus-learning pre-pass
        outputs = [anon.anonymize(t) for t in texts]
    """

    def __init__(
        self,
        level: int = 1,
        salt: str | None = None,
        gazetteer: GazetteerArg = None,
        detector: str = "regex",
        llm: LLMBackend | None = None,
        l4_settings: L4Settings | None = None,
    ) -> None:
        if level == REWRITE_LEVEL:
            if llm is None:
                raise ValueError("level 4 needs an LLM backend: Anonymizer(level=4, llm=...)")
        elif level not in LEVELS:
            levels = [*sorted(LEVELS), REWRITE_LEVEL]
            raise ValueError(f"unknown level {level!r} (expected one of {levels})")
        elif llm is not None or l4_settings is not None:
            raise ValueError("llm and l4_settings are used only at level 4")
        if detector not in DETECTORS:
            raise ValueError(f"unknown detector {detector!r} (expected one of {DETECTORS})")
        if detector == "presidio":
            from veilkit.detectors.presidio import ensure_presidio

            ensure_presidio()
        self.level = level
        self.detector = detector
        self.gazetteer = _load(gazetteer)
        self.learned = LearnedTerms()
        self._mapper = Mapper(salt)
        # Placeholder token -> (type, first original seen), for refill (v0.3 L4).
        self._issued: dict[str, tuple[EntityType, str]] = {}
        self.llm = llm
        self.l4_settings = l4_settings

    def _detect(self, text: str, learned: LearnedTerms) -> list[Span]:
        return detect(
            text, gazetteer=self.gazetteer or None, learned=learned, detector=self.detector
        )

    def _with_doc_terms(self, text: str) -> LearnedTerms:
        doc = learn_from_corpus([text])
        return LearnedTerms(self.learned.names | doc.names, self.learned.orgs | doc.orgs)

    def fit(self, texts: Iterable[str]) -> Anonymizer:
        """Learn names/orgs from ``texts``; returns ``self``.

        Names come from emails and handles. Orgs come from email domains,
        standalone mentions (legal suffixes, contextual cues) and any other ORG
        span detected in the corpus (gazetteer, Presidio), so an org seen once
        anywhere is matched everywhere. Every value detected in the corpus is
        also registered with the mapper so no fake can equal another original.
        Nothing is written to disk.
        """
        texts = list(texts)
        learned = learn_from_corpus(texts)
        self.learned.names |= learned.names
        self.learned.orgs |= learned.orgs
        detected = [self._detect(text, self.learned) for text in texts]
        found = {
            org_core(span.text)
            for spans in detected
            for span in spans
            if span.type is EntityType.ORG and span.source != "learned"
        }
        new_orgs = {core for core in found if learnable_org(core)} - self.learned.orgs
        if new_orgs:
            self.learned.orgs |= new_orgs
            detected = [self._detect(text, self.learned) for text in texts]
        for spans in detected:
            for span in spans:
                self._mapper.observe(span.type, span.text)
        return self

    def anonymize(self, text: str) -> str:
        """Return the anonymized ``text``."""
        return self.anonymize_with_spans(text)[0]

    def anonymize_with_spans(self, text: str) -> tuple[str, list[Span]]:
        """Return the anonymized text and the spans detected in the *original* text."""
        if self.level == REWRITE_LEVEL:
            result, spans = self._rewrite(text, None)
            return result.output, spans
        return self.anonymize_at(text, self.level)

    def rewrite(self, text: str, kind: str | None = None) -> L4Result:
        """Level 4: rewrite one text with the LLM and return the full ``L4Result``.

        The text is masked at level 3 first (call :meth:`fit` on the corpus
        before, as for any level), the model sees only the masked text, and
        placeholders in the guarded rewrite are refilled with this instance's
        level-1 fakes. On any failure (server unreachable, timeout, a guard that
        fails twice) ``output`` is exactly the level-3 text and
        ``fallback_reasons`` says why; it is never the original text. ``kind``
        is the record's kind from metadata (``email``, ``slack``, ``ticket``).
        For a whole corpus, ``veilkit.l4.pipeline.rewrite_corpus`` does the
        same in one call.
        """
        if self.level != REWRITE_LEVEL:
            raise ValueError("rewrite() needs an Anonymizer at level 4")
        return self._rewrite(text, kind)[0]

    def _rewrite(self, text: str, kind: str | None) -> tuple[L4Result, list[Span]]:
        from veilkit.l4.pipeline import mask_record, rewrite_record
        from veilkit.l4.types import L4Settings

        masked, required, spans = mask_record(text, self)
        result = rewrite_record(
            masked,
            required,
            kind,
            anonymizer=self,
            backend=self.llm,
            settings=self.l4_settings or L4Settings(),
        )
        return result, spans

    def mapping(self) -> dict[str, dict[str, str]]:
        """Return ``{type: {original: replacement}}`` accumulated so far."""
        return self._mapper.mapping()

    # --- v0.3 L4 seams (see docs/INTERFACES.md, "v0.3 L4 interfaces") --------

    def anonymize_at(self, text: str, level: int) -> tuple[str, list[Span]]:
        """Like :meth:`anonymize_with_spans`, but at an explicit ``level`` (1-3).

        It shares this instance's mapping, so ``[PERSON_1]`` at level 3 and the
        level-1 fake for the same original come from one consistent corpus
        state. At levels 1-3, calling it at ``self.level`` is exactly
        ``anonymize_with_spans``.
        """
        spans = self.detect(text)
        return self.replace_spans(text, spans, level), spans

    def detect(self, text: str) -> list[Span]:
        """Return the spans veilkit detects in ``text`` (non-overlapping, by start).

        Uses the corpus-learned terms from :meth:`fit` plus terms learned from
        ``text`` itself, exactly as :meth:`anonymize` does. Registers nothing.
        """
        return self._detect(text, self._with_doc_terms(text))

    def replace_spans(self, text: str, spans: Sequence[Span], level: int) -> str:
        """Register ``spans`` (spans of ``text``) and replace them at ``level``.

        Each span's value is observed first, so no fake can equal it. At level
        3 each placeholder is remembered for :meth:`refill`. Overlapping spans
        are skipped, as in ``apply_level``.
        """
        if level not in LEVELS:
            raise ValueError(f"unknown level {level!r} (expected one of {sorted(LEVELS)})")
        for span in spans:
            self._mapper.observe(span.type, span.text)
        out = apply_level(text, spans, level, self._mapper)
        if level == 3:
            pos = 0
            for span in sorted(spans, key=lambda s: s.start):
                if span.start < pos:
                    continue
                token = self._mapper.placeholder(span.type, span.text)  # a lookup by now
                self._issued.setdefault(token, (span.type, span.text))
                pos = span.end
        return out

    def issued_placeholders(self) -> frozenset[str]:
        """Placeholder tokens (``"[PERSON_1]"``) this instance has produced at level 3."""
        return frozenset(self._issued)

    def refill(self, text: str) -> str:
        """Replace every issued placeholder in ``text`` with its level-1 fake.

        The fake is this instance's consistent L1 fake for the placeholder's
        original value, so ``[PERSON_1]`` becomes the same fake person a level-1
        run with the same salt (over the same corpus, in the same order) gives.
        Tokens this instance did not issue are left unchanged.
        """

        def fill(m: re.Match[str]) -> str:
            issued = self._issued.get(m.group(0))
            if issued is None:
                return m.group(0)
            return replacement(Span(0, len(issued[1]), issued[0], issued[1]), 1, self._mapper)

        return PLACEHOLDER_RE.sub(fill, text)


def anonymize(
    text: str,
    level: int = 1,
    salt: str | None = None,
    gazetteer: GazetteerArg = None,
    llm: LLMBackend | None = None,
) -> str:
    """One-shot convenience wrapper: ``Anonymizer(...).fit([text]).anonymize(text)``.

    ``llm`` is the backend for level 4 and must be left out below it.
    """
    anon = Anonymizer(level=level, salt=salt, gazetteer=gazetteer, llm=llm)
    return anon.fit([text]).anonymize(text)
