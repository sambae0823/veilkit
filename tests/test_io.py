import io
import json

import pytest

from priveil.io import format_records, read_records, write_records


def test_read_jsonl_preserves_other_keys(tmp_path):
    src = tmp_path / "in.jsonl"
    rows = [
        {"id": 1, "text": "hello", "entities": [{"start": 0, "end": 5, "type": "PERSON"}]},
        {"id": 2, "text": "world"},
    ]
    src.write_text("\n".join(json.dumps(r) for r in rows) + "\n\n", encoding="utf-8")
    records, kind = read_records(src)
    assert kind == "jsonl"
    assert records == rows


def test_read_jsonl_custom_field(tmp_path):
    src = tmp_path / "in.jsonl"
    src.write_text('{"body": "x", "text": 3}\n', encoding="utf-8")
    records, _ = read_records(src, field="body")
    assert records == [{"body": "x", "text": 3}]


@pytest.mark.parametrize(
    ("content", "match"),
    [
        ("not json\n", "JSON object"),
        ("[1, 2]\n", "JSON object"),
        ('{"other": "x"}\n', "no 'text' field"),
        ('{"text": 5}\n', "must be a string"),
    ],
)
def test_read_jsonl_errors_name_the_line(tmp_path, content, match):
    src = tmp_path / "bad.jsonl"
    src.write_text('{"text": "ok"}\n' + content, encoding="utf-8")
    with pytest.raises(ValueError, match=match) as exc:
        read_records(src)
    assert ":2:" in str(exc.value)


def test_read_txt_is_one_record(tmp_path):
    src = tmp_path / "doc.txt"
    body = "Line one\nLine two\n"
    src.write_text(body, encoding="utf-8")
    records, kind = read_records(src)
    assert kind == "txt"
    assert records == [{"text": body}]


def test_read_txt_custom_field(tmp_path):
    src = tmp_path / "doc.txt"
    src.write_text("hi", encoding="utf-8")
    assert read_records(src, field="body")[0] == [{"body": "hi"}]


def test_stdin_jsonl_detected():
    stdin = io.StringIO('{"text": "a"}\n\n{"text": "b", "k": 1}\n')
    records, kind = read_records("-", stdin=stdin)
    assert kind == "jsonl"
    assert records == [{"text": "a"}, {"text": "b", "k": 1}]


@pytest.mark.parametrize(
    "content",
    ['{"text": "a"}\nplain line\n', "just some text\n", "", "[1]\n"],
)
def test_stdin_text_fallback(content):
    records, kind = read_records("-", stdin=io.StringIO(content))
    assert kind == "txt"
    assert records == [{"text": content}]


def test_jsonl_roundtrip_unicode(tmp_path):
    rows = [{"text": "Zoë – café", "id": "a"}, {"text": "b\nc"}]
    out = tmp_path / "sub" / "out.jsonl"
    write_records(rows, out, "jsonl")
    raw = out.read_text(encoding="utf-8")
    assert "Zoë" in raw
    assert raw.endswith("\n")
    assert read_records(out)[0] == rows


def test_txt_write_is_verbatim(tmp_path):
    out = tmp_path / "out.txt"
    write_records([{"text": "a\r\nb\n"}], out, "txt")
    assert out.read_bytes() == b"a\r\nb\n"


def test_write_stdout_mirrors_kind():
    buf = io.StringIO()
    write_records([{"text": "x", "n": 1}], "-", "jsonl", stdout=buf)
    assert buf.getvalue() == '{"text": "x", "n": 1}\n'
    buf = io.StringIO()
    write_records([{"body": "doc"}], "-", "txt", field="body", stdout=buf)
    assert buf.getvalue() == "doc"


def test_format_records_rejects_unknown_kind():
    with pytest.raises(ValueError):
        format_records([{"text": "x"}], "csv")  # type: ignore[arg-type]
