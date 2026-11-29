"""LLM backend contract for L4 (v0.3). Standard library only."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


class LLMError(Exception):
    """Base class for backend failures. `reason` is the l4_fallback reason."""

    reason = "unreachable"


class LLMUnreachable(LLMError):
    reason = "unreachable"


class LLMTimeout(LLMError):
    reason = "timeout"


class RemoteLLMRefused(ValueError):
    """A non-loopback LLM URL was given without allow_remote=True."""


@dataclass(frozen=True)
class ChatRequest:
    messages: tuple[dict[str, str], ...]
    schema: dict[str, Any] | None = None
    seed: int = 7
    temperature: float = 0.2
    think: bool = False


@runtime_checkable
class LLMBackend(Protocol):
    model: str

    def chat(self, request: ChatRequest) -> str: ...

    def digest(self) -> str | None: ...


@runtime_checkable
class EmbeddingBackend(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...
