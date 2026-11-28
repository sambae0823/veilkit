"""run_eval, report.json/report.html and the eval CLI path (eval task).

The real core anonymizer is built by another task, so these tests inject the
small :class:`FakeAnonymizer`. All data is synthetic.
"""

from __future__ import annotations

import json
import re

import pytest

from eval_fake_anonymizer import FakeAnonymizer
from priveil.eval import runner
from priveil.eval.canaries import CANARY_KINDS
from priveil.eval.failif import check_fail_if
from priveil.eval.report import render_html, write_report

TEMPLATES = [
    "Hi team, Jennifer Smith reported the export bug. Reach her at jen.s@acme.example.",
    "Customer called from (415) 555-0142 on 2025-03-04 about invoice 88.",
    "Dana opened a ticket. SSN on the form was 000-12-3456, please purge it.",
    "Server 192.0.2.44 rejected key sk_live_abcdefghijklmnop1234 yesterday.",
    "Quorline Talvorre asked about project Thistlewick on 2025-03-05.",
]


def _labeled_corpus(n: int = 20) -> list[dict]:
    patterns = {
        "PERSON": r"Jennifer Smith|Dana|Quorline Talvorre",
        "EMAIL": r"jen\.s@acme\.example",
        "PHONE": r"\(415\) 555-0142",
        "SSN": r"000-12-3456",
        "IP_ADDRESS": r"192\.0\.2\.44",
        "API_KEY": r"sk_live_\w+",
        "DATE": r"2025-03-0\d",
    }
    records = []
    for i in range(n):
        text = TEMPLATES[i % len(TEMPLATES)]
        entities = [
            {"start": m.start(), "end": m.end(), "type": etype}
            for etype, pat in patterns.items()
            for m in re.finditer(pat, text)
        ]
        records.append({"id": i, "text": text, "entities": entities})
    return records


@pytest.fixture(autouse=True)
def fake_anonymizer(monkeypatch):
    FakeAnonymizer.instances.clear()
    monkeypatch.setattr(runner, "Anonymizer", FakeAnonymizer)
    return FakeAnonymizer


def _sensitive_values(records: list[dict]) -> set[str]:
    return {r["text"][e["start"] : e["end"]] for r in records for e in r["entities"]}


def test_run_eval_summary_and_sections():
    records = _labeled_corpus()
    report = runner.run_eval(records, 1, salt="s", seed=0)
    s = report["summary"]

    assert report["level"] == 1 and report["level_name"] == "pseudonymize"
    assert s["records"] == 20 and s["labeled_records"] == 20
    assert s["canaries_inserted"] == 20
    for kind in CANARY_KINDS:
        assert f"canary_survival_{kind}" in s
    # the fake detects structured canaries and dictionary names, not rare names/codenames
    for kind in ("EMAIL", "PHONE", "SSN", "CREDIT_CARD", "IP_ADDRESS", "API_KEY", "URL"):
        assert s[f"canary_survival_{kind}"] == 0.0, kind
    assert s["canary_survival_PERSON_COMMON"] == 0.0
    assert s["canary_survival_PERSON_RARE"] == 1.0
    assert s["canary_partial_survival_PERSON_RARE"] == 1.0
    assert s["canary_survival_CODENAME"] == 1.0
    assert s["canary_survival"] == 0.0
    assert report["canaries"]["per_kind"]["CODENAME"]["expected_limitation"] is True

    # labeled metrics
    assert s["recall_EMAIL"] == 1.0 and s["leak_rate_EMAIL"] == 0.0
    assert s["leak_rate_SSN"] == 0.0 and s["leak_rate_API_KEY"] == 0.0
    assert s["recall_DATE"] == 0.0 and s["leak_rate_DATE"] == 1.0  # fake keeps dates
    assert report["labeled"]["per_type"]["DATE"]["kept_by_level"] is True
    # "Quorline Talvorre" is not in the dictionary: 4 of 12 PERSON values leak
    assert s["leak_rate_PERSON"] == pytest.approx(4 / 12, abs=1e-6)
    assert s["leak_rate_structured"] == 0.0
    # overall leak rate leaves out DATE, which L1 keeps on purpose: 4 of 32 values
    assert s["leak_rate"] == pytest.approx(4 / 32, abs=1e-6)
    assert s["recall"] == pytest.approx(28 / 40, abs=1e-6)  # rare names and dates missed
    assert s["false_positive_spans"] == 0 and s["false_positive_rate"] == 0.0

    # utility
    assert s["consistency"] == 1.0
    assert report["utility"]["consistency_unaligned_records"] == 0
    assert 0.0 < s["text_retention"] < 1.0
    assert s["length_ratio"] > 0

    assert all(isinstance(v, (int, float)) for v in s.values())
    assert check_fail_if(s, ["leak_rate_EMAIL>0", "consistency<1"]) == []
    assert check_fail_if(s, ["leak_rate_PERSON>0.1"]) != []


def test_run_eval_two_passes_and_settings_passed_through():
    runner.run_eval(_labeled_corpus(5), 2, salt="k", detector="regex", gazetteer=None)
    assert len(FakeAnonymizer.instances) == 2  # clean pass + canary pass
    for inst in FakeAnonymizer.instances:
        assert inst.level == 2 and inst.salt == "k" and inst.fitted


def test_run_eval_without_labels_or_canaries():
    records = [{"text": "Michael Brown wrote from jen.s@acme.example."}]
    report = runner.run_eval(records, 3, canaries_per_record=0)
    s = report["summary"]
    assert report["labeled"] is None
    assert s["canaries_inserted"] == 0
    assert not any(k.startswith(("canary_survival", "leak_rate", "recall")) for k in s)
    assert len(FakeAnonymizer.instances) == 1


