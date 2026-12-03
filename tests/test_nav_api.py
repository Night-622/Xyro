"""Rename, pin, search and reveal endpoints for getting around the site."""
import json

from fastapi.testclient import TestClient


def client_with_chats(tmp_path, monkeypatch, chats):
    import xyro.server as srv
    d = tmp_path / "chats"
    d.mkdir()
    for c in chats:
        (d / f"{c['id']}.json").write_text(json.dumps(c), encoding="utf-8")
    monkeypatch.setattr(srv.RUNNER, "chats", d)
    monkeypatch.setattr(srv.RUNNER, "sessions", {})
    return TestClient(srv.app, base_url="http://127.0.0.1"), srv, {"x-xyro-token": srv.TOKEN}


def chat(cid, title, *texts, **extra):
    return {"id": cid, "title": title, "messages": [{"role": "user", "content": t} for t in texts],
            "ui": [], "todos": [], **extra}


def test_new_endpoints_need_the_token(tmp_path, monkeypatch):
    c, srv, h = client_with_chats(tmp_path, monkeypatch, [chat("a", "A")])
    assert c.patch("/api/session/a", json={"title": "x"}).status_code == 403
    assert c.get("/api/search", params={"q": "x"}).status_code == 403
    assert c.post("/api/reveal", json={"path": str(tmp_path)}).status_code == 403


def test_rename_and_pin(tmp_path, monkeypatch):
    c, srv, h = client_with_chats(tmp_path, monkeypatch, [chat("a", "Old title"), chat("b", "Other")])
    assert c.patch("/api/session/a", headers=h, json={"title": "  New title  "}).status_code == 200
    assert c.patch("/api/session/a", headers=h, json={"title": "   "}).status_code == 200    # ignored
    assert c.patch("/api/session/b", headers=h, json={"pinned": True}).status_code == 200
    listed = {s["id"]: s for s in c.get("/api/sessions", headers=h).json()}
    assert listed["a"]["title"] == "New title" and listed["a"]["pinned"] is False
    assert listed["b"]["pinned"] is True and listed["b"]["source"] == "site"


def test_search_finds_message_text_and_handles_regex_characters(tmp_path, monkeypatch):
    c, srv, h = client_with_chats(tmp_path, monkeypatch, [
        chat("a", "Obby", "make the checkpoints red please"),
        chat("b", "Maths", "what is (2*3)\4 ?"),
        chat("c", "Other", "nothing here")])
    hits = c.get("/api/search", headers=h, params={"q": "CHECKPOINTS"}).json()
    assert [x["id"] for x in hits] == ["a"] and "checkpoints" in hits[0]["snippet"].lower()
    assert [x["id"] for x in c.get("/api/search", headers=h, params={"q": "(2*3)\4"}).json()] == ["b"]
    assert [x["id"] for x in c.get("/api/search", headers=h, params={"q": "obby"}).json()] == ["a"]
    assert c.get("/api/search", headers=h, params={"q": ""}).json() == []


def test_reveal_only_inside_the_workspace(tmp_path, monkeypatch):
    c, srv, h = client_with_chats(tmp_path, monkeypatch, [])
    opened = []
    monkeypatch.setattr(srv, "_open_in_explorer", opened.append)
    folder = srv.CFG.workspace
    assert c.post("/api/reveal", headers=h, json={"path": str(folder)}).status_code == 200
    assert c.post("/api/reveal", headers=h, json={"path": "C:/Windows"}).status_code == 404
    assert c.post("/api/reveal", headers=h, json={"path": str(folder / ".xyro")}).status_code == 404
    assert len(opened) == 1


# --- review fixes ------------------------------------------------------------------------------------
def test_rename_and_pin_keep_the_chat_date(tmp_path, monkeypatch):
    import os
    import time
    c, srv, h = client_with_chats(tmp_path, monkeypatch, [chat("old", "Old chat")])
    f = tmp_path / "chats" / "old.json"
    ninety_days_ago = time.time() - 90 * 86400
    os.utime(f, (ninety_days_ago, ninety_days_ago))
    c.patch("/api/session/old", headers=h, json={"pinned": True})
    c.patch("/api/session/old", headers=h, json={"title": "Renamed"})
    listed = {s["id"]: s for s in c.get("/api/sessions", headers=h).json()}
    assert abs(listed["old"]["updated"] - ninety_days_ago) < 5 and listed["old"]["title"] == "Renamed"


def test_listing_and_search_run_off_the_event_loop():
    import inspect
    import xyro.server as srv
    # plain functions: FastAPI runs them in a worker thread, so reading many chat files can't stall streams
    assert not inspect.iscoroutinefunction(srv.sessions)
    assert not inspect.iscoroutinefunction(srv.search)
