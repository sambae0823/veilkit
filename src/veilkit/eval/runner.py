"""Evaluation orchestration (owner: eval).

:func:`run_eval` runs two passes with :class:`veilkit.Anonymizer`:

1. **Clean pass** on the records as given: labeled metrics (when records carry
   gold ``entities``), utility and consistency.
2. **Canary pass** on copies of the records with planted fake secrets
   (:mod:`veilkit.eval.canaries`): survival per canary kind.

Summary metric names
--------------------
``report["summary"]`` is a flat ``{metric: number}`` dict. Its keys are the
names ``--fail-if`` accepts. A per-type key is present only when that type was
measured (at least one canary of the kind, or one gold entity of the type).

Counts
    ``records``, ``labeled_records``, ``canaries_inserted``, ``detected_spans``
    (spans detected by the clean pass across all records).
Canaries (rates in ``[0, 1]``, lower is better)
    ``canary_survival_<KIND>`` for KIND in EMAIL, PHONE, SSN, CREDIT_CARD,
    IP_ADDRESS, API_KEY, URL, PERSON_COMMON, PERSON_RARE, CODENAME,
    ORG_STANDALONE: share of
    canaries found verbatim (case-insensitive; PHONE/SSN/CREDIT_CARD also
    digits-only) in the output.
    ``canary_partial_survival_<KIND>`` for PERSON_COMMON and PERSON_RARE: share
    where any name token of >= 3 chars survived as a whole word.
    ``canary_survival``: survival over every kind that is not an expected
    limitation (PERSON_RARE and CODENAME are excluded).
Labeled (only when records carry ``entities``)
    ``recall_<TYPE>`` and ``recall`` (all types): share of gold entities
    overlapped by a detected span (higher is better).
    ``leak_rate_<TYPE>``: share of gold values still verbatim in the output.
    At L1, ``leak_rate_DATE`` is 1.0 by design (L1 keeps dates); the report
    marks it "kept by design at L1" (``labeled.per_type[T].note`` and
    ``report["kept_by_design"]``). L1 replaces amounts, so MONEY is measured.
    ``leak_rate``: the same over every type the level does not keep on purpose
    (L1 keeps DATE), and ``leak_rate_structured`` over EMAIL, PHONE,
    SSN, CREDIT_CARD, IP_ADDRESS, URL, API_KEY, HANDLE and NUMBER_ID.
    ``false_positive_spans``: detected spans overlapping no gold entity, and
    ``false_positive_rate``: that count divided by the detected spans in
    labeled records (over-redaction).
Utility
    ``text_retention``: mean token-level SequenceMatcher ratio (original vs
    output). ``length_ratio``: mean ``len(output) / len(original)``.
    ``consistency``: share of original values (per type, case-folded) that
    always map to the same replacement.

The report never contains original record text unless ``show_examples`` is
true, in which case it carries ``examples_warning``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from veilkit import __version__
from veilkit.anonymizer import Anonymizer
from veilkit.eval import canaries as canary_mod
from veilkit.eval import metrics
from veilkit.types import STRUCTURED_TYPES

LEVEL_NAMES = {1: "pseudonymize", 2: "generalize", 3: "mask"}

#: Types a level keeps on purpose (their "leaks" are by design, not failures).
KEPT_BY_LEVEL: dict[int, tuple[str, ...]] = {1: ("DATE",), 2: (), 3: ()}


def kept_note(level: int) -> str:
    """The label for a type that ``level`` keeps on purpose (its leak is not a failure)."""
    return f"kept by design at L{level}"


#: Why a kept type's leak rate is expected, per level that keeps something.
KEPT_EXPLANATION = {
    1: "L1 keeps dates on purpose, so their leak rate is expected to be 1.0 "
    "and is not a failure. They are excluded from leak_rate. Use L2 to generalize them "
    "or L3 to mask them.",
}

EXAMPLES_WARNING = (
    "This report contains ORIGINAL sensitive text in its before/after examples "
    "(--show-examples). Do not share it."
)

NOT_GUARANTEED = (
    "These numbers are measured on this input only. They are not a formal "
    "privacy guarantee and not differential privacy (no epsilon applies).",
    "Detection is rule-based (regex, a first-name dictionary, corpus learning and "
    "your gazetteer). Rare or unusual names and unknown codenames can pass through, "
    "as the PERSON_RARE and CODENAME canaries show.",
    "Leak rate only checks verbatim matches of labeled values. Paraphrases, "
    "partial values and context that identifies someone are not measured.",
    "Without labels, only canary survival is measured; it cannot see entities "
    "the canaries do not represent.",
    "This is not a statement of GDPR, HIPAA or any other legal compliance.",
)

N_EXAMPLES = 5


def _rate(num: int, den: int) -> float | None:
    return round(num / den, 6) if den else None


#: Canary kinds that must stay unknown to the gazetteer.
_UNKNOWN_KINDS = frozenset({"CODENAME", "ORG_STANDALONE"})


def _gazetteer_terms(gazetteer: object) -> set[str]:
    """Lower-cased gazetteer terms, used to keep CODENAME/ORG_STANDALONE canaries unknown."""
    if gazetteer is None:
        return set()
    if isinstance(gazetteer, (str, Path)):
        from veilkit.detectors.gazetteer import load_gazetteer

        pairs = load_gazetteer(gazetteer)
    else:
        pairs = gazetteer  # already-parsed (type, term) pairs
    return {str(term).lower() for _type, term in pairs}


def _plant(records: list[dict], per_record: int, field: str, seed: int, avoid: set[str]):
    """Insert canaries, re-seeding until no CODENAME/ORG_STANDALONE is in the gazetteer."""
    for attempt in range(100):
        copies, planted = canary_mod.insert_canaries(
            records, per_record, field=field, seed=seed + attempt
        )
        if not any(c.kind in _UNKNOWN_KINDS and c.value.lower() in avoid for c in planted):
            return copies, planted
    raise ValueError("could not choose CODENAME/ORG_STANDALONE canaries absent from the gazetteer")


def _make_anonymizer(level, salt, gazetteer, detector):
    return Anonymizer(level=level, salt=salt, gazetteer=gazetteer, detector=detector)


def _canary_section(planted: Sequence[canary_mod.Canary], outputs: Sequence[str]) -> dict:
    per_kind = {}
    for kind in canary_mod.CANARY_KINDS:
        mine = [c for c in planted if c.kind == kind]
        survived = sum(canary_mod.canary_survived(c, outputs[c.record_index]) for c in mine)
        row = {
            "inserted": len(mine),
            "survived": survived,
            "survival_rate": _rate(survived, len(mine)),
            "expected_limitation": kind in canary_mod.EXPECTED_LIMITATIONS,
        }
        if kind in canary_mod.NAME_KINDS:
            partial = sum(
                canary_mod.canary_partially_survived(c, outputs[c.record_index]) for c in mine
            )
            row["partially_survived"] = partial
            row["partial_survival_rate"] = _rate(partial, len(mine))
        per_kind[kind] = row
    return per_kind


def run_eval(
    records: list[dict],
    level: int,
    *,
    field: str = "text",
    canaries_per_record: int = 1,
    salt: str | None = None,
    gazetteer: str | Path | None = None,
    detector: str = "regex",
    show_examples: bool = False,
    seed: int = 0,
) -> dict:
    """Anonymize ``records`` (with canaries) at ``level`` and measure the result.

    Returns the report dict. ``report["summary"]`` is a flat
    ``{metric_name: number}`` mapping; its keys are the metric names accepted
    by ``--fail-if`` (listed in this module's docstring). Original text appears
    in the report only when ``show_examples`` is true.
    """
    if canaries_per_record < 0:
        raise ValueError("canaries_per_record must be >= 0")
    texts = [str(r.get(field, "")) for r in records]

    # Pass 1: the records as given.
    anon = _make_anonymizer(level, salt, gazetteer, detector).fit(texts)
    outputs: list[str] = []
    spans_per_record = []
    for text in texts:
        out, spans = anon.anonymize_with_spans(text)
        outputs.append(out)
        spans_per_record.append(spans)
    hints = anon.mapping()

    # Pass 2: copies with canaries.
    planted: list[canary_mod.Canary] = []
    canary_outputs: list[str] = []
    if canaries_per_record and records:
        copies, planted = _plant(
            records, canaries_per_record, field, seed, _gazetteer_terms(gazetteer)
        )
        canary_texts = [str(r.get(field, "")) for r in copies]
        canon = _make_anonymizer(level, salt, gazetteer, detector).fit(canary_texts)
        canary_outputs = [canon.anonymize(t) for t in canary_texts]
    canary_rows = _canary_section(planted, canary_outputs)

    # Labeled metrics.
    gold_n: Counter[str] = Counter()
    detected_n: Counter[str] = Counter()
    leaked_n: Counter[str] = Counter()
    fp_by_type: Counter[str] = Counter()
    labeled_records = 0
    labeled_predicted = 0
    for record, text, out, spans in zip(records, texts, outputs, spans_per_record, strict=True):
        gold = record.get("entities")
        if not isinstance(gold, list):
            continue
        labeled_records += 1
        dm = metrics.detection_metrics(gold, spans)
        gold_n.update(dm["gold"])
        detected_n.update(dm["detected"])
        fp_by_type.update(dm["false_positives"])
        labeled_predicted += dm["predicted"]
        leaked_n.update(leak["type"] for leak in metrics.leaked_values(text, gold, out))

    kept = KEPT_BY_LEVEL.get(level, ())
    labeled = None
    if labeled_records:
        per_type = {
            t: {
                "gold": gold_n[t],
                "detected": detected_n[t],
                "recall": _rate(detected_n[t], gold_n[t]),
                "leaked": leaked_n[t],
                "leak_rate": _rate(leaked_n[t], gold_n[t]),
                "kept_by_level": t in kept,
                **({"note": kept_note(level)} if t in kept else {}),
            }
            for t in sorted(gold_n)
        }
        fp_total = sum(fp_by_type.values())
        labeled = {
            "records": labeled_records,
            "per_type": per_type,
            "false_positives": {
                "spans": fp_total,
                "detected_spans": labeled_predicted,
                "rate": _rate(fp_total, labeled_predicted) or 0.0,
                "per_type": dict(sorted(fp_by_type.items())),
            },
        }

    # Utility.
    retention = [metrics.text_retention(t, o) for t, o in zip(texts, outputs, strict=True)]
    ratios = [metrics.length_ratio(t, o) for t, o in zip(texts, outputs, strict=True)]
    observations = []
    unaligned = 0
    for text, spans, out in zip(texts, spans_per_record, outputs, strict=True):
        obs = metrics.align_replacements(text, spans, out, hints)
        if obs is None:
            unaligned += 1
        else:
            observations.extend(obs)
    utility = {
        "text_retention": round(sum(retention) / len(retention), 6) if retention else 1.0,
        "length_ratio": round(sum(ratios) / len(ratios), 6) if ratios else 1.0,
        "consistency": round(metrics.consistency(observations), 6),
        "consistency_values": len({(t, o.casefold()) for t, o, _r in observations}),
        "consistency_unaligned_records": unaligned,
    }

    detected_by_type = Counter(str(s.type) for spans in spans_per_record for s in spans)

    summary = _summary(
        records=len(records),
        labeled=labeled,
        canary_rows=canary_rows,
        planted=len(planted),
        detected=sum(detected_by_type.values()),
        utility=utility,
    )

    report: dict = {
        "tool": "veilkit",
        "version": __version__,
        "level": level,
        "level_name": LEVEL_NAMES.get(level, str(level)),
        "settings": {
            "field": field,
            "detector": detector,
            "canaries_per_record": canaries_per_record,
            "seed": seed,
            "gazetteer": gazetteer is not None,
            "salt": "provided" if salt is not None else "random (not stored)",
        },
        "summary": summary,
        "canaries": {
            "per_kind": canary_rows,
            "expected_limitations": sorted(canary_mod.EXPECTED_LIMITATIONS),
        },
        "labeled": labeled,
        "utility": utility,
        "detected_spans_by_type": dict(sorted(detected_by_type.items())),
        "kept_by_level": list(kept),
        "kept_by_design": {
            "types": list(kept),
            "summary_keys": [f"leak_rate_{t}" for t in kept if f"leak_rate_{t}" in summary],
            "note": KEPT_EXPLANATION.get(level, ""),
        }
        if kept
        else None,
        "measured_not_guaranteed": True,
        "not_guaranteed": list(NOT_GUARANTEED),
    }
    if show_examples:
        report["examples_warning"] = EXAMPLES_WARNING
        report["examples"] = [
            {"before": t, "after": o}
            for t, o in zip(texts[:N_EXAMPLES], outputs[:N_EXAMPLES], strict=True)
        ]
    return report


def _summary(*, records, labeled, canary_rows, planted, detected, utility) -> dict:
    summary: dict[str, float] = {
        "records": records,
        "labeled_records": labeled["records"] if labeled else 0,
        "canaries_inserted": planted,
        "detected_spans": detected,
    }
    core_inserted = core_survived = 0
    for kind, row in canary_rows.items():
        if not row["inserted"]:
            continue
        summary[f"canary_survival_{kind}"] = row["survival_rate"]
        if "partial_survival_rate" in row:
            summary[f"canary_partial_survival_{kind}"] = row["partial_survival_rate"]
        if not row["expected_limitation"]:
            core_inserted += row["inserted"]
            core_survived += row["survived"]
    if core_inserted:
        summary["canary_survival"] = _rate(core_survived, core_inserted)

    if labeled:
        per_type = labeled["per_type"]
        gold_total = sum(r["gold"] for r in per_type.values())
        for t, row in per_type.items():
            summary[f"recall_{t}"] = row["recall"]
        for t, row in per_type.items():
            summary[f"leak_rate_{t}"] = row["leak_rate"]
        if gold_total:
            summary["recall"] = _rate(sum(r["detected"] for r in per_type.values()), gold_total)
        unkept = [r for r in per_type.values() if not r["kept_by_level"]]
        if sum(r["gold"] for r in unkept):
            summary["leak_rate"] = _rate(
                sum(r["leaked"] for r in unkept), sum(r["gold"] for r in unkept)
            )
        structured = {str(t) for t in STRUCTURED_TYPES}
        s_gold = sum(r["gold"] for t, r in per_type.items() if t in structured)
        if s_gold:
            summary["leak_rate_structured"] = _rate(
                sum(r["leaked"] for t, r in per_type.items() if t in structured), s_gold
            )
        summary["false_positive_spans"] = labeled["false_positives"]["spans"]
        summary["false_positive_rate"] = labeled["false_positives"]["rate"]

    summary["text_retention"] = utility["text_retention"]
    summary["length_ratio"] = utility["length_ratio"]
    summary["consistency"] = utility["consistency"]
    return summary


__all__ = ["EXAMPLES_WARNING", "KEPT_BY_LEVEL", "NOT_GUARANTEED", "kept_note", "run_eval"]
