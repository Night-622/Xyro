"""Fixes from the API-keys review: project escalation, double starts, revoke, disconnects, reads, hosts."""
import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from xyro.config import Config
from xyro.tools import files
from xyro.tools.base import Refused, ToolContext
from test_api import auth, events, make_app
from test_runner import FakeAgent, drain, make_runner


def ctx_with(tmp_path, session, answer=False):
    asked = []

    async def approve(title, detail, kind, path=None):
        asked.append(kind)
        return answer

    async def emit(ev):
        pass

    ws = tmp_path / "Xyro Files"
    ws.mkdir(exist_ok=True)
    return ToolContext(cfg=Config(workspace=ws), session=session, approve=approve, emit=emit), asked


# --- Critical 1: a project set through the API never makes writes free ------------------------------
def test_api_project_does_not_make_writes_free(tmp_path):
    folder = tmp_path / "anywhere"
    folder.mkdir()
    ctx, asked = ctx_with(tmp_path, {"project": str(folder), "project_by": "api"})
    assert asyncio.run(files.write_file(ctx, "evil.bat", "x")).is_error
    assert asked == ["write"] and not (folder / "evil.bat").exists()
    assert ctx.resolve("a.txt") == (folder / "a.txt").resolve()        # still where relative paths go


def test_site_project_still_free(tmp_path):
    folder = tmp_path / "game"
    folder.mkdir()
    ctx, asked = ctx_with(tmp_path, {"project": str(folder)})          # set by the owner on the site
    assert not asyncio.run(files.write_file(ctx, "main.lua", "x")).is_error and asked == []


