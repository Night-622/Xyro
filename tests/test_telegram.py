"""Xyro on the owner's phone through a Telegram bot: pairing, messages out, messages and buttons in."""
import asyncio

import pytest

from xyro import telegram as T
from xyro.config import Config, ModelSpec

TOKEN = "123456789:" + "A" * 35


class FakeAPI:
    """Records Bot API calls; getUpdates hands out queued updates."""
    def __init__(self):
        self.calls, self.updates = [], []

    async def __call__(self, method, params):
        self.calls.append((method, params))
        if method == "getUpdates":
            out, self.updates = self.updates, []
            return out
        return {"message_id": len(self.calls)}

    def sent(self, method="sendMessage"):
        return [p for m, p in self.calls if m == method]


class FakeRunner:
    def __init__(self):
        self.approvals, self.questions, self.owner, self.watchers = {}, {}, {}, []
        self.started, self.stopped = [], []
        self.sessions = {}

    def start_chat(self, sid, message, model_id, **kw):
        self.started.append((sid, message, model_id, kw))
        q = asyncio.Queue()
        for ev in ({"type": "text", "text": "Hello from "}, {"type": "text", "text": "Elara"}, None):
            q.put_nowait(ev)
        return q

    def stop(self, sid):
        self.stopped.append(sid)


def make(tmp_path):
    cfg = Config(workspace=tmp_path / "ws")
    (cfg.workspace / ".xyro").mkdir(parents=True)
    cfg.models["xyro"] = ModelSpec(id="xyro", display="Elara", command="/elara", file=tmp_path / "x", kind="moe",
                                   role="", ctx=4096)
    cfg.models["xyro-pro"] = ModelSpec(id="xyro-pro", display="Sable", command="/sable", file=tmp_path / "x",
                                       kind="dense", role="", ctx=4096)
    api, runner = FakeAPI(), FakeRunner()
    return T.TelegramBridge(cfg, runner, api=api), api, runner


def msg(chat, text, uid=1):
    return {"update_id": uid, "message": {"chat": {"id": chat}, "text": text}}


def run(coro):
    return asyncio.run(coro)


# --- setting up ----------------------------------------------------------------------------------
def test_a_token_is_checked_saved_and_never_shown(tmp_path):
    b, api, _ = make(tmp_path)
    with pytest.raises(ValueError):
        b.set_token("not a token")
    b.set_token(TOKEN)
    st = b.status()
    assert st["configured"] and not st["paired"] and len(st["pair_code"]) == 6
    assert TOKEN not in str(st)
    assert T.TelegramBridge(b.cfg, b.runner, api=api).status()["configured"]       # survives a restart


def test_only_the_pairing_code_pairs_and_then_only_that_chat_counts(tmp_path):
    b, api, runner = make(tmp_path)
    b.set_token(TOKEN)
    code = b.status()["pair_code"]
    api.updates = [msg(111, "/start 000000", 1), msg(222, "hello", 2)]
    run(b.poll_once())
    assert not b.status()["paired"] and api.sent() == []                           # strangers get nothing
    api.updates = [msg(333, f"/start {code}", 3)]
    run(b.poll_once())
    assert b.status()["paired"] and api.sent()[-1]["chat_id"] == 333
    api.updates = [msg(111, "do something", 4)]
    run(b.poll_once())
    assert runner.started == [] and api.sent()[-1]["chat_id"] == 333                # still only the pairing reply


def paired(tmp_path):
    b, api, runner = make(tmp_path)
    b.set_token(TOKEN)
    api.updates = [msg(333, f"/start {b.status()['pair_code']}", 1)]
    run(b.poll_once())
    api.calls.clear()
    return b, api, runner


# --- messages from the phone ---------------------------------------------------------------------
def test_a_message_from_the_phone_is_a_chat_with_xyro(tmp_path):
    b, api, runner = paired(tmp_path)
    api.updates = [msg(333, "what's 2+2?", 5)]
    run(b.poll_once())
    sid, text, model, kw = runner.started[0]
    assert sid.startswith("tg-") and text == "what's 2+2?" and model == "xyro" and kw.get("source") == "telegram"
    assert api.sent()[-1]["text"] == "Hello from Elara"


def test_phone_commands_new_model_and_stop(tmp_path):
    b, api, runner = paired(tmp_path)
    api.updates = [msg(333, "/model sable", 5), msg(333, "hi", 6)]
    run(b.poll_once())
    assert runner.started[-1][2] == "xyro-pro"
    first = runner.started[-1][0]
    api.updates = [msg(333, "/new", 7), msg(333, "hi again", 8)]
    run(b.poll_once())
    assert runner.started[-1][0] != first
    api.updates = [msg(333, "/stop", 9)]
    run(b.poll_once())
    assert runner.stopped == [runner.started[-1][0]]


def test_long_replies_are_split_for_telegram(tmp_path):
    assert [len(p) for p in T.split_text("x" * 9000)] == [4000, 4000, 1000]
    assert T.split_text("") == ["(no reply)"]


# --- messages to the phone -----------------------------------------------------------------------
def test_an_approval_comes_with_buttons_that_answer_it(tmp_path):
    b, api, runner = paired(tmp_path)

    async def go():
        fut = asyncio.get_running_loop().create_future()
        runner.approvals["a1"] = fut
        b.watch("chat1", {"type": "approval", "id": "a1", "title": "Run a command", "detail": "git push", "kind": "command"})
        await asyncio.sleep(0)
        sent = api.sent()[-1]
        assert "git push" in sent["text"]
        buttons = [btn["callback_data"] for row in sent["reply_markup"]["inline_keyboard"] for btn in row]
        assert "a:a1:1" in buttons and "a:a1:0" in buttons
        api.updates = [{"update_id": 9, "callback_query": {"id": "cq", "data": "a:a1:1",
                                                            "message": {"chat": {"id": 333}, "message_id": 5}}}]
        await b.poll_once()
        return fut.result()

    assert run(go()) == (True, False)


