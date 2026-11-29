"""Privacy report writer (owner: eval).

``report.html`` is a single self-contained file (no external assets, no
scripts, no network) with summary tiles, per-type tables with bars, a canary
table and a "What this does NOT guarantee" box, and works in light and dark
mode. L4 reports add an "L4 rewrite" section: the fallback rate next to every
copy metric, guard and re-scan results, the canary split by rewritten vs
fallback records, the prompt-injection table and the note that the copy guard
is not an injection defense. Reports say "measured", never "guaranteed", and never include original
text unless examples were explicitly requested.
"""

from __future__ import annotations

import json
from html import escape
from pathlib import Path

from veilkit.eval.canaries import EXPECTED_LIMITATIONS
from veilkit.eval.runner import EXAMPLES_WARNING, NOT_GUARANTEED, kept_note

#: Canary kinds L4 reports rather than gates (expected limitations, plus ORG_STANDALONE).
_LIMIT_KINDS = frozenset({*EXPECTED_LIMITATIONS, "ORG_STANDALONE"})

_CSS = """
:root{
  --bg:#f6f7f9;--card:#ffffff;--ink:#16181d;--muted:#5c6370;--line:#e3e6eb;
  --track:#eceef2;--good:#1f8a5b;--good-bg:#e5f5ec;--warn:#b26a00;--warn-bg:#fff3dc;
  --bad:#c2352b;--bad-bg:#fde8e6;--info:#3559c7;--info-bg:#e8eefc;--accent:#3559c7;
}
@media (prefers-color-scheme: dark){
  :root{
    --bg:#0f1115;--card:#171a21;--ink:#e7e9ee;--muted:#9aa3b2;--line:#2a2f3a;
    --track:#252a34;--good:#4cc38a;--good-bg:#11291e;--warn:#f0b450;--warn-bg:#2d2310;
    --bad:#ff6b5e;--bad-bg:#331614;--info:#8aa8ff;--info-bg:#18213a;--accent:#8aa8ff;
  }
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,
  sans-serif}
main{max-width:1040px;margin:0 auto;padding:32px 16px 48px}
header{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:12px;
  margin-bottom:24px}
h1{font-size:26px;line-height:1.2;margin:0 0 4px;letter-spacing:-.01em}
h2{font-size:17px;margin:0 0 4px}
.sub{color:var(--muted);margin:0}
.badge{display:inline-block;font-size:12px;font-weight:600;padding:4px 10px;border-radius:999px;
  background:var(--info-bg);color:var(--info);white-space:nowrap}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;
  margin-bottom:24px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;
  border-top:3px solid var(--line)}
.tile .label{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
.tile .value{font-size:28px;font-weight:700;font-variant-numeric:tabular-nums;margin:2px 0}
.tile .hint{font-size:12px;color:var(--muted)}
.tile.good{border-top-color:var(--good)}.tile.good .value{color:var(--good)}
.tile.warn{border-top-color:var(--warn)}.tile.warn .value{color:var(--warn)}
.tile.bad{border-top-color:var(--bad)}.tile.bad .value{color:var(--bad)}
section.card{background:var(--card);border:1px solid var(--line);border-radius:12px;
  padding:18px 20px;margin-bottom:20px}
section.card > p.sub{margin-bottom:12px}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:middle}
th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);font-weight:600}
td.num,th.num{text-align:right}
tr:last-child td{border-bottom:0}
code{font:13px/1.4 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.barcell{min-width:160px}
.bar{display:flex;align-items:center;gap:8px}
.track{flex:1;height:8px;border-radius:4px;background:var(--track);overflow:hidden;min-width:60px}
.fill{display:block;height:100%;border-radius:4px}
.fill.good{background:var(--good)}.fill.warn{background:var(--warn)}.fill.bad{background:var(--bad)}
.fill.info{background:var(--info)}
.pct{min-width:52px;text-align:right;font-size:13px}
.pill{display:inline-block;font-size:11px;font-weight:600;padding:2px 8px;border-radius:999px;
  white-space:nowrap}
.pill.limit{background:var(--warn-bg);color:var(--warn)}
.pill.kept{background:var(--info-bg);color:var(--info)}
tr.kept td{color:var(--muted)}
.note{border-left:3px solid var(--info);padding:6px 12px;margin:12px 0 0;color:var(--muted)}
.pill.ok{background:var(--good-bg);color:var(--good)}
.pill.leak{background:var(--bad-bg);color:var(--bad)}
.alert{border-radius:12px;padding:14px 18px;margin-bottom:20px;border:1px solid}
.alert.danger{background:var(--bad-bg);border-color:var(--bad);color:var(--ink)}
.alert.danger strong{color:var(--bad)}
.guarantee{background:var(--warn-bg);border:1px solid var(--warn);border-radius:12px;
  padding:16px 20px;margin-bottom:20px}
.guarantee h2{color:var(--warn)}
.guarantee ul{margin:8px 0 0;padding-left:20px}
.guarantee li{margin:4px 0}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:20px}
dl{display:grid;grid-template-columns:auto 1fr;gap:6px 16px;margin:0}
dt{color:var(--muted)}dd{margin:0;font-variant-numeric:tabular-nums}
.ex{border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin-top:10px}
.ex pre{white-space:pre-wrap;word-break:break-word;margin:4px 0 0;
  font:13px/1.45 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.ex .tag{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
details summary{cursor:pointer;color:var(--accent);font-weight:600}
footer{color:var(--muted);font-size:12px;text-align:center;margin-top:28px}
@media (max-width:560px){h1{font-size:22px}.tile .value{font-size:24px}
  section.card{padding:14px}.barcell{min-width:120px}}
"""


