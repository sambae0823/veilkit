"""L4 eval metrics over hand-built L4Result lists (ACCEPTANCE v0.3 item 7).

No model, no network: results are built by hand and the embedder is a
bag-of-words fake. All data is synthetic.
"""

from __future__ import annotations

import pytest

from eval_l4_fakes import FakeEmbedder
from veilkit.eval import l4_metrics as m
from veilkit.eval.canaries import Canary, canary_survived
from veilkit.l4.types import FALLBACK_REASONS, L4Result
from veilkit.types import EntityType, Span

ORIGINAL = (
    "Please send the quarterly billing report and the audit notes to Dana Smith "
    "before the Friday call."
)
MASKED = (
    "Please send the quarterly billing report and the audit notes to [PERSON_1] "
    "before the Friday call."
)
REWRITE = "Could [PERSON_1] get the money summary ahead of our weekly sync?"
FILLED = "Could Alex Doe get the money summary ahead of our weekly sync?"

#: Item-7 keys that need no embedder.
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
)
SIMILARITY_KEYS = ("l4_meaning_similarity_mean", "l4_meaning_similarity_p10", "l4_retrieval_top1")


def no_hits(_text):
    return []


def rewritten(masked=MASKED, rewrite=REWRITE, output=FILLED, **kw) -> L4Result:
    kw.setdefault("attempts", 1)
    kw.setdefault("attempt1_integrity_ok", True)
    return L4Result(masked=masked, output=output, rewritten=True, rewrite_masked=rewrite, **kw)


def fallback(masked=MASKED, reasons=("copy",), **kw) -> L4Result:
    kw.setdefault("attempts", 2)
    return L4Result(masked=masked, output=masked, rewritten=False, fallback_reasons=reasons, **kw)


def summary(originals, results, **kw):
    kw.setdefault("detect", no_hits)
    kw.setdefault("dictionary", set())
    return m.l4_summary(originals, results, **kw)


# --------------------------------------------------------------------------- helpers


def test_tokens_lowercase_strip_punctuation_and_keep_placeholders():
    assert m.tokens("Hi, [PERSON_1]! It's DONE.") == ["hi", "[PERSON_1]", "it's", "done"]


def test_placeholders_break_runs():
    a = m.tokens_ph_break("send [PERSON_1] the file", "a")
    b = m.tokens_ph_break("send [PERSON_1] the file", "b")
    assert m.longest_common_run(a, b) == 2  # "the file"; the placeholder never matches


def test_ngram_share_and_percentile():
    words = list("abcdefghij")
    assert m.ngram_share(words, words) == 1.0
    assert m.ngram_share(words[:7], words) is None  # fewer than 8 words
    assert m.ngram_share(words, list(reversed(words))) == 0.0
    assert m.percentile([1, 2, 3, 4, 5], 0.5) == 3
    assert m.percentile([0, 10], 0.95) == pytest.approx(9.5)
    assert m.percentile([], 0.5) is None


def test_copy_stats_compare_original_with_final_output():
    share, run = m.copy_stats(ORIGINAL, ORIGINAL)
    assert share == 1.0
    assert run == len(m.tokens(ORIGINAL))
    share, run = m.copy_stats(ORIGINAL, FILLED)
    assert share == 0.0
    assert run <= 1


# --------------------------------------------------------------------------- fallback and copy


def test_rewritten_vs_all_records_and_fallback_rate():
    results = [rewritten(), rewritten(), fallback(), fallback(reasons=("integrity", "copy"))]
    s = summary([ORIGINAL] * 4, results)
    assert s["l4_records"] == 4
    assert s["l4_rewritten_records"] == 2
    assert s["l4_fallback_records"] == 2
    assert s["l4_fallback_rate"] == 0.5
    # Rewritten records copy nothing; fallback records keep the L3 text and its wording.
    assert s["l4_copy_rate"] == 0.0
    assert s["l4_longest_copy_max"] <= 1
    assert s["l4_copy_rate_all"] > 0.0
    assert s["l4_longest_copy_max_all"] >= 6
    assert s["l4_longest_copy_p95_all"] >= s["l4_longest_copy_p95"]


