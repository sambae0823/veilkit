"""Core replacement: reserved-range fakes, consistent mapping, levels, Anonymizer API."""

from __future__ import annotations

import re

import pytest

from veilkit import Anonymizer, anonymize
from veilkit.detectors.regex import detect_regex
from veilkit.luhn import luhn_valid
from veilkit.replace import fakes
from veilkit.replace.generalize import generalize_date, mask_digits, money_range
from veilkit.replace.levels import LEVELS, apply_level
from veilkit.replace.mapping import Mapper
from veilkit.types import EntityType as T
from veilkit.types import Span

SEEDS = range(0, 4000, 37)


# --- reserved ranges ---------------------------------------------------------


def _phone_ok(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    if len(digits) == 11:
        assert digits[0] == "1"
        digits = digits[1:]
    return len(digits) == 10 and digits[3:6] == "555" and digits[6:8] == "01"


def _ip_ok(value: str) -> bool:
    net, _, host = value.rpartition(".")
    return net in ("192.0.2", "198.51.100", "203.0.113") and 1 <= int(host) <= 254


@pytest.mark.parametrize("seed", SEEDS)
def test_generators_use_reserved_ranges(seed):
    assert fakes.fake_email(seed).endswith(".example")
    assert ".example" in fakes.fake_url(seed, "https://acme.com/x/1")
    assert _phone_ok(fakes.fake_phone(seed, "(415) 555-2671"))
    assert _phone_ok(fakes.fake_phone(seed, "+44 20 7946 0958"))
    assert fakes.fake_ssn(seed).startswith("000-")
    card = re.sub(r"\D", "", fakes.fake_credit_card(seed, "4111 1111 1111 1111"))
    assert card.startswith("400000") and len(card) == 16 and luhn_valid(card)
    assert _ip_ok(fakes.fake_ip(seed))
    assert "EXAMPLE" in fakes.fake_api_key(seed, "sk_live_abcdefghijklmnop1234")
    assert fakes.fake_org(seed).isalpha()


def test_generator_for():
    assert fakes.generator_for(T.SSN) is fakes.fake_ssn
    with pytest.raises(KeyError):
        fakes.generator_for(T.PERSON)


def test_fake_shapes_mirror_original():
    assert re.fullmatch(r"\(\d{3}\) 555-01\d\d", fakes.fake_phone(5, "(415) 555-2671"))
    card = fakes.fake_credit_card(5, "4111-1111-1111-1111")
    assert re.fullmatch(r"\d{4}-\d{4}-\d{4}-\d{4}", card)
    assert fakes.fake_api_key(5, "AKIAABCDEFGHIJKLMNOP").startswith("AKIAEXAMPLE")
    assert len(fakes.fake_api_key(5, "AKIAABCDEFGHIJKLMNOP")) == 20
    assert len(fakes.fake_number_id(5, "48213377")) == 8


@pytest.mark.parametrize(
    ("etype", "original"),
    [
        (T.EMAIL, "dana.kim@globex.com"),
        (T.URL, "https://globex.com/users/dana"),
        (T.PHONE, "415-555-2671"),
        (T.SSN, "123-45-6789"),
        (T.CREDIT_CARD, "4111 1111 1111 1111"),
        (T.IP_ADDRESS, "10.20.30.40"),
        (T.API_KEY, "ghp_abcdefghijklmnopqrstuvwxyz0123456789"),
        (T.HANDLE, "@dana.kim"),
    ],
)
def test_mapper_fakes_are_in_reserved_ranges(etype, original):
    fake = Mapper("salt").fake(etype, original)
    assert fake != original
    if etype in (T.EMAIL, T.URL):
        assert ".example" in fake
    elif etype is T.PHONE:
        assert _phone_ok(fake)
    elif etype is T.SSN:
        assert fake.startswith("000-")
    elif etype is T.CREDIT_CARD:
        assert fake.replace(" ", "").startswith("400000")
    elif etype is T.IP_ADDRESS:
        assert _ip_ok(fake)
    elif etype is T.API_KEY:
        assert fake.startswith("ghp_EXAMPLE")


# --- consistent mapping ------------------------------------------------------


def test_name_email_handle_map_to_same_fake_person():
    m = Mapper("s")
    full = m.fake(T.PERSON, "Dana Kim")
    first, last = full.split()
    assert m.fake(T.PERSON, "Dana") == first
    assert m.fake(T.PERSON, "DANA KIM") == full.upper()
    assert m.fake(T.HANDLE, "@dana.kim") == f"@{first.lower()}.{last.lower()}"
    email = m.fake(T.EMAIL, "dana.kim@globex.example")
    org = m.fake(T.ORG, "Globex")
    assert email == f"{first.lower()}.{last.lower()}@{org.lower()}.example"
    assert m.fake(T.ORG, "GLOBEX Inc.") == f"{org.upper()} Inc."


def test_case_style_preserved():
    m = Mapper("s")
    title = m.fake(T.PERSON, "Dana")
    assert m.fake(T.PERSON, "dana") == title.lower()
    assert m.fake(T.PERSON, "DANA") == title.upper()


def test_mapping_is_injective_and_never_identity():
    m = Mapper("s")
    tokens = [f"Name{chr(97 + i)}{chr(97 + j)}" for i in range(26) for j in range(26)]
    fakes_out = [m.fake(T.PERSON, t) for t in tokens]
    assert len(set(fakes_out)) == len(tokens)
    assert all(f.casefold() != t.casefold() for f, t in zip(fakes_out, tokens, strict=True))
    ips = [f"10.0.{i}.{j}" for i in range(3) for j in range(1, 200)]
    ip_fakes = [m.fake(T.IP_ADDRESS, ip) for ip in ips]
    assert len(set(ip_fakes)) == len(ips)


def test_observed_originals_are_never_used_as_fakes():
    canary = "192.0.2.1"
    for salt in map(str, range(30)):
        m = Mapper(salt)
        m.observe(T.IP_ADDRESS, canary)
        fakes_out = [m.fake(T.IP_ADDRESS, f"10.0.0.{i}") for i in range(1, 60)]
        assert not any(canary in f for f in fakes_out)


def test_same_salt_is_deterministic_and_salts_differ():
    assert Mapper("a").fake(T.PERSON, "Dana Kim") == Mapper("a").fake(T.PERSON, "Dana Kim")
    outs = {Mapper(str(i)).fake(T.EMAIL, "dana.kim@globex.example") for i in range(5)}
    assert len(outs) > 1


def test_default_salt_is_random():
    outs = {Mapper().fake(T.SSN, "123-45-6789") for _ in range(5)}
    assert len(outs) > 1


def test_placeholders_and_mapping():
    m = Mapper("s")
    assert m.placeholder(T.PERSON, "Dana Kim") == "[PERSON_1]"
    assert m.placeholder(T.PERSON, "Sam Ortiz") == "[PERSON_2]"
    assert m.placeholder(T.PERSON, "dana  kim") == "[PERSON_1]"
    assert m.placeholder(T.PHONE, "(415) 555-2671") == m.placeholder(T.PHONE, "415.555.2671")
    m.fake(T.EMAIL, "a.b@c.example")
    mapping = m.mapping()
    assert mapping["PERSON"]["Dana Kim"] == "[PERSON_1]"
    assert "a.b@c.example" in mapping["EMAIL"]


# --- generalization ----------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [("2025-11-24", "November 2025"), ("11/24/2025", "November 2025"), ("1/5/25", "January 2025"),
     ("Nov 24, 2025", "November 2025"), ("24 November 2025", "November 2025")],
)  # fmt: skip
def test_generalize_date(value, expected):
    assert generalize_date(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [("$12,500", "$10k–$100k"), ("$1.5M", "$1M–$10M"), ("€300", "€100–€1k"),
     ("USD 1,200", "USD 1k–10k"), ("40 GBP", "10–100 GBP"), ("$0.50", "$0–$1")],
)  # fmt: skip
def test_money_range(value, expected):
    assert money_range(value) == expected


