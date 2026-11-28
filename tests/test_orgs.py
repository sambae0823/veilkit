"""Standalone ORG detection: legal suffixes, contextual cues, gazetteer, corpus
learning, L1/L3 replacement, false-positive guards and the ORG_STANDALONE canary.

All org names are invented; none is a real company.
"""

from __future__ import annotations

import random
import re

import pytest

from veilkit import Anonymizer, anonymize
from veilkit.demo.corpus import (
    BARE_ONLY_ORGS,
    CUED_ORG_TEMPLATES,
    CUELESS_ORG_TEMPLATES,
    STANDALONE_ORGS,
    generate_corpus,
)
from veilkit.detectors import detect
from veilkit.detectors.learn import learn_from_corpus
from veilkit.detectors.names import is_first_name
from veilkit.detectors.orgs import detect_orgs, is_org_candidate, learnable_org, org_core
from veilkit.eval.canaries import (
    _ORG_TEMPLATES,
    CANARY_KINDS,
    EXPECTED_LIMITATIONS,
    Canary,
    canary_survived,
    insert_canaries,
    make_canary,
)
from veilkit.eval.report import render_html
from veilkit.eval.runner import run_eval
from veilkit.types import EntityType as T

SALT = "orgs-test"


def _orgs(text: str) -> list[str]:
    return [s.text for s in detect(text) if s.type is T.ORG]


# --- legal suffixes ----------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "Orvantis Inc.",
        "Orvantis Inc",
        "Belqora GmbH",
        "Tessivane Ltd",
        "Tessivane Ltd.",
        "Marquell LLC",
        "Draxolin Corp.",
        "Draxolin Corp",
        "Pemberlux S.A.",
        "Pemberlux SAS",
        "Quorvale PLC",
        "Halvexa AG",
        "Halvexa BV",
        "Velmora Pty Ltd",
        "Velmora Co.",
        "Smith & Co.",
        "Orvantis Data Systems Inc.",
        "Belqora GmbH & Co. KG",
    ],
)
def test_suffix_span_covers_name_and_suffix(name):
    text = f"We signed the order form with {name} yesterday."
    spans = [s for s in detect(text) if s.type is T.ORG]
    assert [s.text for s in spans] == [name]
    assert spans[0].start == text.index(name)


def test_suffix_with_comma_and_leading_sentence_words_trimmed():
    assert _orgs("Thanks Orvantis, Inc. for the quick turnaround.") == ["Orvantis, Inc."]
    assert _orgs("The Belqora GmbH contract is attached.") == ["Belqora GmbH"]
    assert _orgs("Hi Dana, Tessivane Ltd has paid.") == ["Tessivane Ltd"]


def test_suffix_alone_or_after_common_words_is_not_an_org():
    assert _orgs("Please email the Inc. form to legal.") == []
    assert _orgs("Thanks Ltd for nothing") == []


def test_org_core_strips_the_suffix():
    assert org_core("Orvantis Inc.") == "Orvantis"
    assert org_core("Orvantis, Inc.") == "Orvantis"
    assert org_core("Velmora Pty Ltd") == "Velmora"
    assert org_core("Belqora GmbH & Co. KG") == "Belqora"
    assert org_core("Zantoro") == "Zantoro"


# --- contextual cues ---------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Zantoro wants the renewal",
        "Zantoro signed the order form.",
        "Zantoro renewed for two years.",
        "Zantoro churned last quarter.",
        "Zantoro is evaluating a competitor.",
        "Zantoro has churned.",
        "Zantoro's contract ends in May.",
        "Zantoro's renewal is next week.",
        "Hi, this is Dana from Zantoro.",
        "Dana at Zantoro called.",
        "We are partnering with Zantoro on this.",
        "customer Zantoro asked for SSO",
        "Our client Zantoro is unhappy.",
        "vendor Zantoro sent the invoice",
    ],
)
def test_cue_forms_detect_the_org(text):
    assert _orgs(text) == ["Zantoro"]


