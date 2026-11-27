"""CLI smoke tests (owner: cli-docs).

The library APIs behind the handlers are monkeypatched so these tests pin the
CLI's own behavior: argument wiring, I/O, warnings and exit codes. All data
here is synthetic and uses reserved ranges (``.example``, 555-01xx).
"""

from __future__ import annotations

import io
import json
import os
import stat
import sys
from pathlib import Path
from typing import ClassVar

import pytest

import priveil.anonymizer
import priveil.demo.runner
import priveil.eval.failif
import priveil.eval.report
import priveil.eval.runner
from priveil import cli
from priveil.detectors.presidio import INSTALL_HINT, PresidioUnavailableError


class FakeAnonymizer:
    """Stand-in for ``Anonymizer`` that tags text with its level and records calls."""

    instances: ClassVar[list[FakeAnonymizer]] = []

    def __init__(self, level=1, salt=None, gazetteer=None, detector="regex"):
        self.kwargs = {"level": level, "salt": salt, "gazetteer": gazetteer, "detector": detector}
        self.fitted: list[str] | None = None
        self.calls: list[str] = []
        FakeAnonymizer.instances.append(self)

    def fit(self, texts):
        self.fitted = list(texts)
        return self

    def anonymize(self, text):
        assert self.fitted is not None, "fit must run over the corpus before anonymize"
        self.calls.append(text)
        return f"<{self.kwargs['level']}>" + text.replace("dana.kim@globex.example", "[EMAIL_1]")

    def mapping(self):
        return {"EMAIL": {"dana.kim@globex.example": "maya.lin@vorlix.example"}}


@pytest.fixture
def fake_anonymizer(monkeypatch):
    FakeAnonymizer.instances = []
    monkeypatch.setattr(priveil.anonymizer, "Anonymizer", FakeAnonymizer)
    return FakeAnonymizer


def _write_jsonl(path: Path, texts: list[str]) -> None:
    path.write_text(
        "".join(json.dumps({"id": i, "text": t}) + "\n" for i, t in enumerate(texts)),
        encoding="utf-8",
    )


# --- run --------------------------------------------------------------------


def test_run_jsonl_end_to_end(tmp_path, fake_anonymizer, capsys):
    src = tmp_path / "in.jsonl"
    out = tmp_path / "out.jsonl"
    _write_jsonl(src, ["Mail dana.kim@globex.example today", "Call 555-0142"])

    code = cli.main(["run", str(src), "-o", str(out), "--level", "2", "--salt", "s1"])

    assert code == 0
    (anon,) = fake_anonymizer.instances
    assert anon.kwargs == {"level": 2, "salt": "s1", "gazetteer": None, "detector": "regex"}
    assert anon.fitted == ["Mail dana.kim@globex.example today", "Call 555-0142"]
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert rows == [
        {"id": 0, "text": "<2>Mail [EMAIL_1] today"},
        {"id": 1, "text": "<2>Call 555-0142"},
    ]
    # No mapping file requested -> no re-identification warning.
    assert "RE-IDENTIFICATION" not in capsys.readouterr().err


def test_run_custom_field_keeps_other_keys(tmp_path, fake_anonymizer):
    src = tmp_path / "in.jsonl"
    out = tmp_path / "out.jsonl"
    src.write_text(json.dumps({"body": "hi dana", "text": "untouched"}) + "\n")

    assert cli.main(["run", str(src), "-o", str(out), "--field", "body"]) == 0
    assert json.loads(out.read_text()) == {"body": "<1>hi dana", "text": "untouched"}


def test_run_txt_whole_file_is_one_document(tmp_path, fake_anonymizer):
    src = tmp_path / "note.txt"
    out = tmp_path / "note.out.txt"
    src.write_text("line one\nline two\n", encoding="utf-8")

    assert cli.main(["run", str(src), "-o", str(out), "--level", "3"]) == 0
    assert fake_anonymizer.instances[0].calls == ["line one\nline two\n"]
    assert out.read_text(encoding="utf-8") == "<3>line one\nline two\n"


def test_run_stdin_to_stdout(monkeypatch, fake_anonymizer, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("plain text from stdin\n"))

    assert cli.main(["run", "-", "-o", "-"]) == 0
    assert capsys.readouterr().out.startswith("<1>plain text from stdin")


def test_run_passes_gazetteer_and_detector(tmp_path, fake_anonymizer):
    src = tmp_path / "in.txt"
    gaz = tmp_path / "terms.txt"
    src.write_text("Project Bluefin")
    gaz.write_text("CUSTOM\tBluefin\n")

    code = cli.main(["run", str(src), "-o", str(tmp_path / "o.txt"), "--gazetteer", str(gaz)])
    assert code == 0
    assert fake_anonymizer.instances[0].kwargs["gazetteer"] == str(gaz)