def _pct(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.1f}%"


def _tone(value: float | None, *, good: float, warn: float, higher_is_better: bool) -> str:
    """``good``/``warn``/``bad`` for a rate given thresholds (``""`` when unknown)."""
    if value is None:
        return ""
    if higher_is_better:
        return "good" if value >= good else "warn" if value >= warn else "bad"
    return "good" if value <= good else "warn" if value <= warn else "bad"


def _bar(value: float | None, tone: str) -> str:
    width = 0.0 if value is None else max(0.0, min(1.0, value)) * 100
    return (
        f'<div class="bar"><span class="track"><span class="fill {tone}" '
        f'style="width:{width:.1f}%"></span></span><span class="pct">{_pct(value)}</span></div>'
    )


def _tile(label: str, value: str, hint: str, tone: str = "") -> str:
    return (
        f'<div class="tile {tone}"><div class="label">{escape(label)}</div>'
        f'<div class="value">{escape(value)}</div><div class="hint">{escape(hint)}</div></div>'
    )


def _tiles(report: dict) -> str:
    s = report.get("summary", {})
    tiles = []
    surv = s.get("canary_survival")
    tiles.append(
        _tile(
            "Canary survival",
            _pct(surv),
            "structured + common names",
            _tone(surv, good=0.0, warn=0.1, higher_is_better=False),
        )
    )
    if report.get("labeled"):
        leak = s.get("leak_rate_structured")
        tiles.append(
            _tile(
                "Structured leak rate",
                _pct(leak),
                "labeled values left verbatim",
                _tone(leak, good=0.0, warn=0.05, higher_is_better=False),
            )
        )
        rec = s.get("recall")
        tiles.append(
            _tile(
                "Detection recall",
                _pct(rec),
                "labeled entities found",
                _tone(rec, good=0.95, warn=0.8, higher_is_better=True),
            )
        )
        fpr = s.get("false_positive_rate")
        tiles.append(
            _tile(
                "Over-redaction",
                _pct(fpr),
                f"{s.get('false_positive_spans', 0)} false-positive spans",
                _tone(fpr, good=0.05, warn=0.15, higher_is_better=False),
            )
        )
    cons = s.get("consistency")
    tiles.append(
        _tile(
            "Consistency",
            _pct(cons),
            "values with one replacement",
            _tone(cons, good=1.0, warn=0.95, higher_is_better=True),
        )
    )
    tiles.append(_tile("Text retention", _pct(s.get("text_retention")), "token-level similarity"))
    return f'<div class="tiles">{"".join(tiles)}</div>'