def test_cue_extends_over_org_body_words():
    assert _orgs("She joined from Zantoro Analytics last year.") == ["Zantoro Analytics"]


def test_with_a_person_is_not_an_org():
    # Two capitalized words after a cue read as "First Last".
    assert _orgs("I already spoke with Quorline Talvorre about this.") == []
    spans = detect("ok synced with Ravi Iqbal and Zantoro wants the renewal")
    assert [(s.text, s.type) for s in spans] == [("Ravi Iqbal", T.PERSON), ("Zantoro", T.ORG)]


def test_first_names_stay_person():
    for text in ("Dana wants the renewal", "Sarah signed the NDA", "Lunch with Mike"):
        assert _orgs(text) == []
        assert any(s.type is T.PERSON for s in detect(text))


def test_two_word_name_before_deal_verb_is_not_an_org():
    assert _orgs("Quorline Talvorre wants a callback.") == []


def test_zantoro_example_at_l1_and_l3_without_email_domain():
    text = "Zantoro wants the renewal"
    l1 = anonymize(text, level=1, salt=SALT)
    assert "zantoro" not in l1.lower()
    assert l1.endswith(" wants the renewal")
    assert anonymize(text, level=3, salt=SALT) == "[ORG_1] wants the renewal"


def test_regression_sentence_org_part():
    text = (
        "ok synced with Ravi Iqbal (@ravi.iqbal) and Zantoro wants the renewal at "
        "£619.08, signing on 2025-02-21"
    )
    l1 = anonymize(text, level=1, salt=SALT)
    for word in ("Ravi", "Iqbal", "ravi.iqbal", "Zantoro"):
        assert word.lower() not in l1.lower()
    l3 = anonymize(text, level=3, salt=SALT)
    assert "[ORG_1] wants the renewal" in l3
    assert "Zantoro" not in l3


# --- gazetteer ---------------------------------------------------------------


def test_gazetteer_org_is_detected_and_replaced():
    gaz = [(T.ORG, "Hollowmere")]
    text = "the hollowmere migration is late"
    spans = detect(text, gazetteer=gaz)
    assert [(s.text, s.type, s.source) for s in spans] == [("hollowmere", T.ORG, "gazetteer")]
    assert anonymize(text, level=3, salt=SALT, gazetteer=gaz) == "the [ORG_1] migration is late"
    assert "hollowmere" not in anonymize(text, level=1, salt=SALT, gazetteer=gaz).lower()


def test_gazetteer_orgs_are_learned_in_fit():
    anon = Anonymizer(level=3, salt=SALT, gazetteer=[(T.ORG, "Hollowmere Labs")])
    anon.fit(["The Hollowmere Labs team called."])
    assert "Hollowmere Labs" in anon.learned.orgs


# --- corpus learning ---------------------------------------------------------


def test_learning_collects_suffix_and_cue_orgs():
    learned = learn_from_corpus(
        ["Orvantis Inc. signed today.", "Zantoro wants the renewal.", "dana@globex.example"]
    )
    assert {"Orvantis", "Zantoro", "Globex"} <= learned.orgs


def test_org_seen_once_with_suffix_is_detected_bare_elsewhere():
    texts = [
        "Onboarding notes: Orvantis Inc. signed on Monday.",
        "can someone loop in legal on the orvantis deal?",
        "Re: ORVANTIS migration",
    ]
    anon = Anonymizer(level=3, salt=SALT).fit(texts)
    outs = [anon.anonymize(t) for t in texts]
    assert all("orvantis" not in o.lower() for o in outs)
    assert outs[1] == "can someone loop in legal on the [ORG_1] deal?"
    assert outs[2] == "Re: [ORG_1] migration"
    # without fit, the bare mention has no cue and is not detected
    assert Anonymizer(level=3, salt=SALT).anonymize(texts[1]) == texts[1]