def test_mask_digits():
    assert mask_digits("48213377") == "******77"


# --- levels -------------------------------------------------------------------

TEXT = (
    "Hi Dana Kim, ping @dana.kim or dana.kim@globex.example. Card 4111 1111 1111 1111, "
    "SSN 123-45-6789, IP 10.1.2.3, call (415) 555-2671 on Nov 24, 2025 about $12,500 "
    "for order 48213377. Thanks, Dana"
)
SECRETS = ["Dana", "Kim", "dana.kim", "4111 1111", "123-45-6789", "10.1.2.3", "555-2671",
           "48213377", "globex"]  # fmt: skip


def test_levels_table():
    assert LEVELS == {1: "pseudonymize", 2: "generalize", 3: "mask"}


def test_level1_pseudonymizes_shifts_dates_and_keeps_amounts():
    out = anonymize(TEXT, level=1, salt="s")
    for secret in SECRETS:
        assert secret not in out
    assert "Nov 24, 2025" not in out
    assert "$12,500" not in out and re.search(r"about \$\d{1,2},\d{3} for", out)
    assert re.search(r"Hi (\w+) \w+, .* Thanks, \1$", out)


def test_level2_generalizes():
    out = anonymize(TEXT, level=2, salt="s")
    for secret in SECRETS:
        assert secret not in out
    assert "November 2025" in out and "$10k–$100k" in out
    assert re.search(r"order \*{6}\d\d", out)