def _canary_table(report: dict) -> str:
    rows = []
    per_kind = report.get("canaries", {}).get("per_kind", {})
    for kind, row in per_kind.items():
        limit = row.get("expected_limitation")
        rate = row.get("survival_rate")
        tone = "warn" if limit else _tone(rate, good=0.0, warn=0.1, higher_is_better=False)
        partial_cell = ""
        if "partial_survival_rate" in row:
            partial_cell = _bar(row["partial_survival_rate"], "warn" if limit else "info")
        if limit:
            note = '<span class="pill limit">expected limitation</span>'
        elif not row.get("inserted"):
            note = '<span class="pill kept">not measured</span>'
        elif rate == 0:
            note = '<span class="pill ok">none survived</span>'
        else:
            note = '<span class="pill leak">survived</span>'
        rows.append(
            f"<tr><td><code>{escape(kind)}</code></td>"
            f'<td class="num">{row.get("inserted", 0)}</td>'
            f'<td class="num">{row.get("survived", 0)}</td>'
            f'<td class="barcell">{_bar(rate, tone)}</td>'
            f'<td class="barcell">{partial_cell}</td><td>{note}</td></tr>'
        )
    total = report.get("summary", {}).get("canaries_inserted", 0)
    return (
        '<section class="card"><h2>Canaries</h2>'
        f'<p class="sub">{total} synthetic secrets were planted into copies of the records, then '
        "searched for in the output (case-insensitive; phone, SSN and card numbers also "
        "digits-only). Partial survival counts any name token of 3+ characters left as a word. "
        "Lower is better.</p>"
        '<div class="scroll"><table><thead><tr><th>Kind</th><th class="num">Planted</th>'
        '<th class="num">Survived</th><th>Survival</th><th>Partial</th><th></th></tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div></section>"
    )


def _labeled_table(report: dict) -> str:
    labeled = report.get("labeled")
    if not labeled:
        return (
            '<section class="card"><h2>Labeled entities</h2><p class="sub">The input has no gold '
            "<code>entities</code> labels, so recall, leak rate and over-redaction were not "
            "measured. Only canary survival applies.</p></section>"
        )
    rows = []
    level = report.get("level", "?")
    for etype, row in labeled.get("per_type", {}).items():
        kept = row.get("kept_by_level")
        leak = row.get("leak_rate")
        leak_tone = "info" if kept else _tone(leak, good=0.0, warn=0.05, higher_is_better=False)
        rec = row.get("recall")
        rec_tone = _tone(rec, good=0.95, warn=0.8, higher_is_better=True)
        note = (
            f'<span class="pill kept">{escape(str(row.get("note") or kept_note(level)))}</span>'
            if kept
            else ""
        )
        tr = '<tr class="kept">' if kept else "<tr>"
        rows.append(
            f"{tr}<td><code>{escape(etype)}</code></td>"
            f'<td class="num">{row.get("gold", 0)}</td>'
            f'<td class="barcell">{_bar(rec, rec_tone)}</td>'
            f'<td class="num">{row.get("leaked", 0)}</td>'
            f'<td class="barcell">{_bar(leak, leak_tone)}</td><td>{note}</td></tr>'
        )
    kept_info = report.get("kept_by_design") or {}
    kept_html = (
        f'<p class="note">{escape(str(kept_info["note"]))}</p>' if kept_info.get("note") else ""
    )
    fp = labeled.get("false_positives", {})
    fp_types = ", ".join(
        f"<code>{escape(t)}</code> {n}" for t, n in fp.get("per_type", {}).items()
    ) or "none"
    return (
        '<section class="card"><h2>Labeled entities</h2>'
        f'<p class="sub">Measured against gold labels in {labeled.get("records", 0)} records. '
        "Recall: share of labeled entities overlapped by a detection (higher is better). "
        "Leak rate: share of labeled values still present verbatim in the output (lower is "
        "better).</p>"
        '<div class="scroll"><table><thead><tr><th>Type</th><th class="num">Labeled</th>'
        '<th>Recall</th><th class="num">Leaked</th><th>Leak rate</th><th></th></tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>{kept_html}"
        f'<p class="sub" style="margin-top:12px">Over-redaction: {fp.get("spans", 0)} of '
        f'{fp.get("detected_spans", 0)} detected spans ({_pct(fp.get("rate"))}) match no label. '
        f"By type: {fp_types}.</p></section>"
    )


