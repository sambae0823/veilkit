"""Keyed fake generators drawing only from reserved/test ranges (owner: core).

Every generator takes a deterministic ``seed`` (derived by the
:class:`~priveil.replace.mapping.Mapper` from ``HMAC(salt, type|value)``) and
returns a value that cannot be real:

* emails and URLs under the ``.example`` TLD (RFC 2606)
* phones with exchange ``555`` and line ``01xx``
* SSNs with area ``000``
* credit cards with test BIN ``4000 00...``, Luhn-valid
* IPv4 from RFC 5737 (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24)
* org names invented from built-in syllables (not real brands)

Generators are pure functions of ``seed``: consecutive seeds walk the value
space, which the mapper uses to probe for an unused fake.
"""

from __future__ import annotations

import hashlib
import importlib
import re
from collections.abc import Callable
from functools import lru_cache

from priveil.detectors._words import COMMON_WORDS
from priveil.luhn import luhn_check_digit
from priveil.types import EntityType

#: Signature of a fake generator: ``(seed, original) -> fake``. ``original`` is
#: passed so generators can mirror its shape (separators, length, case).
FakeGenerator = Callable[[int, str], str]

#: The reserved top-level domain for every fake email and URL.
FAKE_TLD = "example"

#: RFC 5737 documentation networks.
IP_NETWORKS: tuple[str, ...] = ("192.0.2", "198.51.100", "203.0.113")

#: Test BIN prefix for fake cards.
CARD_PREFIX = "400000"

#: Marker embedded in every fake API key.
API_KEY_MARKER = "EXAMPLE"

#: Known API-key prefixes, longest first, kept on the fake.
API_KEY_PREFIXES: tuple[str, ...] = (
    "github_pat_",
    "sk_live_",
    "sk_test_",
    "rk_live_",
    "rk_test_",
    "sk-proj-",
    "sk-ant-",
    "xoxa-",
    "xoxb-",
    "xoxp-",
    "xoxr-",
    "xoxs-",
    "ghp_",
    "gho_",
    "ghu_",
    "ghs_",
    "ghr_",
    "AKIA",
    "ASIA",
    "AIza",
    "sk-",
)

#: Syllables for invented organization names and codenames.
SYLLABLES: tuple[str, ...] = (
    "bra", "cor", "dal", "ven", "lux", "mor", "nex", "quo", "ril", "sar",
    "tav", "vel", "wen", "zan", "kel", "dro", "fin", "gal", "hol", "jor",
    "kas", "lom", "mir", "nor", "pel", "ral", "sol", "tor", "ulm", "vor",
    "yel", "zor", "bel", "cav", "dex", "fal", "gor", "hal", "ist", "jun",
    "kor", "lan", "mav", "nol", "oth", "pra", "qui", "ros", "sil", "tre",
)  # fmt: skip
ENDINGS: tuple[str, ...] = ("a", "ex", "is", "on", "ia", "ix", "um", "era", "o", "ent")

_AREA_CODES: tuple[str, ...] = tuple(
    str(a) for a in range(201, 990) if str(a)[1:] != "11" and str(a)[1] != "9"
)


class _Stream:
    """Deterministic pseudo-random integers derived from ``seed`` via SHA-256."""

    def __init__(self, seed: int) -> None:
        self._seed = seed
        self._counter = 0
        self._buf = b""

    def _next_byte(self) -> int:
        if not self._buf:
            self._buf = hashlib.sha256(f"{self._seed}:{self._counter}".encode()).digest()
            self._counter += 1
        b, self._buf = self._buf[0], self._buf[1:]
        return b

    def below(self, n: int) -> int:
        """Return an integer in ``[0, n)``."""
        value = 0
        for _ in range(8):
            value = (value << 8) | self._next_byte()
        return value % n

    def choice(self, seq: str | tuple[str, ...]) -> str:
        return seq[self.below(len(seq))]

    def digits(self, n: int) -> str:
        return "".join(str(self.below(10)) for _ in range(n))