def test_level3_masks_with_numbered_placeholders():
    out = anonymize(TEXT, level=3, salt="s")
    assert out.startswith("Hi [PERSON_1], ping [HANDLE_1] or [EMAIL_1].")
    assert "[DATE_1]" in out and "[MONEY_1]" in out and "[NUMBER_ID_1]" in out
    assert out.endswith("Thanks, [PERSON_2]")
    assert not detect_regex(out)


def test_apply_level_rejects_bad_level_and_mismatched_spans():
    with pytest.raises(ValueError):
        apply_level("x", [], 4, Mapper("s"))
    with pytest.raises(ValueError):
        apply_level("abc", [Span(0, 1, T.PERSON, "z")], 1, Mapper("s"))


# --- Anonymizer API -------------------------------------------------------------


def test_same_salt_gives_byte_identical_output():
    texts = [TEXT, "Sam Ortiz (sam.ortiz@initech.example) met Dana Kim at 192.0.2.4."]
    a = Anonymizer(level=1, salt="k").fit(texts)
    b = Anonymizer(level=1, salt="k").fit(texts)
    assert [a.anonymize(t) for t in texts] == [b.anonymize(t) for t in texts]
    assert a.mapping() == b.mapping()


def test_anonymizer_consistent_across_documents():
    texts = ["Ticket from dana.kim@globex.example", "Dana Kim called again", "cc @dana.kim"]
    anon = Anonymizer(level=1, salt="k").fit(texts)
    outs = [anon.anonymize(t) for t in texts]
    person = anon.mapping()["PERSON"]["Dana Kim"]
    first, last = person.split()
    assert f"{first.lower()}.{last.lower()}@" in outs[0]
    assert outs[1] == f"{person} called again"
    assert outs[2] == f"cc @{first.lower()}.{last.lower()}"


def test_anonymize_with_spans_returns_original_spans():
    anon = Anonymizer(level=3, salt="k")
    out, spans = anon.anonymize_with_spans("mail dana@globex.example")
    assert out == "mail [EMAIL_1]"
    assert [(s.start, s.end, s.text) for s in spans] == [(5, 24, "dana@globex.example")]


def test_anonymizer_gazetteer(tmp_path):
    path = tmp_path / "g.txt"
    path.write_text("Bluebird\n", encoding="utf-8")
    out = Anonymizer(level=1, salt="k", gazetteer=path).anonymize("Bluebird ships")
    assert "Bluebird" not in out and out.endswith(" ships")
    out3 = anonymize("Bluebird ships", level=3, gazetteer=[(T.CUSTOM, "bluebird")])
    assert out3 == "[CUSTOM_1] ships"


def test_anonymizer_validates_arguments():
    with pytest.raises(ValueError):
        Anonymizer(level=4)
    with pytest.raises(ValueError):
        Anonymizer(detector="nope")
