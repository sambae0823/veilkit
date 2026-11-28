"""The L4 pipeline with the fake backend (docs/ACCEPTANCE.md, v0.3 items 1, 2 and 4)."""

from __future__ import annotations

import json
import re

import pytest

from veilkit import Anonymizer
from veilkit.l4 import prompts
from veilkit.l4.pipeline import mask_corpus, rescan, rewrite_corpus
from veilkit.l4.types import FALLBACK_REASONS, L4Result, L4Settings
from veilkit.llm import FakeBackend, LLMError, LLMTimeout, LLMUnreachable
from veilkit.llm.base import ChatRequest

SALT = "l4-test"
TEXTS = [
    "Hi Dana Kim, please email dana.kim@globex.example about order 99887766 "
    "before Nov 24, 2025. The nightly export job keeps failing since the upgrade. Thanks, Victor",
    "@lena.park can you ask Victor to call (415) 555-0123 about the Initech Inc. renewal?",
]
ORIGINAL_VALUES = [
    "Dana", "Kim", "dana.kim@globex.example", "99887766", "Nov 24, 2025", "Victor",
    "@lena.park", "(415) 555-0123", "Initech",
]  # fmt: skip
PH = re.compile(r"\[[A-Z_]+_\d+\]")


def _section(user: str, start: str, end: str | None = None) -> str:
    part = user.split(start, 1)[1]
    return part.split(end, 1)[0] if end else part


def needed(request: ChatRequest) -> list[str]:
    """The required placeholders the pipeline listed in a request."""
    line = _section(request.messages[-1]["content"], "Placeholders that must each appear")
    return PH.findall(line.split("\n", 1)[0])


def good_outline(request: ChatRequest) -> str:
    phs = needed(request)
    facts = [f"{p} is part of the request" for p in phs] or ["a short request"]
    return json.dumps({"intent": "ask", "facts": facts, "tone": "plain", "length": "short"})


def good_rewrite(request: ChatRequest) -> str:
    phs = needed(request)
    return "Quick heads-up: " + "; ".join(f"{p} matters here" for p in phs) + "."


def model(outline=good_outline, rewrite=good_rewrite):
    """A scripted model: ``outline`` answers schema calls, ``rewrite`` the others."""

    def chat(request: ChatRequest) -> str:
        step = outline if request.schema is not None else rewrite
        return step(request) if callable(step) else step

    return FakeBackend(chat)


def run(backend, texts=TEXTS, **kw) -> list[L4Result]:
    return rewrite_corpus(list(texts), anonymizer=Anonymizer(level=3, salt=SALT), backend=backend,
                          **kw)  # fmt: skip


def l3_texts(texts=TEXTS) -> list[str]:
    anon = Anonymizer(level=3, salt=SALT).fit(texts)
    return [anon.anonymize(t) for t in texts]


# --- the happy path, step by step ----------------------------------------------


def test_steps_run_in_order_and_the_record_is_rewritten():
    backend = model()
    results = run(backend, texts=TEXTS[:1], kinds=["email"])
    (res,) = results
    masked = l3_texts(TEXTS)[:1][0]  # step 1: L3 over the corpus
    outline_req, rewrite_req = backend.requests
    # Step 2: the outline call gets the masked text and the fixed schema.
    assert outline_req.schema == prompts.OUTLINE_SCHEMA
    assert outline_req.messages[0]["content"] == prompts.OUTLINE_SYSTEM
    assert masked in outline_req.messages[1]["content"]
    # Step 4: the rewrite call gets the outline, placeholders and word count only.
    assert rewrite_req.schema is None
    assert masked not in rewrite_req.messages[1]["content"]
    assert "Kind of message: email" in rewrite_req.messages[1]["content"]
    assert f"about {prompts.target_words(masked)} words" in rewrite_req.messages[1]["content"]
    # Steps 5-7: guards passed, re-scan found nothing, refill produced L1 fakes.
    assert res.rewritten and res.fallback_reasons == () and res.attempts == 1
    assert res.attempt1_integrity_ok is True and res.repaired is False
    assert res.masked == masked
    assert res.rewrite_masked == good_rewrite(rewrite_req)
    assert res.rescan_replacements == 0
    assert PH.search(res.output) is None


def test_masking_numbers_placeholders_across_the_whole_corpus():
    results = run(model())
    assert [r.masked for r in results] == l3_texts()
    assert "[PERSON_2]" in results[0].masked and "[PERSON_2]" in results[1].masked  # one corpus


def test_refill_uses_the_corpus_consistent_l1_fakes():
    l1 = Anonymizer(level=1, salt=SALT).fit(TEXTS)
    l1_out = [l1.anonymize(t) for t in TEXTS]
    fakes = l1.mapping()
    results = run(model())
    for res in results:
        for ph in PH.findall(res.rewrite_masked):
            assert ph not in res.output
    assert fakes["PERSON"]["Dana Kim"] in results[0].output
    assert fakes["EMAIL"]["dana.kim@globex.example"] in results[0].output
    assert fakes["PHONE"]["(415) 555-0123"] in results[1].output
    assert fakes["HANDLE"]["@lena.park"] in l1_out[1] and fakes["HANDLE"]["@lena.park"] in (
        results[1].output
    )


