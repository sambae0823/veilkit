"""Demo orchestration (owner: demo).

``run_demo`` generates the fixed-seed corpus, evaluates it at L1, L2 and L3
and writes one report per level plus an ``index.html`` that compares them.
The index is a single self-contained file (inline CSS and SVG, no scripts,
no external assets, no network) that works in light and dark mode. It shows
only aggregate metrics, never corpus text.
"""

from __future__ import annotations

import html
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path

from veilkit.demo.corpus import DEFAULT_SEED, generate_corpus
from veilkit.demo.names import RARE_FIRST_NAMES
from veilkit.eval import report as eval_report
from veilkit.eval import runner as eval_runner
from veilkit.io import write_records

LEVELS: tuple[int, ...] = (1, 2, 3)
LEVEL_NAMES = {1: "pseudonymize", 2: "generalize", 3: "mask"}

#: Fixed salt so the demo output is reproducible run to run. It keys only the
#: fake values of a synthetic corpus, so publishing it reveals nothing.
DEMO_SALT = "veilkit-demo"

#: Headline metrics for the chart: (label, report.json summary key, lower is
#: better). Keys are the exact names written by :func:`veilkit.eval.runner.run_eval`.
#: ``leak_rate`` excludes the types a level keeps on purpose (DATE and MONEY at L1).
HEADLINES: tuple[tuple[str, str, bool], ...] = (
    ("Leak rate", "leak_rate", True),
    ("Structured leak rate", "leak_rate_structured", True),
    ("PERSON leak rate", "leak_rate_PERSON", True),
    ("Canary survival", "canary_survival", True),
    ("Detection recall", "recall", False),
    ("False-positive share", "false_positive_rate", True),
    ("Text retention", "text_retention", False),
    ("Consistency", "consistency", False),
)
_MAX_CHART_METRICS = 8


