"""Core detectors: regex, Luhn, names, corpus learning, gazetteer, Presidio, overlaps."""

from __future__ import annotations

import importlib.util
import itertools

import pytest

from veilkit.detectors import detect
from veilkit.detectors.gazetteer import detect_gazetteer, load_gazetteer
from veilkit.detectors.learn import LearnedTerms, detect_learned, learn_from_corpus
from veilkit.detectors.names import detect_names, first_name_dictionary
from veilkit.detectors.overlap import resolve_overlaps
from veilkit.detectors.presidio import INSTALL_HINT, PresidioUnavailableError, detect_presidio
from veilkit.detectors.regex import detect_regex
from veilkit.luhn import luhn_valid
from veilkit.types import EntityType as T
from veilkit.types import Span


def found(text: str, etype: T) -> list[str]:
    return [s.text for s in detect_regex(text) if s.type is etype]


# --- Luhn ------------------------------------------------------------------


@pytest.mark.parametrize("digits", ["4111111111111111", "4000000000000002", "79927398713", "0"])
def test_luhn_valid(digits):
    assert luhn_valid(digits)


@pytest.mark.parametrize("digits", ["4111111111111112", "79927398710", "", "4111-1111", "12a4"])
def test_luhn_invalid(digits):
    assert not luhn_valid(digits)


# --- regex detectors --------------------------------------------------------


def test_email():
    assert found("mail dana.kim+x@mail.globex.example.", T.EMAIL) == [
        "dana.kim+x@mail.globex.example"
    ]


def test_url_strips_trailing_punctuation():
    text = "see https://status.acme.example/incidents/42?x=1, or www.acme.example."
    assert found(text, T.URL) == [
        "https://status.acme.example/incidents/42?x=1",
        "www.acme.example",
    ]


@pytest.mark.parametrize(
    "phone",
    ["(415) 555-0123", "415-555-0123", "415.555.0123", "+1 415 555 0123", "+44 20 7946 0958",
     "+49 30 1234 5678"],
)  # fmt: skip
def test_phone_formats(phone):
    assert found(f"call {phone} today", T.PHONE) == [phone]


def test_phone_needs_eight_digits():
    assert found("ext +1 555 01", T.PHONE) == []
    assert found("call 555-0123", T.PHONE) == []


def test_ssn():
    assert found("SSN 000-12-3456 on file", T.SSN) == ["000-12-3456"]
    assert found("SSN 000 12 3456", T.SSN) == ["000 12 3456"]


def test_credit_card_is_luhn_validated():
    assert found("card 4111 1111 1111 1111 ok", T.CREDIT_CARD) == ["4111 1111 1111 1111"]
    assert found("card 4111-1111-1111-1111", T.CREDIT_CARD) == ["4111-1111-1111-1111"]
    assert found("card 4000000000000002", T.CREDIT_CARD) == ["4000000000000002"]
    assert found("card 4111 1111 1111 1112", T.CREDIT_CARD) == []


def test_ipv4_octets_at_most_255():
    assert found("from 192.0.2.10.", T.IP_ADDRESS) == ["192.0.2.10"]
    assert found("from 255.255.255.255", T.IP_ADDRESS) == ["255.255.255.255"]
    assert found("from 256.1.1.1 and 1.2.3.999", T.IP_ADDRESS) == []
    assert found("version 1.2.3.4.5", T.IP_ADDRESS) == []


@pytest.mark.parametrize(
    "key",
    [
        "sk-abcdefghijklmnopqrstuvwx",
        "sk_live_abcdefghijklmnop1234",
        "ghp_abcdefghijklmnopqrstuvwxyz0123456789",
        "github_pat_11ABCDEFG0123456789_abcdefghij",
        "AKIAABCDEFGHIJKLMNOP",
        "xoxb-1234567890-abcdefghij",
        "AIzaSyA1234567890abcdefghijklmnopqrstu",
    ],
)
def test_api_key_prefixes(key):
    assert found(f"key {key} leaked", T.API_KEY) == [key]


@pytest.mark.parametrize("sep", ["api_key=", "token: ", "secret=", "API_KEY = '"])
def test_generic_api_key_covers_value_only(sep):
    value = "a1B2c3D4e5F6g7H8i9J0kLmN"
    assert found(f"{sep}{value}", T.API_KEY) == [value]