_LOWER = "abcdefghijklmnopqrstuvwxyz"
_DIGITS = "0123456789"


def mirror_shape(seed: int, original: str) -> str:
    """Replace letters with letters (same case) and digits with digits; keep the rest."""
    stream = _Stream(seed)
    out = []
    for ch in original:
        if ch.isdigit():
            out.append(stream.choice(_DIGITS))
        elif ch.isalpha() and ch.isascii():
            c = stream.choice(_LOWER)
            out.append(c.upper() if ch.isupper() else c)
        elif ch.isalpha():
            out.append(stream.choice(_LOWER))
        else:
            out.append(ch)
    return "".join(out)


# --- names and orgs ---------------------------------------------------------


def _pool(attrs: tuple[str, ...]) -> tuple[str, ...]:
    module = importlib.import_module("faker.providers.person.en_US")
    names: set[str] = set()
    for attr in attrs:
        for base in module.Provider.__mro__:
            value = base.__dict__.get(attr)
            if isinstance(value, (tuple, list, dict)):
                names.update(n for n in value if isinstance(n, str))
                break
    return tuple(
        sorted(n for n in names if n.isalpha() and len(n) >= 3 and n.lower() not in COMMON_WORDS)
    )


@lru_cache(maxsize=1)
def first_name_pool() -> tuple[str, ...]:
    """Fake first names (Faker en_US list, common words removed), sorted."""
    return _pool(("first_names_female", "first_names_male", "first_names"))


@lru_cache(maxsize=1)
def last_name_pool() -> tuple[str, ...]:
    """Fake last names (Faker en_US list, common words removed), sorted."""
    return _pool(("last_names",))


def fake_first_name(seed: int) -> str:
    pool = first_name_pool()
    return pool[seed % len(pool)]


def fake_last_name(seed: int) -> str:
    pool = last_name_pool()
    return pool[seed % len(pool)]


def invented_word(seed: int) -> str:
    """A pronounceable invented word from :data:`SYLLABLES`, e.g. "Velnorix"."""
    stream = _Stream(seed)
    parts = [stream.choice(SYLLABLES) for _ in range(2 + stream.below(2))]
    word = "".join(parts) + stream.choice(ENDINGS)
    return word[:1].upper() + word[1:]


def fake_org(seed: int) -> str:
    return invented_word(seed)


def fake_codename(seed: int, original: str = "") -> str:
    """Invented codename with the same number of words as ``original``."""
    n = max(1, len(original.split()))
    return " ".join(invented_word(seed + i * 7919) for i in range(n))


# --- structured types --------------------------------------------------------


