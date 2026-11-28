import pytest

from veilkit.types import STRUCTURED_TYPES, TYPE_PRIORITY, EntityType, Span, type_rank

ALL_TYPES = [
    "PERSON", "ORG", "EMAIL", "PHONE", "SSN", "CREDIT_CARD", "IP_ADDRESS",
    "URL", "API_KEY", "HANDLE", "CUSTOM", "DATE", "MONEY", "NUMBER_ID",
]  # fmt: skip


def test_entity_types_are_exactly_the_spec_set():
    assert [t.value for t in EntityType] == ALL_TYPES


def test_entity_type_is_a_str_enum():
    assert EntityType.EMAIL == "EMAIL"
    assert str(EntityType.EMAIL) == "EMAIL"
    assert EntityType("PHONE") is EntityType.PHONE


def test_type_priority_is_a_total_order_over_all_types():
    assert isinstance(TYPE_PRIORITY, tuple)
    assert len(TYPE_PRIORITY) == len(set(TYPE_PRIORITY)) == len(EntityType)
    assert set(TYPE_PRIORITY) == set(EntityType)
    assert type_rank(TYPE_PRIORITY[0]) == 0


def test_type_priority_prefers_specific_structured_types():
    assert type_rank(EntityType.EMAIL) < type_rank(EntityType.HANDLE)
    assert type_rank(EntityType.CREDIT_CARD) < type_rank(EntityType.NUMBER_ID)
    assert type_rank(EntityType.URL) < type_rank(EntityType.ORG)


def test_structured_types():
    assert {t.value for t in STRUCTURED_TYPES} == {
        "EMAIL", "PHONE", "SSN", "CREDIT_CARD", "IP_ADDRESS", "URL",
        "API_KEY", "HANDLE", "NUMBER_ID",
    }  # fmt: skip


def test_span_defaults_and_immutability():
    s = Span(4, 9, EntityType.PERSON, "Alice")
    assert s.source == "regex"
    assert s.score == 1.0
    assert len(s) == 5
    with pytest.raises(AttributeError):
        s.start = 0  # type: ignore[misc]


def test_span_is_hashable_and_comparable():
    a = Span(0, 3, EntityType.ORG, "Foo", source="learned", score=0.5)
    b = Span(0, 3, EntityType.ORG, "Foo", source="learned", score=0.5)
    assert a == b
    assert len({a, b}) == 1


def test_span_coerces_type_string():
    assert Span(0, 1, "SSN", "x").type is EntityType.SSN  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("start", "end", "text"),
    [(-1, 2, "abc"), (3, 2, ""), (0, 3, "ab")],
)
def test_span_rejects_inconsistent_offsets(start, end, text):
    with pytest.raises(ValueError):
        Span(start, end, EntityType.CUSTOM, text)


def test_span_overlaps_is_half_open():
    a = Span(0, 5, EntityType.PERSON, "Alice")
    assert a.overlaps(Span(4, 6, EntityType.PERSON, "e "))
    assert not a.overlaps(Span(5, 7, EntityType.PERSON, " B"))
