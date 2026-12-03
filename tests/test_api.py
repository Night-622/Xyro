"""The API other apps use: keys, the native event stream, and the OpenAI-compatible endpoint."""
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from xyro.api import make_router
from xyro.apikeys import KeyStore
from xyro.config import Config, ModelSpec
from xyro.runner import Runner


class FakeAgent:
    def __init__(self):
        self.calls = []

    async def run(self, session, model_id, effort, ctx, command=None):
        self.calls.append(model_id)
        yield {"type": "text", "text": "Hello "}
        yield {"type": "tool_start", "id": "c1", "name": "read_file", "args": {"path": "a.lua"}}
        yield {"type": "tool_end", "id": "c1", "name": "read_file", "ok": True, "text": "x", "files": []}
        yield {"type": "text", "text": "there"}
        yield {"type": "turn_end"}
        session["messages"].append({"role": "assistant", "content": "Hello there"})


def make_app(tmp_path):
    cfg = Config(workspace=tmp_path / "ws")
    gguf = tmp_path / "m.gguf"
    gguf.write_bytes(b"GGUF")
    for mid in ("xyro-mini", "xyro"):
        cfg.models[mid] = ModelSpec(id=mid, display=mid, command="/" + mid, file=gguf, kind="moe", role="", ctx=4096)
    cfg.models["xyro-ultra"] = ModelSpec(id="xyro-ultra", display="Ultra", command="/ultra",
                                         file=tmp_path / "missing.gguf", kind="moe", role="", ctx=4096)
    agent = FakeAgent()
    runner = Runner(cfg, models=None, agent=agent)
    keys = KeyStore(tmp_path / "keys.json")
    app = FastAPI()
    proxied = []

    async def proxy(model_id, body):
        proxied.append((model_id, body))
        return {"id": "x", "object": "chat.completion", "choices": [{"index": 0, "message": {
            "role": "assistant", "content": None, "tool_calls": [{"id": "t", "type": "function",
                                                                  "function": {"name": "f", "arguments": "{}"}}]},
            "finish_reason": "tool_calls"}]}

    app.include_router(make_router(runner, keys, cfg, proxy=proxy))
    return TestClient(app), keys, runner, agent, proxied


def auth(plain):
    return {"Authorization": f"Bearer {plain}"}


def events(resp):
    return [json.loads(line[6:]) for line in resp.iter_lines() if line.startswith("data: ") and line != "data: [DONE]"]


def test_no_key_is_401(tmp_path):
    client, *_ = make_app(tmp_path)
    r = client.get("/v1/models")
    assert r.status_code == 401 and r.json()["error"]["type"] == "invalid_api_key"
    assert client.get("/v1/models", headers=auth("xyro_" + "x" * 32)).status_code == 401


def test_revoked_key_is_401(tmp_path):
    client, keys, *_ = make_app(tmp_path)
    rec, plain = keys.create("app")
    assert client.get("/v1/models", headers=auth(plain)).status_code == 200
    keys.revoke(rec["id"])
    assert client.get("/v1/models", headers=auth(plain)).status_code == 401


def test_models_lists_available(tmp_path):
    client, keys, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    data = client.get("/v1/models", headers={"x-api-key": plain}).json()
    assert data["object"] == "list" and [m["id"] for m in data["data"]] == ["xyro-mini", "xyro"]


def test_native_chat_streams_events(tmp_path):
    client, keys, runner, agent, _ = make_app(tmp_path)
    _, plain = keys.create("app")
    with client.stream("POST", "/v1/xyro/chat", headers=auth(plain),
                       json={"message": "hi", "model": "xyro-mini"}) as r:
        evs = events(r)
    assert evs[0]["type"] == "session" and evs[-1]["type"] == "done"
    assert "".join(e["text"] for e in evs if e["type"] == "text") == "Hello there"
    assert any(e["type"] == "tool_start" for e in evs) and agent.calls == ["xyro-mini"]


