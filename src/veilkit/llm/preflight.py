"""Check that a local Ollama server has the models an L4 run needs (``make verify-llm``).

Usage::

    python -m veilkit.llm.preflight [--url URL] [--model qwen3:8b]
                                    [--embed-model nomic-embed-text] [--digest 500a1f067a9f]

Asks ``/api/tags`` once (loopback only, standard library only) and exits 0 when
every model is present, or 1 with a clear message saying what to start or pull.
A digest that differs from ``--digest`` is a warning, not a failure: the
``verify-llm`` gates were calibrated on that digest.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from veilkit.l4.types import DEFAULT_MODEL, DEFAULT_URL
from veilkit.llm import _http
from veilkit.llm.base import LLMError
from veilkit.llm.loopback import check_llm_url

#: The digest of ``qwen3:8b`` the v0.3 gates were measured on (ACCEPTANCE v0.3 item 6).
RECOMMENDED_DIGEST = "500a1f067a9f"


def _models(url: str, timeout: float) -> dict[str, str]:
    """``{name: digest}`` from ``/api/tags``; ``name:latest`` is also listed as ``name``."""
    resp = _http.request_json(_http.join(url, "/api/tags"), None, timeout)
    found: dict[str, str] = {}
    for entry in resp.get("models") or []:
        if not isinstance(entry, dict):
            continue
        digest = str(entry.get("digest") or "")
        for key in ("name", "model"):
            name = entry.get(key)
            if isinstance(name, str) and name:
                found[name] = digest
                if name.endswith(":latest"):
                    found[name[: -len(":latest")]] = digest
    return found


def check(
    url: str, models: Sequence[str], digest: str | None = None, timeout: float = 10.0
) -> list[str]:
    """Return the problems found (empty when ready). Prints a digest warning to stderr."""
    check_llm_url(url, allow_remote=False)
    try:
        found = _models(url.rstrip("/"), timeout)
    except LLMError as exc:
        return [
            f"no Ollama server answered at {url} ({exc}). Install Ollama and start it "
            "(`ollama serve`); veilkit only uses a server on 127.0.0.1, ::1 or localhost."
        ]
    problems = [
        f"model {m!r} is not installed on the Ollama server at {url}: run `ollama pull {m}`"
        for m in models
        if m not in found
    ]
    if digest and models and models[0] in found and not found[models[0]].startswith(digest):
        print(
            f"veilkit preflight: WARNING: {models[0]} has digest {found[models[0]][:12]}, "
            f"not {digest}; the verify-llm gates were calibrated on {digest}.",
            file=sys.stderr,
        )
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m veilkit.llm.preflight", description=__doc__)
    p.add_argument("--url", default=DEFAULT_URL)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--embed-model", default="nomic-embed-text")
    p.add_argument("--digest", default=None, help="expected digest prefix of --model")
    args = p.parse_args(argv)
    models = [args.model] + ([args.embed_model] if args.embed_model else [])
    try:
        problems = check(args.url, models, args.digest)
    except ValueError as exc:
        problems = [str(exc)]
    for problem in problems:
        print(f"veilkit preflight: {problem}", file=sys.stderr)
    if problems:
        return 1
    print(f"veilkit preflight: {', '.join(models)} ready at {args.url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
