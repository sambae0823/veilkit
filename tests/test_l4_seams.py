"""Public Anonymizer seams for L4 (docs/INTERFACES.md, "v0.3 L4 interfaces")."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from veilkit import Anonymizer
from veilkit.demo.corpus import generate_corpus
from veilkit.types import EntityType, Span

TEXTS = [r["text"] for r in generate_corpus(n=40)]
L4_SRC = Path(__file__).resolve().parents[1] / "src" / "veilkit" / "l4"


@pytest.mark.parametrize("level", [1, 2, 3])
def test_anonymize_at_own_level_is_anonymize_with_spans(level):
    a = Anonymizer(level=level, salt="s").fit(TEXTS)
    b = Anonymizer(level=level, salt="s").fit(TEXTS)
    for text in TEXTS:
        assert a.anonymize_at(text, level) == b.anonymize_with_spans(text)


def test_l3_then_l1_on_one_instance_matches_separate_l3_and_l1_runs():
    l3 = Anonymizer(level=3, salt="s").fit(TEXTS)
    l1 = Anonymizer(level=1, salt="s").fit(TEXTS)
    both = Anonymizer(level=3, salt="s").fit(TEXTS)
    for text in TEXTS:
        assert both.anonymize_at(text, 3)[0] == l3.anonymize(text)
        assert both.anonymize_at(text, 1)[0] == l1.anonymize(text)


def test_detect_returns_the_spans_anonymize_uses_and_registers_nothing():
    anon = Anonymizer(level=3, salt="s").fit(TEXTS)
    before = anon.mapping()
    spans = anon.detect(TEXTS[0])
    assert anon.mapping() == before
    assert spans == anon.anonymize_with_spans(TEXTS[0])[1]


def test_refill_turns_issued_placeholders_into_the_l1_fakes():
    text = "Ping Dana Kim at dana.kim@globex.example or (415) 555-0123."
    l1 = Anonymizer(level=1, salt="s").fit([text])
    anon = Anonymizer(level=3, salt="s").fit([text])
    masked, _ = anon.anonymize_at(text, 3)
    anon.anonymize_at(text, 1)
    assert anon.issued_placeholders() == {"[PERSON_1]", "[EMAIL_1]", "[PHONE_1]"}
    assert anon.refill(masked) == l1.anonymize(text)
    reordered = "[PHONE_1] / [EMAIL_1] / [PERSON_1] and [PERSON_9] [Your Name]"
    filled = anon.refill(reordered)
    assert filled.endswith("and [PERSON_9] [Your Name]")  # not issued: left alone
    assert "Dana" not in filled and "[PHONE_1]" not in filled


def test_replace_spans_observes_and_numbers_new_values_like_l3():
    anon = Anonymizer(level=3, salt="s").fit(["Ask Dana Kim."])
    anon.anonymize_at("Ask Dana Kim.", 3)
    text = "Lena Park joined."
    out = anon.replace_spans(text, [Span(0, 9, EntityType.PERSON, "Lena Park")], 3)
    assert out == "[PERSON_2] joined."
    assert "[PERSON_2]" in anon.issued_placeholders()
    assert "Lena" not in anon.refill(out)
    assert "Park" not in anon.refill(out)


def test_replace_spans_rejects_unknown_levels():
    with pytest.raises(ValueError):
        Anonymizer(level=3).replace_spans("x", [], 4)


def test_l4_code_uses_no_private_members():
    """ACCEPTANCE v0.3 item 2: no L4 code touches leading-underscore members."""
    offenders = []
    for path in sorted(L4_SRC.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Attribute)
                and node.attr.startswith("_")
                and not node.attr.startswith("__")
            ):
                offenders.append(f"{path.name}:{node.lineno} .{node.attr}")
            if isinstance(node, ast.ImportFrom):
                offenders += [
                    f"{path.name}:{node.lineno} import {a.name}"
                    for a in node.names
                    if a.name.startswith("_")
                ]
    assert offenders == []
