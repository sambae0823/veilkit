"""Shared L4 settings and per-record result (v0.3)."""

from __future__ import annotations

from dataclasses import dataclass

FALLBACK_REASONS = (
    "unreachable",
    "timeout",
    "invalid_outline",
    "integrity",
    "copy",
    "shape",
    "refusal",
    "json_output",
)
DEFAULT_MODEL = "qwen3:8b"
DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_TIMEOUT = 60.0
DEFAULT_SEED = 7
DEFAULT_TEMPERATURE = 0.2
DEFAULT_COPY_N = 6


@dataclass(frozen=True)
class L4Settings:
    model: str = DEFAULT_MODEL
    mode: str = "outline"
    seed: int = DEFAULT_SEED
    temperature: float = DEFAULT_TEMPERATURE
    think: bool = False
    copy_n: int = DEFAULT_COPY_N


@dataclass(frozen=True)
class L4Result:
    masked: str
    output: str
    rewritten: bool
    fallback_reasons: tuple[str, ...] = ()
    attempts: int = 0
    attempt1_integrity_ok: bool | None = None
    repaired: bool = False
    rewrite_masked: str | None = None
    rescan_replacements: int = 0
