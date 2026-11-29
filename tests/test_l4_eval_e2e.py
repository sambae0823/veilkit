"""End to end: M2c's ``run_eval(level=4)`` through the real ``rewrite_corpus``.

No stub pipeline: the eval runner imports ``veilkit.l4.pipeline.rewrite_corpus``
itself, and the official ``veilkit.llm.FakeBackend`` plays the model. It writes
outlines and rewrites that keep the required placeholders, and it invents one
email on some records so re-scan has work to do. No model, no network.
"""

from __future__ import annotations

import json
import re

import pytest

from veilkit.demo.corpus import generate_corpus
from veilkit.eval import runner
from veilkit.l4.types import FALLBACK_REASONS
from veilkit.llm import FakeBackend, FakeEmbedder
from veilkit.llm.base import ChatRequest

SALT = "veilkit-demo"
PH = re.compile(r"\[[A-Z_]+_\d+\]")
STRUCTURED_CANARIES = ("EMAIL", "PHONE", "SSN", "CREDIT_CARD", "IP_ADDRESS", "API_KEY", "URL")


def _needed(request: ChatRequest) -> list[str]:
    user = request.messages[-1]["content"]
    line = user.split("Placeholders that must each appear", 1)[1].split("\n", 1)[0]
    return PH.findall(line)


def fake_model(request: ChatRequest) -> str:
    phs = _needed(request)
    if request.schema is not None:
        facts = [f"{p} is involved" for p in phs] or ["a short note"]
        return json.dumps({"intent": "inform", "facts": facts, "tone": "plain", "length": "short"})
    words = int(re.search(r"about (\d+) words", request.messages[-1]["content"]).group(1))
    body = "; ".join(f"{p} is involved" for p in phs) or "A short note"
    pad = " Nothing else changed." * max(0, words // 6 - len(phs))
    extra = " Reach mia.ross@hooli.example for more." if len(phs) % 3 == 0 else ""
    return f"Update: {body}.{pad}{extra}"


@pytest.fixture(scope="module")
def corpus() -> list[dict]:
    return generate_corpus(n=30)


@pytest.fixture(scope="module")
def run(corpus):
    backend = FakeBackend(fake_model)
    report = runner.run_eval(
        corpus, 4, salt=SALT, llm=backend, embedder=FakeEmbedder(), heuristic_dictionary=set()
    )
    return report, backend


def test_level4_eval_runs_the_real_pipeline_and_meets_the_invariants(run):
    report, backend = run
    summary = report["summary"]
    assert backend.calls > 0
    assert summary["l4_placeholder_integrity"] == 1.0
    assert summary["l4_invented_identifiers"] == 0
    for kind in STRUCTURED_CANARIES:
        assert summary.get(f"canary_survival_{kind}", 0) == 0, kind
    assert summary["l4_rewritten_records"] > 0
    assert 0 <= summary["l4_fallback_rate"] < 1
    if "l4_longest_copy_max" in summary:
        assert summary["l4_longest_copy_max"] <= 6


def test_level4_eval_reports_only_known_fallback_reasons_and_masked_inputs(run, corpus):
    report, backend = run
    text = json.dumps(report["l4"])
    assert set(report["l4"]["fallback_reasons"]) == set(FALLBACK_REASONS)
    assert report["summary"]["l4_rescan_replacements"] > 0  # the invented emails
    # The model only saw masked text: no labeled original value reached it.
    sent = "\n".join(m["content"] for req in backend.requests for m in req.messages)
    for rec in corpus:
        for ent in rec["entities"]:
            value = rec["text"][ent["start"] : ent["end"]]
            if ent["type"] in STRUCTURED_CANARIES:
                assert value not in sent, value
    assert report["l4"]["settings"]["mode"] == "outline"
    assert "injections" in text


def test_level4_eval_kinds_come_from_record_metadata(run, corpus):
    _report, backend = run
    rewrites = [r.messages[-1]["content"] for r in backend.requests if r.schema is None]
    kinds = {line for r in rewrites for line in r.splitlines() if line.startswith("Kind of")}
    assert kinds <= {
        "Kind of message: email",
        "Kind of message: chat message",
        "Kind of message: support ticket",
        "Kind of message: message",
    }
    assert len(kinds) >= 2
