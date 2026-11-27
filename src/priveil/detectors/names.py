"""Dictionary name detector, no ML (owner: core).

First names come from Faker's locale name lists minus an exclusion list of
common words (months, weekdays, Will, May, Grace, Hope, Bill, Mark, ...). A
match extends to a following capitalized surname. Honorific cue:
``Mr|Mrs|Ms|Dr|Prof`` + a capitalized word.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Iterable
from functools import lru_cache

from priveil.detectors._words import COMMON_WORDS, SURNAME_WORDS
from priveil.types import EntityType, Span

#: Faker person-provider locales whose first-name lists form the dictionary.
#: Latin-script locales only; the generic ``en`` list is left out because it
#: contains many ordinary English words.
NAME_LOCALES: tuple[str, ...] = (
    "en_US",
    "en_GB",
    "en_IE",
    "en_IN",
    "en_NZ",
    "en_KE",
    "en_NG",
    "en_PK",
    "de_DE",
    "fr_FR",
    "es_ES",
    "es_MX",
    "it_IT",
    "pt_BR",
    "nl_NL",
    "sv_SE",
)

HONORIFICS: frozenset[str] = frozenset({"Mr", "Mrs", "Ms", "Mx", "Dr", "Prof"})

#: A word, allowing internal apostrophes and hyphens ("O'Brien", "Mary-Kate").
WORD_RE = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")

_FIRST_NAME_ATTRS = ("first_names", "first_names_male", "first_names_female")


def _class_attr(cls: type, name: str) -> object:
    for base in cls.__mro__:
        if name in base.__dict__:
            return base.__dict__[name]
    return None


def _faker_names(attrs: Iterable[str]) -> set[str]:
    names: set[str] = set()
    for locale in NAME_LOCALES:
        try:
            module = importlib.import_module(f"faker.providers.person.{locale}")
        except ImportError:  # pragma: no cover - depends on the installed faker
            continue
        provider = module.Provider
        for attr in attrs:
            value = _class_attr(provider, attr)
            # Lists are tuples, lists or (Ordered)dicts of name -> weight;
            # some locales define properties instead, which we skip.
            if isinstance(value, (tuple, list, dict, set, frozenset)):
                names.update(n for n in value if isinstance(n, str))
    return names


@lru_cache(maxsize=1)
def first_name_dictionary() -> frozenset[str]:
    """Return the lower-cased first-name dictionary (common words excluded)."""
    names = _faker_names(_FIRST_NAME_ATTRS)
    return frozenset(
        n.lower()
        for n in names
        if len(n) >= 2 and n.isalpha() and n.lower() not in COMMON_WORDS
    )


def is_first_name(word: str) -> bool:
    """True when ``word`` (any case) is in the first-name dictionary."""
    return word.lower() in first_name_dictionary()


def is_title_case(word: str) -> bool:
    """True for "Dana", "McAllister", "O'Brien"; false for "DANA", "dana"."""
    return word[:1].isupper() and any(c.islower() for c in word[1:])


def _strip_possessive(word: str) -> str:
    if len(word) > 2 and word[-2] in "'’" and word[-1] in "sS":
        return word[:-2]
    return word


def _first_name_token(word: str) -> bool:
    if not is_title_case(word):
        return False
    head = word.split("-")[0]
    if not all(is_title_case(part) for part in word.split("-")):
        return False
    return is_first_name(head) and "'" not in head and "’" not in head


def _surname_token(word: str) -> bool:
    if not is_title_case(word):
        return False
    low = word.lower()
    return low not in COMMON_WORDS or low in SURNAME_WORDS


def _initial(text: str, start: int, end: int) -> bool:
    return end - start == 1 and text[start].isupper() and text[end : end + 1] == "."


def _extend(text: str, words: list[re.Match[str]], i: int, end: int) -> int:
    """Extend a name that currently ends at word ``i`` / offset ``end``."""
    extended = 0
    while extended < 2 and i + 1 < len(words):
        cur, nxt = words[i], words[i + 1]
        if _strip_possessive(cur.group(0)) != cur.group(0):
            break  # "Dana's Kim" is not a full name
        gap = text[end : nxt.start()]
        cur_is_initial = _initial(text, cur.start(), cur.end())
        if gap != " " and not (cur_is_initial and gap == ". "):
            break
        word = _strip_possessive(nxt.group(0))
        nxt_is_initial = _initial(text, nxt.start(), nxt.end())
        if not (nxt_is_initial or _surname_token(word)):
            break
        if extended == 1 and not (cur_is_initial or _first_name_token(cur.group(0))):
            break  # a third token only after a middle name or initial
        i += 1
        end = nxt.start() + (len(word) + 1 if nxt_is_initial else len(word))
        extended += 1
        if nxt_is_initial and text[end - 1] == ".":
            # Do not swallow the period of an initial that ends the name.
            follow = i + 1 < len(words) and text[end : words[i + 1].start()] == " "
            if not follow or not _surname_token(_strip_possessive(words[i + 1].group(0))):
                end -= 1
                break
    return end


def detect_names(text: str) -> list[Span]:
    """Return PERSON spans found by the dictionary/honorific rules (``source="names"``)."""
    words = list(WORD_RE.finditer(text))
    spans: list[Span] = []
    covered_until = -1
    for i, m in enumerate(words):
        if m.start() < covered_until:
            continue
        word = _strip_possessive(m.group(0))
        start = None
        idx = i
        if _first_name_token(word):
            start = m.start()
        elif word in HONORIFICS and i + 1 < len(words):
            nxt = words[i + 1]
            gap = text[m.end() : nxt.start()]
            cand = _strip_possessive(nxt.group(0))
            if re.fullmatch(r"\.?[ \t]+", gap) and (
                _first_name_token(cand) or _surname_token(cand)
            ):
                start, idx, word = nxt.start(), i + 1, cand
        if start is None:
            continue
        end = _extend(text, words, idx, start + len(word))
        spans.append(Span(start, end, EntityType.PERSON, text[start:end], source="names"))
        covered_until = end
    return spans