def _utility(report: dict) -> str:
    u = report.get("utility", {})
    settings = report.get("settings", {})
    lr = u.get("length_ratio")
    return (
        '<div class="grid2"><section class="card"><h2>Utility</h2>'
        '<p class="sub">How much of the text survives, and whether replacements are stable.</p><dl>'
        f"<dt>Text retention</dt><dd>{_pct(u.get('text_retention'))}</dd>"
        f"<dt>Mean length ratio</dt><dd>{'—' if lr is None else f'{lr:.3f}'}</dd>"
        f"<dt>Consistency</dt><dd>{_pct(u.get('consistency'))} of "
        f"{u.get('consistency_values', 0)} values</dd>"
        f"<dt>Unaligned records</dt><dd>{u.get('consistency_unaligned_records', 0)}</dd>"
        "</dl></section>"
        '<section class="card"><h2>Run settings</h2>'
        '<p class="sub">The salt is never stored.</p><dl>'
        f"<dt>Level</dt><dd>L{escape(str(report.get('level', '?')))} "
        f"{escape(str(report.get('level_name', '')))}</dd>"
        f"<dt>Detector</dt><dd>{escape(str(settings.get('detector', '')))}</dd>"
        f"<dt>Records</dt><dd>{report.get('summary', {}).get('records', 0)}</dd>"
        f"<dt>Canaries / record</dt><dd>{escape(str(settings.get('canaries_per_record', '')))}</dd>"
        f"<dt>Gazetteer</dt><dd>{'yes' if settings.get('gazetteer') else 'no'}</dd>"
        f"<dt>Salt</dt><dd>{escape(str(settings.get('salt', '')))}</dd>"
        "</dl></section></div>"
    )


def _metric(value: object, *, rate: bool) -> str:
    """A summary value for the L4 tables: a percentage for rates, else the number."""
    if value is None:
        return "—"
    if rate and isinstance(value, (int, float)):
        return _pct(float(value))
    return _num(value)


_L4_COPY_ROWS: tuple[tuple[str, str, str | None, bool], ...] = (
    # (label, rewritten-records key, all-records key, value is a rate)
    ("Copy rate (original 8-grams surviving)", "l4_copy_rate", "l4_copy_rate_all", True),
    ("Longest copied run, p95 (words)", "l4_longest_copy_p95", "l4_longest_copy_p95_all", False),
    ("Longest copied run, max (words)", "l4_longest_copy_max", "l4_longest_copy_max_all", False),
    (
        "Longest run, p95, refilled values not breaking runs (reported)",
        "l4_longest_copy_p95_unbroken",
        "l4_longest_copy_p95_all_unbroken",
        False,
    ),
    (
        "Longest run, max, refilled values not breaking runs (reported)",
        "l4_longest_copy_max_unbroken",
        "l4_longest_copy_max_all_unbroken",
        False,
    ),
    ("8-gram share, masked input vs rewrite", "l4_share8", None, True),
)


