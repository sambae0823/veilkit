"""FakeBackend, FakeEmbedder and CachedBackend (model-free, network-free)."""

from __future__ import annotations

import json
import math
import stat

import pytest

from veilkit.llm import (
    CachedBackend,
    ChatRequest,
    EmbeddingBackend,
    FakeBackend,
    FakeEmbedder,
    LLMBackend,
    LLMError,
    LLMTimeout,
    LLMUnreachable,
    request_hash,
)


def req(text: str, **kw) -> ChatRequest:
    return ChatRequest(messages=({"role": "user", "content": text},), **kw)


# --------------------------------------------------------------------------- FakeBackend


def test_fake_scripted_list_and_recording():
    fake = FakeBackend(["one", LLMTimeout, LLMUnreachable("down"), "four"], model="m")
    assert isinstance(fake, LLMBackend)
    assert fake.chat(req("a")) == "one"
    with pytest.raises(LLMTimeout) as t:
        fake.chat(req("b"))
    assert t.value.reason == "timeout"
    with pytest.raises(LLMUnreachable, match="down") as u:
        fake.chat(req("c"))
    assert u.value.reason == "unreachable"
    assert fake.chat(req("d")) == "four"
    assert [r.messages[0]["content"] for r in fake.requests] == ["a", "b", "c", "d"]
    assert fake.calls == 4
    with pytest.raises(RuntimeError, match="exhausted"):
        fake.chat(req("e"))


def test_fake_callable_sees_the_request():
    def respond(r: ChatRequest) -> str:
        if r.seed == 8:
            raise LLMTimeout("slow on retry")
        return "json" if r.schema else r.messages[-1]["content"].upper()

    fake = FakeBackend(respond)
    assert fake.chat(req("hi")) == "HI"
    assert fake.chat(req("hi", schema={"type": "object"})) == "json"
    with pytest.raises(LLMTimeout):
        fake.chat(req("hi", seed=8))
    assert len(fake.requests) == 3


def test_fake_default_echo_and_digest():
    fake = FakeBackend()
    assert fake.chat(req("same text")) == "same text"
    assert fake.digest() == "fake-digest"
    assert FakeBackend(digest=None).digest() is None


def test_fake_is_deterministic():
    outs = [FakeBackend(["x", "y"]) for _ in range(2)]
    assert [b.chat(req("q")) for b in outs] == ["x", "x"]


def test_fake_rejects_bad_steps():
    with pytest.raises(TypeError):
        FakeBackend([42]).chat(req("q"))  # type: ignore[list-item]


def test_fake_embedder():
    emb = FakeEmbedder(dim=32)
    assert isinstance(emb, EmbeddingBackend)
    a, b, c, empty = emb.embed(["the cat sat", "The cat sat!", "quantum ledger audit", ""])

    def cos(x, y):
        return sum(i * j for i, j in zip(x, y, strict=True))

    assert len(a) == 32
    assert math.isclose(cos(a, a), 1.0)
    assert math.isclose(cos(a, b), 1.0)
    assert cos(a, c) < 0.9
    assert empty == [0.0] * 32
    assert emb.embed(["the cat sat"]) == [a]
    first_call = ["the cat sat", "The cat sat!", "quantum ledger audit", ""]
    assert emb.calls == [first_call, ["the cat sat"]]
    with pytest.raises(ValueError):
        FakeEmbedder(dim=0)


# --------------------------------------------------------------------------- cache


def test_request_hash_is_canonical_and_sensitive():
    base = request_hash(req("x"))
    assert base == request_hash(req("x"))
    assert len(base) == 64
    others = (
        req("y"),
        req("x", seed=8),
        req("x", temperature=0.5),
        req("x", think=True),
        req("x", schema={"type": "object"}),
    )
    for other in others:
        assert request_hash(other) != base
    # Dict key order does not matter.
    a = ChatRequest(messages=({"role": "user", "content": "x"},))
    b = ChatRequest(messages=({"content": "x", "role": "user"},))
    assert request_hash(a) == request_hash(b)


