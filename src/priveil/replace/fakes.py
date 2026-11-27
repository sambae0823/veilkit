"""Keyed fake generators drawing only from reserved/test ranges (owner: core).

Every generator takes a deterministic ``seed`` (derived by the
:class:`~priveil.replace.mapping.Mapper` from ``HMAC(salt, type|value)``) and
returns a value that cannot be real:

* emails and URLs under the ``.example`` TLD (RFC 2606)
* phones with exchange ``555`` and line ``01xx``
* SSNs with area ``000``
* credit cards with test BIN ``4000 00...``, Luhn-valid
* IPv4 from RFC 5737 (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24)
* org names invented from built-in syllables (not real brands)
"""

from __future__ import annotations

from collections.abc import Callable

from priveil.types import EntityType

#: Signature of a fake generator: ``(seed, original) -> fake``. ``original`` is
#: passed so generators can mirror its shape (separators, length, case).
FakeGenerator = Callable[[int, str], str]


def fake_first_name(seed: int) -> str:
    raise NotImplementedError("implemented by the core task")


def fake_last_name(seed: int) -> str:
    raise NotImplementedError("implemented by the core task")


def fake_org(seed: int) -> str:
    raise NotImplementedError("implemented by the core task")


def fake_email(seed: int, original: str = "") -> str:
    raise NotImplementedError("implemented by the core task")


def fake_url(seed: int, original: str = "") -> str:
    raise NotImplementedError("implemented by the core task")


def fake_phone(seed: int, original: str = "") -> str:
    raise NotImplementedError("implemented by the core task")


def fake_ssn(seed: int, original: str = "") -> str:
    raise NotImplementedError("implemented by the core task")


def fake_credit_card(seed: int, original: str = "") -> str:
    raise NotImplementedError("implemented by the core task")


def fake_ip(seed: int, original: str = "") -> str:
    raise NotImplementedError("implemented by the core task")


def fake_api_key(seed: int, original: str = "") -> str:
    raise NotImplementedError("implemented by the core task")


def fake_number_id(seed: int, original: str = "") -> str:
    raise NotImplementedError("implemented by the core task")


def generator_for(entity_type: EntityType) -> FakeGenerator:
    """Return the structured-type generator for ``entity_type``."""
    raise NotImplementedError("implemented by the core task")
