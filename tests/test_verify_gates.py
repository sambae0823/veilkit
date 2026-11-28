"""The ``make demo`` quality gates match docs/ACCEPTANCE.md and pass on the demo corpus.

The gate list lives in the Makefile (``L1_GATES``, ``L3_GATES``) as
``--fail-if`` expressions. These tests check that the list covers every
"Quality gates" threshold (v0.1 and v0.2), that every metric is a real ``report.json`` summary
key, and that the demo corpus passes while a tightened threshold would not.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest

from veilkit.demo.corpus import generate_corpus
from veilkit.eval.failif import check_fail_if, parse_fail_if
from veilkit.eval.runner import run_eval
from veilkit.types import STRUCTURED_TYPES

ROOT = Path(__file__).resolve().parents[1]

#: ACCEPTANCE.md "Quality gates", L1: zero leaks and zero canary survival for these types.
L1_ZERO_TYPES = ("EMAIL", "PHONE", "SSN", "CREDIT_CARD", "IP_ADDRESS", "API_KEY", "URL", "HANDLE")
#: There is no HANDLE canary kind, so HANDLE is gated by leak rate only.
L1_CANARY_TYPES = tuple(t for t in L1_ZERO_TYPES if t != "HANDLE")

EXPECTED_L1 = {
    *(f"leak_rate_{t}>0" for t in L1_ZERO_TYPES),
    *(f"canary_survival_{t}>0" for t in L1_CANARY_TYPES),
    "leak_rate_PERSON>0.10",
    "canary_survival_PERSON_COMMON>0.10",
    "consistency<1",
    "false_positive_rate>0.05",
    # v0.2: L1 replaces dates and money, and standalone orgs must not leak
    "leak_rate_DATE>0",
    "leak_rate_MONEY>0",
    "leak_rate_ORG>0.10",
}
EXPECTED_L3 = {
    *(f"leak_rate_{t}>0" for t in sorted(str(t) for t in STRUCTURED_TYPES)),
    "leak_rate_structured>0",
    "leak_rate_ORG>0.10",  # v0.2
}


def _makefile() -> str:
    path = ROOT / "Makefile"
    if not path.exists():
        pytest.skip("Makefile not present")
    return path.read_text(encoding="utf-8")


def _variable(makefile: str, name: str) -> str:
    match = re.search(rf"^{name} = \\\n((?:\t.*\\\n)*\t.*)$", makefile, re.MULTILINE)
    assert match, f"{name} not found in the Makefile"
    return match.group(1).replace("\\\n", " ")


def _gates(name: str) -> list[str]:
    words = shlex.split(_variable(_makefile(), name))
    assert words[::2] == ["--fail-if"] * (len(words) // 2) and len(words) % 2 == 0
    return words[1::2]


def _salt() -> str:
    match = re.search(r"^GATE_SALT = (\S+)$", _makefile(), re.MULTILINE)
    assert match
    return match.group(1)


@pytest.fixture(scope="module")
def demo_summaries() -> dict[int, dict]:
    """Summaries the gate runs see: ``veilkit eval --salt GATE_SALT`` (canary seed 0)."""
    corpus = generate_corpus()
    return {level: run_eval(corpus, level, salt=_salt())["summary"] for level in (1, 3)}


def test_gate_lists_match_acceptance():
    assert set(_gates("L1_GATES")) == EXPECTED_L1
    assert set(_gates("L3_GATES")) == EXPECTED_L3
    for expr in _gates("L1_GATES") + _gates("L3_GATES"):
        parse_fail_if(expr)  # well-formed


def test_demo_recipe_runs_both_gates():
    makefile = _makefile()
    recipe = makefile.split("\ndemo:\n", 1)[1].split("\n\n", 1)[0]
    lines = [line.strip() for line in recipe.splitlines() if line.startswith("\t")]
    assert lines[0].startswith("veilkit demo --out $(DEMO_OUT)")
    l1 = next(line for line in lines if "--level 1" in line)
    l3 = next(line for line in lines if "--level 3" in line)
    for line, var in ((l1, "$(L1_GATES)"), (l3, "$(L3_GATES)")):
        assert line.startswith("veilkit eval $(DEMO_OUT)/corpus.jsonl")
        assert "--salt $(GATE_SALT)" in line and line.endswith(var)
    assert lines.index(l1) > 0 and lines.index(l3) > lines.index(l1)


@pytest.mark.parametrize(("level", "name"), [(1, "L1_GATES"), (3, "L3_GATES")])
def test_gate_metrics_are_real_summary_keys_and_pass(demo_summaries, level, name):
    summary = demo_summaries[level]
    gates = _gates(name)
    missing = [e for e in gates if parse_fail_if(e)[0] not in summary]
    assert not missing, f"not in the L{level} summary: {missing}"
    assert check_fail_if(summary, gates) == []


def test_a_tightened_gate_fails(demo_summaries):
    """Sanity check of the mechanism: a threshold the demo cannot meet is reported."""
    summary = demo_summaries[1]
    assert summary["leak_rate_PERSON"] > 0  # rare names leak on purpose in the demo corpus
    assert check_fail_if(summary, ["leak_rate_PERSON>0"]) != []


def test_org_standalone_canary_is_reported_but_not_gated(demo_summaries):
    for level, name in ((1, "L1_GATES"), (3, "L3_GATES")):
        assert "canary_survival_ORG_STANDALONE" in demo_summaries[level]
        assert not any("ORG_STANDALONE" in e for e in _gates(name))


@pytest.mark.parametrize(
    "stricter", ["leak_rate_ORG>=0", "canary_survival_ORG_STANDALONE>=0", "leak_rate_DATE>=0"]
)
def test_a_stricter_v02_threshold_fails(demo_summaries, stricter):
    assert check_fail_if(demo_summaries[1], [stricter]) != []
