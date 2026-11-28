"""``veilkit run|eval --level 4`` and ``Anonymizer(level=4, llm=...)`` (v0.3 M3).

Model-free and network-free: the built-in fake backend (``--llm-api fake``)
plays the model, and every HTTP call is intercepted by monkeypatching
``veilkit.llm._http.request_json``. All data is synthetic (``.example``,
555-01xx).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from veilkit import Anonymizer, anonymize, cli
from veilkit.l4 import guards
from veilkit.l4.types import L4Result, L4Settings
from veilkit.llm import (
    FakeBackend,
    LLMUnreachable,
    OllamaBackend,
    OpenAICompatBackend,
    _http,
    template_reply,
)

TEXTS = [
    "Hi, Dana Kim here (dana.kim@globex.example, 415-555-0142). Please call me back.",
    "@dana.kim the invoice for Globex went to billing@globex.example yesterday.",
]
ORIGINALS = ("dana.kim@globex.example", "415-555-0142", "billing@globex.example", "Dana")


def _jsonl(path: Path, texts=TEXTS) -> Path:
    path.write_text(
        "".join(json.dumps({"text": t, "kind": "email"}) + "\n" for t in texts), encoding="utf-8"
    )
    return path


def _read(path: Path) -> list[str]:
    return [json.loads(line)["text"] for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def no_network(monkeypatch):
    """Every HTTP call fails as if the server were down; the calls are recorded."""
    calls: list[str] = []

    def refuse(url, payload, timeout, headers=None):
        calls.append(url)
        raise LLMUnreachable(f"cannot reach LLM server at {url}: refused (test)")

    monkeypatch.setattr(_http, "request_json", refuse)
    return calls


# --- veilkit run --level 4 ----------------------------------------------------


def test_run_level4_fake_backend_rewrites_and_never_leaks(tmp_path, capsys, no_network):
    src, out = _jsonl(tmp_path / "in.jsonl"), tmp_path / "out.jsonl"
    code = cli.main(
        ["run", str(src), "-o", str(out), "--level", "4", "--llm-api", "fake", "--salt", "s"]
    )
    assert code == 0
    texts = _read(out)
    assert all(t.startswith("Update:") for t in texts)
    for value in ORIGINALS:
        assert all(value not in t for t in texts), value
    assert not guards.placeholders("\n".join(texts))  # refilled with L1 fakes
    assert "rewrote 2 of 2 records; 0 fell back to L3" in capsys.readouterr().err
    assert no_network == []  # the fake backend makes no HTTP call


def test_run_level4_unreachable_server_falls_back_to_l3_for_every_record(
    tmp_path, capsys, no_network
):
    src = _jsonl(tmp_path / "in.jsonl")
    l3, l4 = tmp_path / "l3.jsonl", tmp_path / "l4.jsonl"
    assert cli.main(["run", str(src), "-o", str(l3), "--level", "3", "--salt", "s"]) == 0
    capsys.readouterr()
    assert cli.main(["run", str(src), "-o", str(l4), "--level", "4", "--salt", "s"]) == 0
    assert _read(l4) == _read(l3)
    err = capsys.readouterr().err
    assert "rewrote 0 of 2 records; 2 fell back to L3 (unreachable 2)" in err
    assert "could not reach the LLM server at http://127.0.0.1:11434" in err
    assert all(line.startswith("veilkit: ") for line in err.splitlines())
    for value in ORIGINALS:
        assert value not in err and all(value not in t for t in _read(l4))
    assert no_network and all(u.startswith("http://127.0.0.1:11434/") for u in no_network)


def test_run_level4_refuses_a_remote_url_without_the_flag(tmp_path, capsys, no_network):
    src = _jsonl(tmp_path / "in.jsonl")
    argv = ["run", str(src), "-o", str(tmp_path / "o.jsonl"), "--level", "4"]
    assert cli.main([*argv, "--llm-url", "http://10.0.0.7:11434"]) == 2
    assert "non-loopback" in capsys.readouterr().err
    assert no_network == []
    assert cli.main([*argv, "--llm-url", "http://10.0.0.7:11434", "--allow-remote-llm"]) == 0
    err = capsys.readouterr().err
    assert "NON-LOOPBACK" in err and "leave this machine" in err


def test_run_level4_cache_is_opt_in_needs_a_salt_and_warns(tmp_path, capsys, no_network):
    src = _jsonl(tmp_path / "in.jsonl")
    cache = tmp_path / "cache"
    argv = ["run", str(src), "-o", str(tmp_path / "o.jsonl"), "--level", "4", "--llm-api", "fake"]
    assert cli.main([*argv, "--llm-cache", str(cache)]) == 2
    assert "--llm-cache needs --salt" in capsys.readouterr().err
    assert cli.main([*argv, "--llm-cache", str(cache), "--salt", "s"]) == 0
    assert "derived from masked text" in capsys.readouterr().err
    entries = sorted(p.name for p in cache.glob("*.json"))
    assert len(entries) == 4  # outline + rewrite per record
    for value in ORIGINALS:
        assert all(value not in p.read_text(encoding="utf-8") for p in cache.glob("*.json"))
    assert cli.main([*argv, "--llm-cache", str(cache), "--salt", "s"]) == 0
    assert sorted(p.name for p in cache.glob("*.json")) == entries


def test_run_level4_fake_backend_is_deterministic(tmp_path, capsys):
    src = _jsonl(tmp_path / "in.jsonl")
    outs = []
    for name in ("a", "b"):
        out = tmp_path / f"{name}.jsonl"
        argv = ["run", str(src), "-o", str(out), "--level", "4", "--llm-api", "fake"]
        assert cli.main([*argv, "--salt", "fixed"]) == 0
        outs.append(out.read_bytes())
    assert outs[0] == outs[1]


def test_level4_flags_reach_the_settings(tmp_path):
    args = cli.build_parser().parse_args(
        [
            "run", "in.jsonl", "-o", "-", "--level", "4", "--llm", "m:1b",
            "--llm-seed", "11", "--temperature", "0.5", "--l4-mode", "paraphrase",
        ]
    )  # fmt: skip
    assert cli._l4_settings(args) == L4Settings(
        model="m:1b", mode="paraphrase", seed=11, temperature=0.5
    )


@pytest.mark.parametrize(
    ("url", "api", "cls"),
    [
        ("http://127.0.0.1:11434", "auto", OllamaBackend),
        ("http://127.0.0.1:8080/v1", "auto", OpenAICompatBackend),
        ("http://127.0.0.1:8080/v1/", "auto", OpenAICompatBackend),
        ("http://127.0.0.1:8080", "openai", OpenAICompatBackend),
        ("http://127.0.0.1:8080/v1", "ollama", OllamaBackend),
    ],
)
def test_llm_api_picks_the_backend(url, api, cls):
    args = cli.build_parser().parse_args(
        ["eval", "x.jsonl", "--level", "4", "--llm-url", url, "--llm-api", api,
         "--llm-timeout", "5"]
    )  # fmt: skip
    backend = cli._inner_backend(args)
    assert isinstance(backend, cls) and backend.timeout == 5


def test_llm_timeout_must_be_positive(tmp_path, capsys):
    src = _jsonl(tmp_path / "in.jsonl")
    argv = ["run", str(src), "-o", "-", "--level", "4", "--llm-timeout", "0"]
    assert cli.main(argv) == 2
    assert "--llm-timeout must be > 0" in capsys.readouterr().err


def test_level4_flags_do_not_change_levels_1_to_3(tmp_path, capsys):
    src = _jsonl(tmp_path / "in.jsonl")
    plain, flagged = tmp_path / "p.jsonl", tmp_path / "f.jsonl"
    assert cli.main(["run", str(src), "-o", str(plain), "--level", "1", "--salt", "s"]) == 0
    argv = ["run", str(src), "-o", str(flagged), "--level", "1", "--salt", "s"]
    assert cli.main([*argv, "--llm", "x", "--l4-mode", "paraphrase"]) == 0
    assert plain.read_bytes() == flagged.read_bytes()


# --- veilkit eval --level 4 ---------------------------------------------------


def test_eval_level4_fake_backend_meets_the_make_verify_gates(tmp_path, capsys, no_network):
    from veilkit.demo.corpus import generate_corpus

    src = tmp_path / "corpus.jsonl"
    src.write_text(
        "".join(json.dumps(r) + "\n" for r in generate_corpus(n=40)), encoding="utf-8"
    )
    gates = [
        "l4_placeholder_integrity<1",
        "l4_invented_identifiers>0",
        *(f"canary_survival_{k}>0" for k in ("EMAIL", "PHONE", "SSN", "CREDIT_CARD")),
        *(f"canary_survival_{k}>0" for k in ("IP_ADDRESS", "API_KEY", "URL")),
    ]
    argv = ["eval", str(src), "--level", "4", "--llm-api", "fake", "--llm", "fake"]
    argv += ["--salt", "veilkit-demo", "--out", str(tmp_path / "rep")]
    code = cli.main(argv + [a for g in gates for a in ("--fail-if", g)])
    assert code == 0
    report = json.loads((tmp_path / "rep" / "report.json").read_text(encoding="utf-8"))
    assert report["level"] == 4 and report["l4"]["settings"]["model"] == "fake"
    assert report["summary"]["l4_rewritten_records"] == 40
    assert "l4_meaning_similarity_mean" in report["summary"]  # the fake embedder
    assert "rewrote 40 of 40 records" in capsys.readouterr().err
    assert no_network == []


def test_eval_level4_unreachable_server_reports_every_record_as_fallback(
    tmp_path, capsys, no_network
):
    src = _jsonl(tmp_path / "in.jsonl")
    out = tmp_path / "rep"
    argv = ["eval", str(src), "--level", "4", "--salt", "s", "--out", str(out)]
    assert cli.main([*argv, "--fail-if", "l4_fallback_rate>0.15"]) == 1
    err = capsys.readouterr().err
    assert "meaning-similarity metrics skipped" in err
    assert "fail-if violated: l4_fallback_rate>0.15" in err
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["summary"]["l4_fallback_rate"] == 1.0
    assert "l4_meaning_similarity_mean" not in report["summary"]


def test_eval_embed_model_none_skips_similarity_without_a_call(tmp_path, capsys, no_network):
    src = _jsonl(tmp_path / "in.jsonl")
    argv = ["eval", str(src), "--level", "4", "--embed-model", "none", "--out", str(tmp_path)]
    assert cli.main(argv) == 0
    assert "meaning-similarity metrics skipped" not in capsys.readouterr().err
    assert not any(u.endswith("/api/embed") for u in no_network)


def test_eval_remote_llm_warns_once(tmp_path, capsys, no_network):
    src = _jsonl(tmp_path / "in.jsonl")
    argv = ["eval", str(src), "--level", "4", "--out", str(tmp_path)]
    assert cli.main([*argv, "--llm-url", "http://10.0.0.7:11434", "--allow-remote-llm"]) == 0
    assert capsys.readouterr().err.count("NON-LOOPBACK") == 1


# --- Python API: Anonymizer(level=4, llm=...) -----------------------------------


def test_anonymizer_level4_needs_an_llm_and_llm_needs_level4():
    with pytest.raises(ValueError, match="level 4 needs an LLM backend"):
        Anonymizer(level=4)
    with pytest.raises(ValueError, match="only at level 4"):
        Anonymizer(level=1, llm=FakeBackend(template_reply))
    with pytest.raises(ValueError, match="unknown level 5"):
        Anonymizer(level=5)


def test_anonymizer_level4_rewrites_with_the_backend():
    backend = FakeBackend(template_reply)
    anon = Anonymizer(level=4, salt="s", llm=backend).fit(TEXTS)
    result = anon.rewrite(TEXTS[0], kind="email")
    assert isinstance(result, L4Result) and result.rewritten
    assert result.output.startswith("Update:")
    assert all(v not in result.output for v in ORIGINALS)
    sent = "\n".join(m["content"] for req in backend.requests for m in req.messages)
    assert all(v not in sent for v in ORIGINALS)  # the model saw masked text only
    out, spans = anon.anonymize_with_spans(TEXTS[1])
    assert out.startswith("Update:") and spans
    assert anonymize(TEXTS[0], level=4, salt="s", llm=FakeBackend(template_reply)).startswith(
        "Update:"
    )


def test_anonymizer_level4_failure_returns_exactly_the_l3_text():
    l3 = Anonymizer(level=3, salt="s").fit(TEXTS)
    expected = [l3.anonymize(t) for t in TEXTS]
    anon = Anonymizer(level=4, salt="s", llm=FakeBackend([LLMUnreachable] * 4)).fit(TEXTS)
    results = [anon.rewrite(t) for t in TEXTS]
    assert [r.output for r in results] == expected
    assert all(r.fallback_reasons == ("unreachable",) for r in results)


def test_anonymizer_level4_refill_matches_level1_fakes():
    l1 = Anonymizer(level=1, salt="s").fit(TEXTS)
    l1_out = [l1.anonymize(t) for t in TEXTS]
    anon = Anonymizer(level=4, salt="s", llm=FakeBackend(template_reply)).fit(TEXTS)
    out = anon.anonymize(TEXTS[0])
    fake_email = anon.mapping()["EMAIL"]["dana.kim@globex.example"]
    assert fake_email in out and fake_email in l1_out[0]


def test_rewrite_needs_level4():
    with pytest.raises(ValueError, match="level 4"):
        Anonymizer(level=3).rewrite("x")


# --- the template fake model ---------------------------------------------------


def test_template_reply_passes_the_guards():
    anon = Anonymizer(level=3, salt="s").fit(TEXTS)
    for text in TEXTS:
        masked = anon.anonymize(text)
        required = guards.placeholders(masked)
        for mode in ("outline", "paraphrase"):
            from veilkit.l4.pipeline import run_attempt

            att = run_attempt(
                masked,
                required,
                "email",
                backend=FakeBackend(template_reply),
                settings=L4Settings(mode=mode),
                seed=7,
            )
            assert att.rewrite is not None and att.reasons == [], (mode, att.reasons)
