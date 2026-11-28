"""Response cache for LLM backends (v0.3, ACCEPTANCE item 5)."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import tempfile
from pathlib import Path

from veilkit.llm.base import ChatRequest, LLMBackend


def request_hash(request: ChatRequest) -> str:
    """SHA-256 of the canonical JSON form of ``request`` (messages, schema, seed, ...)."""
    canonical = json.dumps(
        dataclasses.asdict(request), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class CachedBackend:
    """Wrap a backend so identical requests are answered from a cache.

    Entries are keyed by ``(salt, model, sha256 of the canonical request)``. A hit
    returns the stored reply and makes **no** call to ``inner`` at all. On a miss the
    inner reply is stored together with the inner model digest (when the backend
    reports one), available from :meth:`entry_digest`. Errors are never cached.

    By default the cache lives in memory only. Passing ``cache_dir`` opts in to an
    on-disk JSON cache (one file per entry, named by a hash of the key, so the salt
    is not written out).

    .. warning::
       An on-disk cache holds L4 model output derived from masked text, and masked
       text can still contain values veilkit did not detect. Treat ``cache_dir`` as
       sensitive: keep it private, out of version control, and delete it when done.
    """

    def __init__(self, inner: LLMBackend, salt: str, cache_dir: str | Path | None = None) -> None:
        self.inner = inner
        self.model = inner.model
        self.salt = salt
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None
        self._memory: dict[str, dict[str, str | None]] = {}
        self._digest: str | None = None
        self.hits = 0
        self.misses = 0

    def key(self, request: ChatRequest) -> tuple[str, str, str]:
        return (self.salt, self.model, request_hash(request))

    def chat(self, request: ChatRequest) -> str:
        name = self._entry_name(self.key(request))
        entry = self._load(name)
        if entry is not None:
            self.hits += 1
            return str(entry["output"])
        self.misses += 1
        output = self.inner.chat(request)
        entry = {"model": self.model, "digest": self.digest(), "output": output}
        self._store(name, entry)
        return output

    def digest(self) -> str | None:
        """The inner backend's digest (asked once, then remembered once known)."""
        if self._digest is None:
            self._digest = self.inner.digest()
        return self._digest

    def entry_digest(self, request: ChatRequest) -> str | None:
        """The model digest recorded with the cached reply to ``request`` (None if absent)."""
        entry = self._load(self._entry_name(self.key(request)))
        return None if entry is None else entry.get("digest")

    # ------------------------------------------------------------------ storage

    @staticmethod
    def _entry_name(key: tuple[str, str, str]) -> str:
        return hashlib.sha256(json.dumps(list(key)).encode("utf-8")).hexdigest()

    def _load(self, name: str) -> dict[str, str | None] | None:
        if name in self._memory:
            return self._memory[name]
        if self.cache_dir is None:
            return None
        try:
            entry = json.loads((self.cache_dir / f"{name}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not (isinstance(entry, dict) and isinstance(entry.get("output"), str)):
            return None
        if entry.get("model") != self.model:
            return None
        self._memory[name] = entry
        return entry

    def _store(self, name: str, entry: dict[str, str | None]) -> None:
        self._memory[name] = entry
        if self.cache_dir is None:
            return
        self.cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.cache_dir, prefix=".tmp-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(entry, fh, ensure_ascii=False)
            os.replace(tmp, self.cache_dir / f"{name}.json")
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
