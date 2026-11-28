"""v0.2 dates and times: detection, the L1 shift, L2 generalization and L3 masks.

All dates are synthetic. See docs/ACCEPTANCE.md, "v0.2 changes" items 2 and 3.
"""

from __future__ import annotations

import re
from datetime import date, datetime

import pytest

from veilkit import Anonymizer, anonymize
from veilkit.detectors import detect
from veilkit.detectors.dates import detect_dates, match_date
from veilkit.detectors.regex import detect_regex
from veilkit.replace.dates import MAX_SHIFT_DAYS, DateShift, generalize_date, shift_date
from veilkit.replace.mapping import Mapper
from veilkit.types import EntityType as T

#: Every v0.2 format from ACCEPTANCE.md item 3 plus the v0.1 formats.
FORMATS = [
    # v0.2
    "Feb 21st",
    "21.02.2025",
    "2/21",
    "Q1 2025",
    "Friday, February 21, 2025",
    "3pm",
    "15:30",
    "3:15 pm",
    # v0.1
    "2025-02-21",
    "02/21/2025",
    "Feb 21, 2025",
    "21 February 2025",
]


def _dates(text: str) -> list[str]:
    return [s.text for s in detect(text) if s.type is T.DATE]


# --- detection --------------------------------------------------------------------


@pytest.mark.parametrize("value", FORMATS)
@pytest.mark.parametrize("level", [1, 2, 3])
def test_every_format_detected_with_exact_span_at_every_level(value, level):
    text = f"Note: {value} works for me."
    out, spans = Anonymizer(level=level, salt="s").anonymize_with_spans(text)
    dates = [s for s in spans if s.type is T.DATE]
    assert [(s.start, s.end, s.text) for s in dates] == [(6, 6 + len(value), value)]
    assert value not in out
    assert out.startswith("Note: ") and out.endswith(" works for me.")
    if level == 3:
        assert out == "Note: [DATE_1] works for me."


@pytest.mark.parametrize(
    "value",
    [
        "Feb 21", "February 21st", "SEPT 3RD, 2025", "21st of Feb", "3 May", "21/02/2025",
        "2/21/25", "2025/02/21", "1.2.2025", "Q4-2025", "Q1 FY2025", "Q1 '25", "2025-Q3",
        "Fri 2/21", "Thurs, Feb 20", "Saturday 22.02.2025", "Sun, 2025-02-23", "3 PM",
        "11:05:30 a.m.", "12pm", "9:30", "09:00:15", "2025-02-21T15:30:00Z",
        "2025-02-21 15:30", "2025-02-21T15:30:00.123+01:00",
    ],
)  # fmt: skip
def test_more_variants_are_one_span(value):
    assert _dates(f"see {value} then") == [value]


def test_weekday_prefix_joins_the_span_including_the_comma():
    text = "We sign on Friday, February 21, 2025 at the office."
    assert _dates(text) == ["Friday, February 21, 2025"]
    assert anonymize(text, level=3, salt="s") == "We sign on [DATE_1] at the office."


def test_bare_weekday_is_not_a_date():
    assert _dates("See you Friday, thanks.") == []


def test_time_with_am_pm_is_one_span_not_a_shorter_24h_time():
    assert _dates("call at 3:15 pm today") == ["3:15 pm"]


def test_iso_timestamp_is_one_span():
    assert _dates("logged 2025-02-21T15:30:00Z by the job") == ["2025-02-21T15:30:00Z"]


def test_regex_detector_reports_new_formats():
    found = [s.text for s in detect_regex("on Feb 21st and at 3pm") if s.type is T.DATE]
    assert found == ["Feb 21st", "3pm"]


def test_v01_invalid_numeric_dates_still_rejected():
    assert _dates("2025-13-01 and 13/40/2025") == []


