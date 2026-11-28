"""OpenAI-compatible local server backend (llama.cpp server, LM Studio, vLLM).

Standard-library ``urllib`` only. ``url`` is the server base, with or without a
trailing ``/v1`` (``http://127.0.0.1:8080`` and ``http://127.0.0.1:8080/v1`` are
the same server).
"""

from __future__ import annotations

from typing import Any

from veilkit.llm import _http
from veilkit.llm.base import ChatRequest, LLMUnreachable
from veilkit.llm.loopback import check_llm_url
from veilkit.llm.ollama import DEFAULT_TIMEOUT


class OpenAICompatBackend:
    """Chat (and embeddings) through ``/v1/chat/completions`` and ``/v1/embeddings``.

    A request schema is sent as ``response_format`` ``json_schema``; servers may
    not enforce it, so callers re-validate JSON in code. ``think`` has no standard
    OpenAI field and is not sent. The server reports no model digest, so
    :meth:`digest` returns None. ``api_key`` is optional (some local servers want a
    bearer token).
    """

    def __init__(
        self,
        model: str,
        url: str,
        timeout: float = DEFAULT_TIMEOUT,
        allow_remote: bool = False,
        api_key: str | None = None,
        embed_model: str | None = None,
    ) -> None:
        check_llm_url(url, allow_remote)
        base = url.rstrip("/")
        if base.endswith("/v1"):
            base = base[: -len("/v1")]
        self.model = model
        self.url = base
        self.timeout = timeout
        self.embed_model = embed_model or model
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    def chat(self, request: ChatRequest) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [dict(m) for m in request.messages],
            "stream": False,
            "seed": request.seed,
            "temperature": request.temperature,
        }
        if request.schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "veilkit", "schema": request.schema, "strict": True},
            }
        url = _http.join(self.url, "/v1/chat/completions")
        resp = _http.request_json(url, payload, self.timeout, self._headers)
        choices = resp.get("choices")
        first = choices[0] if isinstance(choices, list) and choices else None
        message = first.get("message") if isinstance(first, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise LLMUnreachable(f"reply from {url} has no choices[0].message.content")
        return content

    def digest(self) -> str | None:
        return None

    def embed(self, texts: list[str]) -> list[list[float]]:
        url = _http.join(self.url, "/v1/embeddings")
        resp = _http.request_json(
            url, {"model": self.embed_model, "input": list(texts)}, self.timeout, self._headers
        )
        data = resp.get("data")
        if not isinstance(data, list) or not all(
            isinstance(d, dict) and isinstance(d.get("index", 0), int) for d in data
        ):
            raise LLMUnreachable(f"reply from {url} has no embeddings data list")
        ordered = sorted(data, key=lambda d: d.get("index", 0))
        vectors = [d.get("embedding") for d in ordered]
        return _http.as_vectors(vectors, len(texts), f"reply from {url}")
