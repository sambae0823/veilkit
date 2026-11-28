"""Public anonymization API (owner: core)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

from veilkit.detectors import DETECTORS, detect
from veilkit.detectors.gazetteer import load_gazetteer
from veilkit.detectors.learn import LearnedTerms, learn_from_corpus
from veilkit.detectors.orgs import learnable_org, org_core
from veilkit.replace.levels import LEVELS, apply_level
from veilkit.replace.mapping import Mapper
from veilkit.types import EntityType, Span

#: A gazetteer argument: a path to a gazetteer file, or pre-parsed pairs.
GazetteerArg = str | Path | Sequence[tuple[EntityType, str]] | None


def _load(gazetteer: GazetteerArg) -> list[tuple[EntityType, str]]:
    if gazetteer is None:
        return []
    if isinstance(gazetteer, (str, Path)):
        return load_gazetteer(gazetteer)
    return [(EntityType(t), term) for t, term in gazetteer]


class Anonymizer:
    """Anonymize a corpus consistently at one privacy level.

    Args:
        level: 1 (pseudonymize), 2 (generalize) or 3 (mask).
        salt: Key for deterministic fakes. ``None`` means a random per-instance
            salt that is never written to disk.
        gazetteer: Path to a gazetteer file or ``(type, term)`` pairs.
        detector: ``"regex"`` or ``"presidio"``.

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
    ) -> None:
        if level not in LEVELS:
            raise ValueError(f"unknown level {level!r} (expected one of {sorted(LEVELS)})")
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
        spans = self._detect(text, self._with_doc_terms(text))
        for span in spans:
            self._mapper.observe(span.type, span.text)
        return apply_level(text, spans, self.level, self._mapper), spans

    def mapping(self) -> dict[str, dict[str, str]]:
        """Return ``{type: {original: replacement}}`` accumulated so far."""
        return self._mapper.mapping()


def anonymize(
    text: str,
    level: int = 1,
    salt: str | None = None,
    gazetteer: GazetteerArg = None,
) -> str:
    """One-shot convenience wrapper: ``Anonymizer(...).fit([text]).anonymize(text)``."""
    return Anonymizer(level=level, salt=salt, gazetteer=gazetteer).fit([text]).anonymize(text)