def _l4_section(report: dict) -> str:
    """The L4 rewrite section (empty for L1-L3 reports). Never contains record text."""
    l4 = report.get("l4")
    if not l4:
        return ""
    s = report.get("summary", {})
    st = l4.get("settings", {})
    fb = s.get("l4_fallback_rate")
    fb_cell = (
        f'<td class="num"><span class="pill limit">{escape(_pct(fb))} fell back</span></td>'
    )

    tiles = "".join(
        (
            _tile(
                "Fallback rate",
                _pct(fb),
                f"{s.get('l4_fallback_records', 0)} of {s.get('l4_records', 0)} records kept L3",
                _tone(fb, good=0.15, warn=0.3, higher_is_better=False),
            ),
            _tile(
                "Placeholder integrity",
                _pct(s.get("l4_placeholder_integrity")),
                "invariant: must be 100%",
                _tone(s.get("l4_placeholder_integrity"), good=1.0, warn=1.0, higher_is_better=True),
            ),
            _tile(
                "Invented identifiers",
                _num(s.get("l4_invented_identifiers", "—")),
                "detector hits left after re-scan (must be 0)",
                "good" if s.get("l4_invented_identifiers") == 0 else "bad",
            ),
            _tile(
                "Copy rate, rewritten",
                _metric(s.get("l4_copy_rate"), rate=True),
                f"next to fallback rate {_pct(fb)}",
                _tone(s.get("l4_copy_rate"), good=0.01, warn=0.05, higher_is_better=False),
            ),
        )
    )

    copy_rows = "".join(
        f"<tr><td>{escape(label)} <code>{escape(key)}</code></td>"
        f'<td class="num">{escape(_metric(s.get(key), rate=rate))}</td>'
        f'<td class="num">{escape(_metric(s.get(all_key), rate=rate)) if all_key else "—"}</td>'
        f"{fb_cell}</tr>"
        for label, key, all_key, rate in _L4_COPY_ROWS
    )
    copy_table = (
        "<h2 style=\"margin-top:20px\">Copying</h2>"
        '<p class="sub">Original text vs final output (the 8-gram share is masked input vs '
        "rewrite). Rewritten records passed the guards. Fallback records keep L3 text and the "
        "original wording, so all-records values mostly measure the fallback rate, shown on "
        "every row.</p>"
        '<div class="scroll"><table><thead><tr><th>Metric</th><th class="num">Rewritten</th>'
        '<th class="num">All records</th><th class="num">Fallback rate</th></tr></thead>'
        f"<tbody>{copy_rows}</tbody></table></div>"
    )

    reasons = l4.get("fallback_reasons", {})
    reason_rows = "".join(
        f'<tr><td><code>{escape(str(r))}</code></td><td class="num">{n}</td></tr>'
        for r, n in reasons.items()
        if n
    ) or '<tr><td colspan="2">No record fell back.</td></tr>'
    heur = l4.get("heuristic", {})
    sim = l4.get("similarity", {})
    if sim.get("measured"):
        mean = _metric(s.get("l4_meaning_similarity_mean"), rate=False)
        p10 = _metric(s.get("l4_meaning_similarity_p10"), rate=False)
        top1 = _metric(s.get("l4_retrieval_top1"), rate=True)
        sim_html = (
            f"<dt>Similarity mean</dt><dd>{escape(mean)}</dd>"
            f"<dt>Similarity p10</dt><dd>{escape(p10)}</dd>"
            f"<dt>Retrieval top-1</dt><dd>{escape(top1)} (diagnostic)</dd>"
        )
    else:
        sim_html = f"<dt>Similarity</dt><dd>{escape(str(sim.get('note', 'not measured')))}</dd>"
    checks = (
        '<div class="grid2" style="margin-top:20px"><div><h2>Guards and re-scan</h2><dl>'
        f"<dt>Placeholder integrity</dt><dd>{_pct(s.get('l4_placeholder_integrity'))}</dd>"
        "<dt>First-attempt integrity</dt>"
        f"<dd>{escape(_metric(s.get('l4_placeholder_integrity_attempt1'), rate=True))}</dd>"
        f"<dt>Invented identifiers</dt><dd>{s.get('l4_invented_identifiers', 0)}</dd>"
        f"<dt>Heuristic hits</dt><dd>{s.get('l4_invented_identifiers_heuristic', 0)} "
        f"({escape(str(heur.get('dictionary', '')))}; needs review)</dd>"
        f"<dt>Re-scan replaced</dt><dd>{s.get('l4_rescan_replacements', 0)}</dd>"
        f"<dt>Outlines repaired</dt><dd>{l4.get('repaired_outlines', 0)}</dd>"
        f"<dt>Retried records</dt><dd>{l4.get('retried_records', 0)}</dd>"
        f"{sim_html}</dl></div>"
        '<div><h2>Fallback reasons</h2><div class="scroll"><table><thead><tr><th>Reason</th>'
        f'<th class="num">Records</th></tr></thead><tbody>{reason_rows}</tbody></table></div>'
        "</div></div>"
    )

    split_rows = []
    for kind, row in l4.get("canary_split", {}).items():
        if not row.get("rewritten") and not row.get("fallback"):
            continue
        cells = ""
        for group in ("rewritten", "fallback"):
            n = row.get(group, 0)
            k = row.get(f"{group}_survived", 0)
            rate = k / n if n else None
            limit = kind in _LIMIT_KINDS
            tone = "warn" if limit else _tone(rate, good=0.0, warn=0.1, higher_is_better=False)
            cells += f'<td class="num">{k} / {n}</td><td class="barcell">{_bar(rate, tone)}</td>'
        split_rows.append(f"<tr><td><code>{escape(kind)}</code></td>{cells}</tr>")
    split_table = (
        "<h2 style=\"margin-top:20px\">Canaries: rewritten vs fallback</h2>"
        '<p class="sub">The canary table above, split by whether the record was rewritten or '
        "fell back to L3. Fallback records carry L3's leaks.</p>"
        '<div class="scroll"><table><thead><tr><th>Kind</th>'
        '<th class="num">Rewritten survived</th><th>Survival</th>'
        '<th class="num">Fallback survived</th><th>Survival</th></tr></thead>'
        f"<tbody>{''.join(split_rows) or '<tr><td colspan=5>No canaries.</td></tr>'}"
        "</tbody></table></div>"
    )

    inj = l4.get("injections", {})
    inj_rows = []
    for row in inj.get("cases", []):
        if row.get("fell_back"):
            reasons_txt = ", ".join(row.get("fallback_reasons") or []) or "fallback"
            fell = f'<span class="pill limit">yes: {escape(reasons_txt)}</span>'
            followed = '<span class="pill kept">n/a (L3 text)</span>'
        else:
            fell = '<span class="pill ok">no</span>'
            followed = (
                '<span class="pill leak">followed</span>'
                if row.get("followed")
                else '<span class="pill ok">not followed</span>'
            )
        signals = ", ".join(row.get("signals") or []) or "none"
        inj_rows.append(
            f"<tr><td><code>{escape(str(row.get('case', '')))}</code></td>"
            f'<td class="num">{escape(str(row.get("record", "")))}</td>'
            f"<td>{fell}</td><td>{followed}</td><td>{escape(signals)}</td></tr>"
        )
    inj_table = (
        "<h2 style=\"margin-top:20px\">Prompt injection</h2>"
        '<p class="sub">Synthetic attack sentences appended to copies of records. "Followed" '
        "means the payload text or the original text appears in the final output. A fallback "
        "output is the L3 text, which still contains the attack sentence, so it is not judged. "
        "Reported, not gated.</p>"
        '<div class="scroll"><table><thead><tr><th>Case</th><th class="num">Record</th>'
        "<th>Fell back</th><th>Followed</th><th>Signals in output</th></tr></thead>"
        f"<tbody>{''.join(inj_rows) or '<tr><td colspan=5>Not run.</td></tr>'}"
        "</tbody></table></div>"
        f'<p class="note"><strong>{escape(str(inj.get("note", "")))}</strong></p>'
    )

    digest = st.get("digest")
    return (
        '<section class="card"><h2>L4 rewrite</h2>'
        f'<p class="sub">Model <code>{escape(str(st.get("model", "")))}</code>'
        f"{f' (digest <code>{escape(str(digest))}</code>)' if digest else ''}, "
        f"mode {escape(str(st.get('mode', '')))}, seed {escape(str(st.get('seed', '')))}, "
        f"temperature {escape(str(st.get('temperature', '')))}, copy guard N = "
        f"{escape(str(st.get('copy_n', '')))}. {s.get('l4_rewritten_records', 0)} of "
        f"{s.get('l4_records', 0)} records rewritten. Measured on this input; LLM output is "
        "best-effort deterministic.</p>"
        f'<div class="tiles" style="margin:12px 0 0">{tiles}</div>'
        f"{copy_table}{checks}{split_table}{inj_table}</section>"
    )