def run_demo(out_dir: str | Path) -> dict:
    """Generate the corpus, run eval at L1, L2 and L3, and write the reports.

    Writes ``corpus.jsonl``, ``L1/``, ``L2/``, ``L3/`` (each with report.json
    and report.html) and an ``index.html`` comparing the levels into
    ``out_dir``. Returns ``{level: report}``.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    corpus = generate_corpus(DEFAULT_SEED)
    write_records(corpus, out / "corpus.jsonl", "jsonl")

    reports: dict[int, dict] = {}
    for level in LEVELS:
        report = eval_runner.run_eval(corpus, level, salt=DEMO_SALT, seed=DEFAULT_SEED)
        eval_report.write_report(report, out / f"L{level}")
        reports[level] = report

    (out / "index.html").write_text(render_index(reports, corpus), encoding="utf-8")
    return reports


# --------------------------------------------------------------------------
# index.html
# --------------------------------------------------------------------------


def _numeric_summary(report: Mapping) -> dict[str, float]:
    summary = report.get("summary", {}) if isinstance(report, Mapping) else {}
    out: dict[str, float] = {}
    for key, value in summary.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if math.isfinite(value):
            out[str(key)] = float(value)
    return out


def select_chart_metrics(summaries: Sequence[Mapping[str, float]]) -> list[tuple[str, str, bool]]:
    """Pick the metrics to chart: ``[(label, summary_key, lower_is_better)]``.

    Only keys present in every summary with values in ``[0, 1]`` qualify.
    The :data:`HEADLINES` keys are used, in order, when they qualify; if none
    does, the first qualifying keys in sorted order are used.
    """
    if not summaries:
        return []
    common = set(summaries[0])
    for s in summaries[1:]:
        common &= set(s)
    unit = sorted(k for k in common if all(0.0 <= s[k] <= 1.0 for s in summaries))

    qualifying = set(unit)
    chosen = [(label, key, lower) for label, key, lower in HEADLINES if key in qualifying]
    if not chosen:
        chosen = [(k, k, False) for k in unit[:_MAX_CHART_METRICS]]
    return chosen[:_MAX_CHART_METRICS]


def _kept_keys(report: Mapping) -> set[str]:
    """Summary keys the report marks as kept by design at its level."""
    kept = report.get("kept_by_design") if isinstance(report, Mapping) else None
    return set(kept.get("summary_keys", ())) if isinstance(kept, Mapping) else set()


def _fmt(value: float | None) -> str:
    if value is None:
        return "–"
    if abs(value) > 1 and value == int(value):
        return f"{int(value):,}"
    return f"{value:.3f}"


def _chart_svg(
    metrics: list[tuple[str, str, bool]],
    summaries: Sequence[Mapping[str, float]],
    levels: Sequence[int],
) -> str:
    """A horizontal grouped bar chart (one group per metric, one bar per level)."""
    if not metrics:
        return '<p class="muted">No comparable metrics were reported.</p>'
    label_w, bar_area, right_pad = 190, 420, 60
    bar_h, bar_gap, group_gap, top = 14, 4, 18, 8
    group_h = len(levels) * (bar_h + bar_gap) - bar_gap
    height = top + len(metrics) * (group_h + group_gap)
    width = label_w + bar_area + right_pad
    parts = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="Headline metrics by level" xmlns="http://www.w3.org/2000/svg">'
    ]
    for gi, (label, key, lower_better) in enumerate(metrics):
        y0 = top + gi * (group_h + group_gap)
        hint = "lower is better" if lower_better else "higher is better"
        parts.append(
            f'<text class="axis-label" x="{label_w - 12}" y="{y0 + group_h / 2 - 2:.1f}" '
            f'text-anchor="end">{html.escape(label)}</text>'
            f'<text class="axis-hint" x="{label_w - 12}" y="{y0 + group_h / 2 + 12:.1f}" '
            f'text-anchor="end">{hint}</text>'
        )
        parts.append(
            f'<line class="baseline" x1="{label_w}" x2="{label_w}" y1="{y0 - 3}" '
            f'y2="{y0 + group_h + 3}"/>'
        )
        for li, level in enumerate(levels):
            value = summaries[li].get(key, 0.0)
            y = y0 + li * (bar_h + bar_gap)
            w = max(0.0, min(1.0, value)) * bar_area
            parts.append(
                f'<rect class="bar l{level}" x="{label_w}" y="{y}" width="{w:.1f}" '
                f'height="{bar_h}" rx="3"><title>L{level} {html.escape(key)}: '
                f"{_fmt(value)}</title></rect>"
                f'<text class="bar-value" x="{label_w + w + 6:.1f}" y="{y + bar_h - 3}">'
                f"{_fmt(value)}</text>"
            )
    parts.append("</svg>")
    return "".join(parts)


def _corpus_stats(corpus: Sequence[Mapping]) -> dict:
    kinds = Counter(r.get("kind", "?") for r in corpus)
    types: Counter = Counter()
    person_total = person_rare = 0
    rare = set(RARE_FIRST_NAMES)
    for r in corpus:
        text = r.get("text", "")
        for e in r.get("entities", []):
            types[e["type"]] += 1
            if e["type"] == "PERSON":
                person_total += 1
                if text[e["start"] : e["end"]].split()[0] in rare:
                    person_rare += 1
    return {
        "records": len(corpus),
        "kinds": dict(sorted(kinds.items())),
        "entities": dict(types.most_common()),
        "rare_share": person_rare / person_total if person_total else 0.0,
    }


_CSS = """
:root{--bg:#f7f7f5;--card:#ffffff;--fg:#1d1f23;--muted:#5d636e;--line:#dfe1e5;
--l1:#2f6fdb;--l2:#c27c0e;--l3:#2d9a6a;--warn-bg:#fff6e5;--warn-line:#e7b45a;color-scheme:light}
@media (prefers-color-scheme: dark){:root{--bg:#121417;--card:#1b1e23;--fg:#e8eaed;
--muted:#9aa1ac;--line:#2e333a;--l1:#6e9fff;--l2:#f0b34a;--l3:#5fd39c;--warn-bg:#2a2416;
--warn-line:#8a6a2a;color-scheme:dark}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:960px;margin:0 auto;padding:32px 16px 64px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:0 0 12px}
.muted{color:var(--muted)}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px;
margin-top:20px;overflow-x:auto}
.levels{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;
margin-top:20px}
.level{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;
border-top:4px solid var(--c)}
.level a{color:var(--fg);font-weight:600}
.level p{margin:4px 0 0}
.legend{display:flex;gap:16px;flex-wrap:wrap;margin-bottom:8px;font-size:13px}
.legend span::before{content:"";display:inline-block;width:12px;height:12px;border-radius:3px;
margin-right:6px;vertical-align:-1px;background:var(--c)}
.chart{width:100%;height:auto;min-width:560px}
.chart .axis-label{fill:var(--fg);font-size:13px}
.chart .axis-hint{fill:var(--muted);font-size:10px}
.chart .bar-value{fill:var(--muted);font-size:11px}
.chart .baseline{stroke:var(--line)}
.bar.l1,.c1{--c:var(--l1);fill:var(--l1)}.bar.l2,.c2{--c:var(--l2);fill:var(--l2)}
.bar.l3,.c3{--c:var(--l3);fill:var(--l3)}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;padding:6px 10px;border-bottom:1px solid var(--line)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
code{font:12px ui-monospace,SFMono-Regular,Menlo,monospace}
.warn{background:var(--warn-bg);border-color:var(--warn-line)}
details summary{cursor:pointer;font-weight:600}
"""


def render_index(reports: Mapping[int, Mapping], corpus: Sequence[Mapping]) -> str:
    """Return the self-contained ``index.html`` comparing the per-level reports."""
    levels = sorted(reports)
    summaries = [_numeric_summary(reports[lv]) for lv in levels]
    metrics = select_chart_metrics(summaries)
    stats = _corpus_stats(corpus)
    esc = html.escape

    level_cards = "".join(
        f'<div class="level c{lv}"><a href="L{lv}/report.html">L{lv} · '
        f"{esc(LEVEL_NAMES.get(lv, ''))}</a>"
        f'<p class="muted"><a href="L{lv}/report.json">report.json</a></p></div>'
        for lv in levels
    )
    legend = "".join(f'<span class="c{lv}">L{lv}</span>' for lv in levels)

    all_keys = sorted({k for s in summaries for k in s})
    head = "".join(f'<th class="num">L{lv}</th>' for lv in levels)
    kept = [_kept_keys(reports[lv]) for lv in levels]
    rows = "".join(
        f"<tr><td><code>{esc(k)}</code></td>"
        + "".join(
            f'<td class="num">{_fmt(s.get(k))}{"*" if k in kept[i] else ""}</td>'
            for i, s in enumerate(summaries)
        )
        + "</tr>"
        for k in all_keys
    )
    kept_levels = [lv for lv, keys in zip(levels, kept, strict=True) if keys]
    kept_footnote = (
        '<p class="muted">* kept by design at '
        + ", ".join(f"L{lv}" for lv in kept_levels)
        + " (L1 keeps dates and amounts), so a leak rate of 1.0 there is expected and "
        "not a failure.</p>"
        if kept_levels
        else ""
    )
    entity_rows = "".join(
        f'<tr><td>{esc(str(t))}</td><td class="num">{c}</td></tr>'
        for t, c in stats["entities"].items()
    )
    kinds = ", ".join(f"{c} {esc(str(k))}" for k, c in stats["kinds"].items())

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>veilkit demo</title>
<style>{_CSS}</style>
</head>
<body>
<main>
<h1>veilkit demo: privacy levels compared</h1>
<p class="muted">Measured on a synthetic, fixed-seed corpus of {stats["records"]} records
({kinds}). Every value in it is fake and drawn from reserved test ranges.</p>
<div class="levels">{level_cards}</div>

<section class="card">
<h2>Headline metrics by level</h2>
<div class="legend">{legend}</div>
{_chart_svg(metrics, summaries, levels)}
</section>

<section class="card">
<h2>All summary metrics</h2>
<details><summary>{len(all_keys)} metrics</summary>
<table><thead><tr><th>metric</th>{head}</tr></thead><tbody>{rows}</tbody></table>
{kept_footnote}
</details>
</section>

<section class="card">
<h2>Corpus</h2>
<p class="muted">Gold-labeled entities per type. About {stats["rare_share"]:.0%} of person
mentions use deliberately rare first names that no name dictionary contains, so the
benchmark includes real misses.</p>
<table><thead><tr><th>type</th><th class="num">gold spans</th></tr></thead>
<tbody>{entity_rows}</tbody></table>
</section>

<section class="card warn">
<h2>What these numbers do NOT guarantee</h2>
<p>These are <strong>measured</strong> results on synthetic data: planted-canary survival,
leak rate against gold labels and utility. They are not a formal privacy guarantee, not a
differential-privacy bound and not a compliance certification. Rare names and unknown
codenames can leak, and real data will behave differently from this demo corpus.</p>
</section>
</main>
</body>
</html>
"""
