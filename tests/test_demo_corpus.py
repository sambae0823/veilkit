import ipaddress
import json
import re
from collections import Counter

import pytest

from veilkit.demo.corpus import (
    BARE_ONLY_ORGS,
    CUSTOMER_ORGS,
    DEFAULT_SEED,
    KINDS,
    STANDALONE_ORGS,
    VENDOR,
    generate_corpus,
)
from veilkit.demo.names import COMMON_FIRST_NAMES, LAST_NAMES, RARE_FIRST_NAMES
from veilkit.types import EntityType

RESERVED_NETS = [
    ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
]
API_KEY_PREFIXES = ("sk-", "sk_live_", "ghp_", "github_pat_", "AKIA", "xoxb-", "AIza")


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


@pytest.fixture(scope="module")
def corpus():
    return generate_corpus()


def _values(corpus, etype):
    return [
        r["text"][e["start"] : e["end"]]
        for r in corpus
        for e in r["entities"]
        if e["type"] == etype
    ]


def test_same_seed_gives_identical_corpus(corpus):
    assert generate_corpus(DEFAULT_SEED) == corpus
    assert json.dumps(generate_corpus(), sort_keys=True) == json.dumps(corpus, sort_keys=True)


def test_different_seed_gives_different_corpus(corpus):
    assert generate_corpus(seed=DEFAULT_SEED + 1) != corpus


def test_size_and_shape(corpus):
    assert len(corpus) == 300
    assert len(generate_corpus(n=17)) == 17
    assert len({r["id"] for r in corpus}) == len(corpus)
    kinds = Counter(r["kind"] for r in corpus)
    assert set(kinds) == set(KINDS)
    assert min(kinds.values()) >= 50
    for r in corpus:
        assert set(r) == {"id", "kind", "text", "entities"}
        assert isinstance(r["text"], str) and r["text"]
        json.dumps(r)  # JSON-serializable


def test_offsets_are_exact_sorted_and_non_overlapping(corpus):
    valid_types = {t.value for t in EntityType}
    for r in corpus:
        prev_end = 0
        for e in r["entities"]:
            assert set(e) == {"start", "end", "type"}
            assert e["type"] in valid_types
            assert 0 <= prev_end <= e["start"] < e["end"] <= len(r["text"])
            span = r["text"][e["start"] : e["end"]]
            assert span == span.strip() and span
            prev_end = e["end"]


def test_offsets_match_inserted_values(corpus):
    people_first = set(COMMON_FIRST_NAMES) | set(RARE_FIRST_NAMES)
    orgs = set(CUSTOMER_ORGS) | {VENDOR} | set(STANDALONE_ORGS) | set(BARE_ONLY_ORGS)
    for r in corpus:
        for e in r["entities"]:
            value = r["text"][e["start"] : e["end"]]
            if e["type"] == "PERSON":
                tokens = value.split()
                assert tokens[0] in people_first
                assert len(tokens) == 1 or (len(tokens) == 2 and tokens[1] in LAST_NAMES)
            elif e["type"] == "ORG":
                # a bare org name, or one with a legal suffix ("Orvantis Inc.")
                assert value in orgs or value.rsplit(" ", 1)[0] in orgs
            elif e["type"] == "HANDLE":
                assert re.fullmatch(r"@[a-z]+\.[a-z]+", value)


def test_every_entity_type_is_represented(corpus):
    types = Counter(e["type"] for r in corpus for e in r["entities"])
    expected = {
        "PERSON", "ORG", "EMAIL", "PHONE", "SSN", "CREDIT_CARD", "IP_ADDRESS",
        "URL", "API_KEY", "HANDLE", "DATE", "MONEY", "NUMBER_ID",
    }  # fmt: skip
    assert expected <= set(types)
    assert all(types[t] >= 20 for t in expected)


def test_emails_and_urls_use_example_tld(corpus):
    for email in _values(corpus, "EMAIL"):
        assert re.fullmatch(r"[a-z]+\.[a-z]+@([a-z]+\.)*example", email), email
    for url in _values(corpus, "URL"):
        assert re.fullmatch(r"https://([a-z]+\.)+example/[a-z/]+/\d+", url), url