# --- false-positive guards ----------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "add 1/2 cup", "a 3/4 majority", "rated 4/5 stars", "scored 7/10", "it took 3 1/2 days",
        "the score was 3-2", "version v1.2/21 shipped", "release 2.1/21 notes",
        "subnet 10.0.0.1/24", "net 192.0.2.0/21", "price $2/21", "ratio 12/21/3",
        "ticket #2/21", "build 2021/21", "MAC 00:11:22:33:44:55",
        "host 192.0.2.15:30 up", "ratio 16:9 screen", "id A3:15 tag", "pay €12:50 now",
        "in Jan 2025 we", "I am 3 years old", "up 24/7", "50/50 split", "1:2 ratio",
    ],
)  # fmt: skip
def test_false_positive_guards(text):
    assert _dates(text) == []


def test_slash_date_does_not_swallow_parts_of_phones_or_money():
    spans = detect("call 415-555-0142 about $1,200/21 units")
    assert all(s.type is not T.DATE for s in spans)


def test_overlap_resolves_to_the_longest_date():
    assert _dates("by Feb 21, 2025 ok") == ["Feb 21, 2025"]
    assert _dates("by 02/21/2025 ok") == ["02/21/2025"]
    assert _dates("on 21 February 2025 ok") == ["21 February 2025"]


# --- L1 shift: rendering --------------------------------------------------------------

PLUS_10 = DateShift(days=10, hours=5)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Feb 21st", "Mar 3rd"),
        ("February 21st", "March 3rd"),
        ("Feb 21", "Mar 3"),
        ("21.02.2025", "03.03.2025"),
        ("1.2.2025", "11.2.2025"),
        ("2/21", "3/3"),
        ("02/21", "03/03"),
        ("Q1 2025", "Q2 2025"),
        ("Friday, February 21, 2025", "Monday, March 3, 2025"),
        ("Fri 2/21", "Mon 3/3"),
        ("3pm", "8pm"),
        ("15:30", "20:30"),
        ("3:15 pm", "8:15 pm"),
        ("11 a.m.", "4 p.m."),
        ("9 AM", "2 PM"),
        ("09:00", "14:00"),
        ("2025-02-21", "2025-03-03"),
        ("2025-02-21T15:30:00Z", "2025-03-03T20:30:00Z"),
        ("02/21/2025", "03/03/2025"),
        ("2/21/25", "3/3/25"),
        ("21/02/2025", "03/03/2025"),
        ("2025/02/21", "2025/03/03"),
        ("Feb 21, 2025", "Mar 3, 2025"),
        ("Feb. 21, 2025", "Mar. 3, 2025"),
        ("SEPT 23RD, 2025", "OCT 3RD, 2025"),
        ("feb 21st", None),  # lower-case month names are not detected
        ("21 February 2025", "3 March 2025"),
        ("21st of Feb", "3rd of Mar"),
        ("Dec 25, 2025", "Jan 4, 2026"),
        ("Q4 '25", "Q1 '26"),
        ("2025-Q4", "2026-Q1"),
    ],
)
def test_shift_renders_in_the_original_format(value, expected):
    if expected is None:
        assert match_date(value) is None
        return
    assert shift_date(value, PLUS_10) == expected


@pytest.mark.parametrize(
    ("days", "value", "expected"),
    [
        (1, "Feb 21st", "Feb 22nd"),
        (2, "Feb 21st", "Feb 23rd"),
        (-10, "Feb 21st", "Feb 11th"),
        (-9, "Feb 21st", "Feb 12th"),
        (-8, "Feb 21st", "Feb 13th"),
        (10, "Feb 21ST", "Mar 3RD"),
        (1, "Friday, February 21, 2025", "Saturday, February 22, 2025"),
        (-1, "FRI, FEB 21, 2025", "THU, FEB 20, 2025"),
        # A weekday that does not match the original date is recomputed from the new date.
        (1, "Monday, February 21, 2025", "Saturday, February 22, 2025"),
        # Without a year the written weekday moves by the shift.
        (3, "Friday, Feb 21", "Monday, Feb 24"),
    ],
)
def test_ordinal_and_weekday_are_recomputed(days, value, expected):
    assert shift_date(value, DateShift(days=days, hours=1)) == expected


def test_new_weekday_matches_the_new_date():
    for days in (1, 7, 30, -45, 200, -364):
        out = shift_date("Friday, February 21, 2025", DateShift(days=days, hours=1))
        m = re.fullmatch(r"(\w+), (\w+ \d+, \d{4})", out)
        assert m, out
        assert datetime.strptime(m.group(2), "%B %d, %Y").strftime("%A") == m.group(1)


