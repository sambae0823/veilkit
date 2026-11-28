"""Minimal JSON-over-HTTP client for the LLM backends. Standard library ``urllib`` only.

The opener ignores proxy settings (``HTTP_PROXY`` and friends) and never follows
redirects, so a request to a loopback URL cannot be routed or redirected off the
machine. Failures are mapped to the backend contract: socket timeouts become
:class:`LLMTimeout`; connection, HTTP and JSON-envelope failures become
:class:`LLMUnreachable`.
"""

from __future__ import annotations

import http.client
import json
import socket
import urllib.error
import urllib.request
from typing import Any

from veilkit.llm.base import LLMTimeout, LLMUnreachable


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # the 3xx response then surfaces as an HTTPError


def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


def request_json(
    url: str,
    payload: dict[str, Any] | None,
    timeout: float,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """POST ``payload`` as JSON (or GET when it is None) and return the JSON object reply."""
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    hdrs = {"Accept": "application/json", **(headers or {})}
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    method = "GET" if data is None else "POST"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with _opener().open(req, timeout=timeout) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        raise LLMUnreachable(f"LLM server returned HTTP {exc.code} for {url}") from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise LLMTimeout(f"LLM call to {url} timed out after {timeout:g}s") from None
        raise LLMUnreachable(f"cannot reach LLM server at {url}: {exc.reason}") from None
    except TimeoutError:
        raise LLMTimeout(f"LLM call to {url} timed out after {timeout:g}s") from None
    except (http.client.HTTPException, OSError) as exc:
        raise LLMUnreachable(f"LLM server connection failed for {url}: {exc}") from None
    try:
        obj = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise LLMUnreachable(f"LLM server at {url} did not return JSON") from None
    if not isinstance(obj, dict):
        raise LLMUnreachable(f"LLM server at {url} returned JSON that is not an object")
    return obj


def join(base: str, path: str) -> str:
    return base.rstrip("/") + path


def as_vectors(raw: Any, n: int, where: str) -> list[list[float]]:
    """Validate an embeddings list: ``n`` lists of numbers."""
    if not isinstance(raw, list) or len(raw) != n:
        raise LLMUnreachable(f"{where}: expected {n} embeddings")
    out: list[list[float]] = []
    for vec in raw:
        if not isinstance(vec, list) or not all(
            isinstance(x, (int, float)) and not isinstance(x, bool) for x in vec
        ):
            raise LLMUnreachable(f"{where}: an embedding is not a list of numbers")
        out.append([float(x) for x in vec])
    return out