def test_deletes_and_self_edits_are_only_approved_on_the_site(tmp_path):
    b, api, runner = paired(tmp_path)

    async def go():
        fut = asyncio.get_running_loop().create_future()
        runner.approvals["a2"] = fut
        b.watch("chat1", {"type": "approval", "id": "a2", "title": "Delete", "detail": "C:/x", "kind": "delete"})
        await asyncio.sleep(0)
        assert "reply_markup" not in api.sent()[-1] and "site" in api.sent()[-1]["text"]
        api.updates = [{"update_id": 9, "callback_query": {"id": "cq", "data": "a:a2:1",
                                                            "message": {"chat": {"id": 333}, "message_id": 5}}}]
        await b.poll_once()                       # a forged button press changes nothing
        return fut.done()

    assert run(go()) is False


def test_a_question_comes_with_its_choices(tmp_path):
    b, api, runner = paired(tmp_path)

    async def go():
        fut = asyncio.get_running_loop().create_future()
        runner.questions["q1"] = fut
        b.watch("chat1", {"type": "question", "id": "q1", "question": "Which colour?",
                          "options": [{"label": "Red"}, {"label": "Blue"}], "multi": False})
        await asyncio.sleep(0)
        api.updates = [{"update_id": 9, "callback_query": {"id": "cq", "data": "q:q1:1",
                                                            "message": {"chat": {"id": 333}, "message_id": 5}}}]
        await b.poll_once()
        return fut.result()

    assert run(go()) == {"answers": ["Blue"], "other": ""}


def test_a_long_reply_finishing_is_sent_short_ones_are_not(tmp_path):
    b, api, _ = paired(tmp_path)

    async def go():
        b.watch("chat1", {"type": "run_end", "seconds": 5, "model": "Lumen", "title": "Shop", "text": "quick"})
        b.watch("chat1", {"type": "run_end", "seconds": 300, "model": "Lumen", "title": "Shop", "text": "All done."})
        b.watch("tg-333", {"type": "run_end", "seconds": 300, "model": "Elara", "title": "x", "text": "phone chat"})
        await asyncio.sleep(0)
        return [p["text"] for p in api.sent()]

    texts = run(go())
    assert len(texts) == 1 and "Lumen" in texts[0] and "All done." in texts[0] and "Shop" in texts[0]


def test_switched_off_or_unpaired_sends_nothing(tmp_path):
    b, api, _ = paired(tmp_path)
    b.set_enabled(False)

    async def go():
        b.watch("chat1", {"type": "run_end", "seconds": 300, "model": "Lumen", "title": "t", "text": "x"})
        await asyncio.sleep(0)
        return await b.notify("hello")

    assert run(go()) is False and api.sent() == []
    b.set_enabled(True)
    b.unpair()
    assert not b.status()["paired"] and run(b.notify("hello")) is False


# --- the site, the API and the notify tool -------------------------------------------------------
def test_site_settings_routes_need_the_token_and_never_return_it(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import xyro.server as srv
    b, api, runner = make(tmp_path)
    monkeypatch.setattr(srv, "TELEGRAM", b)
    c = TestClient(srv.app, base_url="http://127.0.0.1")
    h = {"x-xyro-token": srv.TOKEN}
    assert c.get("/api/telegram").status_code == 403
    assert c.post("/api/telegram", json={"token": TOKEN}).status_code == 403
    assert c.post("/api/telegram", headers=h, json={"token": "nope"}).status_code == 400
    r = c.post("/api/telegram", headers=h, json={"token": TOKEN})
    assert r.status_code == 200 and r.json()["pair_code"] and TOKEN not in r.text
    assert c.post("/api/telegram", headers=h, json={"enabled": False}).json()["enabled"] is False
    assert TOKEN not in c.get("/api/telegram", headers=h).text


def test_the_notify_tool_texts_the_owner(tmp_path, monkeypatch):
    from xyro.tools import system
    from xyro.tools.base import ToolContext
    b, api, _ = paired(tmp_path)
    monkeypatch.setattr(T, "BRIDGE", b)

    async def approve(*a): return True
    async def emit(ev): pass
    ctx = ToolContext(cfg=b.cfg, session={}, approve=approve, emit=emit)
    r = run(system.notify(ctx, "The build finished."))
    assert not r.is_error and "The build finished." in api.sent()[-1]["text"]
    monkeypatch.setattr(T, "BRIDGE", None)
    assert run(system.notify(ctx, "x")).is_error


def test_apps_with_a_key_can_text_the_owner(tmp_path, monkeypatch):
    from test_api import auth, make_app
    b, api, _ = paired(tmp_path)
    monkeypatch.setattr(T, "BRIDGE", b)
    client, keys, *_ = make_app(tmp_path)
    _, plain = keys.create("github")
    assert client.post("/v1/xyro/notify", json={"text": "hi"}).status_code == 401
    r = client.post("/v1/xyro/notify", headers=auth(plain), json={"text": "PR #4 is ready"})
    assert r.status_code == 200 and r.json()["sent"] is True and "PR #4 is ready" in api.sent()[-1]["text"]
