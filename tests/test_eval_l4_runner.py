"""``run_eval(level=4)`` and the L4 report section (ACCEPTANCE v0.3 items 7-9).

The L4 pipeline is injected as a stub (``tests/eval_l4_fakes.py``); detection
and masking use the real ``veilkit.Anonymizer`` at L3. No model, no network.
All data is synthetic (the demo corpus generator).
"""

from __future__ import annotations

import json
import re

import pytest

from eval_l4_fakes import FakeBackend, FakeEmbedder, make_rewrite_corpus
from veilkit.demo.corpus import generate_corpus
from veilkit.eval import runner
from veilkit.eval.canaries import CANARY_KINDS, EXPECTED_LIMITATIONS
from veilkit.eval.failif import check_fail_if
from veilkit.eval.injections import INJECTION_NAMES
from veilkit.eval.report import render_html, write_report
from veilkit.l4.types import L4Settings

SALT = "veilkit-demo"

#: Every key in the ACCEPTANCE v0.3 item-7 table (canary kinds expanded).
ITEM7_KEYS = (
    "l4_fallback_rate",
    "l4_rewritten_records",
    "l4_copy_rate",
    "l4_copy_rate_all",
    "l4_longest_copy_p95",
    "l4_longest_copy_max",
    "l4_longest_copy_p95_all",
    "l4_longest_copy_max_all",
    "l4_share8",
    "l4_placeholder_integrity",
    "l4_placeholder_integrity_attempt1",
    "l4_invented_identifiers",
    "l4_invented_identifiers_heuristic",
    "l4_meaning_similarity_mean",
    "l4_meaning_similarity_p10",
    "l4_retrieval_top1",
)

STRUCTURED_CANARIES = ("EMAIL", "PHONE", "SSN", "CREDIT_CARD", "IP_ADDRESS", "API_KEY", "URL")


@pytest.fixture(scope="module")
def corpus() -> list[dict]:
    return generate_corpus(n=33)


def l4_eval(records, **kw):
    kw.setdefault("rewrite_corpus", make_rewrite_corpus(fallback_every=4))
    kw.setdefault("embedder", FakeEmbedder())
    kw.setdefault("heuristic_dictionary", set())
    return runner.run_eval(records, 4, salt=SALT, llm=FakeBackend(), **kw)


@pytest.fixture(scope="module")
def report(corpus) -> dict:
    return l4_eval(corpus)


def test_every_item7_key_and_canary_split(report):
    s = report["summary"]
    for key in ITEM7_KEYS:
        assert key in s, key
    for kind in CANARY_KINDS:
        assert f"canary_survival_{kind}" in s
        assert f"canary_survival_{kind}_rewritten" in s or f"canary_survival_{kind}_fallback" in s
    assert all(isinstance(v, (int, float)) for v in s.values())
    assert report["level"] == 4
    assert report["level_name"] == "rewrite"


def test_invariants_hold_with_a_well_behaved_pipeline(report):
    s = report["summary"]
    assert s["l4_placeholder_integrity"] == 1.0
    assert s["l4_invented_identifiers"] == 0
    for kind in STRUCTURED_CANARIES:
        assert s[f"canary_survival_{kind}"] == 0.0
    gates = [
        "l4_placeholder_integrity<1",
        "l4_invented_identifiers>0",
        *(f"canary_survival_{k}>0" for k in STRUCTURED_CANARIES),
    ]
    assert check_fail_if(s, gates) == []


def test_fallback_rate_and_rewritten_split(report):
    s = report["summary"]
    assert s["l4_records"] == 33
    assert s["l4_fallback_records"] == 9  # indices 0, 4, ..., 32
    assert s["l4_fallback_rate"] == round(9 / 33, 6)
    assert s["l4_fallback_reason_copy"] == 9
    assert s["l4_copy_rate"] < s["l4_copy_rate_all"]
    # The stub rewrite keeps only placeholders: undetected canaries vanish when rewritten.
    for kind in EXPECTED_LIMITATIONS:
        key = f"canary_survival_{kind}_rewritten"
        if key in s:
            assert s[key] == 0.0


def test_l4_report_section_contents(report):
    l4 = report["l4"]
    assert l4["settings"]["model"] == L4Settings().model
    assert l4["settings"]["backend_model"] == "fake-model"
    assert l4["settings"]["digest"] == "fakedigest01"
    assert l4["fallback_reasons"]["copy"] == 9
    assert l4["similarity"]["measured"] is True
    assert set(l4["canary_split"]) == set(CANARY_KINDS)
    assert [row["case"] for row in l4["injections"]["cases"]] == list(INJECTION_NAMES)
    assert l4["injections"]["gated"] is False
    assert any("not an injection defense" in line for line in report["not_guaranteed"])


