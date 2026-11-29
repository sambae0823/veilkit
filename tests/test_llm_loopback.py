"""Loopback-only guard for LLM URLs (ACCEPTANCE v0.3 items 1 and 5)."""

import subprocess
import sys

import pytest

from veilkit.llm import (
    FakeBackend,
    OllamaBackend,
    OpenAICompatBackend,
    RemoteLLMRefused,
    check_llm_url,
)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:11434",
        "http://127.0.0.1:11434/",
        "http://127.0.0.1",
        "https://127.0.0.1:8443/v1",
        "http://localhost:11434",
        "http://LOCALHOST:8080/v1",
        "http://[::1]:11434",
        "http://[::1]",
    ],
)
def test_loopback_urls_are_allowed_silently(url, capsys):
    check_llm_url(url, allow_remote=False)
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    "url",
    [
        "http://192.0.2.10:11434",
        "http://203.0.113.5",
        "http://10.0.0.1:11434",
        "http://0.0.0.0:11434",
        "http://127.0.0.2:11434",
        "http://ollama.example:11434",
        "http://127.0.0.1.evil.example:11434",
        "http://localhost.example:11434",
        "http://localhost.:11434",
        "http://evil-localhost:11434",
        "http://[::2]:11434",
        "http://[::ffff:127.0.0.1]:11434",
        "http://2130706433:11434",
        "http://0x7f000001:11434",
    ],
)
def test_public_and_lookalike_hosts_are_refused(url):
    with pytest.raises(RemoteLLMRefused, match=r"non-loopback|plain host"):
        check_llm_url(url, allow_remote=False)


@pytest.mark.parametrize(
    "url",
    [
        # userinfo tricks: the real host is after the "@"
        "http://localhost@evil.example:11434",
        "http://127.0.0.1:11434@evil.example",
        "http://user:pw@127.0.0.1:11434",
        "http://127.0.0.1@127.0.0.1:11434",
        # parser-differential tricks
        "http://127.0.0.1\\@evil.example:11434",
        "http://evil.example%2f@127.0.0.1",
        "http://127.0.0.1 .evil.example",
        "http://127.0.0.1%00.evil.example",
    ],
)
def test_userinfo_and_parser_tricks_are_refused_even_with_allow_remote(url, capsys):
    for allow in (False, True):
        with pytest.raises(RemoteLLMRefused):
            check_llm_url(url, allow_remote=allow)
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    "url",
    [
        "ftp://127.0.0.1/x",
        "file:///etc/hosts",
        "127.0.0.1:11434",
        "localhost",
        "",
        "http://",
        "http://127.0.0.1:99999",
        "http://127.0.0.1:0",
        "http://127.0.0.1:port",
    ],
)
def test_malformed_urls_are_refused(url):
    for allow in (False, True):
        with pytest.raises(RemoteLLMRefused):
            check_llm_url(url, allow_remote=allow)


def test_refusal_is_a_valueerror_with_a_clear_message():
    with pytest.raises(ValueError) as exc:
        check_llm_url("http://192.0.2.10:11434", allow_remote=False)
    msg = str(exc.value)
    assert "192.0.2.10" in msg
    assert "127.0.0.1" in msg and "--allow-remote-llm" in msg


def test_allow_remote_prints_one_loud_warning(capsys):
    check_llm_url("http://192.0.2.10:11434", allow_remote=True)
    captured = capsys.readouterr()
    assert captured.out == ""
    lines = [ln for ln in captured.err.splitlines() if ln.strip()]
    assert len(lines) == 1
    assert lines[0].startswith("WARNING")
    assert "192.0.2.10" in lines[0]
    assert "undetected" in lines[0] or "did not detect" in lines[0]
    assert "leave this machine" in lines[0]


def test_allow_remote_on_loopback_does_not_warn(capsys):
    check_llm_url("http://127.0.0.1:11434", allow_remote=True)
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("cls", [OllamaBackend, OpenAICompatBackend])
def test_backends_check_the_url_at_construction(cls, capsys):
    with pytest.raises(RemoteLLMRefused):
        cls("m", url="http://ollama.example:11434")
    backend = cls("m", url="http://ollama.example:11434", allow_remote=True)
    assert backend.model == "m"
    assert "WARNING" in capsys.readouterr().err


def test_ollama_default_url_is_loopback():
    assert OllamaBackend("qwen3:8b").url == "http://127.0.0.1:11434"


def test_importing_llm_package_opens_no_sockets():
    # Fresh interpreter: make any socket creation at import time blow up.
    code = (
        "import socket\n"
        "def boom(*a, **k):\n"
        "    raise SystemExit('socket opened at import time')\n"
        "socket.socket.connect = boom\n"
        "socket.socket.connect_ex = boom\n"
        "socket.socket.sendto = boom\n"
        "socket.create_connection = boom\n"
        "socket.getaddrinfo = boom\n"
        "import veilkit.llm, veilkit.llm.ollama, veilkit.llm.openai_compat\n"
        "veilkit.llm.OllamaBackend('m'); veilkit.llm.OpenAICompatBackend('m', 'http://[::1]:1')\n"
        "print('ok')\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"


def test_fake_backend_needs_no_url():
    assert FakeBackend(["x"]).model == "fake"