def test_phones_are_555_01xx(corpus):
    for phone in _values(corpus, "PHONE"):
        digits = re.sub(r"\D", "", phone)
        if len(digits) == 11:
            assert digits[0] == "1"
            digits = digits[1:]
        assert len(digits) == 10, phone
        assert digits[3:6] == "555" and digits[6:8] == "01", phone


def test_ssns_use_area_000(corpus):
    for ssn in _values(corpus, "SSN"):
        assert re.fullmatch(r"000-\d{2}-\d{4}", ssn), ssn
        assert ssn[4:6] != "00" and ssn[7:] != "0000"


def test_cards_are_luhn_valid_test_bin(corpus):
    for card in _values(corpus, "CREDIT_CARD"):
        digits = re.sub(r"[ -]", "", card)
        assert digits.isdigit() and len(digits) == 16, card
        assert digits.startswith("400000"), card
        assert _luhn_ok(digits), card


def test_ips_are_rfc5737(corpus):
    for ip in _values(corpus, "IP_ADDRESS"):
        addr = ipaddress.ip_address(ip)
        assert any(addr in net for net in RESERVED_NETS), ip


def test_api_keys_are_clearly_fake(corpus):
    keys = _values(corpus, "API_KEY")
    for key in keys:
        assert "FAKE" in key, key
        assert len(key) >= 20, key
    assert any(not key.startswith(API_KEY_PREFIXES) for key in keys), "generic key= form"
    for prefix in API_KEY_PREFIXES:
        assert any(key.startswith(prefix) for key in keys), prefix


def test_generic_key_labels_cover_value_only(corpus):
    pattern = re.compile(r"(api_key=|token: |secret=)(\S+)")
    found = 0
    for r in corpus:
        spans = {(e["start"], e["end"]) for e in r["entities"] if e["type"] == "API_KEY"}
        for m in pattern.finditer(r["text"]):
            assert (m.start(2), m.end(2)) in spans
            found += 1
    assert found


def test_number_ids_and_dates_and_money(corpus):
    for oid in _values(corpus, "NUMBER_ID"):
        assert oid.isdigit() and 6 <= len(oid) <= 7
    for date in _values(corpus, "DATE"):
        assert "2025" in date or date == "3pm"  # times are labeled DATE
    for money in _values(corpus, "MONEY"):
        assert re.search(r"[$€£]|USD", money) and re.search(r"\d", money)


def test_rare_names_are_a_realistic_minority(corpus):
    persons = _values(corpus, "PERSON")
    rare = [p for p in persons if p.split()[0] in RARE_FIRST_NAMES]
    share = len(rare) / len(persons)
    assert 0.04 <= share <= 0.11, share


def test_rare_people_never_appear_as_handle_or_email(corpus):
    rare = {n.lower() for n in RARE_FIRST_NAMES}
    for value in _values(corpus, "EMAIL") + _values(corpus, "HANDLE"):
        local = value.lstrip("@").split("@")[0]
        assert local.split(".")[0] not in rare, value


def test_people_recur_across_forms(corpus):
    """The same person shows up by full name, first name, handle and email."""
    full = Counter(_values(corpus, "PERSON"))
    handles = set(_values(corpus, "HANDLE"))
    emails = set(_values(corpus, "EMAIL"))
    linked = 0
    for name, count in full.items():
        tokens = name.split()
        if len(tokens) != 2:
            continue
        local = f"{tokens[0].lower()}.{tokens[1].lower()}"
        has_email = any(e.startswith(local + "@") for e in emails)
        if count >= 2 and f"@{local}" in handles and has_email and full[tokens[0]] >= 1:
            linked += 1
    assert linked >= 5


def test_no_unlabeled_structured_lookalikes(corpus):
    """Nothing outside gold spans looks like a handle, email or long numeric ID."""
    for r in corpus:
        covered = set()
        for e in r["entities"]:
            covered.update(range(e["start"], e["end"]))
        for m in re.finditer(r"@\w|\d{6,}|https?://", r["text"]):
            assert m.start() in covered, (r["id"], m.group())


def test_url_and_email_spans_end_at_a_clean_boundary(corpus):
    for r in corpus:
        text = r["text"]
        for e in r["entities"]:
            if e["type"] in {"URL", "EMAIL", "HANDLE", "API_KEY"} and e["end"] < len(text):
                nxt = text[e["end"]]
                allowed = " \n" if e["type"] == "URL" else " \n,:)>"
                assert nxt in allowed, (r["id"], e, nxt)