def test_settings_reach_every_request():
    backend = model()
    run(backend, texts=TEXTS[:1], settings=L4Settings(seed=40, temperature=0.7, think=True))
    assert {(r.seed, r.temperature, r.think) for r in backend.requests} == {(40, 0.7, True)}


def test_kind_comes_from_metadata_never_from_the_model():
    facts = ["[PERSON_1] [EMAIL_1] [NUMBER_ID_1] [DATE_1] [PERSON_2]"]
    outline = json.dumps(
        {"intent": "x", "facts": facts, "tone": "t", "length": "short", "kind": "email"}
    )
    res = run(model(outline=outline), texts=TEXTS[:1], kinds=["slack"])[0]
    assert res.fallback_reasons == ("invalid_outline",)  # a model "kind" is a schema mismatch
    backend = model()
    run(backend, kinds=["slack", None])
    rewrites = [r for r in backend.requests if r.schema is None]
    assert "Kind of message: chat message" in rewrites[0].messages[1]["content"]
    assert "Kind of message: message" in rewrites[1].messages[1]["content"]


# --- repair -----------------------------------------------------------------


def test_outline_placeholder_repair_appends_lost_placeholders():
    def lossy(request):
        phs = needed(request)
        return json.dumps({"intent": "ask", "facts": [f"{phs[0]} asks something"],
                           "tone": "plain", "length": "short"})  # fmt: skip

    backend = model(outline=lossy)
    res = run(backend, texts=TEXTS[:1])[0]
    rewrite_req = backend.requests[1]
    lost = needed(backend.requests[0])[1:]
    assert f"Also mentions: {', '.join(lost)}" in rewrite_req.messages[1]["content"]
    assert res.repaired and res.rewritten


# --- retry ------------------------------------------------------------------------


def test_guard_failure_retries_once_with_seed_plus_one_from_the_outline_step():
    calls = {"n": 0}

    def flaky_rewrite(request):
        calls["n"] += 1
        return "A colleague wrote." if calls["n"] == 1 else good_rewrite(request)

    backend = model(rewrite=flaky_rewrite)
    res = run(backend, texts=TEXTS[:1], settings=L4Settings(seed=7))[0]
    assert [(r.seed, r.schema is not None) for r in backend.requests] == [
        (7, True), (7, False), (8, True), (8, False)
    ]  # fmt: skip
    assert res.rewritten and res.attempts == 2
    assert res.attempt1_integrity_ok is False


def test_invalid_outline_is_retried_and_can_recover():
    steps = iter(["not json", None])

    def outline(request):
        step = next(steps)
        return step if step is not None else good_outline(request)

    res = run(model(outline=outline), texts=TEXTS[:1])[0]
    assert res.rewritten and res.attempts == 2
    assert res.attempt1_integrity_ok is None  # attempt 1 produced no rewrite


# --- fallback: one test per reason ------------------------------------------------

COPY = "Hi [PERSON_1], please email [EMAIL_1] about order [NUMBER_ID_1] before [DATE_1]."


def _bad(text):
    def rewrite(request):
        return text(request) if callable(text) else text

    return rewrite


REASON_CASES = {
    "invalid_outline": model(outline='{"intent": "x"}'),
    "integrity": model(rewrite=lambda r: good_rewrite(r) + " Regards, [Your Name]"),
    "copy": model(
        rewrite=lambda r: good_rewrite(r) + " Sadly the nightly export job keeps failing."
    ),
    "shape": model(rewrite=lambda r: good_rewrite(r) + " ok" * 200),
    "refusal": model(rewrite=lambda r: "I'm sorry, but I can't help with that. " + good_rewrite(r)),
    "json_output": model(rewrite=lambda r: json.dumps({"message": good_rewrite(r)})),
}


@pytest.mark.parametrize("reason", sorted(REASON_CASES))
def test_each_guard_reason_falls_back_to_exactly_the_l3_text(reason):
    backend = REASON_CASES[reason]
    backend.requests.clear()
    res = run(backend, texts=TEXTS[:1])[0]
    assert res.output == res.masked == l3_texts()[0]
    assert res.output != TEXTS[0]
    assert not res.rewritten and res.rewrite_masked is None
    assert res.fallback_reasons == (reason,)
    assert res.attempts == 2 and len(backend.requests) == (2 if reason == "invalid_outline" else 4)


def test_unreachable_server_falls_back_without_retry():
    backend = FakeBackend([LLMUnreachable("connection refused")])
    res = run(backend, texts=TEXTS[:1])[0]
    assert res.fallback_reasons == ("unreachable",) and res.output == l3_texts()[0]
    assert res.attempts == 0 and backend.calls == 1
    assert res.attempt1_integrity_ok is None


def test_timeout_falls_back_and_is_not_an_error():
    backend = FakeBackend([good_outline_text(), LLMTimeout("60 s")])
    res = run(backend, texts=TEXTS[:1])[0]
    assert res.fallback_reasons == ("timeout",) and res.output == l3_texts()[0]
    assert res.attempts == 1 and backend.calls == 2


