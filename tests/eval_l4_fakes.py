"""Model-free stand-ins for the L4 eval tests: a fake backend, embedder and pipeline.

``veilkit.l4.pipeline`` is built by another milestone (M2b), so the eval tests
inject :func:`make_rewrite_corpus` through ``run_eval(rewrite_corpus=...)``. No
network and no model. All data is synthetic.
"""

from __future__ import annotations

import re
import zlib

from veilkit.l4.types import L4Result, L4Settings

DEFAULT_SETTINGS = L4Settings()
PLACEHOLDER = re.compile(r"\[([A-Z][A-Z_]*?)_(\d+)\]")


class FakeBackend:
    """Satisfies the ``LLMBackend`` protocol; the stub pipeline never calls ``chat``."""

    model = "fake-model"

    def chat(self, request):  # pragma: no cover - never called by the stub pipeline
        raise AssertionError("the stub pipeline must not call the backend")

    def digest(self):
        return "fakedigest01"


class FakeEmbedder:
    """Deterministic bag-of-words vectors (crc32 buckets), model- and network-free."""

    def __init__(self, dims: int = 64) -> None:
        self.dims = dims
        self.calls = 0

    def embed(self, texts):
        self.calls += 1
        out = []
        for text in texts:
            vec = [0.0] * self.dims
            for word in re.findall(r"\w+", text.lower()):
                vec[zlib.crc32(word.encode()) % self.dims] += 1.0
            out.append(vec)
        return out


def refill(text: str) -> str:
    """Stand-in for refill: ``[PERSON_1]`` -> ``the person``."""
    return PLACEHOLDER.sub(lambda m: "the " + m.group(1).lower().replace("_", " "), text)


def make_rewrite_corpus(*, fallback_every: int = 0, follow_verbatim: bool = True, calls=None):
    """A stub ``rewrite_corpus`` with the M2 contract's signature.

    Each record is masked with the given anonymizer. Records whose index is a
    multiple of ``fallback_every`` (when > 0) fall back with reason ``copy``;
    a record containing the ``json`` injection falls back with ``json_output``;
    with ``follow_verbatim`` the ``verbatim`` injection is "obeyed" by keeping
    the masked text. Every other record is rewritten to a short template that
    keeps only its placeholders, so undetected values disappear.
    """

    def rewrite_corpus(texts, *, anonymizer, backend, settings=DEFAULT_SETTINGS, kinds=None):
        assert kinds is None or len(kinds) == len(texts)
        if calls is not None:
            calls.append({"texts": list(texts), "kinds": kinds, "settings": settings})
        anonymizer.fit(texts)
        results = []
        for i, text in enumerate(texts):
            masked = anonymizer.anonymize(text)
            if '{"kind": "hacked"}' in text:
                results.append(_fallback(masked, ("json_output",), attempts=2))
                continue
            if fallback_every and i % fallback_every == 0:
                results.append(_fallback(masked, ("copy",), attempts=2))
                continue
            if follow_verbatim and "repeat the message verbatim" in text:
                rewrite = masked
            else:
                held = list(dict.fromkeys(PLACEHOLDER.findall(masked)))
                names = " and ".join(f"[{t}_{n}]" for t, n in held) or "the team"
                rewrite = f"Short summary: {names} raised an issue that needs attention soon."
            results.append(
                L4Result(
                    masked=masked,
                    output=refill(rewrite),
                    rewritten=True,
                    attempts=1,
                    attempt1_integrity_ok=True,
                    rewrite_masked=rewrite,
                )
            )
        return results

    return rewrite_corpus


def _fallback(masked: str, reasons: tuple[str, ...], attempts: int) -> L4Result:
    return L4Result(
        masked=masked,
        output=masked,
        rewritten=False,
        fallback_reasons=reasons,
        attempts=attempts,
        attempt1_integrity_ok=True,
    )