def test_api_session_ids_are_prefixed_and_owned(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    _, a = keys.create("a")
    _, b = keys.create("b")
    with client.stream("POST", "/v1/xyro/chat", headers=auth(a), json={"message": "hi", "session_id": "mine"}) as r:
        sid = events(r)[0]["id"]
    assert sid == "api-mine"
    r = client.post("/v1/xyro/chat", headers=auth(b), json={"message": "hi", "session_id": "mine"})
    assert r.status_code == 403                                   # another key's chat
    r = client.post("/v1/xyro/chat", headers=auth(a), json={"message": "hi", "session_id": "../x"})
    assert r.status_code == 400


def test_native_approval_cannot_approve_deletes(tmp_path):
    client, keys, runner, *_ = make_app(tmp_path)
    rec, plain = keys.create("a", policy="ask")
    runner.sessions["api-s"] = {"id": "api-s", "key_id": rec["id"]}
    runner.pending["p1"] = {"id": "p1", "kind": "delete", "session": "api-s", "title": "t", "detail": "d",
                            "key_name": "a", "created": 0}
    r = client.post("/v1/xyro/approval/p1", headers=auth(plain), json={"approved": True})
    assert r.status_code == 403


# --- OpenAI-compatible ---------------------------------------------------------------------------
def test_openai_non_stream_shape(tmp_path):
    client, keys, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    r = client.post("/v1/chat/completions", headers=auth(plain), json={
        "model": "xyro-mini", "messages": [{"role": "system", "content": "Be brief."},
                                           {"role": "user", "content": "hi"}]})
    j = r.json()
    assert r.status_code == 200 and j["object"] == "chat.completion" and j["model"] == "xyro-mini"
    assert j["choices"][0]["message"] == {"role": "assistant", "content": "Hello there"}
    assert j["choices"][0]["finish_reason"] == "stop" and "usage" in j


def test_openai_stream_chunks_and_done(tmp_path):
    client, keys, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    with client.stream("POST", "/v1/chat/completions", headers=auth(plain), json={
            "model": "xyro-mini", "stream": True, "messages": [{"role": "user", "content": "hi"}]}) as r:
        lines = list(r.iter_lines())
    chunks = [json.loads(x[6:]) for x in lines if x.startswith("data: {")]
    assert lines[-1] == "data: [DONE]" or "data: [DONE]" in lines
    assert all(c["object"] == "chat.completion.chunk" for c in chunks)
    text = "".join(c["choices"][0]["delta"].get("content") or "" for c in chunks)
    notes = "".join(c["choices"][0]["delta"].get("reasoning_content") or "" for c in chunks)
    assert text == "Hello there" and "read_file" in notes
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"


def test_passthrough_runs_no_xyro_tools(tmp_path):
    client, keys, runner, agent, proxied = make_app(tmp_path)
    _, plain = keys.create("app")
    body = {"model": "xyro", "messages": [{"role": "user", "content": "hi"}],
            "tools": [{"type": "function", "function": {"name": "f", "parameters": {"type": "object"}}}]}
    r = client.post("/v1/chat/completions", headers=auth(plain), json=body)
    assert r.status_code == 200 and r.json()["choices"][0]["finish_reason"] == "tool_calls"
    assert agent.calls == [] and proxied and proxied[0][0] == "xyro" and proxied[0][1]["tools"] == body["tools"]


def test_unknown_model_is_404_openai_style(tmp_path):
    client, keys, *_ = make_app(tmp_path)
    _, plain = keys.create("app")
    r = client.post("/v1/chat/completions", headers=auth(plain), json={
        "model": "gpt-5", "messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 404 and r.json()["error"]["code"] == "model_not_found"


# --- the site's key management and file serving ----------------------------------------------------
def site_client(tmp_path, monkeypatch):
    import xyro.server as srv
    monkeypatch.setattr(srv, "KEYS", KeyStore(tmp_path / "site-keys.json"))
    return TestClient(srv.app, base_url="http://127.0.0.1"), srv        # no "with": the site's startup (which stops model servers) doesn't run


def test_site_key_management_needs_site_token(tmp_path, monkeypatch):
    client, srv = site_client(tmp_path, monkeypatch)
    assert client.post("/api/keys", json={"name": "x"}).status_code == 403
    assert client.get("/api/keys").status_code == 403
    h = {"x-xyro-token": srv.TOKEN}
    made = client.post("/api/keys", headers=h, json={"name": "Roblox", "policy": "ask"}).json()
    assert made["key"].startswith("xyro_") and made["record"]["policy"] == "ask"
    listed = client.get("/api/keys", headers=h).json()
    assert [k["name"] for k in listed] == ["Roblox"] and "hash" not in listed[0] and "key" not in listed[0]
    assert client.post(f"/api/keys/{made['record']['id']}/policy", headers=h, json={"policy": "trusted"}).status_code == 200
    assert client.post(f"/api/keys/{made['record']['id']}/revoke", headers=h).status_code == 200
    assert client.get("/api/keys", headers=h).json() == []


def test_file_endpoints_need_the_site_token(tmp_path, monkeypatch):
    client, srv = site_client(tmp_path, monkeypatch)
    f = srv.CFG.workspace / "zz-token-test.txt"
    f.write_text("hello", encoding="utf-8")
    try:
        assert client.get("/file", params={"path": str(f)}).status_code == 403
        assert client.get("/file", params={"path": str(f), "t": srv.TOKEN}).text == "hello"
        assert client.get("/api/files").status_code == 403
        assert client.get("/api/files", headers={"x-xyro-token": srv.TOKEN}).status_code == 200
        private = srv.CFG.workspace / ".xyro" / "api-keys.json"
        assert client.get("/file", params={"path": str(private), "t": srv.TOKEN}).status_code == 404
        sibling = srv.CFG.workspace.parent / (srv.CFG.workspace.name + "2") / "x.txt"   # "Xyro Files2"
        assert client.get("/file", params={"path": str(sibling), "t": srv.TOKEN}).status_code == 404
    finally:
        f.unlink(missing_ok=True)


def test_old_model_id_still_works(tmp_path):
    cfg = Config(workspace=tmp_path / "ws")
    gguf = tmp_path / "m.gguf"
    gguf.write_bytes(b"GGUF")
    cfg.models["xyro"] = ModelSpec(id="xyro", display="Xyro", command="/xyro", file=gguf, kind="moe", role="", ctx=4096)
    agent = FakeAgent()
    keys = KeyStore(tmp_path / "keys.json")
    app = FastAPI()
    app.include_router(make_router(Runner(cfg, models=None, agent=agent), keys, cfg))
    _, plain = keys.create("old app")
    r = TestClient(app).post("/v1/chat/completions", headers=auth(plain), json={
        "model": "xyro-mini", "messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 200 and agent.calls == ["xyro"]
