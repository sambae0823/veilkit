"""Reading and writing records.

A *record* is a ``dict`` holding the document text under a configurable field
(default ``"text"``) plus any other keys the input carried (for example gold
``entities`` labels), which are preserved untouched.

Supported inputs:

* ``*.jsonl`` - one JSON object per non-empty line.
* ``*.txt`` (or any other suffix) - the whole file is one document.
* ``-`` - stdin. Treated as JSONL when every non-empty line parses as a JSON
  object, otherwise as one text document.

Output mirrors the input kind: JSONL in, JSONL out; text in, text out. An
output path of ``-`` writes to stdout.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Literal, TextIO

InputKind = Literal["jsonl", "txt"]

STDIO = "-"
DEFAULT_FIELD = "text"


def _parse_object_line(line: str) -> dict | None:
    try:
        value = json.loads(line)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _looks_like_jsonl(content: str) -> bool:
    lines = [line for line in content.splitlines() if line.strip()]
    return bool(lines) and all(_parse_object_line(line) is not None for line in lines)


def parse_jsonl(content: str, field: str = DEFAULT_FIELD, *, origin: str = "<input>") -> list[dict]:
    """Parse JSONL ``content`` into records, validating that ``field`` is a string."""
    records: list[dict] = []
    for lineno, line in enumerate(content.splitlines(), start=1):
        if not line.strip():
            continue
        record = _parse_object_line(line)
        if record is None:
            raise ValueError(f"{origin}:{lineno}: expected a JSON object per line")
        if field not in record:
            raise ValueError(f"{origin}:{lineno}: record has no {field!r} field")
        if not isinstance(record[field], str):
            raise ValueError(f"{origin}:{lineno}: field {field!r} must be a string")
        records.append(record)
    return records


def read_records(
    path: str | Path,
    field: str = DEFAULT_FIELD,
    *,
    stdin: TextIO | None = None,
) -> tuple[list[dict], InputKind]:
    """Read records from ``path`` and report the input kind.

    ``stdin`` overrides :data:`sys.stdin` when ``path`` is ``"-"`` (for tests).
    """
    if str(path) == STDIO:
        content = (stdin if stdin is not None else sys.stdin).read()
        if _looks_like_jsonl(content):
            return parse_jsonl(content, field, origin="<stdin>"), "jsonl"
        return [{field: content}], "txt"

    p = Path(path)
    content = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".jsonl":
        return parse_jsonl(content, field, origin=str(p)), "jsonl"
    return [{field: content}], "txt"


def format_records(records: Iterable[dict], kind: InputKind, field: str = DEFAULT_FIELD) -> str:
    """Serialize ``records`` in the given kind.

    JSONL emits one compact UTF-8 object per line, each newline-terminated.
    Text emits the ``field`` values joined by a single newline, unchanged.
    """
    if kind == "jsonl":
        return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    if kind == "txt":
        return "\n".join(r[field] for r in records)
    raise ValueError(f"unknown output kind: {kind!r}")


def write_records(
    records: Iterable[dict],
    path: str | Path,
    kind: InputKind,
    field: str = DEFAULT_FIELD,
    *,
    stdout: TextIO | None = None,
) -> None:
    """Write ``records`` to ``path`` (or stdout for ``"-"``) in ``kind`` format.

    ``stdout`` overrides :data:`sys.stdout` when ``path`` is ``"-"`` (for tests).
    """
    data = format_records(records, kind, field)
    if str(path) == STDIO:
        out = stdout if stdout is not None else sys.stdout
        out.write(data)
        out.flush()
        return
    p = Path(path)
    if p.parent != Path():
        p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data, encoding="utf-8", newline="")