def test_run_mapping_out_writes_key_with_loud_warning(tmp_path, fake_anonymizer, capsys):
    src = tmp_path / "in.txt"
    mapping = tmp_path / "map.json"
    src.write_text("Mail dana.kim@globex.example")

    code = cli.main(["run", str(src), "-o", str(tmp_path / "o.txt"), "--mapping-out", str(mapping)])

    assert code == 0
    assert json.loads(mapping.read_text()) == {
        "EMAIL": {"dana.kim@globex.example": "maya.lin@vorlix.example"}
    }
    err = capsys.readouterr().err
    assert "RE-IDENTIFICATION KEY" in err
    assert str(mapping) in err
    if os.name == "posix":
        assert stat.S_IMODE(mapping.stat().st_mode) == 0o600


def test_run_missing_input_is_exit_2(tmp_path, fake_anonymizer, capsys):
    code = cli.main(["run", str(tmp_path / "nope.jsonl"), "-o", str(tmp_path / "o.jsonl")])
    assert code == 2
    assert "priveil: error:" in capsys.readouterr().err


def test_run_malformed_jsonl_is_exit_2(tmp_path, fake_anonymizer, capsys):
    src = tmp_path / "bad.jsonl"
    src.write_text('{"text": "ok"}\nnot json\n')
    assert cli.main(["run", str(src), "-o", str(tmp_path / "o.jsonl")]) == 2
    assert "bad.jsonl:2" in capsys.readouterr().err


def test_run_requires_output(tmp_path):
    with pytest.raises(SystemExit) as exc:
        cli.main(["run", str(tmp_path / "in.txt")])
    assert exc.value.code == 2


@pytest.mark.parametrize("level", ["0", "4", "5"])
def test_run_rejects_unimplemented_levels(tmp_path, level):
    with pytest.raises(SystemExit) as exc:
        cli.main(["run", "x.txt", "-o", "y.txt", "--level", level])
    assert exc.value.code == 2


def test_presidio_missing_gives_install_hint_exit_2(tmp_path, monkeypatch, capsys):
    class NoPresidio(FakeAnonymizer):
        def anonymize(self, text):
            raise PresidioUnavailableError(INSTALL_HINT)

    monkeypatch.setattr(priveil.anonymizer, "Anonymizer", NoPresidio)
    src = tmp_path / "in.txt"
    src.write_text("hello")

    code = cli.main(["run", str(src), "-o", str(tmp_path / "o.txt"), "--detector", "presidio"])

    assert code == 2
    assert "pip install 'priveil[presidio]'" in capsys.readouterr().err


def test_not_implemented_is_exit_1(tmp_path, monkeypatch, capsys):
    class Stub(FakeAnonymizer):
        def __init__(self, *a, **kw):
            raise NotImplementedError("Anonymizer")

    monkeypatch.setattr(priveil.anonymizer, "Anonymizer", Stub)
    src = tmp_path / "in.txt"
    src.write_text("hello")
    assert cli.main(["run", str(src), "-o", str(tmp_path / "o.txt")]) == 1
    assert "not implemented yet" in capsys.readouterr().err


# --- eval -------------------------------------------------------------------

SUMMARY = {
    "leak_rate_EMAIL": 0.0,
    "canary_survival_EMAIL": 0.0,
    "canary_survival_PERSON_RARE": 0.4,
    "consistency": 1.0,
    "records": 2,
}


def _simple_fail_if(expr):
    for op in (">=", "<=", "==", "!=", ">", "<"):
        if op in expr:
            metric, value = expr.split(op, 1)
            if not metric.strip():
                break
            return metric.strip(), op, float(value)
    raise ValueError(f"bad --fail-if expression: {expr!r}")


def _simple_check(summary, exprs):
    ops = {
        ">": lambda a, b: a > b,
        "<": lambda a, b: a < b,
        ">=": lambda a, b: a >= b,
        "<=": lambda a, b: a <= b,
        "==": lambda a, b: a == b,
        "!=": lambda a, b: a != b,
    }
    out = []
    for expr in exprs:
        metric, op, value = _simple_fail_if(expr)
        if metric not in summary:
            out.append(f"unknown metric {metric}")
        elif ops[op](summary[metric], value):
            out.append(f"{expr} (actual {summary[metric]})")
    return out


@pytest.fixture
def fake_eval(monkeypatch):
    calls: dict = {}

    def run_eval(records, level, **kwargs):
        calls["records"] = records
        calls["level"] = level
        calls["kwargs"] = kwargs
        return {"summary": dict(SUMMARY), "level": level}

    def write_report(report, out_dir):
        out = Path(out_dir)
        calls["out_dir"] = out
        (out / "report.json").write_text(json.dumps(report))
        (out / "report.html").write_text("<!doctype html><title>report</title>")
        return out / "report.json", out / "report.html"

    monkeypatch.setattr(priveil.eval.runner, "run_eval", run_eval)
    monkeypatch.setattr(priveil.eval.report, "write_report", write_report)
    monkeypatch.setattr(priveil.eval.failif, "parse_fail_if", _simple_fail_if)
    monkeypatch.setattr(priveil.eval.failif, "check_fail_if", _simple_check)
    return calls


