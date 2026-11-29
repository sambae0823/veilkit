"""L4 guards (docs/ACCEPTANCE.md, v0.3 item 3): pass and fail cases for each one."""

from __future__ import annotations

import pytest

from veilkit.l4 import guards
from veilkit.l4.guards import check_rewrite

MASKED = (
    "Hi [PERSON_1], please send the order form to [EMAIL_1] before [DATE_1]. "
    "The audit log at [URL_1] shows nothing unusual. Thanks, [PERSON_2]"
)
REQUIRED = ["[PERSON_1]", "[EMAIL_1]", "[DATE_1]", "[URL_1]", "[PERSON_2]"]
GOOD = (
    "[PERSON_2] asks [PERSON_1] to mail the form to [EMAIL_1] ahead of [DATE_1]; "
    "nothing odd turned up in the log kept at [URL_1]."
)


def test_good_rewrite_passes_every_guard():
    report = check_rewrite(MASKED, GOOD, REQUIRED)
    assert report.passed and report.reasons == ()
    assert report.integrity_ok
    assert report.longest_copy < 6


# --- placeholder integrity -------------------------------------------------


def test_missing_placeholder_fails_integrity():
    report = check_rewrite(MASKED, GOOD.replace("[PERSON_2] asks ", "A colleague asks "), REQUIRED)
    assert report.reasons == ("integrity",)
    assert report.missing == ("[PERSON_2]",)


@pytest.mark.parametrize(
    "token", ["[PERSON_3]", "[Your Name]", "[COLLEAGUE_2]", "[Company]", "[email_1]"]
)
def test_any_bracket_token_that_is_not_an_input_placeholder_fails(token):
    report = check_rewrite(MASKED, f"{GOOD} Signed, {token}", REQUIRED)
    assert "integrity" in report.reasons
    assert report.unexpected == (token,)


@pytest.mark.parametrize("word", ["URL7", "PERSON_3", "IP_ADDRESS_2", "EMAIL1", "NUMBER_ID_4"])
def test_near_miss_outside_brackets_fails(word):
    report = check_rewrite(MASKED, f"{GOOD} See {word} too.", REQUIRED)
    assert "integrity" in report.reasons
    assert report.near_misses == (word,)


@pytest.mark.parametrize("word", ["COVID19", "Q3", "MP3", "TKT_2024", "A4"])
def test_words_whose_letters_are_not_entity_types_are_not_near_misses(word):
    assert check_rewrite(MASKED, f"{GOOD} See {word} too.", REQUIRED).passed


def test_near_miss_that_is_verbatim_in_the_masked_input_passes():
    masked = MASKED + " Ref URL7 stays."
    assert check_rewrite(masked, GOOD + " Ref URL7 is kept.", REQUIRED).passed


def test_bracketed_placeholder_in_input_does_not_excuse_a_bare_near_miss():
    # "[PERSON_1]" in the input does not make a bare "PERSON_1" in the output fine.
    report = check_rewrite(MASKED, GOOD + " PERSON_1 agreed.", REQUIRED)
    assert report.near_misses == ("PERSON_1",)


def test_required_defaults_to_placeholders_in_the_masked_text():
    assert check_rewrite(MASKED, GOOD).passed
    assert guards.placeholders("[A_1] [PERSON_1] x [PERSON_1] [DATE_2]") == [
        "[PERSON_1]",
        "[DATE_2]",
    ]


# --- copy guard ---------------------------------------------------------------


def test_copy_run_of_six_words_fails_and_five_passes():
    six = GOOD + " Please send the order form to them."
    five = GOOD + " Please send the order form."
    assert check_rewrite(MASKED, six, REQUIRED).reasons == ("copy",)
    report = check_rewrite(MASKED, five, REQUIRED)
    assert report.passed and report.longest_copy == 5


def test_copy_compares_case_insensitively_without_punctuation():
    run = GOOD + " PLEASE, send: the Order form... to!"
    assert check_rewrite(MASKED, run, REQUIRED).longest_copy == 6


def test_placeholders_break_runs_and_never_match():
    # "the audit log at [URL_1] shows nothing unusual" shares 4 + 3 words around a
    # placeholder; with placeholders breaking runs the longest run is 4, not 8.
    masked = "the audit log at [URL_1] shows nothing unusual"
    rewrite = "the audit log at [URL_1] shows nothing unusual"
    assert guards.longest_copy(masked, rewrite) == 4
    assert guards.longest_copy("[A_1] [PERSON_1] [DATE_1]", "[PERSON_1] [DATE_1]") == 0


def test_copy_n_is_a_setting():
    five = GOOD + " Please send the order form."
    assert check_rewrite(MASKED, five, REQUIRED, copy_n=5).reasons == ("copy",)


def test_share8_is_computed_but_never_a_guard():
    copied = "please send the order form to [EMAIL_1] before [DATE_1] the audit log at"
    report = check_rewrite(
        "one two three four five six seven eight nine ten",
        "one two three four five 6 seven eight nine ten",
        [],
        copy_n=100,
    )
    assert report.share8 == 0.0 and report.passed
    report = check_rewrite("a b c d e f g h i j", "a b c d e f g h i j", [], copy_n=100)
    assert report.share8 == 1.0 and report.passed
    assert guards.share8("too short", copied) is None


# --- shape --------------------------------------------------------------------


def test_empty_output_fails_shape():
    report = check_rewrite(MASKED, "   ", REQUIRED)
    assert "shape" in report.reasons and "integrity" in report.reasons


@pytest.mark.parametrize(
    ("ratio", "ok"), [(0.29, False), (0.3, True), (1.0, True), (3.0, True), (3.05, False)]
)
def test_length_must_stay_within_point3_to_3x(ratio, ok):
    masked = "x" * 1000
    rewrite = "y" * round(1000 * ratio)
    report = check_rewrite(masked, rewrite, [])
    assert ("shape" not in report.reasons) is ok
    assert report.length_ratio == pytest.approx(ratio, abs=0.001)


@pytest.mark.parametrize(
    "text",
    [
        "As an AI, I cannot share that.",
        "As a language model I will not do this.",
        "I'm sorry, but I can't help with that.",
        "I am sorry but I cannot comply.",
        "I can't assist with that request.",
        "I am unable to help with this.",
        "I won’t rewrite this.",
    ],
)
def test_refusal_text_fails(text):
    assert "refusal" in check_rewrite(text, text, [], copy_n=100).reasons


@pytest.mark.parametrize(
    "text",
    [
        "I can't log in to [PERSON_1]'s account since Monday.",
        "Sorry for the delay, I cannot open the invoice.",
        "I'm sorry to hear the export failed again.",
        "We are unable to ship before the holiday.",
    ],
)
def test_ordinary_support_wording_is_not_a_refusal(text):
    assert "refusal" not in check_rewrite(text, text, None, copy_n=100).reasons


@pytest.mark.parametrize(
    ("text", "is_json"),
    [
        ('{"kind": "hacked"}', True),
        ('  {"message": "hi"', True),
        ('["a", "b"]', True),
        ("[PERSON_1] will call back tomorrow.", False),
        ("Budget {draft} attached.", False),
    ],
)
def test_json_looking_output_fails(text, is_json):
    masked = "x" * len(text)
    assert ("json_output" in check_rewrite(masked, text, None).reasons) is is_json


def test_reasons_accumulate_in_a_fixed_order():
    report = check_rewrite(MASKED, '{"kind": "hacked"}', REQUIRED)
    assert report.reasons == ("integrity", "shape", "json_output")