def test_padding_and_case_follow_the_original():
    assert shift_date("2/5/2025", DateShift(days=1, hours=1)) == "2/6/2025"
    assert shift_date("02/05/2025", DateShift(days=1, hours=1)) == "02/06/2025"
    assert shift_date("02/21/2025", DateShift(days=-30, hours=1)) == "01/22/2025"
    assert shift_date("JUNE 3RD", DateShift(days=30, hours=1)) == "JULY 3RD"


def test_quarters_move_by_whole_quarters_never_zero():
    assert DateShift(days=1, hours=1).quarters == 1
    assert DateShift(days=-1, hours=1).quarters == -1
    assert DateShift(days=200, hours=1).quarters == 2
    assert shift_date("Q1 2025", DateShift(days=-1, hours=1)) == "Q4 2024"
    assert shift_date("Q2 2025", DateShift(days=364, hours=1)) == "Q2 2026"


def test_times_wrap_around_midnight_and_recompute_am_pm():
    assert shift_date("23:30", DateShift(days=1, hours=2)) == "01:30"  # 24 h keeps padding
    assert shift_date("9:30:15", DateShift(days=1, hours=16)) == "1:30:15"
    assert shift_date("11pm", DateShift(days=1, hours=2)) == "1am"
    assert shift_date("12am", DateShift(days=1, hours=12)) == "12pm"
    assert shift_date("12pm", DateShift(days=1, hours=23)) == "11am"


def test_impossible_date_is_clamped_then_shifted():
    assert shift_date("2025-02-30", DateShift(days=1, hours=1)) == "2025-03-01"


def test_unparseable_value_gets_a_shape_preserving_fake_never_verbatim():
    shift = DateShift(days=5, hours=1)
    for value in ("next Friday", "day 12 of 31", "end of March", "soon"):
        out = shift_date(value, shift)
        assert out != value
        assert out == shift_date(value, shift)  # consistent
    assert re.fullmatch(r"day \d\d of \d\d", shift_date("day 12 of 31", shift))


def test_year_less_dates_never_come_back_unchanged():
    for days in (1, -1, 100, 364, -364):
        shift = DateShift(days=days, hours=1)
        for value in ("Feb 21st", "2/21", "Dec 31", "Feb 29", "Mar 1"):
            assert shift_date(value, shift) != value


def test_shift_bounds_are_validated():
    with pytest.raises(ValueError):
        DateShift(days=0, hours=1)
    with pytest.raises(ValueError):
        DateShift(days=MAX_SHIFT_DAYS + 1, hours=1)
    with pytest.raises(ValueError):
        DateShift(days=1, hours=0)


# --- L1 shift: per-salt offset ---------------------------------------------------------


def test_offset_is_nonzero_and_bounded_for_many_salts():
    shifts = [Mapper(f"salt-{i}").date_shift() for i in range(2000)]
    assert all(1 <= abs(s.days) <= MAX_SHIFT_DAYS for s in shifts)
    assert all(1 <= s.hours <= 23 for s in shifts)
    assert any(s.days < 0 for s in shifts) and any(s.days > 0 for s in shifts)
    assert len({s.days for s in shifts}) > 300


def test_offset_is_deterministic_per_salt():
    assert Mapper("abc").date_shift() == Mapper("abc").date_shift()
    assert Mapper("abc").date_shift() != Mapper("abd").date_shift()
    text = "Due Friday, February 21, 2025 at 3pm; kickoff Q1 2025, review 2/21."
    assert anonymize(text, level=1, salt="k") == anonymize(text, level=1, salt="k")


@pytest.mark.parametrize("value", FORMATS)
def test_no_format_survives_l1_for_many_salts(value):
    for i in range(200):
        out = anonymize(f"Note: {value} works.", level=1, salt=f"s{i}")
        # Whole-word check, as the eval leak metric does ("12/21" is not "2/21").
        assert not re.search(rf"(?<!\w){re.escape(value)}(?!\w)", out), (i, out)


