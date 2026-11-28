"""Ollama backend (the L4 default). Talks to ``/api/chat`` with standard-library ``urllib``."""

from __future__ import annotations

from typing import Any

from veilkit.llm import _http
from veilkit.llm.base import ChatRequest, LLMError, LLMUnreachable
from veilkit.llm.loopback import check_llm_url

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_TIMEOUT = 60.0


class OllamaBackend:
    """Chat (and embeddings) through a local Ollama server.

    Each :meth:`chat` is one non-streaming ``/api/chat`` call carrying the request's
    seed and temperature in ``options``, ``think`` at the top level (so hybrid
    thinking models such as qwen3 answer directly), and the request's JSON schema
    as ``format`` when one is given. ``timeout`` is the socket timeout per call.

    The URL is checked by :func:`~veilkit.llm.loopback.check_llm_url` at
    construction; nothing is sent until a method is called.
    """

    def __init__(
        self,
        model: str,
        url: str = DEFAULT_URL,
        timeout: float = DEFAULT_TIMEOUT,
        allow_remote: bool = False,
        embed_model: str | None = None,
    ) -> None:
        check_llm_url(url, allow_remote)
        self.model = model
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.embed_model = embed_model or model
        self._digest: str | None = None

    def chat(self, request: ChatRequest) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [dict(m) for m in request.messages],
            "stream": False,
            "think": request.think,
            "options": {"seed": request.seed, "temperature": request.temperature},
        }
        if request.schema is not None:
            payload["format"] = request.schema
        url = _http.join(self.url, "/api/chat")
        resp = _http.request_json(url, payload, self.timeout)
        if resp.get("error"):
            raise LLMUnreachable(f"Ollama error from {url}: {resp['error']}")
        message = resp.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise LLMUnreachable(f"Ollama reply from {url} has no message content")
        return content

    def digest(self) -> str | None:
        """The model digest from ``/api/tags``, or None if the server or model is unknown.

        Never raises; a successful lookup is remembered.
        """
        if self._digest is None:
            try:
                resp = _http.request_json(_http.join(self.url, "/api/tags"), None, self.timeout)
            except LLMError:
                return None
            names = {self.model, self.model + ":latest"}
            for entry in resp.get("models") or []:
                if isinstance(entry, dict) and (
                    entry.get("name") in names or entry.get("model") in names
                ):
                    digest = entry.get("digest")
                    if isinstance(digest, str) and digest:
                        self._digest = digest
                    break
        return self._digest

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embeddings from ``/api/embed`` with ``embed_model`` (default: ``model``)."""
        url = _http.join(self.url, "/api/embed")
        payload = {"model": self.embed_model, "input": list(texts)}
        resp = _http.request_json(url, payload, self.timeout)
        return _http.as_vectors(resp.get("embeddings"), len(texts), f"Ollama reply from {url}")
