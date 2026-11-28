"""Checks that the repo docs and CI keep their v0.1 promises (owner: cli-docs)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ("README.md", "SECURITY.md", "CONTRIBUTING.md", "CHANGELOG.md")


def _read(name: str) -> str:
    path = ROOT / name
    if not path.exists():
        pytest.skip(f"{name} not present (e.g. running from an sdist)")
    return path.read_text(encoding="utf-8")


def test_readme_has_required_sections():
    readme = _read("README.md")
    for heading in ("## 30-second quickstart", "## Levels", "## Limitations", "## Roadmap"):
        assert heading in readme
    assert "measured on the synthetic demo corpus" in readme
    assert "0 false positives is a property of the templated demo corpus" in readme
    assert "Real text will differ" in readme
    assert "Organization detection is cue-dependent" in readme  # v0.2
    assert "--gazetteer" in readme.split("## Limitations", 1)[1]
    assert "kept by design" not in readme.lower()  # v0.2: L1 replaces dates and money
    assert "illustrative" not in readme.lower()  # real numbers, not a mock-up
    for item in ("Presidio", "rare names", "differential privacy", "GDPR", "HIPAA"):
        assert item.lower() in readme.lower()
    for planned in ("L4", "L5", "dpmm", "benchmark"):
        assert planned in readme


@pytest.mark.parametrize("name", DOCS)
def test_docs_use_only_reserved_example_domains(name):
    text = _read(name)
    for email in re.findall(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)", text):
        assert email.endswith(".example"), email


@pytest.mark.parametrize("name", DOCS)
def test_docs_make_no_unearned_privacy_claims(name):
    text = _read(name).lower()
    for claim in (
        "guarantees privacy",
        "guaranteed privacy",
        "privacy guarantee:",
        "fully anonymous",
        "is gdpr compliant",
        "is hipaa compliant",
        "gdpr-compliant output",
    ):
        assert claim not in text


def test_ci_runs_make_verify_on_supported_pythons():
    ci = _read(".github/workflows/ci.yml")
    for version in ("3.10", "3.11", "3.12", "3.13"):
        assert f'"{version}"' in ci
    assert "make install" in ci
    assert "make verify" in ci
    assert ci.index("make install") < ci.index("make verify")


def test_makefile_verify_order():
    makefile = _read("Makefile")
    recipe = makefile.split("verify:", 1)[1]
    steps = [recipe.index(f"$(MAKE) {t}") for t in ("lint", "test", "demo", "build")]
    assert steps == sorted(steps)


def test_readme_metric_names_are_real_summary_keys():
    """Every key in the README's measured-results table is a real report.json summary key."""
    from veilkit.demo.corpus import generate_corpus
    from veilkit.demo.runner import DEMO_SALT
    from veilkit.eval.runner import run_eval

    readme = _read("README.md")
    section = readme.split("### Measured on the demo corpus", 1)[1].split("\n## ", 1)[0]
    keys = re.findall(r"^\| `([A-Za-z_]+)` \|", section, re.MULTILINE)
    assert len(keys) >= 10
    summary = run_eval(generate_corpus(), 1, salt=DEMO_SALT)["summary"]
    assert [k for k in keys if k not in summary] == []