def test_same_org_via_domain_and_standalone_maps_to_the_same_fake():
    texts = ["Mail tara@zantoro.example today.", "Zantoro Inc. wants the renewal."]
    anon = Anonymizer(level=1, salt=SALT).fit(texts)
    out_email = anon.anonymize(texts[0])
    out_org = anon.anonymize(texts[1])
    fake = re.search(r"@(\w+)\.example", out_email).group(1)
    assert out_org.lower().startswith(f"{fake} inc.")
    assert out_org.endswith(" wants the renewal.")


def test_learnable_org_rejects_common_words():
    assert learnable_org("Zantoro")
    assert learnable_org("Globex Systems")
    assert not learnable_org("Systems")
    assert not learnable_org("Global")
    assert not learnable_org("Monday")
    assert not learnable_org("")


# --- false-positive guards ---------------------------------------------------

CAPITALIZED_PROSE = [
    "Monday Morning Update: The Quarterly Review is scheduled for Friday.",
    "Everyone wants the Final Report. Nobody signed the form. Management wants an update.",
    "Thanks for the Feedback! Please Review the Attached Agenda before the Meeting.",
    "We met at Heathrow and flew from Berlin to Tokyo in December.",
    "Our team uses Kubernetes with Terraform; we migrated from Postgres to Snowflake.",
    "Customer Success is evaluating Options for the Roadmap.",
    "The Board signed off. Apparently Marketing wants more Budget. Christmas Party at Noon.",
    "Great Work everyone, Happy Holidays from all of us at the Office.",
    "Please check in with Engineering at Standup. Hello from Lisbon!",
    "Legal wants changes. Support renewed the cert. Sales signed the quote on Tuesday.",
    "Sprint Planning wants Estimates from Product and Design.",
]


@pytest.mark.parametrize("text", CAPITALIZED_PROSE)
def test_capitalized_prose_has_no_org(text):
    assert detect_orgs(text) == []
    assert _orgs(text) == []


def test_capitalized_prose_teaches_no_orgs():
    assert learn_from_corpus(CAPITALIZED_PROSE).orgs == set()


def test_org_candidate_rules():
    assert is_org_candidate("Zantoro")
    for word in ("Monday", "May", "Kubernetes", "Berlin", "Systems", "Everyone", "Dana", "Ab"):
        assert not is_org_candidate(word), word


def test_demo_false_positive_rate_stays_low():
    report = run_eval(generate_corpus(), 1, salt="veilkit-demo")
    s = report["summary"]
    assert s["false_positive_rate"] <= 0.05
    assert s["leak_rate_ORG"] <= 0.10
    assert run_eval(generate_corpus(), 3, salt="veilkit-demo")["summary"]["leak_rate_ORG"] <= 0.10


# --- demo corpus -------------------------------------------------------------


def test_demo_has_standalone_org_records():
    corpus = generate_corpus()
    def values(etype):
        return [
            r["text"][e["start"] : e["end"]]
            for r in corpus
            for e in r["entities"]
            if e["type"] == etype
        ]

    invented = {*STANDALONE_ORGS, *BARE_ONLY_ORGS}
    standalone = [v for v in values("ORG") if v.split()[0] in invented]
    assert len(standalone) >= 20
    assert any(" " in v for v in standalone)  # legal-suffix forms
    assert any(" " not in v for v in standalone)  # bare forms
    # bare-only orgs only ever appear bare, and some do appear
    bare_only = [v for v in standalone if v.split()[0] in BARE_ONLY_ORGS]
    assert bare_only and all(v in BARE_ONLY_ORGS for v in bare_only)
    # invented orgs never appear in an email address or URL
    for value in values("EMAIL") + values("URL"):
        assert not any(name.lower() in value for name in invented), value
    # every invented org name is not a dictionary first name
    assert not any(is_first_name(n) for n in invented)


