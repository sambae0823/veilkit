"""``make verify-llm`` plumbing: the gate lists, the preflight check and the weekly job.

No model and no network: the preflight's HTTP call is monkeypatched.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest

from veilkit.eval import l4_metrics
from veilkit.eval.failif import parse_fail_if
from veilkit.l4.types import L4Result
from veilkit.llm import LLMUnreachable, _http, preflight

ROOT = Path(__file__).resolve().parents[1]
STRUCTURED_CANARIES = ("EMAIL", "PHONE", "SSN", "CREDIT_CARD", "IP_ADDRESS", "API_KEY", "URL")

#: ACCEPTANCE v0.3 item 9: the model-free L4 gate in `make verify`.
EXPECTED_FAKE = {
    "l4_placeholder_integrity<1",
    "l4_invented_identifiers>0",
    *(f"canary_survival_{k}>0" for k in STRUCTURED_CANARIES),
}
#: ACCEPTANCE v0.3 item 7 and "Quality gates (v0.3)": every `make verify-llm` gate.
EXPECTED_LLM = {
    "l4_fallback_rate>0.15",
    "l4_copy_rate>0.01",
    "l4_longest_copy_p95>=6",
    "l4_longest_copy_max>6",
    "l4_placeholder_integrity<1",
    "l4_invented_identifiers>0",
    "l4_meaning_similarity_mean<0.90",
    "l4_meaning_similarity_p10<0.85",
    *(f"canary_survival_{k}>0" for k in STRUCTURED_CANARIES),
}


def _makefile() -> str:
    return (ROOT / "Makefile").read_text(encoding="utf-8")


def _gates(name: str) -> set[str]:
    match = re.search(rf"^{name} = \\\n((?:\t.*\\\n)*\t.*)$", _makefile(), re.MULTILINE)
    assert match, name
    words = shlex.split(match.group(1).replace("\\\n", " "))
    assert words[::2] == ["--fail-if"] * (len(words) // 2) and len(words) % 2 == 0
    for expr in words[1::2]:
        parse_fail_if(expr)
    return set(words[1::2])


def test_l4_gate_lists_match_acceptance():
    assert _gates("L4_FAKE_GATES") == EXPECTED_FAKE
    assert _gates("L4_LLM_GATES") == EXPECTED_LLM


def test_make_verify_stays_model_free_and_verify_llm_is_separate():
    makefile = _makefile()
    verify = re.search(r"^verify:\n((?:\t.*\n)+)", makefile, re.MULTILINE).group(1)
    assert "verify-llm" not in verify
    demo = re.search(r"^demo:\n((?:\t.*\n)+)", makefile, re.MULTILINE).group(1)
    l4_lines = [line for line in demo.splitlines() if "--level 4" in line]
    assert len(l4_lines) == 3 and all("--llm-api fake" in line for line in l4_lines)
    assert "$(L4_FAKE_GATES)" in demo and "cmp " in demo
    llm = re.search(r"^verify-llm:\n((?:\t.*\n)+)", makefile, re.MULTILINE).group(1)
    assert "veilkit.llm.preflight" in llm.splitlines()[0]
    assert "--l4-mode outline" in llm and "$(LLM_GATES)" in llm
    assert re.search(r"^LLM_GATES \?= \$\(L4_LLM_GATES\)$", makefile, re.MULTILINE)
    assert re.search(r"^LLM_MODEL \?= qwen3:8b$", makefile, re.MULTILINE)
    assert re.search(r"^LLM_URL \?= http://127\.0\.0\.1:11434$", makefile, re.MULTILINE)


def test_weekly_llm_workflow_never_runs_on_pull_requests_or_pushes():
    path = ROOT / ".github" / "workflows" / "llm-weekly.yml"
    text = path.read_text(encoding="utf-8")
    on_block = re.search(r"^on:\n((?:[ #].*\n|\n)+?)(?=^\S)", text, re.MULTILINE).group(1)
    assert "schedule:" in on_block and "workflow_dispatch:" in on_block
    assert "pull_request" not in on_block and "push" not in on_block
    assert "make verify-llm" in text and "upload-artifact" in text


# --- preflight -------------------------------------------------------------------


def _tags(models):
    def fake(url, payload, timeout, headers=None):
        assert url == "http://127.0.0.1:11434/api/tags" and payload is None
        return {"models": [{"name": n, "model": n, "digest": d} for n, d in models]}

    return fake


def test_preflight_ready(monkeypatch, capsys):
    tags = [("qwen3:8b", "500a1f067a9f7826"), ("nomic-embed-text:latest", "0a10")]
    monkeypatch.setattr(_http, "request_json", _tags(tags))
    assert preflight.main(["--digest", "500a1f067a9f"]) == 0
    captured = capsys.readouterr()
    assert "ready" in captured.out and "WARNING" not in captured.err


def test_preflight_missing_model_says_what_to_pull(monkeypatch, capsys):
    monkeypatch.setattr(_http, "request_json", _tags([("qwen3:8b", "abc")]))
    assert preflight.main(["--digest", "500a1f067a9f"]) == 1
    err = capsys.readouterr().err
    assert "ollama pull nomic-embed-text" in err
    assert "WARNING: qwen3:8b has digest abc" in err


def test_preflight_no_server(monkeypatch, capsys):
    def down(url, payload, timeout, headers=None):
        raise LLMUnreachable("refused")

    monkeypatch.setattr(_http, "request_json", down)
    assert preflight.main([]) == 1
    assert "no Ollama server answered" in capsys.readouterr().err


def test_preflight_refuses_a_remote_url(monkeypatch, capsys):
    monkeypatch.setattr(_http, "request_json", pytest.fail)
    assert preflight.main(["--url", "http://10.0.0.5:11434"]) == 1
    assert "non-loopback" in capsys.readouterr().err


# --- a failed embedding call does not lose the run ----------------------------------


class _BrokenEmbedder:
    def embed(self, texts):
        raise LLMUnreachable("cannot reach LLM server at http://127.0.0.1:11434/api/embed")


def test_l4_details_omits_similarity_when_the_embedder_fails():
    results = [
        L4Result(masked="[PERSON_1] asked about the plan", output="x", rewritten=True,
                 rewrite_masked="[PERSON_1] wants plan details", attempt1_integrity_ok=True),
    ]  # fmt: skip
    out = l4_metrics.l4_details(
        ["Dana asked about the plan"], results, detect=lambda t: [], embedder=_BrokenEmbedder(),
        dictionary=set(),
    )  # fmt: skip
    assert "l4_meaning_similarity_mean" not in out["summary"]
    assert out["detail"]["similarity"]["measured"] is False
    assert "embedding call failed" in out["detail"]["similarity"]["note"]