def fake_email(seed: int, original: str = "") -> str:
    first = fake_first_name(seed).lower()
    last = fake_last_name(seed // 7 + 1).lower()
    return f"{first}.{last}@{fake_org(seed).lower()}.{FAKE_TLD}"


def fake_handle(seed: int, original: str = "") -> str:
    return f"@{fake_first_name(seed).lower()}.{fake_last_name(seed // 7 + 1).lower()}"


def fake_url(seed: int, original: str = "") -> str:
    m = re.match(r"(?i)(https?://|www\.)?[^/?#\s]*(.*)", original or "")
    scheme = (m.group(1) if m else None) or "https://"
    rest = m.group(2) if m else ""
    host = f"{fake_org(seed).lower()}.{FAKE_TLD}"
    if scheme.lower() == "www.":
        host = f"www.{host}"
        scheme = ""
    return f"{scheme}{host}{mirror_shape(seed, rest)}"


def phone_digits(seed: int) -> str:
    """Ten NANP digits ``AAA 555 01XX`` (fictional exchange 555, lines 0100-0199)."""
    area = _AREA_CODES[(seed // 100) % len(_AREA_CODES)]
    return f"{area}55501{seed % 100:02d}"


def format_phone(fake10: str, original: str) -> str:
    """Put ten fake digits into the digit layout of ``original`` when it fits."""
    digits = [c for c in original if c.isdigit()]
    ten = len(digits) == 10 or (len(digits) == 11 and digits[0] == "1")
    if not ten:
        prefix = "+1 " if original.strip().startswith("+") else ""
        return f"{prefix}{fake10[:3]}-{fake10[3:6]}-{fake10[6:]}"
    skip = len(digits) - 10  # keep a leading country code "1"
    out, i, seen = [], 0, 0
    for ch in original:
        if ch.isdigit():
            if seen < skip:
                out.append(ch)
            else:
                out.append(fake10[i])
                i += 1
            seen += 1
        else:
            out.append(ch)
    return "".join(out)


def fake_phone(seed: int, original: str = "") -> str:
    return format_phone(phone_digits(seed), original or "000-000-0000")


def ssn_digits(seed: int) -> str:
    """Nine digits with area ``000`` (never issued)."""
    group = seed % 99 + 1
    serial = (seed // 99) % 9999 + 1
    return f"000{group:02d}{serial:04d}"


def format_ssn(fake9: str, original: str) -> str:
    sep = next((c for c in original if not c.isdigit()), "-")
    return f"{fake9[:3]}{sep}{fake9[3:5]}{sep}{fake9[5:]}"


def fake_ssn(seed: int, original: str = "") -> str:
    return format_ssn(ssn_digits(seed), original or "000-00-0000")


def card_digits(seed: int) -> str:
    """Sixteen Luhn-valid digits on the test BIN ``400000``."""
    body = f"{CARD_PREFIX}{seed % 10**9:09d}"
    return body + luhn_check_digit(body)


def format_card(fake16: str, original: str) -> str:
    sep = next((c for c in original if not c.isdigit()), "")
    return sep.join(fake16[i : i + 4] for i in range(0, 16, 4))


def fake_credit_card(seed: int, original: str = "") -> str:
    return format_card(card_digits(seed), original)


def fake_ip(seed: int, original: str = "") -> str:
    idx = seed % (len(IP_NETWORKS) * 254)
    return f"{IP_NETWORKS[idx // 254]}.{idx % 254 + 1}"


def fake_api_key(seed: int, original: str = "") -> str:
    prefix = next((p for p in API_KEY_PREFIXES if original.startswith(p)), "")
    body = original[len(prefix) :]
    length = max(len(body), len(API_KEY_MARKER) + 8)
    tail_len = length - len(API_KEY_MARKER)
    stream = _Stream(seed)
    if body and (body.isupper() or prefix in ("AKIA", "ASIA")):
        alphabet = _LOWER.upper() + _DIGITS
    else:
        alphabet = _LOWER + _LOWER.upper() + _DIGITS
    tail = "".join(stream.choice(alphabet) for _ in range(tail_len))
    return f"{prefix}{API_KEY_MARKER}{tail}"


def fake_number_id(seed: int, original: str = "") -> str:
    n = max(len([c for c in original if c.isdigit()]), 6)
    stream = _Stream(seed)
    first = original[:1] if original[:1] == "0" else str(1 + stream.below(9))
    return first + stream.digits(n - 1)


_GENERATORS: dict[EntityType, FakeGenerator] = {
    EntityType.EMAIL: fake_email,
    EntityType.URL: fake_url,
    EntityType.PHONE: fake_phone,
    EntityType.SSN: fake_ssn,
    EntityType.CREDIT_CARD: fake_credit_card,
    EntityType.IP_ADDRESS: fake_ip,
    EntityType.API_KEY: fake_api_key,
    EntityType.NUMBER_ID: fake_number_id,
    EntityType.HANDLE: fake_handle,
    EntityType.CUSTOM: fake_codename,
}


def generator_for(entity_type: EntityType) -> FakeGenerator:
    """Return the structured-type generator for ``entity_type``.

    Raises:
        KeyError: for types without a standalone generator (PERSON and ORG
            are mapped token-wise by the mapper; DATE and MONEY are kept or
            generalized).
    """
    return _GENERATORS[EntityType(entity_type)]
