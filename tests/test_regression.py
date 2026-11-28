"""v0.2 item 6: the exact regression sentence from docs/ACCEPTANCE.md.

At L1 none of the six sensitive strings may survive (case-insensitive); at L3
each one becomes a typed placeholder.
"""

from __future__ import annotations

import re

import pytest

from veilkit import Anonymizer, anonymize
from veilkit.types import EntityType as T

SENTENCE = (
    "ok synced with Ravi Iqbal (@ravi.iqbal) and Zantoro wants the renewal at £619.08, "
    "signing on 2025-02-21"
)
SENSITIVE = ("Ravi", "Iqbal", "ravi.iqbal", "Zantoro", "619.08", "2025-02-21")


@pytest.mark.parametrize("salt", ["regression", "a", "b", "c", "veilkit-demo"])
def test_l1_leaves_none_of_the_six_strings(salt):
    out = anonymize(SENTENCE, level=1, salt=salt)
    for value in SENSITIVE:
        assert value.lower() not in out.lower(), (value, out)
    # The sentence keeps its shape: only the sensitive values changed.
    assert out.startswith("ok synced with ") and " wants the renewal at £" in out
    assert re.search(r", signing on \d{4}-\d{2}-\d{2}$", out)


def test_l3_replaces_each_original_with_a_typed_placeholder():
    out, spans = Anonymizer(level=3, salt="regression").anonymize_with_spans(SENTENCE)
    for value in SENSITIVE:
        assert value.lower() not in out.lower(), (value, out)
    assert out == (
        "ok synced with [PERSON_1] ([HANDLE_1]) and [ORG_1] wants the renewal at "
        "[MONEY_1], signing on [DATE_1]"
    )
    typed = {s.text: s.type for s in spans}
    assert typed == {
        "Ravi Iqbal": T.PERSON,
        "@ravi.iqbal": T.HANDLE,
        "Zantoro": T.ORG,
        "£619.08": T.MONEY,
        "2025-02-21": T.DATE,
    }