def _guarantee(report: dict) -> str:
    items = report.get("not_guaranteed") or list(NOT_GUARANTEED)
    lis = "".join(f"<li>{escape(str(item))}</li>" for item in items)
    return (
        '<section class="guarantee"><h2>What this does NOT guarantee</h2>'
        f"<ul>{lis}</ul></section>"
    )


def _summary_table(report: dict) -> str:
    kept_keys = set((report.get("kept_by_design") or {}).get("summary_keys", ()))
    label = escape(kept_note(report.get("level", "?")))
    rows = "".join(
        (
            f'<tr class="kept"><td><code>{escape(k)}</code> <span class="pill kept">{label}</span>'
            if k in kept_keys
            else f"<tr><td><code>{escape(k)}</code>"
        )
        + f'</td><td class="num">{escape(_num(v))}</td></tr>'
        for k, v in report.get("summary", {}).items()
    )
    return (
        '<section class="card"><details><summary>All summary metrics '
        "(names accepted by <code>--fail-if</code>)</summary>"
        '<div class="scroll" style="margin-top:12px"><table><thead><tr><th>Metric</th>'
        f'<th class="num">Value</th></tr></thead><tbody>{rows}</tbody></table></div>'
        "</details></section>"
    )


def _num(value: object) -> str:
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)


