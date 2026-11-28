"""Canary generation, insertion and survival logic (eval task). All data synthetic."""

from __future__ import annotations

import importlib
import ipaddress
import pkgutil
import random
import re
from urllib.parse import urlparse

import pytest

from veilkit.eval.canaries import (
    CANARY_KINDS,
    COMMON_FIRST_NAMES,
    EXPECTED_LIMITATIONS,
    RARE_FIRST_NAMES,
    RARE_LAST_NAMES,
    Canary,
    canary_partially_survived,
    canary_survived,
    insert_canaries,
    make_canary,
)

RFC5737 = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")]


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def _faker_name_lists() -> set[str]:
    """Every first/last name in every installed Faker person locale, lower-cased."""
    import faker.providers.person as person

    names: set[str] = set()
    for info in pkgutil.iter_modules(person.__path__):
        try:
            module = importlib.import_module(f"faker.providers.person.{info.name}")
        except Exception:
            continue
        provider = getattr(module, "Provider", None)
        if provider is None:
            continue
        for attr in dir(provider):
            if attr.startswith(("first_name", "last_name")):
                value = getattr(provider, attr)
                if isinstance(value, (list, tuple, dict, set, frozenset)):
                    names |= {str(v).lower() for v in value}
    return names


def test_kinds_and_expected_limitations():
    assert set(CANARY_KINDS) == {
        "EMAIL", "PHONE", "SSN", "CREDIT_CARD", "IP_ADDRESS", "API_KEY", "URL",
        "PERSON_COMMON", "PERSON_RARE", "CODENAME", "ORG_STANDALONE",
    }  # fmt: skip
    assert {"PERSON_RARE", "CODENAME"} == EXPECTED_LIMITATIONS


@pytest.mark.parametrize("seed", range(25))
def test_canary_values_use_reserved_ranges(seed):
    rng = random.Random(seed)
    email = make_canary("EMAIL", rng)
    assert re.fullmatch(r"[a-z]+\.[a-z]+\d\d@[a-z]+\.example", email)

    phone = make_canary("PHONE", rng)
    assert re.search(r"555[ -]01\d\d$", phone)

    ssn = make_canary("SSN", rng)
    assert re.fullmatch(r"000-\d\d-\d{4}", ssn)

    card = make_canary("CREDIT_CARD", rng)
    digits = card.replace(" ", "")
    assert len(digits) == 16 and digits.startswith("400000") and _luhn_ok(digits)

    ip = ipaddress.ip_address(make_canary("IP_ADDRESS", rng))
    assert any(ip in net for net in RFC5737)

    url = urlparse(make_canary("URL", rng))
    assert url.scheme == "https" and url.hostname.endswith(".example")

    key = make_canary("API_KEY", rng)
    assert key.startswith(("sk_live_", "sk-", "ghp_")) and len(key) >= 32

    first, _last = make_canary("PERSON_COMMON", rng).split()
    assert first in COMMON_FIRST_NAMES
    rare_first, rare_last = make_canary("PERSON_RARE", rng).split()
    assert rare_first in RARE_FIRST_NAMES and rare_last in RARE_LAST_NAMES
    assert re.fullmatch(r"[A-Z][a-z]+", make_canary("CODENAME", rng))


def test_make_canary_rejects_unknown_kind():
    with pytest.raises(ValueError, match="unknown canary kind"):
        make_canary("PASSPORT", random.Random(0))


def test_common_names_are_in_the_faker_dictionary():
    from faker.providers.person.en_US import Provider

    dictionary = set(Provider.first_names)
    assert set(COMMON_FIRST_NAMES) <= dictionary


def test_rare_names_are_absent_from_every_installed_faker_list():
    known = _faker_name_lists()
    assert len(known) > 1000  # sanity: the lists were actually found
    leaked = {n for n in (*RARE_FIRST_NAMES, *RARE_LAST_NAMES) if n.lower() in known}
    assert not leaked


def test_insert_canaries_copies_and_rotates_kinds():
    records = [{"id": i, "text": f"Ticket {i}. The export failed again.", "entities": []}
               for i in range(12)]
    snapshot = [dict(r) for r in records]
    copies, planted = insert_canaries(records, per_record=2, seed=7)

    assert records == snapshot  # inputs untouched
    assert len(copies) == 12 and len(planted) == 24
    assert [c.kind for c in planted[: len(CANARY_KINDS)]] == list(CANARY_KINDS)
    for canary in planted:
        assert canary.value in copies[canary.record_index]["text"]
    assert all("entities" not in c for c in copies)
    assert all(c["id"] == r["id"] for c, r in zip(copies, records, strict=True))
    assert len({c.value.lower() for c in planted}) == len(planted)


def test_insert_canaries_is_deterministic_and_respects_field():
    records = [{"body": "First line.\nSecond line."} for _ in range(3)]
    a = insert_canaries(records, field="body", seed=3)
    b = insert_canaries(records, field="body", seed=3)
    c = insert_canaries(records, field="body", seed=4)
    assert a == b
    assert a != c
    assert all("text" not in r for r in a[0])