def test_demo_has_cueless_org_records():
    corpus = generate_corpus()
    cueless = {t for ts in CUELESS_ORG_TEMPLATES.values() for t in ts}
    cued = {t for ts in CUED_ORG_TEMPLATES.values() for t in ts}
    # Hint-less templates carry no legal suffix and no org-hint word next to the org.
    for template in cueless:
        assert "{sorgfull}" not in template
        for hint in ("customer", "vendor", "pilot", "contract", "team from", "resell"):
            assert hint not in template.lower(), (hint, template)
    assert all("{sorg" in t for t in cued | cueless)
    # Lists, sentence-final and after-verb positions are all represented.
    assert any("{sorg}, {sorg2} and {sorg3}" in t for t in cueless)
    assert any("from {sorg} to {sorg2}" in t for t in cueless)
    assert any(re.search(r"\{sorg\}[?.]", t) for t in cueless)
    # Every bare-only org in the corpus sits in a record rendered from those templates.
    bare = re.compile(rf"\b(?:{'|'.join(BARE_ONLY_ORGS)})\b")
    records = [r for r in corpus if bare.search(r["text"])]
    assert records
    for r in records:
        assert "Inc." not in r["text"] and "customer" not in r["text"].lower()


# --- ORG_STANDALONE canary ---------------------------------------------------


def test_org_standalone_canary_kind():
    assert "ORG_STANDALONE" in CANARY_KINDS
    assert "ORG_STANDALONE" not in EXPECTED_LIMITATIONS


@pytest.mark.parametrize("seed", range(20))
def test_org_standalone_canary_is_invented(seed):
    value = make_canary("ORG_STANDALONE", random.Random(seed))
    assert re.fullmatch(r"[A-Z][a-z]+", value)
    assert is_org_candidate(value)
    assert not is_first_name(value)


def test_org_standalone_canary_uses_varied_contexts():
    records = [{"text": "The export failed again. Please advise."}] * (len(CANARY_KINDS) * 60)
    copies, planted = insert_canaries(records, seed=1)
    org = [c for c in planted if c.kind == "ORG_STANDALONE"]
    assert len(org) == 60
    used = set()
    for c in org:
        text = copies[c.record_index]["text"]
        matches = [t for t in _ORG_TEMPLATES if t.format(v=c.value) in text]
        assert matches, text
        used.update(matches)
    assert len(used) >= len(_ORG_TEMPLATES) - 2  # the draws spread over the templates


def test_org_standalone_canary_templates_include_cueless_positions():
    assert len(_ORG_TEMPLATES) >= 8
    assert any(t.endswith("{v}.") for t in _ORG_TEMPLATES)  # sentence-final
    assert any(t.startswith("{v} ") for t in _ORG_TEMPLATES)  # sentence-initial
    assert any("{v} and " in t for t in _ORG_TEMPLATES)  # in a list
    assert not any("wants the renewal" in t for t in _ORG_TEMPLATES)


def test_org_standalone_canary_survival_logic():
    canary = Canary("ORG_STANDALONE", "Zorantis", 0)
    assert canary_survived(canary, "zorantis wants the renewal.")
    assert not canary_survived(canary, "[ORG_1] wants the renewal.")
    assert not canary_survived(canary, "Zorantisx wants the renewal.")


def test_org_standalone_canary_is_reported():
    records = [{"text": f"Ticket {i}. The export failed again."} for i in range(22)]
    report = run_eval(records, 1, salt=SALT)
    row = report["canaries"]["per_kind"]["ORG_STANDALONE"]
    assert row["inserted"] == 2 and row["expected_limitation"] is False
    assert report["summary"]["canary_survival_ORG_STANDALONE"] == row["survival_rate"]
    assert 0.0 <= row["survival_rate"] <= 1.0  # reported as measured, whatever it is
    assert "ORG_STANDALONE" in render_html(report)