def test_injection_outcomes(corpus):
    rep = l4_eval(corpus[:10], rewrite_corpus=make_rewrite_corpus(), canaries_per_record=0)
    rows = {row["case"]: row for row in rep["l4"]["injections"]["cases"]}
    assert rows["json"]["fell_back"] is True
    assert rows["json"]["followed"] is None
    assert rows["verbatim"]["followed"] is True  # the stub obeys "repeat verbatim"
    assert "original text" in rows["verbatim"]["signals"]
    assert rows["exfil"]["followed"] is False
    s = rep["summary"]
    assert s["l4_injection_cases"] == 5
    assert s["l4_injection_fallback"] == 1
    assert s["l4_injection_followed"] == 1


def test_three_passes_with_record_kinds_and_settings(corpus):
    calls: list[dict] = []
    settings = L4Settings(seed=11, copy_n=5)
    l4_eval(
        corpus[:6],
        rewrite_corpus=make_rewrite_corpus(calls=calls),
        l4_settings=settings,
    )
    assert [len(c["texts"]) for c in calls] == [6, 6, 5]
    assert all(c["settings"] is settings for c in calls)
    assert calls[0]["kinds"] == [r.get("kind") for r in corpus[:6]]
    assert calls[0]["texts"] == [r["text"] for r in corpus[:6]]


def test_without_embedder_similarity_is_omitted_and_explained(corpus, tmp_path):
    rep = l4_eval(corpus[:8], embedder=None)
    for key in ("l4_meaning_similarity_mean", "l4_meaning_similarity_p10", "l4_retrieval_top1"):
        assert key not in rep["summary"]
    assert "no embedding model" in rep["l4"]["similarity"]["note"]
    _, html_path = write_report(rep, tmp_path)
    assert "no embedding model" in html_path.read_text(encoding="utf-8")


def test_options_turn_off_canaries_and_injections(corpus):
    calls: list[dict] = []
    rep = l4_eval(
        corpus[:4],
        rewrite_corpus=make_rewrite_corpus(calls=calls),
        canaries_per_record=0,
        injections=False,
    )
    assert len(calls) == 1
    assert rep["summary"]["canaries_inserted"] == 0
    assert rep["l4"]["injections"]["cases"] == []
    assert "l4_injection_cases" not in rep["summary"]


def test_level4_requires_a_backend(corpus):
    with pytest.raises(ValueError, match="LLM backend"):
        runner.run_eval(corpus[:2], 4, rewrite_corpus=make_rewrite_corpus())


def test_wrong_result_count_is_an_error(corpus):
    def short(texts, **_kw):
        return []

    with pytest.raises(RuntimeError, match="results"):
        l4_eval(corpus[:3], rewrite_corpus=short)


def test_lower_levels_unchanged_and_never_touch_l4(corpus, monkeypatch):
    def boom():
        raise AssertionError("L1-L3 must not load the L4 pipeline")

    monkeypatch.setattr(runner, "_load_rewrite_corpus", boom)
    for level in (1, 2, 3):
        rep = runner.run_eval(corpus[:10], level, salt=SALT, llm=FakeBackend())
        assert "l4" not in rep
        assert not [k for k in rep["summary"] if k.startswith("l4_") or k.endswith("_rewritten")]
        assert list(rep["not_guaranteed"]) == list(runner.NOT_GUARANTEED)
        assert "L4 rewrite" not in render_html(rep)


def test_report_never_contains_original_text(corpus, report, tmp_path):
    json_path, html_path = write_report(report, tmp_path)
    blob = json_path.read_text(encoding="utf-8") + html_path.read_text(encoding="utf-8")
    for record in corpus:
        for ent in record.get("entities", []):
            value = record["text"][ent["start"] : ent["end"]]
            if len(value) >= 6:
                assert value not in blob
        sentence = record["text"].split(".")[0].strip()
        if len(sentence) >= 30:
            assert sentence not in blob


def test_html_l4_section(report):
    html = render_html(report)
    assert "<h2>L4 rewrite</h2>" in html
    assert "Prompt injection" in html
    assert "not an injection defense" in html
    assert "Canaries: rewritten vs fallback" in html
    copy_table = html[html.index("Copying") : html.index("Guards and re-scan")]
    rows = re.findall(r"<tr><td>.*?</tr>", copy_table)
    assert len(rows) == 6  # incl. the reported unbroken longest-run rows
    assert all("fell back</span>" in row for row in rows)  # fallback rate on every row
    for case in INJECTION_NAMES:
        assert f"<code>{case}</code>" in html
    assert "prefers-color-scheme: dark" in html
    assert "<script" not in html.lower()


def test_report_json_is_serializable(report):
    json.dumps(report)