def test_cache_hit_makes_no_inner_call():
    inner = FakeBackend(["first", "second"], model="m", digest="d1")
    cached = CachedBackend(inner, salt="s")
    assert isinstance(cached, LLMBackend)
    assert cached.model == "m"
    assert cached.chat(req("a")) == "first"
    assert cached.chat(req("a")) == "first"
    assert inner.calls == 1
    assert (cached.hits, cached.misses) == (1, 1)
    assert cached.chat(req("b")) == "second"
    assert inner.calls == 2
    assert cached.entry_digest(req("a")) == "d1"
    assert cached.entry_digest(req("zzz")) is None
    assert cached.digest() == "d1"


def test_cache_key_includes_salt_model_and_request():
    cached = CachedBackend(FakeBackend(["x"], model="m"), salt="s")
    k = cached.key(req("a"))
    assert k == ("s", "m", request_hash(req("a")))


def test_cache_is_per_salt_and_model(tmp_path):
    CachedBackend(FakeBackend(["salt-s"], model="m"), salt="s", cache_dir=tmp_path).chat(req("a"))
    other_salt = FakeBackend(["salt-t"], model="m")
    assert CachedBackend(other_salt, salt="t", cache_dir=tmp_path).chat(req("a")) == "salt-t"
    other_model = FakeBackend(["model-n"], model="n")
    assert CachedBackend(other_model, salt="s", cache_dir=tmp_path).chat(req("a")) == "model-n"
    assert other_salt.calls == other_model.calls == 1


def test_errors_are_not_cached():
    inner = FakeBackend([LLMTimeout, "ok"])
    cached = CachedBackend(inner, salt="s")
    with pytest.raises(LLMError):
        cached.chat(req("a"))
    assert cached.chat(req("a")) == "ok"
    assert cached.chat(req("a")) == "ok"
    assert inner.calls == 2


def test_memory_cache_is_the_default_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cached = CachedBackend(FakeBackend(["x"]), salt="s")
    cached.chat(req("a"))
    assert cached.cache_dir is None
    assert list(tmp_path.iterdir()) == []


def test_disk_cache_persists_across_instances(tmp_path):
    cache_dir = tmp_path / "l4cache"
    first = CachedBackend(FakeBackend(["stored"], model="m", digest="sha"), "salt-1", cache_dir)
    assert first.chat(req("a")) == "stored"
    files = list(cache_dir.glob("*.json"))
    assert len(files) == 1
    entry = json.loads(files[0].read_text(encoding="utf-8"))
    assert entry == {"model": "m", "digest": "sha", "output": "stored"}
    assert "salt-1" not in files[0].name and "salt-1" not in files[0].read_text(encoding="utf-8")
    assert stat.S_IMODE(files[0].stat().st_mode) & 0o077 == 0

    inner = FakeBackend([], model="m")  # any inner call would raise
    second = CachedBackend(inner, "salt-1", cache_dir)
    assert second.chat(req("a")) == "stored"
    assert second.entry_digest(req("a")) == "sha"
    assert inner.calls == 0


def test_corrupt_disk_entries_are_misses(tmp_path):
    cached = CachedBackend(FakeBackend(["v1"], model="m"), "s", tmp_path)
    cached.chat(req("a"))
    (path,) = tmp_path.glob("*.json")
    path.write_text("{not json", encoding="utf-8")
    again = CachedBackend(FakeBackend(["v2"], model="m"), "s", tmp_path)
    assert again.chat(req("a")) == "v2"
    assert json.loads(path.read_text(encoding="utf-8"))["output"] == "v2"


def test_cache_docstring_warns_about_disk_contents():
    doc = CachedBackend.__doc__ or ""
    assert "masked text" in doc and "opt" in doc
