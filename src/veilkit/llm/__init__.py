"""LLM backends for L4 (v0.3): Ollama, OpenAI-compatible, fake, cache, loopback guard.

Importing this package sends nothing anywhere; network traffic happens only when a
backend method is called, and only to a loopback host unless remote use is allowed.
"""

from veilkit.llm.base import (
    ChatRequest,
    EmbeddingBackend,
    LLMBackend,
    LLMError,
    LLMTimeout,
    LLMUnreachable,
    RemoteLLMRefused,
)
from veilkit.llm.cache import CachedBackend, request_hash
from veilkit.llm.fake import FakeBackend, FakeEmbedder, template_reply
from veilkit.llm.loopback import LOOPBACK_HOSTS, check_llm_url
from veilkit.llm.ollama import DEFAULT_TIMEOUT, DEFAULT_URL, OllamaBackend
from veilkit.llm.openai_compat import OpenAICompatBackend

__all__ = [
    "DEFAULT_TIMEOUT",
    "DEFAULT_URL",
    "LOOPBACK_HOSTS",
    "CachedBackend",
    "ChatRequest",
    "EmbeddingBackend",
    "FakeBackend",
    "FakeEmbedder",
    "LLMBackend",
    "LLMError",
    "LLMTimeout",
    "LLMUnreachable",
    "OllamaBackend",
    "OpenAICompatBackend",
    "RemoteLLMRefused",
    "check_llm_url",
    "request_hash",
    "template_reply",
]