def test_generic_api_key_needs_twenty_chars():
    assert found("token: short1234567890", T.API_KEY) == []


def test_handle():
    assert found("thanks @dana.kim and @here, mail a@b.example", T.HANDLE) == ["@dana.kim"]


@pytest.mark.parametrize(
    "date", ["2025-11-24", "11/24/2025", "1/5/25", "Nov 24, 2025", "November 24 2025",
             "24 November 2025", "3rd June 2025"],
)  # fmt: skip
def test_date_formats(date):
    assert found(f"due {date}.", T.DATE) == [date]


def test_invalid_dates_rejected():
    assert found("2025-13-01 and 13/40/2025", T.DATE) == []


@pytest.mark.parametrize(
    "money", ["$12,500.00", "$1.5M", "€300", "£40k", "USD 1,200", "EUR 50", "1,200 GBP", "$ 20"]
)
def test_money_formats(money):
    assert found(f"paid {money} yesterday", T.MONEY) == [money]


def test_number_id_six_or_more_digits():
    assert found("order #4821337 and 12345", T.NUMBER_ID) == ["4821337"]
    assert found("pi 3.1415926", T.NUMBER_ID) == []


# --- names ------------------------------------------------------------------


def names(text: str) -> list[str]:
    return [s.text for s in detect_names(text)]


def test_dictionary_name_with_surname():
    assert names("Please ask Dana Kim about it.") == ["Dana Kim"]
    assert names("Olivia said hi") == ["Olivia"]


def test_dictionary_is_loaded_from_faker():
    dictionary = first_name_dictionary()
    assert len(dictionary) > 1000
    assert {"olivia", "james", "priya"} <= dictionary


@pytest.mark.parametrize(
    "word",
    ["Will", "May", "Grace", "Hope", "Bill", "Mark", "June", "Monday", "Chase", "Grant", "Joy"],
)
def test_common_words_are_not_names(word):
    assert word.lower() not in first_name_dictionary()
    assert names(f"{word} it was. {word} again.") == []


def test_capitalized_prose_has_no_false_positives():
    text = (
        "Hi Team, Thanks for the Update. Please Grant access by Monday. "
        "Will the Billing Status change in May? Mark it Resolved. Hope that helps. "
        "Our Austin office uses Ruby and Python. Grace period ends in June."
    )
    assert names(text) == []


def test_honorific_cue():
    assert names("Dr. Okonkwo approved it") == ["Okonkwo"]
    assert names("Ms Zephyrine Okafor called") == ["Zephyrine Okafor"]


def test_possessive_and_contraction():
    assert names("Dana's laptop") == ["Dana"]
    assert names("Don't do that") == []


def test_middle_initial():
    assert names("Signed, Dana J. Kim") == ["Dana J. Kim"]
    assert names("Mary Ann Smith joined") == ["Mary Ann Smith"]


def test_lowercase_and_allcaps_are_not_dictionary_matches():
    assert names("dana and DANA") == []


# --- corpus learning --------------------------------------------------------


def test_learn_names_and_orgs():
    learned = learn_from_corpus(["write to dana.kim@globex.example or @sam.ortiz-lee"])
    assert {"Dana", "Kim", "Dana Kim", "Sam", "Ortiz", "Lee"} <= learned.names
    assert learned.orgs == {"Globex"}


def test_learning_skips_webmail_roles_and_opaque_ids():
    learned = learn_from_corpus(
        ["support@initech.example billing@gmail.com dkim@mail.yahoo.com ops42@x.example @here"]
    )
    assert learned.names == set()
    assert learned.orgs == {"Initech"}


def test_learning_keeps_single_known_first_name():
    assert learn_from_corpus(["dana@acme-corp.example"]).names == {"Dana"}
    assert learn_from_corpus(["dana@acme-corp.example"]).orgs == {"Acme Corp"}


def test_detect_learned_case_insensitive_whole_words():
    learned = LearnedTerms(names={"Dana", "Kim", "Dana Kim"}, orgs={"Globex"})
    spans = detect_learned("dana kim of GLOBEX met Dana; danakim no", learned)
    texts = [(s.text, s.type) for s in resolve_overlaps(spans)]
    assert texts == [("dana kim", T.PERSON), ("GLOBEX", T.ORG), ("Dana", T.PERSON)]
    assert all(s.source == "learned" for s in spans)


