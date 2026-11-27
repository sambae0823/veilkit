"""Command-line interface (owner: cli-docs).

Subcommands ``run``, ``eval`` and ``demo`` plus ``--version``. The parser is
the contract from docs/ACCEPTANCE.md ("CLI"); handlers delegate to the
library modules and contain no detection, replacement or metric logic.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from priveil import __version__
from priveil.detectors import DETECTORS
from priveil.detectors.presidio import PresidioUnavailableError
from priveil.io import DEFAULT_FIELD, read_records, write_records
from priveil.replace.levels import LEVELS

MAPPING_WARNING = (
    "WARNING: {path} is a RE-IDENTIFICATION KEY mapping original values to fakes. "
    "Store it like the original data, or delete it."
)
SUMMARY_LIMIT = 12
#: Summary keys shown first in the terminal summary, when the report has them.
HEADLINE_HINTS = ("leak_rate", "canary_survival", "consistency", "false_positive", "retention")
EXAMPLES_WARNING = (
    "WARNING: --show-examples puts ORIGINAL sensitive text into the report. "
    "Do not share this report."
)


def _err(message: str) -> None:
    print(f"priveil: {message}", file=sys.stderr)


def _format_number(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, int):
        return str(value)
    return f"{value:.3f}"


def format_summary(summary: dict, level: int, limit: int = SUMMARY_LIMIT) -> str:
    """Return a short, plain-text view of ``report["summary"]``.

    Headline metrics (leak rates, canary survival, consistency, ...) come
    first; the full set is always in report.json.
    """
    keys = sorted(summary)
    headline = [k for k in keys if any(h in k for h in HEADLINE_HINTS)]
    rest = [k for k in keys if k not in headline]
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
        choices=sorted(LEVELS),
        default=1,
        help="privacy level: 1 pseudonymize, 2 generalize, 3 mask (default: 1)",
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
        help="detection backend (presidio needs the priveil[presidio] extra)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="priveil",
        description=(
            "Turn sensitive text into fake text at a chosen privacy level, "
            "with a measured (not guaranteed) privacy report. Runs 100% locally."
        ),
    )
    parser.add_argument("--version", action="version", version=f"priveil {__version__}")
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
    ev.set_defaults(handler=_cmd_eval)

    demo = sub.add_parser("demo", help="generate the synthetic demo corpus and reports")
    demo.add_argument(
        "--out", default="demo_out", metavar="DIR", help="output directory (default: demo_out)"
    )
    demo.set_defaults(handler=_cmd_demo)

    return parser


def _cmd_run(args: argparse.Namespace) -> int:
    from priveil.anonymizer import Anonymizer

    records, kind = read_records(args.input, args.field)
    anon = Anonymizer(
        level=args.level, salt=args.salt, gazetteer=args.gazetteer, detector=args.detector
    )
    anon.fit(r[args.field] for r in records)
    out = [{**r, args.field: anon.anonymize(r[args.field])} for r in records]
    write_records(out, args.output, kind, args.field)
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
    from priveil.eval.failif import check_fail_if, parse_fail_if
    from priveil.eval.report import write_report
    from priveil.eval.runner import run_eval

    for expr in args.fail_if:
        parse_fail_if(expr)  # reject malformed expressions before doing any work
    if args.canaries_per_record < 0:
        raise ValueError("--canaries-per-record must be >= 0")
    if args.show_examples:
        _err(EXAMPLES_WARNING)

    records, _kind = read_records(args.input, args.field)
    report = run_eval(
        records,
        args.level,
        field=args.field,
        canaries_per_record=args.canaries_per_record,
        salt=args.salt,
        gazetteer=args.gazetteer,
        detector=args.detector,
        show_examples=args.show_examples,
    )
    Path(args.out).mkdir(parents=True, exist_ok=True)
    json_path, html_path = write_report(report, args.out)
    print(format_summary(report.get("summary", {}), args.level))
    print(f"wrote {json_path} and {html_path}")

    violations = check_fail_if(report["summary"], args.fail_if)
    for message in violations:
        _err(f"fail-if violated: {message}")
    return 1 if violations else 0


def _cmd_demo(args: argparse.Namespace) -> int:
    from priveil.demo.runner import run_demo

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