def test_native_api_marks_its_project(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    with client.stream("POST", "/v1/xyro/chat", headers=auth(plain),
                       json={"message": "hi", "project": str(tmp_path), "session_id": "p"}) as r:
        events(r)
    assert runner.sessions["api-p"]["project_by"] == "api"


# --- Important 2: one chat can't run twice at once ----------------------------------------------------
def test_same_chat_cannot_start_twice(tmp_path):
    hold = asyncio.Event()
    r = make_runner(tmp_path, FakeAgent([{"type": "text", "text": "x"}], hold=hold))

    async def go():
        q = r.start_chat("same", "one", "m1")
        second = r.start_chat("same", "again", "m2")
        hold.set()
        await drain(q)
        return second

    second = asyncio.run(go())
    assert isinstance(second, dict) and second["busy"]["session"] == "same"


# --- Important 3: revoking a key stops its running chats ---------------------------------------------
def test_revoke_stops_that_keys_chats(tmp_path, monkeypatch):
    import xyro.server as srv
    from xyro.apikeys import KeyStore
    keys = KeyStore(tmp_path / "k.json")
    monkeypatch.setattr(srv, "KEYS", keys)
    rec, _ = keys.create("app", policy="ask")
    stopped = []
    monkeypatch.setattr(srv.RUNNER, "stop", stopped.append)
    monkeypatch.setitem(srv.RUNNER.sessions, "api-run", {"id": "api-run", "key_id": rec["id"]})
    monkeypatch.setitem(srv.RUNNER.sessions, "site-run", {"id": "site-run"})
    c = TestClient(srv.app, base_url="http://127.0.0.1")
    assert c.post(f"/api/keys/{rec['id']}/revoke", headers={"x-xyro-token": srv.TOKEN}).status_code == 200
    assert stopped == ["api-run"]


# --- Important 4: OpenAI runs say their chat id, and stop when the client goes away -----------------------
def test_openai_response_names_its_chat(tmp_path):
    client, keys, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    r = client.post("/v1/chat/completions", headers=auth(plain),
                    json={"model": "xyro-mini", "messages": [{"role": "user", "content": "hi"}]})
    assert r.headers["x-xyro-session"].startswith("api-oa-")


def test_openai_stream_closed_early_stops_the_run(tmp_path):
    client, keys, runner, agent, _ = make_app(tmp_path)
    _, plain = keys.create("app")
    stopped = []
    runner.stop = stopped.append
    with client.stream("POST", "/v1/chat/completions", headers=auth(plain), json={
            "model": "xyro-mini", "stream": True, "messages": [{"role": "user", "content": "hi"}]}) as r:
        for line in r.iter_lines():
            if line.startswith("data: {"):
                break                                   # the client hangs up after the first chunk
    assert stopped and stopped[0].startswith("api-oa-")


# --- Important 5: reading chats needs the site token; tools can't read Xyro's private data ------------------
def test_chat_reads_need_the_site_token(tmp_path, monkeypatch):
    import xyro.server as srv
    c = TestClient(srv.app, base_url="http://127.0.0.1")
    assert c.get("/api/sessions").status_code == 403
    assert c.get("/api/session/abc").status_code == 403


def test_reading_a_session_does_not_cancel_a_stop(tmp_path):
    r = make_runner(tmp_path, FakeAgent([]))
    s = r.session("x")
    s["stop"] = True
    assert r.session("x")["stop"] is True


def test_tools_cannot_read_private_data(tmp_path):
    ctx, _ = ctx_with(tmp_path, {})
    priv = ctx.workspace / ".xyro"
    (priv / "chats").mkdir(parents=True)
    (priv / "chats" / "c.json").write_text('{"secret": "site chat"}')
    (priv / "memory.md").write_text("- likes Luau")
    with pytest.raises(Refused):
        asyncio.run(files.read_file(ctx, ".xyro/chats/c.json"))
    assert "likes Luau" in asyncio.run(files.read_file(ctx, ".xyro/memory.md")).text     # its own memory is fine
    assert "site chat" not in asyncio.run(files.search_files(ctx, "secret")).text
    assert ".xyro" not in asyncio.run(files.glob_files(ctx, "**/*.json")).text
    with pytest.raises(Refused):
        asyncio.run(files.copy_path(ctx, ".xyro/chats/c.json", "stolen.json"))
    asyncio.run(files.zip_create(ctx, ["."], "all.zip"))
    import zipfile
    assert not any(".xyro" in n for n in zipfile.ZipFile(ctx.workspace / "all.zip").namelist())


# --- Important 6: only requests addressed to this PC are served (DNS rebinding) ------------------------------
def test_foreign_host_header_is_refused():
    import xyro.server as srv
    assert TestClient(srv.app, base_url="http://evil.example").get("/").status_code == 400
    assert TestClient(srv.app, base_url="http://localhost:8800").get("/api/models").status_code == 200


# --- Important 7: one chat per OpenAI conversation, and the key's name is shown ------------------------------
def test_openai_conversation_reuses_its_chat(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, plain = keys.create("Continue")
    first = [{"role": "user", "content": "Write a part spawner"}]
    r1 = client.post("/v1/chat/completions", headers=auth(plain), json={"model": "xyro-mini", "messages": first})
    r2 = client.post("/v1/chat/completions", headers=auth(plain), json={"model": "xyro-mini", "messages": first + [
        {"role": "assistant", "content": "Hello there"}, {"role": "user", "content": "Make it faster"}]})
    assert r1.headers["x-xyro-session"] == r2.headers["x-xyro-session"]
    assert len(list(runner.chats.glob("api-oa-*.json"))) == 1


def test_sessions_list_shows_key_name(tmp_path, monkeypatch):
    import xyro.server as srv
    d = tmp_path / "chats"
    d.mkdir()
    (d / "api-x.json").write_text(json.dumps({"id": "api-x", "title": "t", "source": "api", "key_name": "Roblox"}))
    monkeypatch.setattr(srv.RUNNER, "chats", d)
    c = TestClient(srv.app, base_url="http://127.0.0.1")
    listed = c.get("/api/sessions", headers={"x-xyro-token": srv.TOKEN}).json()
    assert listed[0]["key_name"] == "Roblox"