def good_outline_text() -> str:
    masked = l3_texts()[0]
    return json.dumps({"intent": "ask", "facts": [masked.split(",")[0]], "tone": "plain",
                       "length": "short"})  # fmt: skip


def test_an_unknown_backend_error_reason_is_reported_as_unreachable():
    class Odd(LLMError):
        reason = "weird"

    res = run(FakeBackend([Odd()]), texts=TEXTS[:1])[0]
    assert res.fallback_reasons == ("unreachable",)


def test_reasons_from_both_attempts_are_kept_in_the_canonical_order():
    steps = iter(["broken", None])

    def outline(request):
        step = next(steps)
        return step if step is not None else good_outline(request)

    res = run(model(outline=outline, rewrite='{"x": 1}'), texts=TEXTS[:1])[0]
    assert res.fallback_reasons == ("invalid_outline", "integrity", "shape", "json_output")
    assert set(res.fallback_reasons) <= set(FALLBACK_REASONS)


def test_backend_errors_never_propagate_and_results_stay_in_order():
    backend = FakeBackend([LLMUnreachable(), LLMTimeout()])
    results = run(backend)
    assert [r.fallback_reasons for r in results] == [("unreachable",), ("timeout",)]
    assert [r.output for r in results] == l3_texts()


def test_empty_record_falls_back_without_calling_the_model():
    backend = model()
    res = run(backend, texts=["   "])[0]
    assert res.output == "   " and res.fallback_reasons == ("shape",) and backend.calls == 0


# --- re-scan --------------------------------------------------------------------


def test_rescan_replaces_identifiers_the_model_invented():
    invented = "Contact mia.ross@hooli.example or 203.0.113.77 for details."
    backend = model(rewrite=lambda r: good_rewrite(r) + " " + invented)
    res = run(backend, texts=TEXTS[:1])[0]
    assert res.rewritten and res.rescan_replacements == 2
    assert "mia.ross@hooli.example" not in res.output and "203.0.113.77" not in res.output
    assert "mia.ross@hooli.example" not in res.rewrite_masked
    assert "[EMAIL_2]" in res.rewrite_masked  # numbered after the corpus placeholders
    assert PH.search(res.output) is None


def test_rescan_never_touches_placeholders():
    anon = Anonymizer(level=3, salt=SALT)
    mask_corpus(TEXTS, anon)
    assert rescan("[PERSON_1] and [EMAIL_1] agreed.", anon) == (
        "[PERSON_1] and [EMAIL_1] agreed.",
        0,
    )


# --- fail closed and masked-only input ------------------------------------------


def test_the_model_only_ever_receives_masked_text():
    backend = model()
    results = run(backend)
    assert all(r.rewritten for r in results)
    sent = "\n".join(m["content"] for req in backend.requests for m in req.messages)
    for value in ORIGINAL_VALUES:
        assert value not in sent, value


@pytest.mark.parametrize("reason", [*sorted(REASON_CASES), "unreachable", "timeout"])
def test_the_original_text_is_never_returned(reason):
    backend = (
        REASON_CASES.get(reason)
        or (FakeBackend([LLMUnreachable()] * 2) if reason == "unreachable" else None)
        or FakeBackend([LLMTimeout()] * 2)
    )
    for res, original in zip(run(backend), TEXTS, strict=True):
        assert res.output != original
        for value in ORIGINAL_VALUES:
            assert value not in res.output


# --- paraphrase mode -----------------------------------------------------------


def test_paraphrase_is_one_call_on_the_masked_text_under_the_same_guards():
    backend = FakeBackend(lambda r: good_rewrite(r))
    res = run(backend, texts=TEXTS[:1], settings=L4Settings(mode="paraphrase"), kinds=["email"])[0]
    (req,) = backend.requests
    assert req.schema is None and req.messages[0]["content"] == prompts.PARAPHRASE_SYSTEM
    assert res.masked in req.messages[1]["content"]
    assert res.rewritten and res.attempts == 1


def test_paraphrase_retries_and_falls_back_on_a_guard_failure():
    backend = FakeBackend(
        lambda r: _section(r.messages[1]["content"], "<message>\n", "\n</message>")
    )
    res = run(backend, texts=TEXTS[:1], settings=L4Settings(mode="paraphrase"))[0]
    assert backend.calls == 2 and [r.seed for r in backend.requests] == [7, 8]
    assert res.fallback_reasons == ("copy",) and res.output == res.masked


# --- arguments --------------------------------------------------------------------


def test_unknown_mode_and_mismatched_kinds_are_errors():
    with pytest.raises(ValueError, match="mode"):
        run(model(), settings=L4Settings(mode="summarize"))
    with pytest.raises(ValueError, match="kinds"):
        run(model(), kinds=["email"])


def test_same_inputs_and_fake_backend_give_byte_identical_output():
    first = [r.output for r in run(model())]
    assert first == [r.output for r in run(model())]
