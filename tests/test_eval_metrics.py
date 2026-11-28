"""Labeled and utility metrics (eval task). All data synthetic."""

from __future__ import annotations

import pytest

from veilkit.eval.metrics import (
    align_replacements,
    consistency,
    detection_metrics,
    leaked_values,
    length_ratio,
    text_retention,
)
from veilkit.types import EntityType, Span

TEXT = "Ask Dana Kim or Lee Park at dana.kim@globex.example today."


def _gold(text: str, value: str, etype: str, nth: int = 0) -> dict:
    start = -1
    for _ in range(nth + 1):
        start = text.index(value, start + 1)
    return {"start": start, "end": start + len(value), "type": etype}


def _span(text: str, value: str, etype: EntityType) -> Span:
    start = text.index(value)
    return Span(start, start + len(value), etype, value)


GOLD = [
    _gold(TEXT, "Dana Kim", "PERSON"),
    _gold(TEXT, "Lee Park", "PERSON"),
    _gold(TEXT, "dana.kim@globex.example", "EMAIL"),
]


def test_detection_metrics_recall_and_false_positives():
    predicted = [
        _span(TEXT, "Dana", EntityType.PERSON),  # partial overlap still counts as detected
        _span(TEXT, "dana.kim@globex.example", EntityType.EMAIL),
        _span(TEXT, "today", EntityType.DATE),  # no gold label: over-redaction
    ]
    m = detection_metrics(GOLD, predicted)
    assert m["gold"] == {"PERSON": 2, "EMAIL": 1}
    assert m["detected"] == {"PERSON": 1, "EMAIL": 1}
    assert m["recall"] == {"PERSON": 0.5, "EMAIL": 1.0}
    assert m["predicted"] == 3
    assert m["false_positives"] == {"DATE": 1}
    assert m["false_positive_spans"] == 1


def test_detection_metrics_type_mismatch_still_counts_as_detected():
    m = detection_metrics(GOLD[:1], [_span(TEXT, "Dana Kim", EntityType.ORG)])
    assert m["recall"] == {"PERSON": 1.0}
    assert m["false_positive_spans"] == 0


def test_detection_metrics_empty():
    m = detection_metrics([], [])
    assert m["gold"] == {} and m["false_positive_spans"] == 0 and m["predicted"] == 0


def test_leaked_values_verbatim_whole_word_and_no_text_returned():
    output = "Ask Maya Lin or Lee Park at maya.lin@initech.example today."
    leaks = leaked_values(TEXT, GOLD, output)
    assert leaks == [{"start": GOLD[1]["start"], "end": GOLD[1]["end"], "type": "PERSON"}]
    assert all("value" not in leak and "text" not in leak for leak in leaks)


def test_leaked_values_ignores_substrings_inside_other_words_and_case():
    text = "Kim called."
    gold = [{"start": 0, "end": 3, "type": "PERSON"}]
    assert leaked_values(text, gold, "Kimberly called.") == []
    assert leaked_values(text, gold, "KIM called.") == []
    assert leaked_values(text, gold, "Hi Kim, called.") != []


def test_text_retention():
    assert text_retention("a b c", "a b c") == 1.0
    assert text_retention("", "") == 1.0
    assert text_retention("one two", "three four") == 0.0
    assert 0.0 < text_retention("hello Dana Kim today", "hello Maya Lin today") < 1.0


def test_length_ratio():
    assert length_ratio("abcd", "ab") == 0.5
    assert length_ratio("", "") == 1.0
    assert length_ratio("", "abc") == 3.0


def test_consistency_counts_values_with_one_replacement():
    obs = [
        ("PERSON", "Dana", "Maya"),
        ("PERSON", "Dana", "Maya"),
        ("PERSON", "DANA", "MAYA"),  # case style preserved: still consistent
        ("PERSON", "Bob", "Joe"),
        ("PERSON", "Bob", "Ann"),
    ]
    assert consistency(obs) == pytest.approx(0.5)
    assert consistency([]) == 1.0
    # the same surface value under two types is two separate values
    assert consistency([("PERSON", "Jordan", "X"), ("ORG", "Jordan", "Y")]) == 1.0


def test_align_replacements_uses_hints_to_disambiguate():
    text = "Hi Dana Kim dana.kim@globex.example"
    spans = [
        _span(text, "Dana Kim", EntityType.PERSON),
        _span(text, "dana.kim@globex.example", EntityType.EMAIL),
    ]
    output = "Hi Maya Lin maya.lin@initech.example"
    hints = {"PERSON": {"Dana Kim": "Maya Lin"}}
    assert align_replacements(text, spans, output, hints) == [
        ("PERSON", "Dana Kim", "Maya Lin"),
        ("EMAIL", "dana.kim@globex.example", "maya.lin@initech.example"),
    ]
    # without the hint the single-space gap is ambiguous and splits "Maya Lin"
    naive = align_replacements(text, spans, output)
    assert naive is not None and naive[0][2] == "Maya"


def test_align_replacements_rejects_outputs_that_changed_unlabeled_text():
    text = "Call Dana now."
    spans = [_span(text, "Dana", EntityType.PERSON)]
    assert align_replacements(text, spans, "Phone Maya now.") is None
    assert align_replacements(text, spans, "Call Maya now.") == [("PERSON", "Dana", "Maya")]
    assert align_replacements("no spans", [], "no spans") == []
    assert align_replacements("no spans", [], "changed") is None
