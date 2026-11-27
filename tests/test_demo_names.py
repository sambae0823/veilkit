import importlib
from collections.abc import Mapping

import pytest
from faker.config import AVAILABLE_LOCALES

from priveil.demo.names import COMMON_FIRST_NAMES, LAST_NAMES, RARE_FIRST_NAMES


def _faker_first_names() -> set[str]:
    """Every first name in every installed Faker locale's person provider."""
    names: set[str] = set()
    for locale in AVAILABLE_LOCALES:
        try:
            module = importlib.import_module(f"faker.providers.person.{locale}")
        except ImportError:
            continue
        provider = getattr(module, "Provider", None)
        for attr in dir(provider):
            if not attr.startswith("first_name"):
                continue
            value = getattr(provider, attr)
            if not isinstance(value, (list, tuple, set, frozenset, Mapping)):
                continue  # methods, properties and other non-list attributes
            names.update(str(name).casefold() for name in value)
    return names


@pytest.fixture(scope="module")
def faker_first_names():
    names = _faker_first_names()
    assert len(names) > 1000, "expected Faker's locale first-name lists to be installed"
    return names


def test_rare_names_absent_from_every_faker_locale(faker_first_names):
    present = [n for n in RARE_FIRST_NAMES if n.casefold() in faker_first_names]
    assert present == []


def test_lists_are_non_empty_unique_and_disjoint():
    for names in (COMMON_FIRST_NAMES, RARE_FIRST_NAMES, LAST_NAMES):
        assert names
        assert len(set(names)) == len(names)
        assert all(n.isalpha() and n[0].isupper() for n in names)
    assert not set(COMMON_FIRST_NAMES) & set(RARE_FIRST_NAMES)


def test_rare_names_are_a_minority_of_the_list():
    assert len(RARE_FIRST_NAMES) < len(COMMON_FIRST_NAMES) / 2