def test_intervals_are_preserved_across_a_corpus():
    originals = ["2025-01-03", "2025-02-21", "2025-02-28", "2025-12-30", "2026-03-01"]
    texts = [f"Record {i} was filed on {d}." for i, d in enumerate(originals)]
    anon = Anonymizer(level=1, salt="corpus").fit(texts)
    outs = [anon.anonymize(t) for t in texts]
    shifted = [date.fromisoformat(re.search(r"\d{4}-\d\d-\d\d", o).group(0)) for o in outs]
    base = [date.fromisoformat(d) for d in originals]
    deltas = {(s - b).days for s, b in zip(shifted, base, strict=True)}
    assert len(deltas) == 1 and 0 not in deltas
    assert deltas == {anon._mapper.date_shift().days}


def test_mixed_formats_in_one_corpus_share_the_offset():
    text = "Opened 2025-02-21, follow-up 02/24/2025, closed Feb 28th, 2025."
    shift = Mapper("mix").date_shift()
    out = anonymize(text, level=1, salt="mix")
    m = re.fullmatch(
        r"Opened (\d{4}-\d\d-\d\d), follow-up (\d\d/\d\d/\d{4}), closed (\w+ \d+\w\w, \d{4})\.",
        out,
    )
    assert m, out
    got = [
        datetime.strptime(m.group(1), "%Y-%m-%d").date(),
        datetime.strptime(m.group(2), "%m/%d/%Y").date(),
        datetime.strptime(re.sub(r"(\d)(st|nd|rd|th)", r"\1", m.group(3)), "%b %d, %Y").date(),
    ]
    want = [date(2025, 2, 21), date(2025, 2, 24), date(2025, 2, 28)]
    assert [(g - w).days for g, w in zip(got, want, strict=True)] == [shift.days] * 3


def test_same_date_maps_to_the_same_fake_everywhere():
    anon = Anonymizer(level=1, salt="c")
    a = anon.anonymize("Start Feb 21st.")
    b = anon.anonymize("Again Feb 21st!")
    assert a[6:-1] == b[6:-1]
    assert anon.mapping()["DATE"]["Feb 21st"] == a[6:-1]


def test_l1_date_leak_free_and_l1_still_pseudonymizes():
    text = "Dana Kim (dana.kim@globex.example) signs Friday, February 21, 2025 at 15:30."
    out = anonymize(text, level=1, salt="s")
    for secret in ("Dana", "dana.kim", "February 21, 2025", "Friday", "15:30"):
        assert secret not in out


# --- L2 and L3 ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Feb 21st", "February"),
        ("2/21", "February"),
        ("21.02.2025", "February 2025"),
        ("21/02/2025", "February 2025"),
        ("Friday, February 21, 2025", "February 2025"),
        ("2025-02-21T15:30:00Z", "February 2025"),
        ("Q1 2025", "2025"),
        ("Q3 '24", "2024"),
        ("3pm", "afternoon"),
        ("15:30", "afternoon"),
        ("9:30 am", "morning"),
        ("18:00", "evening"),
        ("11pm", "night"),
        ("02:00", "night"),
        ("2025-02-21", "February 2025"),
        ("next Friday", None),
    ],
)
def test_l2_generalization(value, expected):
    assert generalize_date(value) == expected


def test_l2_applies_in_the_pipeline():
    out = anonymize("Kickoff Q1 2025 on Friday, Feb 21 at 3pm (21.02.2025).", level=2, salt="s")
    assert out == "Kickoff 2025 on February at afternoon (February 2025)."


def test_l3_numbers_dates_consistently():
    out = anonymize("Feb 21st, then 3pm, then Feb 21st again, Q1 2025.", level=3, salt="s")
    assert out == "[DATE_1], then [DATE_2], then [DATE_1] again, [DATE_3]."


def test_detect_dates_spans_are_dates_from_regex():
    spans = detect_dates("on 2/21 at 15:30")
    assert {(s.text, s.type, s.source) for s in spans} == {
        ("2/21", T.DATE, "regex"),
        ("15:30", T.DATE, "regex"),
    }