def test_fallback_reason_counts_cover_every_reason():
    results = [fallback(reasons=("timeout",)), fallback(reasons=("integrity", "copy")), rewritten()]
    s = summary([ORIGINAL] * 3, results)
    for reason in FALLBACK_REASONS:
        assert f"l4_fallback_reason_{reason}" in s
    assert s["l4_fallback_reason_timeout"] == 1
    assert s["l4_fallback_reason_integrity"] == 1
    assert s["l4_fallback_reason_copy"] == 1
    assert s["l4_fallback_reason_unreachable"] == 0


def test_share8_is_masked_input_vs_rewrite():
    copied = rewritten(rewrite=MASKED, output=MASKED.replace("[PERSON_1]", "Alex Doe"))
    s = summary([ORIGINAL], [copied])
    assert s["l4_share8"] > 0.0
    assert summary([ORIGINAL], [rewritten()])["l4_share8"] == 0.0


def test_undefined_keys_are_omitted_not_none():
    s = summary(["short text"], [fallback(masked="short [PERSON_1]")])
    assert s["l4_fallback_rate"] == 1.0
    assert "l4_copy_rate" not in s  # no rewritten record
    assert "l4_copy_rate_all" not in s  # no record with 8 words
    assert "l4_longest_copy_max_all" in s
    assert all(v is not None for v in s.values())


# --------------------------------------------------------------------------- placeholder integrity


def test_integrity_is_one_for_kept_placeholders_and_exact_fallbacks():
    s = summary([ORIGINAL] * 2, [rewritten(), fallback()])
    assert s["l4_placeholder_integrity"] == 1.0


@pytest.mark.parametrize(
    "result",
    [
        rewritten(rewrite="Could someone get the money summary ahead of our weekly sync?"),
        rewritten(rewrite=REWRITE + " Ask [PERSON_2] too."),
        rewritten(output="Could [PERSON_1] get the money summary ahead of our weekly sync?"),
        rewritten(rewrite=None),
        L4Result(masked=MASKED, output=ORIGINAL, rewritten=False, fallback_reasons=("copy",)),
    ],
    ids=["dropped", "new-placeholder", "unfilled-output", "no-rewrite", "fallback-not-l3"],
)
def test_integrity_failures(result):
    assert summary([ORIGINAL], [result])["l4_placeholder_integrity"] == 0.0
    assert not m.placeholder_integrity_ok(result)


def test_placeholders_introduced_by_rescan_are_allowed():
    rescanned = rewritten(rewrite=REWRITE + " Ask [EMAIL_4] too.", rescan_replacements=1)
    assert m.placeholder_integrity_ok(rescanned)


def test_attempt1_integrity_counts_only_records_the_model_saw():
    results = [
        rewritten(attempt1_integrity_ok=True),
        rewritten(attempts=2, attempt1_integrity_ok=False),
        fallback(reasons=("invalid_outline",), attempts=2, attempt1_integrity_ok=None),
        fallback(reasons=("unreachable",), attempts=0, attempt1_integrity_ok=None),
    ]
    s = summary([ORIGINAL] * 4, results)
    assert s["l4_placeholder_integrity_attempt1"] == pytest.approx(1 / 3, abs=1e-6)
    only_unreachable = summary([ORIGINAL], [fallback(reasons=("unreachable",), attempts=0)])
    assert "l4_placeholder_integrity_attempt1" not in only_unreachable


# --------------------------------------------------------------------------- invented identifiers


def test_invented_identifiers_use_veilkit_detectors_and_skip_placeholders():
    clean = rewritten()
    leaked = rewritten(rewrite=REWRITE + " Write to ops.lead@corp.example today.")
    s = m.l4_summary([ORIGINAL] * 2, [clean, leaked], dictionary=set())
    assert s["l4_invented_identifiers"] == 1
    assert m.detector_hits(REWRITE, lambda t: [Span(6, 16, EntityType.PERSON, t[6:16])]) == []


def test_invented_identifiers_ignore_fallback_records():
    def always(text):
        return [Span(0, 6, EntityType.PERSON, text[:6])]

    s = summary([ORIGINAL], [fallback()], detect=always)
    assert s["l4_invented_identifiers"] == 0


