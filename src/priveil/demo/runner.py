"""Demo orchestration (owner: demo)."""

from __future__ import annotations

from pathlib import Path


def run_demo(out_dir: str | Path) -> dict:
    """Generate the corpus, run eval at L1, L2 and L3, and write the reports.

    Writes ``corpus.jsonl``, ``L1/``, ``L2/``, ``L3/`` (each with report.json
    and report.html) and an ``index.html`` comparing the levels into
    ``out_dir``. Returns ``{level: report}``.
    """
    raise NotImplementedError("run_demo is implemented by the demo task")
