"""Deterministic, model-free, network-free backends for tests and ``make verify``."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable, Sequence

from veilkit.llm.base import ChatRequest, LLMError

#: One scripted step: a reply, or an LLMError (instance or class) to raise on cue.
Step = str | LLMError | type[LLMError]


class FakeBackend:
    """A scriptable stand-in for an LLM.

    ``script`` is either a sequence of steps consumed one per :meth:`chat` call
    (a ``str`` is returned; an :class:`LLMError` instance or subclass, such as
    ``LLMTimeout`` or ``LLMUnreachable``, is raised) or a callable
    ``(ChatRequest) -> str`` that may itself raise. With no script it echoes the
    last message's content. Running past the end of a sequence raises
    ``RuntimeError`` (a test bug, deliberately not an ``LLMError``).

    Every request received is appended to :attr:`requests`, including ones that
    raise.
    """

    def __init__(
        self,
        script: Sequence[Step] | Callable[[ChatRequest], str] | None = None,
        *,
        model: str = "fake",
        digest: str | None = "fake-digest",
    ) -> None:
        self.model = model
        self._digest = digest
        self._fn: Callable[[ChatRequest], str] | None = None
        self._steps: list[Step] = []
        if script is None:
            self._fn = _echo
        elif callable(script):
            self._fn = script
        else:
            self._steps = list(script)
        self._pos = 0
        self.requests: list[ChatRequest] = []

    @property
    def calls(self) -> int:
        return len(self.requests)

    def chat(self, request: ChatRequest) -> str:
        self.requests.append(request)
        if self._fn is not None:
            return self._fn(request)
        if self._pos >= len(self._steps):
            raise RuntimeError(
                f"FakeBackend script exhausted after {len(self._steps)} response(s)"
            )
        step = self._steps[self._pos]
        self._pos += 1
        if isinstance(step, str):
            return step
        if isinstance(step, LLMError) or (isinstance(step, type) and issubclass(step, LLMError)):
            raise step
        raise TypeError(f"FakeBackend step must be str or LLMError, got {type(step).__name__}")

    def digest(self) -> str | None:
        return self._digest


def _echo(request: ChatRequest) -> str:
    return request.messages[-1].get("content", "") if request.messages else ""


_WORD = re.compile(r"\w+")


class FakeEmbedder:
    """Deterministic bag-of-words embeddings (hashed into ``dim`` buckets, L2-normalised).

    Texts that share words get a higher cosine similarity, identical texts get 1.0,
    and an empty text gets the zero vector. Calls are recorded in :attr:`calls`.
    """

    def __init__(self, dim: int = 64) -> None:
        if dim < 1:
            raise ValueError("dim must be at least 1")
        self.dim = dim
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self._vector(t) for t in texts]

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for word in _WORD.findall(text.lower()):
            h = hashlib.sha256(word.encode("utf-8")).digest()
            vec[int.from_bytes(h[:4], "big") % self.dim] += 1.0
        norm = math.sqrt(sum(x * x for x in vec))
        return [x / norm for x in vec] if norm else vec


_PLACEHOLDER = re.compile(r"\[[A-Z][A-Z_]*_\d+\]")
_WORDS = re.compile(r"about (\d+) words")
_NEEDED_CUE = "Placeholders that must each appear"
_PAD = " Nothing else changed."


def template_reply(request: ChatRequest) -> str:
    """A deterministic, model-free stand-in that "answers" veilkit's L4 prompts.

    It reads only the required-placeholder line and the target word count from the
    last message. A schema request (the outline call) gets a valid outline whose
    facts name each placeholder; any other request (rewrite or paraphrase) gets a
    short templated message that uses each placeholder once and is padded to about
    the target length. It never copies the input's wording and never invents an
    identifier, so it passes the L4 guards. It is a smoke-test backend for
    ``make verify`` and ``--llm-api fake``, not a rewrite: its output says nothing
    about what a real model would write.
    """
    content = request.messages[-1].get("content", "") if request.messages else ""
    _, _, after = content.partition(_NEEDED_CUE)
    needed_line = after.split("\n", 1)[0]
    needed = list(dict.fromkeys(_PLACEHOLDER.findall(needed_line)))
    facts = [f"{p} is involved" for p in needed]
    if request.schema is not None:
        outline = {"intent": "inform", "facts": facts or ["a short note"], "tone": "plain"}
        return json.dumps({**outline, "length": "short"})
    match = _WORDS.search(content)
    words = int(match.group(1)) if match else 8
    body = "; ".join(facts) if facts else "A short note"
    pad = _PAD * max(0, (words - 1 - 3 * len(facts)) // 3)
    return f"Update: {body}.{pad}"