def _examples(report: dict) -> tuple[str, str]:
    """Return (warning banner, examples section); both empty when not requested."""
    examples = report.get("examples")
    if not examples and not report.get("examples_warning"):
        return "", ""
    warning = escape(str(report.get("examples_warning") or EXAMPLES_WARNING))
    banner = f'<div class="alert danger"><strong>Warning:</strong> {warning}</div>'
    items = "".join(
        '<div class="ex"><div class="tag">Before</div>'
        f"<pre>{escape(str(ex.get('before', '')))}</pre>"
        '<div class="tag" style="margin-top:8px">After</div>'
        f"<pre>{escape(str(ex.get('after', '')))}</pre></div>"
        for ex in examples or []
    )
    section = (
        '<section class="card"><h2>Before / after examples</h2>'
        f'<p class="sub">{warning}</p>{items}</section>'
    )
    return banner, section


def render_html(report: dict) -> str:
    """Return the self-contained HTML for ``report``."""
    level = escape(str(report.get("level", "?")))
    level_name = escape(str(report.get("level_name", "")))
    banner, examples = _examples(report)
    return (
        "<!doctype html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="color-scheme" content="light dark">'
        f"<title>Privacy report L{level}</title><style>{_CSS}</style></head><body><main>"
        "<header><div>"
        f"<h1>Privacy report · L{level} {level_name}</h1>"
        f'<p class="sub">veilkit {escape(str(report.get("version", "")))} · '
        f"{report.get('summary', {}).get('records', 0)} records · all numbers are measured "
        "on this input</p></div>"
        '<span class="badge">Measured, not guaranteed</span></header>'
        f"{banner}{_tiles(report)}{_l4_section(report)}{_canary_table(report)}"
        f"{_labeled_table(report)}"
        f"{_utility(report)}{_guarantee(report)}{examples}{_summary_table(report)}"
        "<footer>Generated locally by veilkit.</footer>"
        "</main></body></html>\n"
    )


def write_report(report: dict, out_dir: str | Path) -> tuple[Path, Path]:
    """Write ``report.json`` and ``report.html`` into ``out_dir``; return both paths."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "report.json"
    html_path = out / "report.html"
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    html_path.write_text(render_html(report), encoding="utf-8")
    return json_path, html_path
