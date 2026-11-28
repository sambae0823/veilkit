"""The same salt gives byte-identical output (ACCEPTANCE.md "Quality gates").

Covers the ``anonymize`` function, the ``Anonymizer`` class on the demo corpus
and the ``veilkit run`` CLI, in-process and across separate processes with
different hash seeds (so set or dict ordering cannot leak into the output).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from veilkit import Anonymizer, anonymize
from veilkit.cli import main
from veilkit.demo.corpus import generate_corpus

TEXT = (
    "Hi, Dana Kim here (dana.kim@globex.example, @dana.kim, (415) 555-2671). "
    "SSN 123-45-6789, card 4111 1111 1111 1111, host 10.1.2.3, "
    "key sk_live_abcdefghijklmnop1234. Refund $1,200 by Nov 24, 2025. "
    "Ticket 99887766, see https://globex.example/t/42."
)


@pytest.mark.parametrize("level", [1, 2, 3])
def test_anonymize_same_salt_is_byte_identical(level):
    first = anonymize(TEXT, level=level, salt="same-salt")
    assert first.encode() == anonymize(TEXT, level=level, salt="same-salt").encode()
    assert first != TEXT


def test_anonymize_different_salts_differ():
    assert anonymize(TEXT, level=1, salt="a") != anonymize(TEXT, level=1, salt="b")


@pytest.mark.parametrize("level", [1, 2, 3])
def test_anonymizer_same_salt_is_byte_identical_on_the_demo_corpus(level):
    texts = [r["text"] for r in generate_corpus(n=60)]

    def run() -> str:
        anon = Anonymizer(level=level, salt="same-salt").fit(texts)
        return "\n".join(anon.anonymize(t) for t in texts)

    assert run().encode() == run().encode()


def _corpus_file(tmp_path):
    path = tmp_path / "in.jsonl"
    lines = [json.dumps({"id": r["id"], "text": r["text"]}) for r in generate_corpus(n=40)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.mark.parametrize("level", ["1", "2", "3"])
def test_cli_run_same_salt_is_byte_identical(tmp_path, level):
    src = _corpus_file(tmp_path)
    outs = []
    for name in ("a.jsonl", "b.jsonl"):
        out = tmp_path / name
        assert main(["run", str(src), "-o", str(out), "--level", level, "--salt", "s"]) == 0
        outs.append(out.read_bytes())
    assert outs[0] == outs[1]
    assert outs[0] != src.read_bytes()


def test_cli_run_is_byte_identical_across_processes(tmp_path):
    src = _corpus_file(tmp_path)
    outs = []
    for hash_seed in ("1", "2"):
        out = tmp_path / f"out-{hash_seed}.jsonl"
        env = {**os.environ, "PYTHONHASHSEED": hash_seed}
        subprocess.run(
            [sys.executable, "-m", "veilkit", "run", str(src), "-o", str(out), "--salt", "s"],
            check=True,
            env=env,
            capture_output=True,
        )
        outs.append(out.read_bytes())
    assert outs[0] == outs[1]
