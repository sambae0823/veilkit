"""``--fail-if`` parsing and checking (eval task)."""

from __future__ import annotations

import pytest

from veilkit.eval.failif import OPERATORS, check_fail_if, parse_fail_if


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("leak_rate_EMAIL>0", ("leak_rate_EMAIL", ">", 0.0)),
        ("leak_rate_EMAIL >= 0.5", ("leak_rate_EMAIL", ">=", 0.5)),
        ("consistency<1", ("consistency", "<", 1.0)),
        ("consistency<=0.99", ("consistency", "<=", 0.99)),
        ("canary_survival_PERSON_COMMON==1", ("canary_survival_PERSON_COMMON", "==", 1.0)),
        ("  false_positive_rate != 0  ", ("false_positive_rate", "!=", 0.0)),
        ("records>-1e3", ("records", ">", -1000.0)),
    ],
)
def test_parse_fail_if(expr, expected):
    assert parse_fail_if(expr) == expected


def test_all_operators_parse():
    for op in OPERATORS:
        assert parse_fail_if(f"m{op}1")[1] == op


@pytest.mark.parametrize(
    "expr", ["", "consistency", ">0", "m>", "m>abc", "m=1", "m=>1", "m>1 2", "m>nan", "1m>0"]
)
def test_parse_fail_if_rejects_malformed(expr):
    with pytest.raises(ValueError):
        parse_fail_if(expr)


SUMMARY = {"leak_rate_EMAIL": 0.0, "consistency": 1.0, "false_positive_rate": 0.08}


def test_check_fail_if_passes_and_violates():
    assert check_fail_if(SUMMARY, []) == []
    assert check_fail_if(SUMMARY, ["leak_rate_EMAIL>0", "consistency<1"]) == []
    violations = check_fail_if(SUMMARY, ["false_positive_rate>0.05", "consistency==1"])
    assert len(violations) == 2
    assert "false_positive_rate = 0.08" in violations[0]


def test_check_fail_if_unknown_metric_is_a_violation():
    violations = check_fail_if(SUMMARY, ["leak_rate_PASSPORT>0"])
    assert len(violations) == 1
    assert "unknown metric 'leak_rate_PASSPORT'" in violations[0]


def test_check_fail_if_raises_on_malformed():
    with pytest.raises(ValueError):
        check_fail_if(SUMMARY, ["consistency"])
