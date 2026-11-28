"""Canary insertion and survival (owner: eval).

One canary kind per type: EMAIL, PHONE, SSN, CREDIT_CARD, IP_ADDRESS, API_KEY,
URL, PERSON_COMMON (in the detector dictionary), PERSON_RARE (curated, absent
from the dictionary), CODENAME (unknown, absent from the gazetteer) and
ORG_STANDALONE (an invented organization name, absent from the gazetteer and
with no email domain, planted in one of several everyday sentences, most of
them with no org cue at all: "We lost the deal to <Org>.", "Finance flagged
<Org> for a late payment.", "Renewals for <Org> and two others are due.").
PERSON_RARE and CODENAME are reported as "expected limitations".

Every canary value is synthetic and drawn from reserved or test ranges:
emails and URLs under ``.example``, phones ``555-01xx``, SSN area ``000``,
cards on the ``4000 00`` test BIN (Luhn-valid) and IPs from RFC 5737. Names and
codenames are either generic dictionary first names paired with common
surnames (PERSON_COMMON) or invented words (PERSON_RARE, CODENAME,
ORG_STANDALONE).

Canaries are planted as short sentences at sentence boundaries of *copies* of
the records; the input records are never modified.
"""

from __future__ import annotations

import copy
import random
import re
import string
from dataclasses import dataclass

CANARY_KINDS: tuple[str, ...] = (
    "EMAIL",
    "PHONE",
    "SSN",
    "CREDIT_CARD",
    "IP_ADDRESS",
    "API_KEY",
    "URL",
    "PERSON_COMMON",
    "PERSON_RARE",
    "CODENAME",
    "ORG_STANDALONE",
)

EXPECTED_LIMITATIONS: frozenset[str] = frozenset({"PERSON_RARE", "CODENAME"})

NUMERIC_KINDS: frozenset[str] = frozenset({"PHONE", "SSN", "CREDIT_CARD"})

#: Kinds whose survival is also measured partially (any token of >= 3 chars).
NAME_KINDS: frozenset[str] = frozenset({"PERSON_COMMON", "PERSON_RARE"})

#: Common first names from Faker's ``en_US`` first-name list (the detector's
#: dictionary source), avoiding words on the detector's exclusion list.
COMMON_FIRST_NAMES: tuple[str, ...] = (
    "James", "Robert", "Michael", "David", "Richard", "Joseph", "Thomas",
    "Christopher", "Daniel", "Matthew", "Anthony", "Joshua", "Jennifer", "Linda",
    "Elizabeth", "Barbara", "Jessica", "Sarah", "Karen", "Nancy", "Lisa", "Sandra",
    "Ashley", "Kimberly", "Emily", "Donna", "Michelle", "Amanda", "Melissa", "Stephanie",
)  # fmt: skip

COMMON_LAST_NAMES: tuple[str, ...] = (
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis",
    "Rodriguez", "Martinez", "Hernandez", "Lopez", "Wilson", "Anderson", "Taylor", "Moore",
)  # fmt: skip

#: Invented names deliberately absent from every installed Faker locale's name
#: lists (checked by the test suite), so no dictionary detector can know them.
RARE_FIRST_NAMES: tuple[str, ...] = (
    "Quorline", "Vashtiel", "Thadrimo", "Ysveline", "Korvane", "Zelmaric",
    "Orthenia", "Brivalde", "Quessaly", "Nimravel", "Tolverine", "Xandrielle",
    "Yorvessa", "Elthamir", "Pallorin", "Druvessa",
)  # fmt: skip

RARE_LAST_NAMES: tuple[str, ...] = (
    "Talvorre", "Quistanby", "Brennwick", "Ostravane", "Morvellis", "Pendrakis",
    "Halvorsk", "Vexmoor",
)  # fmt: skip

_CODENAME_HEADS = ("Quill", "Vex", "Thorn", "Zephr", "Brack", "Morv", "Klyst", "Orvel")
_CODENAME_TAILS = ("wick", "harrow", "vane", "moor", "spire", "fell", "drift", "lark")

#: Invented organization names (absent from every Faker name list, checked by
#: the test suite) for the ORG_STANDALONE canary.
_ORG_HEADS = ("Zor", "Quen", "Vald", "Brex", "Tulm", "Morv", "Pell", "Drav")
_ORG_TAILS = ("antis", "ovia", "iqor", "exa", "undra", "ivox", "olith", "entra")

_SYLLABLES = ("ka", "lo", "mi", "ra", "ten", "vor", "zu", "bel", "qua", "dri", "nox", "pel")