def test_insert_canaries_zero_and_negative():
    records = [{"text": "hello"}]
    copies, planted = insert_canaries(records, per_record=0)
    assert copies == records and planted == []
    with pytest.raises(ValueError):
        insert_canaries(records, per_record=-1)


def test_insert_canaries_handles_empty_text():
    copies, planted = insert_canaries([{"text": ""}], seed=1)
    assert planted[0].value in copies[0]["text"]


def test_survival_is_case_insensitive_substring():
    canary = Canary("EMAIL", "kalo.mira42@tenvor.example", 0)
    assert canary_survived(canary, "cc KALO.MIRA42@TENVOR.EXAMPLE please")
    assert not canary_survived(canary, "cc fake.person@other.example please")


@pytest.mark.parametrize(
    ("value", "output", "expected"),
    [
        ("(415) 555-0142", "call 4155550142 now", True),
        ("(415) 555-0142", "call 415.555.0142 now", True),
        ("+1 415 555 0142", "call (415) 555-0142", True),
        ("(415) 555-0142", "call (415) 555-0199", False),
        ("(415) 555-0142", "room 415, floor 555, desk 0142", False),
    ],
)
def test_phone_survival_after_digit_normalization(value, output, expected):
    assert canary_survived(Canary("PHONE", value, 0), output) is expected


def test_ssn_and_card_digit_normalization():
    ssn = Canary("SSN", "000-12-3456", 0)
    assert canary_survived(ssn, "ssn 000123456")
    assert canary_survived(ssn, "ssn 000 12 3456")
    assert not canary_survived(ssn, "codes 000 and 123456")
    card = Canary("CREDIT_CARD", "4000 0012 3456 7899", 0)
    assert canary_survived(card, "card 4000-0012-3456-7899 declined")
    assert not canary_survived(card, "card 4000 0099 9999 9999 declined")


def test_non_numeric_kinds_do_not_use_digit_normalization():
    ip = Canary("IP_ADDRESS", "192.0.2.15", 0)
    assert canary_survived(ip, "from 192.0.2.15")
    assert not canary_survived(ip, "from 1920215")


def test_partial_survival_for_names():
    canary = Canary("PERSON_RARE", "Quorline Talvorre", 0)
    assert not canary_survived(canary, "I spoke with Quorline Smith.")
    assert canary_partially_survived(canary, "I spoke with Quorline Smith.")
    assert canary_partially_survived(canary, "talvorre was there")
    assert not canary_partially_survived(canary, "Quorlinesque Talvorrex")
    assert canary_partially_survived(canary, "I spoke with Quorline Talvorre.")


def test_partial_survival_ignores_short_tokens():
    canary = Canary("PERSON_COMMON", "Al Ng", 0)
    assert not canary_partially_survived(canary, "Al Ng was here")


def test_partial_survival_falls_back_for_non_name_kinds():
    canary = Canary("SSN", "000-12-3456", 0)
    assert canary_partially_survived(canary, "000123456")
    assert not canary_partially_survived(canary, "000-99-0000")


@pytest.mark.parametrize(
    ("kind", "value", "output", "expected"),
    [
        # A canary does not "survive" inside a longer value.
        ("IP_ADDRESS", "192.0.2.1", "from 192.0.2.15 today", False),
        ("IP_ADDRESS", "192.0.2.1", "from 1192.0.2.1 today", False),
        ("IP_ADDRESS", "192.0.2.1", "from 192.0.2.1.", True),
        ("IP_ADDRESS", "192.0.2.1", "(192.0.2.1)", True),
        ("URL", "https://ab.example/x/1234", "see https://ab.example/x/12345", False),
        ("URL", "https://ab.example/x/1234", "see https://ab.example/x/1234.", True),
        ("EMAIL", "kalo.mira42@tenvor.example", "xkalo.mira42@tenvor.example", False),
        ("EMAIL", "kalo.mira42@tenvor.example", "<kalo.mira42@tenvor.example>", True),
        ("CODENAME", "Thornwick", "the Thornwicks launch", False),
        ("CODENAME", "Thornwick", "the thornwick launch", True),
        ("API_KEY", "sk-abc123", "key sk-abc1234", False),
        # Numeric kinds: the digits-only match is boundary-aware too.
        ("SSN", "000-12-3456", "id 9000123456", False),
        ("SSN", "000-12-3456", "id 0001234567", False),
        ("SSN", "000-12-3456", "id 000123456.", True),
        ("PHONE", "(415) 555-0142", "call 4155550142 3", True),
        ("PHONE", "(415) 555-0142", "ext 41555501425", False),
        ("CREDIT_CARD", "4000 0012 3456 7899", "ref 40000012345678990", False),
    ],
)
def test_survival_respects_word_and_number_boundaries(kind, value, output, expected):
    assert canary_survived(Canary(kind, value, 0), output) is expected
