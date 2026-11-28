"""A tiny stand-in for ``veilkit.Anonymizer`` used by the eval tests.

It detects a few structured types (only in the reserved ranges the tests use)
and a handful of dictionary first names, so the eval tests do not depend on the
real core implementation. All data is synthetic.
"""

from __future__ import annotations

import re
from typing import ClassVar

from veilkit.eval.canaries import _ORG_HEADS, _ORG_TAILS, COMMON_FIRST_NAMES
from veilkit.types import EntityType, Span

_NAMES = "|".join(sorted({*COMMON_FIRST_NAMES, "Dana"}, key=len, reverse=True))
# The ORG_STANDALONE canary's invented names, plus "<Org> wants the renewal".
_ORGS = rf"(?:{'|'.join(_ORG_HEADS)})(?:{'|'.join(_ORG_TAILS)})"

PATTERNS: tuple[tuple[EntityType, re.Pattern[str]], ...] = (
    (EntityType.URL, re.compile(r"https?://[\w./-]+[\w/]")),
    (EntityType.EMAIL, re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    (EntityType.CREDIT_CARD, re.compile(r"\b4000 00\d\d(?: \d{4}){2}\b")),
    (EntityType.SSN, re.compile(r"\b000-\d\d-\d{4}\b")),
    (EntityType.PHONE, re.compile(r"(?:\+1 )?\(?\b\d{3}\)?[ -]555[ -]01\d\d\b")),
    (EntityType.IP_ADDRESS, re.compile(r"\b(?:192\.0\.2|198\.51\.100|203\.0\.113)\.\d{1,3}\b")),
    (EntityType.API_KEY, re.compile(r"\b(?:sk_live_|sk-|ghp_)[A-Za-z0-9]{20,}")),
    (EntityType.PERSON, re.compile(rf"\b(?:{_NAMES})(?: [A-Z][a-z]+)?\b")),
    (EntityType.ORG, re.compile(rf"\b{_ORGS}\b|\b[A-Z][a-z]+(?= wants the renewal)")),
)


class FakeAnonymizer:
    """Same public surface as ``veilkit.Anonymizer``; replacement is trivial."""

    instances: ClassVar[list[FakeAnonymizer]] = []

    def __init__(self, level=1, salt=None, gazetteer=None, detector="regex", *, inconsistent=False):
        self.level = level
        self.salt = salt
        self.gazetteer = gazetteer
        self.detector = detector
        self.inconsistent = inconsistent
        self.fitted = False
        self.seen: list[str] = []
        self._map: dict[str, dict[str, str]] = {}
        self._counter = 0
        FakeAnonymizer.instances.append(self)

    def fit(self, texts):
        self.seen = list(texts)
        self.fitted = True
        return self

    def _detect(self, text: str) -> list[Span]:
        found = [
            (m.start(), m.end(), etype)
            for etype, pattern in PATTERNS
            for m in pattern.finditer(text)
        ]
        found.sort(key=lambda f: (f[0], -(f[1] - f[0])))
        spans: list[Span] = []
        for start, end, etype in found:
            if spans and start < spans[-1].end:
                continue
            spans.append(Span(start, end, etype, text[start:end]))
        return spans

    def _replacement(self, span: Span) -> str:
        bucket = self._map.setdefault(str(span.type), {})
        if span.text not in bucket or self.inconsistent:
            self._counter += 1
            if self.level == 3:
                bucket[span.text] = f"[{span.type}_{self._counter}]"
            else:
                bucket[span.text] = f"Fake{span.type.value.title()}{self._counter}"
        return bucket[span.text]

    def anonymize_with_spans(self, text: str) -> tuple[str, list[Span]]:
        spans = self._detect(text)
        out, cursor = [], 0
        for span in spans:
            out.append(text[cursor : span.start])
            out.append(self._replacement(span))
            cursor = span.end
        out.append(text[cursor:])
        return "".join(out), spans

    def anonymize(self, text: str) -> str:
        return self.anonymize_with_spans(text)[0]

    def mapping(self) -> dict[str, dict[str, str]]:
        return {t: dict(m) for t, m in self._map.items()}