def test_heuristic_flags_unknown_identifiers_independently():
    words = {"could", "get", "the", "money", "summary", "call"}
    hits = m.heuristic_identifiers(
        MASKED, "Could [PERSON_1] call Zorbixa at 212-555-0199 or see TKT-4471 today?", words
    )
    kinds = {h["kind"] for h in hits}
    assert {"capitalized", "number", "code"} <= kinds
    assert all(h["value"] != "Could" for h in hits)  # dictionary word
    assert all("PERSON" not in h["value"] for h in hits)  # placeholders are ignored
    s = summary(
        [ORIGINAL],
        [rewritten(rewrite="Could [PERSON_1] call Zorbixa about the summary?")],
        dictionary=words,
    )
    assert s["l4_invented_identifiers_heuristic"] == 1


def test_default_heuristic_dictionary_includes_corpus_vocabulary():
    d = m.l4_details([ORIGINAL], [rewritten()], detect=no_hits)
    assert "corpus vocabulary" in d["detail"]["heuristic"]["dictionary"]
    assert "quarterly" in m.corpus_dictionary([MASKED])


def test_rescan_replacements_are_summed_over_rewritten_records():
    results = [rewritten(rescan_replacements=2), rewritten(rescan_replacements=1), fallback()]
    assert summary([ORIGINAL] * 3, results)["l4_rescan_replacements"] == 3


# --------------------------------------------------------------------------- similarity


def test_similarity_keys_omitted_without_embedder_with_reason():
    d = m.l4_details([ORIGINAL], [rewritten()], detect=no_hits, dictionary=set())
    for key in SIMILARITY_KEYS:
        assert key not in d["summary"]
    assert d["detail"]["similarity"]["measured"] is False
    assert "no embedding model" in d["detail"]["similarity"]["note"]


def test_similarity_and_retrieval_with_fake_embedder():
    sources = [
        "Invoice [PERSON_1] billing overdue payment reminder",
        "Server outage database restart [PERSON_2] tonight",
        "Holiday party catering [PERSON_3] venue booking",
    ]
    rewrites = [
        "Billing reminder: [PERSON_1] invoice payment overdue",
        "Database restart tonight after server outage, [PERSON_2]",
        "Party venue booking and catering for [PERSON_3]",
    ]
    results = [
        L4Result(masked=s, output=r, rewritten=True, attempts=1, rewrite_masked=r)
        for s, r in zip(sources, rewrites, strict=True)
    ]
    results.append(fallback(masked="Unrelated fallback text about [PERSON_4]"))
    emb = FakeEmbedder()
    s = summary([*sources, "x"], results, embedder=emb)
    for key in ITEM7_KEYS[:-1] + SIMILARITY_KEYS:
        if key in ("l4_copy_rate", "l4_copy_rate_all", "l4_share8"):
            continue  # these short texts have no 8-word sequences
        assert key in s, key
    assert 0.5 < s["l4_meaning_similarity_p10"] <= s["l4_meaning_similarity_mean"] <= 1.0
    assert s["l4_retrieval_top1"] == 1.0
    assert emb.calls == 2  # one batch for masked inputs, one for rewrites


def test_retrieval_counts_a_rewrite_closer_to_another_source():
    a, b = "alpha beta gamma delta", "omega sigma kappa lambda"
    results = [
        L4Result(masked=a, output=b, rewritten=True, attempts=1, rewrite_masked=b),
        L4Result(masked=b, output=b, rewritten=True, attempts=1, rewrite_masked=b),
    ]
    s = summary([a, b], results, embedder=FakeEmbedder())
    assert s["l4_retrieval_top1"] == 0.5


def test_no_rewritten_records_means_no_similarity_values():
    d = m.l4_details(
        [ORIGINAL], [fallback()], detect=no_hits, dictionary=set(), embedder=FakeEmbedder()
    )
    assert "l4_meaning_similarity_mean" not in d["summary"]
    assert "No record was rewritten" in d["detail"]["similarity"]["note"]


# --------------------------------------------------------------------------- canary split