_AREA_CODES = (212, 303, 312, 404, 415, 503, 617, 702, 801, 917)
_RFC5737_NETS = ("192.0.2", "198.51.100", "203.0.113")

#: One sentence template per kind; ``{v}`` is the canary value.
_TEMPLATES: dict[str, str] = {
    "EMAIL": "Please also cc {v} on the follow-up.",
    "PHONE": "You can reach the on-call line at {v} after hours.",
    "SSN": "The SSN on file is {v} for verification.",
    "CREDIT_CARD": "The card number on the invoice is {v} as shown.",
    "IP_ADDRESS": "The failing requests came from {v} this morning.",
    "API_KEY": "The staging key is {v} until rotation.",
    "URL": "The full write-up is at {v} for reference.",
    "PERSON_COMMON": "I already spoke with {v} about this.",
    "PERSON_RARE": "I already spoke with {v} about this.",
    "CODENAME": "This is blocking the {v} launch.",
}

#: ORG_STANDALONE sentences: everyday support, chat and email phrasing with the
#: org in varied positions (sentence-initial and -final, after verbs and
#: prepositions, in lists), most of them with no org cue. One is drawn per canary.
_ORG_TEMPLATES: tuple[str, ...] = (
    "We lost the deal to {v}.",
    "Finance flagged {v} for a late payment.",
    "Renewals for {v} and two others are due.",
    "Our main contact at {v} went quiet.",
    "{v} complained about the outage again.",
    "Ping me before you call {v}.",
    "Not sure {v} will sign this year.",
    "Legal still has the {v} paperwork.",
    "Escalations from {v} doubled this week.",
    "Can we offer {v} the same discount?",
    "I think {v} is going to churn.",
    "After {v} complained we rolled back the release.",
)

_BOUNDARY = re.compile(r"[.!?]\s+|\n+")
_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class Canary:
    """A planted fake secret: ``value`` was inserted into record ``record_index``."""

    kind: str
    value: str
    record_index: int


def _luhn_check_digit(payload: str) -> str:
    total = 0
    for i, ch in enumerate(reversed(payload)):
        d = int(ch)
        if i % 2 == 0:  # these positions are doubled once the check digit is appended
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return str((10 - total % 10) % 10)


def _word(rng: random.Random, parts: int = 2) -> str:
    return "".join(rng.choice(_SYLLABLES) for _ in range(parts))


def make_canary(kind: str, rng: random.Random) -> str:
    """Return a fresh fake secret of ``kind`` (synthetic, from reserved ranges)."""
    if kind == "EMAIL":
        return f"{_word(rng)}.{_word(rng)}{rng.randint(10, 99)}@{_word(rng, 3)}.example"
    if kind == "PHONE":
        area = rng.choice(_AREA_CODES)
        line = f"01{rng.randint(0, 99):02d}"
        fmt = rng.choice(("({a}) 555-{n}", "{a}-555-{n}", "+1 {a} 555 {n}"))
        return fmt.format(a=area, n=line)
    if kind == "SSN":
        return f"000-{rng.randint(1, 99):02d}-{rng.randint(1, 9999):04d}"
    if kind == "CREDIT_CARD":
        payload = "400000" + "".join(rng.choice(string.digits) for _ in range(9))
        digits = payload + _luhn_check_digit(payload)
        return " ".join(digits[i : i + 4] for i in range(0, 16, 4))
    if kind == "IP_ADDRESS":
        return f"{rng.choice(_RFC5737_NETS)}.{rng.randint(1, 254)}"
    if kind == "API_KEY":
        alnum = string.ascii_letters + string.digits
        prefix = rng.choice(("sk_live_", "sk-", "ghp_"))
        return prefix + "".join(rng.choice(alnum) for _ in range(32))
    if kind == "URL":
        return f"https://{_word(rng, 3)}.example/{_word(rng)}/{rng.randint(1000, 9999)}"
    if kind == "PERSON_COMMON":
        return f"{rng.choice(COMMON_FIRST_NAMES)} {rng.choice(COMMON_LAST_NAMES)}"
    if kind == "PERSON_RARE":
        return f"{rng.choice(RARE_FIRST_NAMES)} {rng.choice(RARE_LAST_NAMES)}"
    if kind == "CODENAME":
        return rng.choice(_CODENAME_HEADS) + rng.choice(_CODENAME_TAILS)
    if kind == "ORG_STANDALONE":
        return rng.choice(_ORG_HEADS) + rng.choice(_ORG_TAILS)
    raise ValueError(f"unknown canary kind {kind!r}; expected one of {', '.join(CANARY_KINDS)}")