def test_run_eval_detects_inconsistent_replacement(monkeypatch):
    monkeypatch.setattr(
        runner, "Anonymizer", lambda **kw: FakeAnonymizer(**kw, inconsistent=True)
    )
    records = [{"text": "Dana met Dana."}, {"text": "Dana again."}]
    report = runner.run_eval(records, 1, canaries_per_record=0)
    assert report["summary"]["consistency"] == 0.0


def test_codename_canaries_avoid_gazetteer_terms():
    records = [{"text": f"Note {i}."} for i in range(10)]
    first = runner.run_eval(records, 1)
    # find which codename seed 0 plants, then forbid it through the gazetteer
    from priveil.eval.canaries import insert_canaries

    _copies, planted = insert_canaries(records, seed=0)
    codename = next(c.value for c in planted if c.kind == "CODENAME")
    FakeAnonymizer.instances.clear()
    runner.run_eval(records, 1, gazetteer=[("CUSTOM", codename)])
    canary_text = " ".join(
        t for inst in FakeAnonymizer.instances[1:] for t in getattr(inst, "seen", [])
    )
    assert codename.lower() not in canary_text.lower()
    assert first["summary"]["canary_survival_CODENAME"] == 1.0


def test_report_never_contains_original_text_by_default(tmp_path):
    records = _labeled_corpus()
    report = runner.run_eval(records, 1, salt="secret-salt")
    json_path, html_path = write_report(report, tmp_path / "out")
    assert json_path.name == "report.json" and html_path.name == "report.html"

    raw_json = json_path.read_text(encoding="utf-8")
    html = html_path.read_text(encoding="utf-8")
    for value in _sensitive_values(records) | {r["text"] for r in records}:
        assert value not in raw_json, value
        assert value not in html, value
    assert "secret-salt" not in raw_json and "secret-salt" not in html
    assert "examples" not in report and "examples_warning" not in report

    data = json.loads(raw_json)
    assert set(data) >= {"summary", "canaries", "labeled", "utility", "not_guaranteed", "level"}
    assert data["summary"] == report["summary"]


def test_show_examples_includes_text_with_warning(tmp_path):
    records = _labeled_corpus(3)
    report = runner.run_eval(records, 1, show_examples=True)
    assert report["examples_warning"]
    assert report["examples"][0]["before"] == records[0]["text"]
    html = render_html(report)
    assert "Warning:" in html and "ORIGINAL sensitive text" in html
    assert "Before / after examples" in html


def test_html_is_self_contained_and_honest():
    report = runner.run_eval(_labeled_corpus(), 1)
    html = render_html(report)
    assert html.startswith("<!doctype html>")
    lowered = html.lower()
    for forbidden in ("http://", "https://", "<script", "<link", "@import", "url(", "src="):
        assert forbidden not in lowered, forbidden
    assert "prefers-color-scheme: dark" in html
    assert "What this does NOT guarantee" in html
    assert "Canaries" in html and "Labeled entities" in html
    assert 'class="track"' in html  # bars
    assert "guaranteed" not in lowered.replace("not guaranteed", "").replace(
        "does not guarantee", ""
    )
    for claim in ("compliant", "gdpr compliant", "hipaa compliant"):
        assert claim not in lowered


def test_html_escapes_report_strings():
    report = runner.run_eval([{"text": "x"}], 1, canaries_per_record=0, show_examples=True)
    report["examples"] = [{"before": "<b>a</b>", "after": "<i>b</i>"}]
    html = render_html(report)
    assert "<b>a</b>" not in html and "&lt;b&gt;a&lt;/b&gt;" in html


def test_cli_eval_writes_reports_and_applies_fail_if(tmp_path, monkeypatch, capsys):
    from priveil.cli import main

    src = tmp_path / "in.jsonl"
    src.write_text(
        "\n".join(json.dumps(r) for r in _labeled_corpus(10)) + "\n", encoding="utf-8"
    )
    out = tmp_path / "rep"
    code = main(["eval", str(src), "--level", "1", "--out", str(out),
                 "--fail-if", "leak_rate_EMAIL>0"])
    assert code == 0
    assert (out / "report.json").exists() and (out / "report.html").exists()

    code = main(["eval", str(src), "--out", str(out), "--fail-if", "leak_rate_PERSON>0"])
    assert code == 1
    assert "fail-if violated" in capsys.readouterr().err


def test_l1_marks_date_and_money_as_kept_by_design_not_failure():
    report = runner.run_eval(_labeled_corpus(), 1, salt="s", seed=0)
    date = report["labeled"]["per_type"]["DATE"]
    assert date["kept_by_level"] is True and date["note"] == "kept by design at L1"
    assert "note" not in report["labeled"]["per_type"]["EMAIL"]
    kept = report["kept_by_design"]
    assert kept["types"] == ["DATE", "MONEY"]
    assert kept["summary_keys"] == ["leak_rate_DATE"]  # MONEY is not labeled in this corpus
    assert "not a failure" in kept["note"]
    # The numeric value stays honest, and the overall leak_rate leaves kept types out.
    assert report["summary"]["leak_rate_DATE"] == date["leak_rate"]

    page = render_html(report)
    assert page.count("kept by design at L1") == 2  # labeled table + summary table
    assert '<tr class="kept"><td><code>DATE</code>' in page
    assert "not a failure" in page


@pytest.mark.parametrize("level", [2, 3])
def test_l2_l3_keep_nothing_by_design(level):
    report = runner.run_eval(_labeled_corpus(), level, salt="s", seed=0)
    assert report["kept_by_design"] is None
    assert all("note" not in row for row in report["labeled"]["per_type"].values())
    assert "kept by design" not in render_html(report)
