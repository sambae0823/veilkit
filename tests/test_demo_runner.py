import json
import re

import pytest

from veilkit.demo import run_demo
from veilkit.demo import runner as demo_runner
from veilkit.demo.corpus import generate_corpus


def _fake_report(level):
    return {
        "level": level,
        "summary": {
            "leak_rate": 0.02 * level,
            "leak_rate_EMAIL": 0.0,
            "canary_survival": 0.05 / level,
            "recall": 0.9,
            "false_positive_spans": 0,
            "false_positive_rate": 0.01,
            "text_retention": 1.0 - 0.2 * level,
            "consistency": 1.0,
            "records": 300,
            "flag": True,
        },
    }


@pytest.fixture
def patched(monkeypatch):
    calls = []

    def fake_run_eval(records, level, **kwargs):
        calls.append((len(records), level, kwargs))
        return _fake_report(level)

    def fake_write_report(report, out_dir):
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "report.json").write_text(json.dumps(report), encoding="utf-8")
        (out_dir / "report.html").write_text("<html></html>", encoding="utf-8")
        return out_dir / "report.json", out_dir / "report.html"

    monkeypatch.setattr(demo_runner.eval_runner, "run_eval", fake_run_eval)
    monkeypatch.setattr(demo_runner.eval_report, "write_report", fake_write_report)
    return calls


def test_run_demo_writes_everything(tmp_path, patched):
    out = tmp_path / "demo"
    reports = run_demo(out)
    assert sorted(reports) == [1, 2, 3]
    assert [level for _, level, _ in patched] == [1, 2, 3]
    assert all(n == 300 for n, _, _ in patched)
    # Fixed salt: the demo is reproducible.
    assert len({kw["salt"] for _, _, kw in patched}) == 1
    for level in (1, 2, 3):
        assert (out / f"L{level}" / "report.json").is_file()
        assert (out / f"L{level}" / "report.html").is_file()
    lines = (out / "corpus.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == generate_corpus()
    assert (out / "index.html").is_file()


def test_index_is_self_contained_and_themed(tmp_path, patched):
    run_demo(tmp_path)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert page.startswith("<!doctype html>")
    assert "<svg" in page and "<rect" in page  # the chart
    assert "prefers-color-scheme: dark" in page
    for level in (1, 2, 3):
        assert f'href="L{level}/report.html"' in page
    # No external assets or network: only relative links to the level reports.
    assert not re.search(r"""(src|href)=["'](https?:)?//""", page)
    assert "<script" not in page and "@import" not in page
    # Honest wording.
    assert "guaranteed" not in page.lower().replace("not guarantee", "")
    assert "measured" in page.lower()


def test_index_contains_no_corpus_text(tmp_path, patched):
    run_demo(tmp_path)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    for record in generate_corpus()[:50]:
        for e in record["entities"]:
            value = record["text"][e["start"] : e["end"]]
            if e["type"] not in {"ORG", "DATE", "MONEY"}:
                assert value not in page


def test_chart_metric_selection_prefers_headlines():
    summaries = [_fake_report(lv)["summary"] for lv in (1, 2, 3)]
    numeric = [{k: float(v) for k, v in s.items() if not isinstance(v, bool)} for s in summaries]
    chosen = demo_runner.select_chart_metrics(numeric)
    keys = [key for _, key, _ in chosen]
    assert keys == [
        "leak_rate",  # the overall key, not leak_rate_EMAIL
        "canary_survival",
        "recall",
        "false_positive_rate",  # not false_positive_spans, a count
        "text_retention",
        "consistency",
    ]
    assert "records" not in keys  # outside [0, 1]


def test_chart_shows_the_intended_metrics_on_the_real_demo_reports():
    """The chart keys must be real report.json summary keys, all of them present."""
    corpus = generate_corpus()
    summaries = [
        demo_runner._numeric_summary(
            demo_runner.eval_runner.run_eval(corpus, lv, salt=demo_runner.DEMO_SALT)
        )
        for lv in (1, 3)
    ]
    chosen = demo_runner.select_chart_metrics(summaries)
    assert chosen == list(demo_runner.HEADLINES)


def test_index_marks_kept_by_design_values():
    # No level keeps a type since v0.2; the marker still works if one ever does.
    reports = {
        2: {
            "summary": {"leak_rate_CUSTOM": 1.0, "leak_rate_EMAIL": 0.0},
            "kept_by_design": {"summary_keys": ["leak_rate_CUSTOM"]},
        },
        3: {"summary": {"leak_rate_CUSTOM": 0.0, "leak_rate_EMAIL": 0.0}, "kept_by_design": None},
    }
    page = demo_runner.render_index(reports, generate_corpus(n=5))
    assert '<td class="num">1.000*</td>' in page
    assert '<td class="num">0.000*</td>' not in page
    assert "kept by design at L2" in page


def test_index_marks_nothing_kept_for_real_reports():
    reports = {lv: {"summary": {"leak_rate_DATE": 0.0}, "kept_by_design": None} for lv in (1, 3)}
    page = demo_runner.render_index(reports, generate_corpus(n=5))
    assert "kept by design" not in page


def test_chart_metric_selection_falls_back_to_unit_metrics():
    summaries = [{"alpha": 0.5, "beta": 3.0}, {"alpha": 0.4, "beta": 2.0}]
    assert demo_runner.select_chart_metrics(summaries) == [("alpha", "alpha", False)]
    assert demo_runner.select_chart_metrics([]) == []
