"""Corpus-learning pre-pass (owner: core).

Learns person names from email local parts and handles (``dana.kim@...``,
``@dana.kim`` -> "Dana", "Kim", "Dana Kim") and organizations from email
domains (``globex.example`` -> "Globex", skipping webmail providers) and from
standalone mentions (``Orvantis Inc.``, ``Zantoro wants the renewal``). Learned
terms are kept in memory only and matched case-insensitively as whole words.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from veilkit.detectors._words import (
    COMMON_WORDS,
    NON_ORG_LABELS,
    NON_PERSON_HANDLES,
    PUBLIC_SECOND_LEVEL,
    ROLE_WORDS,
    WEBMAIL_LABELS,
)
from veilkit.detectors.names import is_first_name
from veilkit.detectors.orgs import detect_orgs, learnable_org, org_core
from veilkit.detectors.regex import EMAIL_RE, HANDLE_RE
from veilkit.types import EntityType, Span


@dataclass
class LearnedTerms:
    """Terms learned from a corpus. Never persisted to disk."""

    names: set[str] = field(default_factory=set)
    orgs: set[str] = field(default_factory=set)

    def __bool__(self) -> bool:
        return bool(self.names or self.orgs)


_SPLIT_RE = re.compile(r"[._+\-]+")


def name_tokens(identifier: str) -> list[str]:
    """Split an email local part or handle into alphabetic name tokens.

    Digits are dropped, role words ("support", "billing") and one-letter
    initials are skipped. A single remaining token is kept only when the
    identifier had a separator ("j.smith") or the token is a known first name
    ("dana"), so opaque ids like "dkim" or "ops42" are not learned.
    """
    parts = [p for p in _SPLIT_RE.split(identifier.lower()) if p]
    alpha = [re.sub(r"\d+", "", p) for p in parts]
    if any(a in ROLE_WORDS for a in alpha):
        return []
    tokens = [a for a in alpha if len(a) >= 2 and a.isalpha()]
    if len(tokens) == 1 and len(parts) < 2 and not is_first_name(tokens[0]):
        return []
    return tokens


def org_label(domain: str) -> str | None:
    """Return the organization label of ``domain`` ("mail.globex.example" -> "globex").

    Returns ``None`` for webmail providers and reserved names.
    """
    labels = [lbl for lbl in domain.lower().split(".") if lbl]
    if len(labels) < 2:
        return None
    idx = len(labels) - 2
    if len(labels) >= 3 and labels[idx] in PUBLIC_SECOND_LEVEL and len(labels[-1]) == 2:
        idx -= 1
    label = labels[idx]
    if (
        len(label) < 3
        or label.isdigit()
        or label in WEBMAIL_LABELS
        or label in NON_ORG_LABELS
    ):
        return None
    return label


def _title(token: str) -> str:
    return token[:1].upper() + token[1:]


def _learn_identifier(identifier: str, learned: LearnedTerms) -> None:
    tokens = name_tokens(identifier)
    if not tokens:
        return
    learned.names.update(_title(t) for t in tokens)
    if len(tokens) > 1:
        learned.names.add(" ".join(_title(t) for t in tokens))


def learn_from_corpus(texts: Iterable[str]) -> LearnedTerms:
    """Scan ``texts`` for emails/handles and return the learned names and orgs.

    Orgs come from email domains and from standalone org mentions (legal
    suffixes and contextual cues, :func:`veilkit.detectors.orgs.detect_orgs`),
    so an org seen once anywhere is matched everywhere.
    """
    learned = LearnedTerms()
    for text in texts:
        for m in EMAIL_RE.finditer(text):
            local, _, domain = m.group(0).rpartition("@")
            _learn_identifier(local, learned)
            label = org_label(domain)
            if label:
                learned.orgs.add(" ".join(_title(p) for p in label.split("-") if p))
        for m in HANDLE_RE.finditer(text):
            handle = m.group(0)[1:]
            if handle.lower() not in NON_PERSON_HANDLES:
                _learn_identifier(handle, learned)
        for span in detect_orgs(text):
            core = org_core(span.text)
            if learnable_org(core):
                learned.orgs.add(core)
    return learned


def _term_regex(terms: Iterable[str]) -> re.Pattern[str] | None:
    alts = sorted({t for t in terms if t}, key=len, reverse=True)
    if not alts:
        return None
    body = "|".join(r"[\s-]+".join(re.escape(w) for w in t.split()) for t in alts)
    return re.compile(rf"(?<![\w@])(?:{body})(?![\w])", re.IGNORECASE)


def _acceptable_case(matched: str) -> bool:
    """Lower-case matches of short or common words are too ambiguous ("long", "li")."""
    if not matched.islower():
        return True
    words = matched.split()
    return not (len(words) == 1 and (len(matched) < 3 or matched in COMMON_WORDS))


def detect_learned(text: str, learned: LearnedTerms) -> list[Span]:
    """Return PERSON/ORG spans for learned terms in ``text`` (``source="learned"``)."""
    spans: list[Span] = []
    for terms, etype in ((learned.names, EntityType.PERSON), (learned.orgs, EntityType.ORG)):
        regex = _term_regex(terms)
        if regex is None:
            continue
        for m in regex.finditer(text):
            if _acceptable_case(m.group(0)):
                spans.append(
                    Span(m.start(), m.end(), etype, m.group(0), source="learned")
                )
    spans.sort(key=lambda s: (s.start, s.end))
    return spans
