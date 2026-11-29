"""Loopback-only guard for LLM server URLs (v0.3, ACCEPTANCE item 5)."""

from __future__ import annotations

import re
import sys
from urllib.parse import urlsplit

from veilkit.llm.base import RemoteLLMRefused

#: The only hosts an LLM URL may name without ``allow_remote=True``.
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

# Characters allowed in the authority part (host[:port], IPv6 in brackets). Anything else
# (userinfo "@", backslashes, whitespace, percent-escapes) is refused outright, because URL
# parsers disagree about such authorities and a disagreement is how look-alikes get through.
_SAFE_NETLOC = re.compile(r"^(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9.\-]+)(:\d{1,5})?$")

REMOTE_WARNING = (
    "WARNING: veilkit is sending text to a NON-LOOPBACK LLM server ({host}). "
    "Masked text can still contain values veilkit did not detect, and it will "
    "leave this machine. Use a local server unless you accept that risk."
)


def check_llm_url(url: str, allow_remote: bool) -> None:
    """Refuse ``url`` unless its host is loopback, or ``allow_remote`` is True.

    Loopback means exactly ``127.0.0.1``, ``::1`` or ``localhost`` (any case).
    Look-alikes such as ``127.0.0.1.evil.example``, ``localhost.example`` or
    ``http://localhost@evil.example`` are refused. A URL that is not plain
    ``http``/``https`` with a simple ``host[:port]`` authority is refused even with
    ``allow_remote``. With ``allow_remote=True`` and a non-loopback host, one loud
    warning goes to stderr.

    Raises:
        RemoteLLMRefused: the URL is malformed, or names a non-loopback host
            without ``allow_remote``.
    """
    host = _host(url)
    if host in LOOPBACK_HOSTS:
        return
    if not allow_remote:
        raise RemoteLLMRefused(
            f"refusing LLM URL with non-loopback host {host!r}: veilkit only talks to an "
            "LLM server on 127.0.0.1, ::1 or localhost unless remote use is explicitly "
            "allowed (--allow-remote-llm)"
        )
    print(REMOTE_WARNING.format(host=host), file=sys.stderr)


def _host(url: str) -> str:
    if not isinstance(url, str):
        raise RemoteLLMRefused(f"LLM URL must be a string, got {type(url).__name__}")
    try:
        parts = urlsplit(url)
        port = parts.port  # validates the port range
    except ValueError as exc:
        raise RemoteLLMRefused(f"invalid LLM URL {url!r}: {exc}") from None
    if parts.scheme not in ("http", "https"):
        raise RemoteLLMRefused(f"LLM URL must use http or https, got {url!r}")
    if not _SAFE_NETLOC.match(parts.netloc) or not parts.hostname:
        raise RemoteLLMRefused(f"LLM URL must have a plain host[:port], got {url!r}")
    if port == 0:
        raise RemoteLLMRefused(f"invalid LLM URL port in {url!r}")
    return parts.hostname.lower()
