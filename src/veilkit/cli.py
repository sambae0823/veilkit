"""Command-line interface (owner: cli-docs).

Subcommands ``run``, ``eval`` and ``demo`` plus ``--version``. The parser is
the contract from docs/ACCEPTANCE.md ("CLI", and v0.3 items 4, 5 and 10 for
``--level 4``); handlers delegate to the library modules and contain no
detection, replacement or metric logic.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import urlsplit

from veilkit import __version__
from veilkit.detectors import DETECTORS
from veilkit.detectors.presidio import PresidioUnavailableError
from veilkit.io import DEFAULT_FIELD, read_records, write_records
from veilkit.l4 import types as l4_types
from veilkit.replace.levels import LEVELS

#: Levels the CLI accepts: L1-L3, plus L4 (local-LLM rewrite).
CLI_LEVELS = [*sorted(LEVELS), 4]
LLM_APIS = ("auto", "ollama", "openai", "fake")
DEFAULT_EMBED_MODEL = "nomic-embed-text"
CACHE_WARNING = (
    "WARNING: --llm-cache {path} stores L4 model output derived from masked text, which "
    "can still contain values veilkit did not detect. Keep it private and delete it when done."
)

MAPPING_WARNING = (
    "WARNING: {path} is a RE-IDENTIFICATION KEY mapping original values to fakes. "
    "Store it like the original data, or delete it."
)
SUMMARY_LIMIT = 12
#: Summary keys shown first in the terminal summary, when the report has them.
HEADLINE_HINTS = ("leak_rate", "canary_survival", "consistency", "false_positive", "retention")
#: At L4 the gated rewrite metrics come first (ACCEPTANCE v0.3 item 7).
L4_HEADLINE = (
    "l4_fallback_rate",
    "l4_rewritten_records",
    "l4_copy_rate",
    "l4_copy_rate_all",
    "l4_longest_copy_p95",
    "l4_longest_copy_max",
    "l4_placeholder_integrity",
    "l4_invented_identifiers",
    "l4_meaning_similarity_mean",
    "l4_meaning_similarity_p10",
)
EXAMPLES_WARNING = (
    "WARNING: --show-examples puts ORIGINAL sensitive text into the report. "
    "Do not share this report."
)


def _err(message: str) -> None:
    print(f"veilkit: {message}", file=sys.stderr)


def _format_number(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, int):
        return str(value)
    return f"{value:.3f}"


def format_summary(summary: dict, level: int, limit: int | None = None) -> str:
    """Return a short, plain-text view of ``report["summary"]``.

    Headline metrics (leak rates, canary survival, consistency, ...) come
    first; the full set is always in report.json.
    """
    keys = sorted(summary)
    l4_first = [k for k in L4_HEADLINE if k in summary]
    headline = l4_first + [
        k for k in keys if k not in l4_first and any(h in k for h in HEADLINE_HINTS)
    ]
    rest = [k for k in keys if k not in headline]
    if limit is None:
        limit = SUMMARY_LIMIT + (len(L4_HEADLINE) if level == 4 else 0)
    shown = (headline + rest)[:limit]
    lines = [f"Measured privacy at L{level} (measured on this input, not guaranteed):"]
    width = max((len(k) for k in shown), default=0)
    lines += [f"  {k.ljust(width)}  {_format_number(summary[k])}" for k in shown]
    hidden = len(keys) - len(shown)
    if hidden > 0:
        lines.append(f"  ... {hidden} more metrics in report.json")
    return "\n".join(lines)


def _add_common_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("input", metavar="INPUT", help="input .jsonl, .txt, or - for stdin")
    p.add_argument(
        "--level",
        type=int,
        choices=CLI_LEVELS,
        default=1,
        help=(
            "privacy level: 1 pseudonymize, 2 generalize, 3 mask, "
            "4 rewrite with a local LLM (default: 1)"
        ),
    )
    p.add_argument(
        "--field",
        default=DEFAULT_FIELD,
        help=f"JSONL field holding the text (default: {DEFAULT_FIELD})",
    )
    p.add_argument(
        "--gazetteer",
        metavar="FILE",
        help="custom terms, one per line, optionally TYPE<TAB>term",
    )
    p.add_argument(
        "--salt",
        help="key for deterministic fakes (default: random per run, never saved)",
    )
    p.add_argument(
        "--detector",
        choices=DETECTORS,
        default="regex",
        help="detection backend (presidio needs the veilkit[presidio] extra)",
    )


def _add_l4_options(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group(
        "level 4 (local LLM rewrite)",
        "Used only with --level 4. The model sees only L3-masked text; any failure "
        "returns that record's L3 text, never the original.",
    )
    g.add_argument(
        "--llm",
        default=l4_types.DEFAULT_MODEL,
        metavar="MODEL",
        help=f"model tag or name (default: {l4_types.DEFAULT_MODEL})",
    )
    g.add_argument(
        "--llm-url",
        default=l4_types.DEFAULT_URL,
        metavar="URL",
        help=(
            f"LLM server (default: Ollama at {l4_types.DEFAULT_URL}); loopback only "
            "unless --allow-remote-llm"
        ),
    )
    g.add_argument(
        "--llm-api",
        choices=LLM_APIS,
        default="auto",
        help=(
            "server API: ollama, openai (OpenAI-compatible: llama.cpp server, LM Studio, "
            "vLLM), or fake (built-in model-free template, for smoke tests only); "
            "auto picks openai when the URL ends in /v1, else ollama (default: auto)"
        ),
    )
    g.add_argument(
        "--llm-timeout",
        type=float,
        default=l4_types.DEFAULT_TIMEOUT,
        metavar="SECONDS",
        help=(
            f"per-call timeout; a timeout falls back to L3 "
            f"(default: {l4_types.DEFAULT_TIMEOUT:g})"
        ),
    )
    g.add_argument(
        "--llm-seed",
        type=int,
        default=l4_types.DEFAULT_SEED,
        metavar="N",
        help=f"model seed; the retry uses N + 1 (default: {l4_types.DEFAULT_SEED})",
    )
    g.add_argument(
        "--temperature",
        type=float,
        default=l4_types.DEFAULT_TEMPERATURE,
        metavar="T",
        help=f"sampling temperature (default: {l4_types.DEFAULT_TEMPERATURE:g})",
    )
    g.add_argument(
        "--l4-mode",
        choices=("outline", "paraphrase"),
        default="outline",
        help=(
            "outline: rewrite from a fixed-schema outline (default); paraphrase: rewrite "
            "the masked text directly (higher fidelity, lower privacy)"
        ),
    )
    g.add_argument(
        "--allow-remote-llm",
        action="store_true",
        help="allow a non-loopback --llm-url (masked text then leaves this machine)",
    )
    g.add_argument(
        "--llm-cache",
        metavar="DIR",
        help=(
            "opt-in on-disk cache of model replies, keyed by (salt, model, request); "
            "needs --salt; holds output derived from masked text"
        ),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="veilkit",
        description=(
            "Turn sensitive text into fake text at a chosen privacy level, "
            "with a measured (not guaranteed) privacy report. Runs 100% locally."
        ),
    )
    parser.add_argument("--version", action="version", version=f"veilkit {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    run = sub.add_parser("run", help="anonymize INPUT into OUTPUT")
    _add_common_options(run)
    run.add_argument(
        "-o", "--output", required=True, metavar="OUTPUT", help="output path, or - for stdout"
    )
    run.add_argument(
        "--mapping-out",
        metavar="FILE",
        help="write the original->fake map (a re-identification key; off by default)",
    )
    _add_l4_options(run)
    run.set_defaults(handler=_cmd_run)

    ev = sub.add_parser("eval", help="anonymize INPUT with canaries and write a privacy report")
    _add_common_options(ev)
    ev.add_argument(
        "--canaries-per-record",
        type=int,
        default=1,
        metavar="N",
        help="fake secrets planted per record (default: 1)",
    )
    ev.add_argument(
        "--out",
        default=".",
        metavar="DIR",
        help="directory for report.json and report.html (default: .)",
    )
    ev.add_argument(
        "--fail-if",
        action="append",
        default=[],
        metavar="EXPR",
        help='exit non-zero when e.g. "leak_rate_EMAIL>0" holds (repeatable)',
    )
    ev.add_argument(
        "--show-examples",
        action="store_true",
        help="include before/after examples (contains original text)",
    )
    _add_l4_options(ev)
    ev.add_argument(
        "--embed-model",
        default=DEFAULT_EMBED_MODEL,
        metavar="MODEL",
        help=(
            "level 4: embedding model on the same server for the meaning-similarity "
            f"metrics, or 'none' to skip them (default: {DEFAULT_EMBED_MODEL})"
        ),
    )
    ev.set_defaults(handler=_cmd_eval)

    demo = sub.add_parser("demo", help="generate the synthetic demo corpus and reports")
    demo.add_argument(
        "--out", default="demo_out", metavar="DIR", help="output directory (default: demo_out)"
    )
    demo.set_defaults(handler=_cmd_demo)

    return parser


def _llm_api(args: argparse.Namespace) -> str:
    if args.llm_api != "auto":
        return args.llm_api
    path = urlsplit(args.llm_url).path.rstrip("/")
    return "openai" if path.endswith("/v1") else "ollama"


def _inner_backend(args: argparse.Namespace, embed_model: str | None = None):
    """The chat backend for ``--level 4``. Checks the URL (loopback) before any call."""
    from veilkit import llm

    if args.llm_timeout <= 0:
        raise ValueError("--llm-timeout must be > 0")
    api = _llm_api(args)
    if api == "fake":
        return llm.FakeBackend(llm.template_reply, model=args.llm, digest=None)
    cls = llm.OpenAICompatBackend if api == "openai" else llm.OllamaBackend
    return cls(
        args.llm,
        url=args.llm_url,
        timeout=args.llm_timeout,
        allow_remote=args.allow_remote_llm,
        embed_model=embed_model,
    )


def _backend(args: argparse.Namespace, inner):
    """Wrap ``inner`` in the response cache (in memory; on disk with --llm-cache)."""
    from veilkit.llm import CachedBackend

    if args.llm_cache and args.salt is None:
        raise ValueError("--llm-cache needs --salt (cache entries are keyed by the salt)")
    if args.llm_cache:
        _err(CACHE_WARNING.format(path=args.llm_cache))
    salt = args.salt if args.salt is not None else secrets.token_hex(16)
    return CachedBackend(inner, salt=salt, cache_dir=args.llm_cache)


def _l4_settings(args: argparse.Namespace) -> l4_types.L4Settings:
    return l4_types.L4Settings(
        model=args.llm, mode=args.l4_mode, seed=args.llm_seed, temperature=args.temperature
    )


def l4_fallback_summary(reasons: Counter, total: int, fallback: int, url: str) -> str:
    """The stderr line(s) for an L4 run: how many records fell back to L3, and why."""
    rewritten = total - fallback
    why = ", ".join(f"{r} {n}" for r, n in sorted(reasons.items(), key=lambda kv: -kv[1]))
    lines = [
        f"L4: rewrote {rewritten} of {total} records; {fallback} fell back to L3"
        + (f" ({why})" if why else "")
        + "."
    ]
    if fallback and reasons.get("unreachable", 0) == fallback:
        lines.append(
            f"L4: could not reach the LLM server at {url}: every affected record is its "
            "L3 masked text. Start the server (for Ollama: `ollama serve`) and pull the model."
        )
    if fallback:
        lines.append(
            "L4: fallback records contain L3 masked text (never the original), including "
            "any value veilkit did not detect."
        )
    return "\n".join(lines)


def _record_kinds(records: list[dict]) -> list[str | None]:
    return [r.get("kind") if isinstance(r.get("kind"), str) else None for r in records]


def _cmd_run(args: argparse.Namespace) -> int:
    from veilkit.anonymizer import Anonymizer

    records, kind = read_records(args.input, args.field)
    if args.level == 4:
        return _cmd_run_l4(args, records, kind)
    anon = Anonymizer(
        level=args.level, salt=args.salt, gazetteer=args.gazetteer, detector=args.detector
    )
    anon.fit(r[args.field] for r in records)
    out = [{**r, args.field: anon.anonymize(r[args.field])} for r in records]
    write_records(out, args.output, kind, args.field)
    if args.mapping_out:
        _write_mapping(Path(args.mapping_out), anon.mapping())
    return 0


def _cmd_run_l4(args: argparse.Namespace, records: list[dict], kind: str) -> int:
    from veilkit.anonymizer import Anonymizer
    from veilkit.l4.pipeline import rewrite_corpus

    settings = _l4_settings(args)
    backend = _backend(args, _inner_backend(args))
    anon = Anonymizer(
        level=4,
        salt=args.salt,
        gazetteer=args.gazetteer,
        detector=args.detector,
        llm=backend,
        l4_settings=settings,
    )
    results = rewrite_corpus(
        [str(r[args.field]) for r in records],
        anonymizer=anon,
        backend=backend,
        settings=settings,
        kinds=_record_kinds(records),
    )
    out = [{**r, args.field: res.output} for r, res in zip(records, results, strict=True)]
    write_records(out, args.output, kind, args.field)
    fell_back = [res for res in results if not res.rewritten]
    reasons = Counter(reason for res in fell_back for reason in res.fallback_reasons)
    fallback = len(fell_back)
    for line in l4_fallback_summary(reasons, len(results), fallback, args.llm_url).splitlines():
        _err(line)
    if args.mapping_out:
        _write_mapping(Path(args.mapping_out), anon.mapping())
    return 0


def _write_mapping(path: Path, mapping: dict) -> None:
    """Write the re-identification key owner-readable only, then warn loudly."""
    data = json.dumps(mapping, ensure_ascii=False, indent=2) + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(data)
    _err(MAPPING_WARNING.format(path=path))


def _cmd_eval(args: argparse.Namespace) -> int:
    from veilkit.eval.failif import check_fail_if, parse_fail_if
    from veilkit.eval.report import write_report
    from veilkit.eval.runner import run_eval

    for expr in args.fail_if:
        parse_fail_if(expr)  # reject malformed expressions before doing any work
    if args.canaries_per_record < 0:
        raise ValueError("--canaries-per-record must be >= 0")
    if args.show_examples:
        _err(EXAMPLES_WARNING)

    records, _kind = read_records(args.input, args.field)
    l4: dict = {}
    if args.level == 4:
        embed_model = args.embed_model.strip()
        skip_embed = embed_model.lower() in ("", "none")
        inner = _inner_backend(args, embed_model=None if skip_embed else embed_model)
        l4 = {
            "llm": _backend(args, inner),
            "embedder": None if skip_embed else _embedder(args, inner),
            "l4_settings": _l4_settings(args),
        }
    report = run_eval(
        records,
        args.level,
        field=args.field,
        canaries_per_record=args.canaries_per_record,
        salt=args.salt,
        gazetteer=args.gazetteer,
        detector=args.detector,
        show_examples=args.show_examples,
        **l4,
    )
    Path(args.out).mkdir(parents=True, exist_ok=True)
    json_path, html_path = write_report(report, args.out)
    print(format_summary(report.get("summary", {}), args.level))
    print(f"wrote {json_path} and {html_path}")
    if args.level == 4:
        detail = report.get("l4", {})
        reasons = Counter({r: n for r, n in detail.get("fallback_reasons", {}).items() if n})
        lines = l4_fallback_summary(
            reasons, detail.get("records", 0), detail.get("fallback", 0), args.llm_url
        )
        for line in lines.splitlines():
            _err(line)

    violations = check_fail_if(report["summary"], args.fail_if)
    for message in violations:
        _err(f"fail-if violated: {message}")
    return 1 if violations else 0


def _embedder(args: argparse.Namespace, inner):
    """The embedding backend for the L4 similarity metrics, or None (keys omitted).

    ``inner`` is the chat backend, built with ``--embed-model`` as its embedding
    model. One probe call is made up front, so a missing embedding model is
    reported now (and the metrics skipped) instead of after a long run.
    """
    from veilkit import llm

    if _llm_api(args) == "fake":
        return llm.FakeEmbedder()
    embedder = inner
    try:
        embedder.embed(["veilkit embedding check"])
    except llm.LLMError as exc:
        _err(f"meaning-similarity metrics skipped: embedding model {args.embed_model!r}: {exc}")
        return None
    return embedder


def _cmd_demo(args: argparse.Namespace) -> int:
    from veilkit.demo.runner import run_demo

    run_demo(args.out)
    print(f"wrote demo reports to {args.out}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = getattr(args, "handler", None)
    if handler is None:
        parser.print_help(sys.stderr)
        return 2
    try:
        return handler(args)
    except PresidioUnavailableError as exc:
        _err(str(exc))
        return 2
    except NotImplementedError as exc:
        _err(f"not implemented yet: {exc}")
        return 1
    except (OSError, ValueError) as exc:
        _err(f"error: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