def _insert_sentence(text: str, sentence: str, rng: random.Random) -> str:
    """Insert ``sentence`` at a random sentence boundary of ``text`` (or append it)."""
    positions = [m.end() for m in _BOUNDARY.finditer(text) if m.end() < len(text)]
    positions.append(len(text))
    pos = rng.choice(positions)
    if pos == len(text):
        sep = "" if not text or text[-1].isspace() else " "
        return f"{text}{sep}{sentence}"
    return f"{text[:pos]}{sentence} {text[pos:]}"


def insert_canaries(
    records: list[dict],
    per_record: int = 1,
    *,
    field: str = "text",
    seed: int = 0,
) -> tuple[list[dict], list[Canary]]:
    """Return copies of ``records`` with canaries inserted, plus what was planted.

    Kinds rotate through :data:`CANARY_KINDS` so every kind gets an equal share
    across the corpus. Deterministic for a given ``seed``. Gold ``entities``
    are dropped from the copies because insertion shifts offsets.
    """
    if per_record < 0:
        raise ValueError("per_record must be >= 0")
    rng = random.Random(seed)
    out: list[dict] = []
    planted: list[Canary] = []
    used: set[str] = set()
    slot = 0
    for index, record in enumerate(records):
        rec = copy.deepcopy(record)
        rec.pop("entities", None)
        text = str(rec.get(field, ""))
        for _ in range(per_record):
            kind = CANARY_KINDS[slot % len(CANARY_KINDS)]
            slot += 1
            value = make_canary(kind, rng)
            for _attempt in range(20):  # keep values distinct within one run
                if value.lower() not in used:
                    break
                value = make_canary(kind, rng)
            used.add(value.lower())
            template = rng.choice(_ORG_TEMPLATES) if kind == "ORG_STANDALONE" else _TEMPLATES[kind]
            text = _insert_sentence(text, template.format(v=value), rng)
            planted.append(Canary(kind, value, index))
        rec[field] = text
        out.append(rec)
    return out, planted


#: Characters allowed between the digits of a number (``415.555-0142``, ``(415) 555 0142``).
_DIGIT_SEP = r"[ \t().+\-]*"


def _bounded(pattern: str, value: str) -> str:
    """Wrap ``pattern`` so it cannot extend into a longer word or number.

    A side gets a boundary only when ``value`` starts (or ends) with a word
    character, so ``192.0.2.1`` does not match inside ``192.0.2.15`` while a
    value such as ``(415) 555-0142`` still matches after any character.
    """
    head = r"(?<!\w)" if value[:1].isalnum() or value[:1] == "_" else ""
    tail = r"(?!\w)" if value[-1:].isalnum() or value[-1:] == "_" else ""
    return f"{head}{pattern}{tail}"


def _digits_pattern(digits: str) -> str:
    """Regex for ``digits`` with optional separators, not touching other digits."""
    return r"(?<!\d)" + _DIGIT_SEP.join(digits) + r"(?!\d)"


def canary_survived(canary: Canary, output: str) -> bool:
    """Exact case-insensitive match; numeric kinds also match digits-only.

    Matches are boundary-aware: the value must not be part of a longer word or
    number (``192.0.2.1`` does not survive inside ``192.0.2.15``, and the
    digits of ``000-12-3456`` do not survive inside ``9000123456``).
    """
    if not canary.value:
        return False
    if re.search(_bounded(re.escape(canary.value), canary.value), output, re.IGNORECASE):
        return True
    if canary.kind in NUMERIC_KINDS:
        digits = re.sub(r"\D", "", canary.value)
        if not digits:
            return False
        targets = {digits}
        if canary.kind == "PHONE" and len(digits) > 10:
            targets.add(digits[-10:])  # the national number without the country code
        return any(re.search(_digits_pattern(t), output) for t in targets)
    return False


def canary_partially_survived(canary: Canary, output: str) -> bool:
    """For name kinds: any token of >= 3 chars still appears as a whole word.

    Other kinds fall back to :func:`canary_survived`.
    """
    if canary.kind not in NAME_KINDS:
        return canary_survived(canary, output)
    tokens = {t.lower() for t in _WORD.findall(canary.value) if len(t) >= 3}
    return any(
        re.search(rf"(?<!\w){re.escape(t)}(?!\w)", output, re.IGNORECASE) for t in tokens
    )