def test_eval_writes_report_and_prints_measured_summary(tmp_path, fake_eval, capsys):
    src = tmp_path / "in.jsonl"
    _write_jsonl(src, ["a", "b"])
    out_dir = tmp_path / "reports" / "L3"

    code = cli.main(
        [
            "eval",
            str(src),
            "--level",
            "3",
            "--out",
            str(out_dir),
            "--canaries-per-record",
            "2",
            "--salt",
            "s",
        ]
    )

    assert code == 0
    assert (out_dir / "report.json").exists() and (out_dir / "report.html").exists()
    assert fake_eval["level"] == 3
    assert fake_eval["kwargs"]["canaries_per_record"] == 2
    assert fake_eval["kwargs"]["salt"] == "s"
    assert fake_eval["kwargs"]["show_examples"] is False
    out = capsys.readouterr().out
    assert "Measured privacy at L3" in out
    assert "not guaranteed" in out
    assert "leak_rate_EMAIL" in out and "consistency" in out
    assert "guaranteed privacy" not in out.lower()


def test_eval_fail_if_violation_exits_1(tmp_path, fake_eval, capsys):
    src = tmp_path / "in.jsonl"
    _write_jsonl(src, ["a"])

    code = cli.main(
        [
            "eval",
            str(src),
            "--out",
            str(tmp_path),
            "--fail-if",
            "leak_rate_EMAIL>0",
            "--fail-if",
            "canary_survival_PERSON_RARE>0.3",
        ]
    )

    assert code == 1
    err = capsys.readouterr().err
    assert "fail-if violated: canary_survival_PERSON_RARE>0.3" in err
    assert "leak_rate_EMAIL" not in err


def test_eval_fail_if_passing_exits_0(tmp_path, fake_eval):
    src = tmp_path / "in.jsonl"
    _write_jsonl(src, ["a"])
    code = cli.main(["eval", str(src), "--out", str(tmp_path), "--fail-if", "consistency<1.0"])
    assert code == 0


def test_eval_fail_if_unknown_metric_exits_1(tmp_path, fake_eval, capsys):
    src = tmp_path / "in.jsonl"
    _write_jsonl(src, ["a"])
    code = cli.main(["eval", str(src), "--out", str(tmp_path), "--fail-if", "nope>0"])
    assert code == 1
    assert "unknown metric" in capsys.readouterr().err


def test_eval_malformed_fail_if_exits_2_before_work(tmp_path, fake_eval, capsys):
    src = tmp_path / "in.jsonl"
    _write_jsonl(src, ["a"])
    code = cli.main(["eval", str(src), "--out", str(tmp_path), "--fail-if", ">>"])
    assert code == 2
    assert "records" not in fake_eval  # nothing ran
    assert "bad --fail-if" in capsys.readouterr().err


def test_eval_negative_canaries_exits_2(tmp_path, fake_eval):
    src = tmp_path / "in.jsonl"
    _write_jsonl(src, ["a"])
    assert cli.main(["eval", str(src), "--canaries-per-record", "-1"]) == 2


def test_eval_show_examples_warns(tmp_path, fake_eval, capsys):
    src = tmp_path / "in.jsonl"
    _write_jsonl(src, ["a"])
    code = cli.main(["eval", str(src), "--out", str(tmp_path), "--show-examples"])
    assert code == 0
    assert fake_eval["kwargs"]["show_examples"] is True
    assert "ORIGINAL sensitive text" in capsys.readouterr().err


def test_format_summary_limits_and_orders():
    summary = {f"zz_metric_{i:02d}": i for i in range(20)} | {"leak_rate_SSN": 0.0}
    text = cli.format_summary(summary, level=1, limit=5)
    lines = text.splitlines()
    assert lines[0].startswith("Measured privacy at L1")
    assert lines[1].strip().startswith("leak_rate_SSN")  # headline metrics first
    assert len(lines) == 1 + 5 + 1
    assert lines[-1].strip() == "... 16 more metrics in report.json"


def test_format_summary_number_formatting():
    text = cli.format_summary({"consistency": 1.0, "records": 300, "flag": True}, level=2)
    assert "1.000" in text and "300" in text and "True" in text


# --- demo -------------------------------------------------------------------


def test_demo_calls_run_demo(tmp_path, monkeypatch, capsys):
    seen = {}

    def run_demo(out_dir):
        seen["out"] = out_dir
        return {}

    monkeypatch.setattr(priveil.demo.runner, "run_demo", run_demo)
    assert cli.main(["demo", "--out", str(tmp_path / "d")]) == 0
    assert seen["out"] == str(tmp_path / "d")
    assert str(tmp_path / "d") in capsys.readouterr().out


def test_demo_default_out(monkeypatch):
    args = cli.build_parser().parse_args(["demo"])
    assert args.out == "demo_out"
