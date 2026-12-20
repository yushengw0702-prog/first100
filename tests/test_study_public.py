"""Exercise startup and recovery without opening a real tunnel or sending invites."""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

from opc_agent import study_public


def test_local_fixed_and_isolated_workspaces_do_not_start_tunnels(monkeypatch):
    monkeypatch.delenv("STUDY_DIR", raising=False)
    for url in ("", "https://study.example.org"):
        access = study_public.PublicAccess(url)
        assert not access.auto
        assert access.status() == {"public": url, "public_pending": False}
    monkeypatch.setenv("STUDY_DIR", "isolated")
    access = study_public.PublicAccess("auto")
    assert not access.auto and not access.url


def test_tunnel_exit_replaces_address_after_validation(monkeypatch, tmp_path):
    monkeypatch.delenv("STUDY_DIR", raising=False)
    monkeypatch.setattr(study_public, "BIN", tmp_path / "cloudflared")
    study_public.BIN.touch()
    access = study_public.PublicAccess("auto")
    relay = SimpleNamespace(returncode=None)
    urls = ["https://first.trycloudflare.com", "https://second.trycloudflare.com"]
    events = []

    @asynccontextmanager
    async def child(*args, **kwargs):
        if "--fd" in args:
            yield relay
            return
        assert args[-1] == "http://127.0.0.1:8789"
        stream = asyncio.StreamReader()
        stream.feed_data(b"https://invalid.trycloudflare.com.example.org\n")
        stream.feed_data(f"| {urls[len(events)]} |\n".encode())
        stream.feed_eof()
        proc = SimpleNamespace(returncode=None, stderr=stream)
        events.append(proc)
        yield proc

    async def probe(url):
        assert access.status()["public_pending"]
        if url != study_public.ORIGIN:
            assert url == urls[len(events) - 1]
        return True

    async def advance(seconds):
        if seconds == 10:
            assert access.status()["public_pending"]
        elif seconds == 1:
            assert access.url == urls[len(events) - 1]
            events[-1].returncode = 1
            if len(events) == 2:
                relay.returncode = 1

    monkeypatch.setattr(study_public, "child", child)
    monkeypatch.setattr(study_public, "reachable", probe)
    monkeypatch.setattr(study_public.asyncio, "sleep", advance)
    asyncio.run(access.serve(SimpleNamespace(fileno=lambda: 7)))
    assert len(events) == 2 and access.status()["public_pending"]