def test_learned_common_word_needs_capital():
    learned = LearnedTerms(names={"Long"})
    assert [s.text for s in detect_learned("a long day for Ann Long", learned)] == ["Long"]


def test_learned_terms_are_memory_only():
    assert not LearnedTerms()
    assert LearnedTerms(names={"Dana"})


# --- gazetteer --------------------------------------------------------------


def test_gazetteer_file(tmp_path):
    path = tmp_path / "terms.txt"
    path.write_text("Project Bluebird\n\nORG\tHooli Labs\nperson\tZed Quist\n", encoding="utf-8")
    terms = load_gazetteer(path)
    assert terms == [
        (T.CUSTOM, "Project Bluebird"),
        (T.ORG, "Hooli Labs"),
        (T.PERSON, "Zed Quist"),
    ]
    spans = detect_gazetteer("project  bluebird ships for Hooli Labs", terms)
    assert [(s.text, s.type, s.source) for s in spans] == [
        ("project  bluebird", T.CUSTOM, "gazetteer"),
        ("Hooli Labs", T.ORG, "gazetteer"),
    ]


def test_gazetteer_unknown_type(tmp_path):
    path = tmp_path / "bad.txt"
    path.write_text("NOPE\tterm\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"bad.txt:1: unknown entity type"):
        load_gazetteer(path)


# --- Presidio ---------------------------------------------------------------


@pytest.mark.skipif(
    importlib.util.find_spec("presidio_analyzer") is not None, reason="presidio installed"
)
def test_presidio_missing_gives_install_hint():
    with pytest.raises(PresidioUnavailableError, match=r"pip install 'veilkit\[presidio\]'"):
        detect_presidio("Dana Kim")
    with pytest.raises(PresidioUnavailableError):
        detect("Dana Kim", detector="presidio")
    assert "veilkit[presidio]" in INSTALL_HINT


def test_unknown_detector():
    with pytest.raises(ValueError, match="unknown detector"):
        detect("x", detector="spacy")


# --- overlaps ---------------------------------------------------------------


def sp(start: int, end: int, etype: T) -> Span:
    return Span(start, end, etype, "x" * (end - start))


def test_overlap_longest_wins():
    out = resolve_overlaps([sp(0, 4, T.HANDLE), sp(0, 10, T.EMAIL), sp(12, 14, T.PERSON)])
    assert [(s.start, s.end, s.type) for s in out] == [(0, 10, T.EMAIL), (12, 14, T.PERSON)]


def test_overlap_tie_uses_type_priority_then_start():
    out = resolve_overlaps([sp(0, 16, T.NUMBER_ID), sp(0, 16, T.CREDIT_CARD)])
    assert [s.type for s in out] == [T.CREDIT_CARD]
    out = resolve_overlaps([sp(2, 6, T.PERSON), sp(0, 4, T.PERSON)])
    assert [(s.start, s.end) for s in out] == [(0, 4)]


def test_detect_returns_sorted_non_overlapping():
    text = "Dana Kim (dana.kim@globex.example, @dana.kim) paid $1,200 on 2025-11-24, id 9876543"
    spans = detect(text, learned=learn_from_corpus([text]))
    assert spans == sorted(spans, key=lambda s: s.start)
    assert all(not a.overlaps(b) for a, b in itertools.pairwise(spans))
    assert [(s.text, s.type) for s in spans] == [
        ("Dana Kim", T.PERSON),
        ("dana.kim@globex.example", T.EMAIL),
        ("@dana.kim", T.HANDLE),
        ("$1,200", T.MONEY),
        ("2025-11-24", T.DATE),
        ("9876543", T.NUMBER_ID),
    ]


def test_detect_extends_rare_first_name_before_learned_surname():
    text = "I spoke with Zephyrine Okafor (z.okafor@initech.example) today."
    spans = detect(text, learned=learn_from_corpus([text]))
    assert ("Zephyrine Okafor", T.PERSON) in [(s.text, s.type) for s in spans]
