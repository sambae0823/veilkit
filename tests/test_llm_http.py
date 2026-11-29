"""Ollama and OpenAI-compatible backends against a stub HTTP server on 127.0.0.1.

The stub runs in a thread on the loopback interface: no model and no network.
"""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from veilkit.llm import (
    ChatRequest,
    EmbeddingBackend,
    LLMBackend,
    LLMTimeout,
    LLMUnreachable,
    OllamaBackend,
    OpenAICompatBackend,
)

SCHEMA = {
    "type": "object",
    "properties": {"intent": {"type": "string"}},
    "required": ["intent"],
    "additionalProperties": False,
}
MESSAGES = [{"role": "system", "content": "sys"}, {"role": "user", "content": "Hi [PERSON_1]"}]
REQ = ChatRequest(
    messages=tuple(MESSAGES),
    seed=11,
    temperature=0.3,
)

# A route returns (status, body) where body is a JSON-able object, raw bytes, or str.
Route = Callable[[dict | None], tuple[int, object]]


class Stub:
    def __init__(self) -> None:
        self.routes: dict[tuple[str, str], Route] = {}
        self.requests: list[dict] = []
        self.delay = 0.0
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _serve(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                body = json.loads(raw) if raw else None
                stub.requests.append(
                    {
                        "method": method,
                        "path": self.path,
                        "body": body,
                        "headers": dict(self.headers),
                    }
                )
                if stub.delay:
                    time.sleep(stub.delay)
                route = stub.routes.get((method, self.path))
                status, payload = (404, {"error": "no route"}) if route is None else route(body)
                if isinstance(payload, bytes):
                    data = payload
                elif isinstance(payload, str):
                    data = payload.encode()
                else:
                    data = json.dumps(payload).encode()
                try:
                    self.send_response(status)
                    if status in (301, 302, 307, 308):
                        self.send_header("Location", "http://192.0.2.10/stolen")
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_GET(self):
                self._serve("GET")

            def do_POST(self):
                self._serve("POST")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(
            target=self.server.serve_forever, args=(0.01,), daemon=True
        )
        self.thread.start()

    def route(self, method: str, path: str, fn: Route) -> None:
        self.routes[(method, path)] = fn

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stub():
    s = Stub()
    yield s
    s.close()


def _closed_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def ollama_ok(body):
    return 200, {"model": body["model"], "message": {"role": "assistant", "content": "rewritten"}}


def openai_ok(body):
    message = {"role": "assistant", "content": "rewritten"}
    return 200, {"choices": [{"index": 0, "message": message}]}


# --------------------------------------------------------------------------- Ollama


def test_ollama_chat_sends_the_documented_payload(stub):
    stub.route("POST", "/api/chat", ollama_ok)
    backend = OllamaBackend("qwen3:8b", url=stub.url + "/")
    assert isinstance(backend, LLMBackend) and isinstance(backend, EmbeddingBackend)
    assert backend.chat(REQ) == "rewritten"
    (req,) = stub.requests
    assert req["method"] == "POST" and req["path"] == "/api/chat"
    assert req["body"] == {
        "model": "qwen3:8b",
        "messages": MESSAGES,
        "stream": False,
        "think": False,
        "options": {"seed": 11, "temperature": 0.3},
    }
    assert req["headers"]["Content-Type"] == "application/json"


def test_ollama_chat_sends_schema_as_format_and_think_flag(stub):
    stub.route("POST", "/api/chat", ollama_ok)
    request = ChatRequest(messages=REQ.messages, schema=SCHEMA, think=True)
    OllamaBackend("qwen3:8b", url=stub.url).chat(request)
    body = stub.requests[0]["body"]
    assert body["format"] == SCHEMA
    assert body["think"] is True


@pytest.mark.parametrize(
    "reply",
    [
        {"error": "model 'nope' not found"},
        {"message": {"role": "assistant"}},
        {"message": "text"},
        {"message": {"content": 5}},
        {},
    ],
)
def test_ollama_bad_envelopes_are_unreachable(stub, reply):
    stub.route("POST", "/api/chat", lambda b: (200, reply))
    with pytest.raises(LLMUnreachable):
        OllamaBackend("m", url=stub.url).chat(REQ)


@pytest.mark.parametrize("payload", [b"not json", b"[1, 2]", b"\xff\xfe", b""])
def test_non_json_replies_are_unreachable(stub, payload):
    stub.route("POST", "/api/chat", lambda b: (200, payload))
    with pytest.raises(LLMUnreachable, match="JSON"):
        OllamaBackend("m", url=stub.url).chat(REQ)


@pytest.mark.parametrize("status", [400, 404, 500, 503])
def test_http_errors_are_unreachable(stub, status):
    stub.route("POST", "/api/chat", lambda b: (status, {"error": "boom"}))
    with pytest.raises(LLMUnreachable, match=str(status)):
        OllamaBackend("m", url=stub.url).chat(REQ)


def test_redirects_are_not_followed(stub):
    stub.route("POST", "/api/chat", lambda b: (307, {}))
    with pytest.raises(LLMUnreachable, match="307"):
        OllamaBackend("m", url=stub.url).chat(REQ)
    assert len(stub.requests) == 1


def test_connection_refused_is_unreachable():
    backend = OllamaBackend("m", url=f"http://127.0.0.1:{_closed_port()}")
    with pytest.raises(LLMUnreachable) as exc:
        backend.chat(REQ)
    assert exc.value.reason == "unreachable"


def test_slow_server_is_a_timeout(stub):
    stub.route("POST", "/api/chat", ollama_ok)
    stub.delay = 1.0
    with pytest.raises(LLMTimeout) as exc:
        OllamaBackend("m", url=stub.url, timeout=0.2).chat(REQ)
    assert exc.value.reason == "timeout"


def test_proxy_environment_is_ignored(stub, monkeypatch):
    dead = f"http://127.0.0.1:{_closed_port()}"
    for var in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(var, dead)
    for var in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(var, raising=False)
    stub.route("POST", "/api/chat", ollama_ok)
    assert OllamaBackend("m", url=stub.url).chat(REQ) == "rewritten"


def test_ollama_digest_from_tags(stub):
    tags = {
        "models": [
            {"name": "phi4-mini:latest", "model": "phi4-mini:latest", "digest": "aaa"},
            {"name": "qwen3:8b", "model": "qwen3:8b", "digest": "sha-qwen"},
            {"name": "llama3:latest", "model": "llama3:latest", "digest": "bbb"},
        ]
    }
    stub.route("GET", "/api/tags", lambda b: (200, tags))
    backend = OllamaBackend("qwen3:8b", url=stub.url)
    assert backend.digest() == "sha-qwen"
    assert backend.digest() == "sha-qwen"
    assert len(stub.requests) == 1  # remembered
    assert OllamaBackend("llama3", url=stub.url).digest() == "bbb"  # ":latest" implied
    assert OllamaBackend("missing", url=stub.url).digest() is None


def test_ollama_digest_is_none_when_server_is_down():
    assert OllamaBackend("m", url=f"http://127.0.0.1:{_closed_port()}").digest() is None


def test_ollama_embed(stub):
    stub.route("POST", "/api/embed", lambda b: (200, {"embeddings": [[0.5, 1], [0, -2.5]]}))
    backend = OllamaBackend("qwen3:8b", url=stub.url, embed_model="nomic-embed-text")
    assert backend.embed(["a", "b"]) == [[0.5, 1.0], [0.0, -2.5]]
    assert stub.requests[0]["body"] == {"model": "nomic-embed-text", "input": ["a", "b"]}


@pytest.mark.parametrize(
    "reply",
    [{}, {"embeddings": [[1.0]]}, {"embeddings": [[1.0], ["x"]]}, {"embeddings": [[1.0], [True]]}],
)
def test_ollama_bad_embeddings_are_unreachable(stub, reply):
    stub.route("POST", "/api/embed", lambda b: (200, reply))
    with pytest.raises(LLMUnreachable):
        OllamaBackend("m", url=stub.url).embed(["a", "b"])


# --------------------------------------------------------------------------- OpenAI-compatible


@pytest.mark.parametrize("suffix", ["", "/", "/v1", "/v1/"])
def test_openai_chat_payload_and_url_forms(stub, suffix):
    stub.route("POST", "/v1/chat/completions", openai_ok)
    backend = OpenAICompatBackend("local-model", url=stub.url + suffix)
    assert isinstance(backend, LLMBackend)
    assert backend.chat(REQ) == "rewritten"
    (req,) = stub.requests
    assert req["path"] == "/v1/chat/completions"
    assert req["body"] == {
        "model": "local-model",
        "messages": MESSAGES,
        "stream": False,
        "seed": 11,
        "temperature": 0.3,
    }
    assert "Authorization" not in req["headers"]


def test_openai_schema_goes_in_response_format_and_key_in_header(stub):
    stub.route("POST", "/v1/chat/completions", openai_ok)
    backend = OpenAICompatBackend("m", url=stub.url, api_key="sk-local")
    backend.chat(ChatRequest(messages=REQ.messages, schema=SCHEMA))
    req = stub.requests[0]
    assert req["body"]["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "veilkit", "schema": SCHEMA, "strict": True},
    }
    assert req["headers"]["Authorization"] == "Bearer sk-local"
    assert backend.digest() is None


@pytest.mark.parametrize(
    "reply",
    [
        {},
        {"choices": []},
        {"choices": [{"message": {"content": None}}]},
        {"choices": ["x"]},
        {"error": {"message": "bad"}},
    ],
)
def test_openai_bad_envelopes_are_unreachable(stub, reply):
    stub.route("POST", "/v1/chat/completions", lambda b: (200, reply))
    with pytest.raises(LLMUnreachable):
        OpenAICompatBackend("m", url=stub.url).chat(REQ)


def test_openai_timeout_and_refused(stub):
    stub.route("POST", "/v1/chat/completions", openai_ok)
    stub.delay = 1.0
    with pytest.raises(LLMTimeout):
        OpenAICompatBackend("m", url=stub.url, timeout=0.2).chat(REQ)
    with pytest.raises(LLMUnreachable):
        OpenAICompatBackend("m", url=f"http://127.0.0.1:{_closed_port()}").chat(REQ)


def test_openai_embed_orders_by_index(stub):
    data = {"data": [{"index": 1, "embedding": [2, 2]}, {"index": 0, "embedding": [1, 1]}]}
    stub.route("POST", "/v1/embeddings", lambda b: (200, data))
    backend = OpenAICompatBackend("m", url=stub.url + "/v1", embed_model="emb")
    assert isinstance(backend, EmbeddingBackend)
    assert backend.embed(["a", "b"]) == [[1.0, 1.0], [2.0, 2.0]]
    assert stub.requests[0]["body"] == {"model": "emb", "input": ["a", "b"]}


def test_openai_bad_embeddings_are_unreachable(stub):
    stub.route("POST", "/v1/embeddings", lambda b: (200, {"data": "nope"}))
    with pytest.raises(LLMUnreachable):
        OpenAICompatBackend("m", url=stub.url).embed(["a"])