def test_canary_split_by_rewritten_and_fallback():
    planted = [
        Canary("PERSON_RARE", "Quorline Talvorre", 0),
        Canary("PERSON_RARE", "Vashtiel Brennwick", 1),
        Canary("EMAIL", "kalo.mira12@bel.example", 1),
    ]
    outputs = ["A short rewrite.", "Vashtiel Brennwick asked [EMAIL_1] about it."]
    results = [rewritten(), fallback()]
    split = m.canary_split(planted, outputs, results, ("PERSON_RARE", "EMAIL"), canary_survived)
    assert split["PERSON_RARE"] == {
        "rewritten": 1,
        "rewritten_survived": 0,
        "fallback": 1,
        "fallback_survived": 1,
    }
    keys = m.canary_split_summary(split)
    assert keys["canary_survival_PERSON_RARE_rewritten"] == 0.0
    assert keys["canary_survival_PERSON_RARE_fallback"] == 1.0
    assert keys["canary_survival_EMAIL_fallback"] == 0.0
    assert "canary_survival_EMAIL_rewritten" not in keys  # no email canary was rewritten


def test_length_mismatch_is_an_error():
    with pytest.raises(ValueError, match="originals"):
        m.l4_summary([ORIGINAL], [], detect=no_hits)


def test_every_item7_key_without_embedder():
    s = summary([ORIGINAL, ORIGINAL], [rewritten(), fallback()])
    for key in ITEM7_KEYS:
        assert key in s, key


# ------------------------------------------------------------------ refilled values break runs


def test_refilled_values_break_copy_runs_like_the_guard():
    # A shifted date can keep its year and month ("2025-02-21" -> "2025-02-07"), so the
    # refilled fake extends a copied run at its edge: 4 copied words + "2025 02" = 6.
    original = "Sorry, we moved the review to 2025-02-21 because of travel."
    masked = "Sorry, we moved the review to [DATE_1] because of travel."
    rewrite = "Heads up: we moved the review to [DATE_1] for travel reasons."
    output = rewrite.replace("[DATE_1]", "2025-02-07")
    r = rewritten(masked=masked, rewrite=rewrite, output=output)
    assert m.copy_stats(original, output)[1] == 7  # "we moved the review to 2025 02"
    assert m.longest_copy_broken(r) == 5  # "we moved the review to"
    s = summary([original], [r])
    assert s["l4_longest_copy_max"] == 5
    assert s["l4_longest_copy_max_unbroken"] == 7
    assert s["l4_longest_copy_p95_unbroken"] == 7.0
    assert s["l4_longest_copy_max_all_unbroken"] == 7


def test_copied_wording_still_counts_when_runs_are_broken():
    original = "please send the quarterly billing report and the audit notes to Dana today"
    masked = "please send the quarterly billing report and the audit notes to [PERSON_1] today"
    rewrite = "Please send the quarterly billing report and the audit notes to [PERSON_1]."
    r = rewritten(masked=masked, rewrite=rewrite, output=rewrite.replace("[PERSON_1]", "Alex"))
    assert m.longest_copy_broken(r) == 11
    assert summary([original], [r])["l4_longest_copy_max"] == 11


def test_fallback_records_break_runs_at_placeholders_only():
    fb = fallback()
    assert m.longest_copy_broken(fb) == max(
        len(seg.split()) for seg in m.PLACEHOLDER_RE.split(fb.masked)[0::3]
    )


def test_eval_with_the_fake_backend_reports_both_definitions():
    from veilkit.demo.corpus import generate_corpus
    from veilkit.eval.runner import run_eval
    from veilkit.llm import FakeBackend, template_reply

    report = run_eval(
        generate_corpus(n=20), 4, salt="s", llm=FakeBackend(template_reply), injections=False
    )
    s = report["summary"]
    for key in ("l4_longest_copy_p95", "l4_longest_copy_max"):
        for suffix in ("", "_all"):
            assert f"{key}{suffix}" in s and f"{key}{suffix}_unbroken" in s
    assert s["l4_longest_copy_max"] <= s["l4_longest_copy_max_unbroken"]
