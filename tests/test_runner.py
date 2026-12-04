"""The chat runner shared by the site and the API."""
import asyncio
import json

import pytest

from xyro.config import Config, ModelSpec
from xyro.runner import Runner


class FakeAgent:
    def __init__(self, events, hold=None):
        self.events, self.hold = events, hold

    async def run(self, session, model_id, effort, ctx, command=None):
        if self.hold:
            await self.hold.wait()
        for ev in self.events:
            yield ev
        session["messages"].append({"role": "assistant", "content": "hi"})


def make_runner(tmp_path, agent):
    cfg = Config(workspace=tmp_path / "ws")
    for mid in ("m1", "m2"):
        cfg.models[mid] = ModelSpec(id=mid, display=mid.upper(), command="/" + mid,
                                    file=tmp_path / "x.gguf", kind="moe", role="", ctx=4096)
    return Runner(cfg, models=None, agent=agent)


async def drain(q):
    out = []
    while (ev := await q.get()) is not None:
        out.append(ev)
    return out


def test_runner_streams_a_fake_agent(tmp_path):
    r = make_runner(tmp_path, FakeAgent([{"type": "text", "text": "Hel"}, {"type": "text", "text": "lo"}]))

    async def go():
        return await drain(r.start_chat("chat1", "hello", "m1", source="api"))

    evs = asyncio.run(go())
    assert [e["text"] for e in evs if e["type"] == "text"] == ["Hel", "lo"]
    saved = json.loads((r.chats / "chat1.json").read_text(encoding="utf-8"))
    assert saved["source"] == "api" and saved["title"] == "hello"
    assert saved["ui"][-1]["items"] == [{"type": "text", "text": "Hello"}]


def test_bad_chat_ids_are_refused(tmp_path):
    r = make_runner(tmp_path, FakeAgent([]))
    for bad in ("../../evil", "a/b", r"C:\x", "", "x" * 65):
        with pytest.raises(ValueError):
            r.start_chat(bad, "hi", "m1")
    with pytest.raises(ValueError):
        r.start_chat("ok", "hi", "no-such-model")


def test_model_is_claimed_before_the_run_starts(tmp_path):
    hold = asyncio.Event()
    r = make_runner(tmp_path, FakeAgent([{"type": "text", "text": "x"}], hold=hold))

    async def go():
        q1 = r.start_chat("a", "one", "m1")
        busy = r.start_chat("b", "two", "m2")            # immediately, before the first run got going
        hold.set()
        await drain(q1)
        return busy, dict(r.active)

    busy, active_after = asyncio.run(go())
    assert isinstance(busy, dict) and busy["busy"]["model"] == "M1"
    assert active_after == {}


# --- approval policies for API keys ---------------------------------------------------------
from xyro.runner import api_approve  # noqa: E402


def test_policy_table():
    table = {
        "deny":    {"write": "deny", "command": "deny", "mcp": "deny", "skill": "deny",
                    "delete": "deny", "self_edit": "deny", "plan": "deny", "other": "deny"},
        "ask":     {"write": "ask", "command": "ask", "mcp": "ask", "skill": "ask",
                    "delete": "ask", "self_edit": "ask", "plan": "ask", "other": "ask"},
        "trusted": {"write": "allow", "command": "allow", "mcp": "allow", "skill": "allow",
                    "delete": "ask", "self_edit": "ask", "plan": "ask", "other": "ask"},
    }
    for policy, kinds in table.items():
        for kind, want in kinds.items():
            assert api_approve(policy, kind) == want, (policy, kind)
    assert api_approve("unknown-policy", "write") == "deny"


class ApprovingAgent:
    """Asks for one approval per kind given, then reports the answers as text."""
    def __init__(self, kinds):
        self.kinds = kinds

    async def run(self, session, model_id, effort, ctx, command=None):
        for k in self.kinds:
            ok = await ctx.approve(f"do {k}", "details", k)
            yield {"type": "text", "text": f"{k}={ok};"}


def run_api(tmp_path, kinds, policy, lookup=None, timeout=0.2):
    r = make_runner(tmp_path, ApprovingAgent(kinds))
    r.approval_timeout = timeout
    key = {"id": "k1", "name": "script", "policy": policy}
    seen_pending = []

    async def go():
        q = r.start_chat("api-1", "go", "m1", source="api", key=key,
                         key_lookup=lookup or (lambda kid: key))
        out = []
        while (ev := await q.get()) is not None:
            if ev["type"] == "approval":
                seen_pending.append(dict(r.pending))
            out.append(ev)
        return "".join(e["text"] for e in out if e["type"] == "text")

    return asyncio.run(go()), seen_pending, r


def test_deny_policy_never_asks(tmp_path):
    text, pending, _ = run_api(tmp_path, ["write", "command"], "deny")
    assert text == "write=False;command=False;" and pending == []


def test_trusted_allows_write_but_asks_for_delete(tmp_path):
    text, pending, r = run_api(tmp_path, ["write", "delete"], "trusted")
    assert text == "write=True;delete=False;"              # nobody answered the delete in time
    assert len(pending) == 1 and list(pending[0].values())[0]["kind"] == "delete"
    assert r.pending == {}                                   # cleaned up after the timeout


def test_revoked_key_is_refused_mid_run(tmp_path):
    text, pending, _ = run_api(tmp_path, ["write"], "trusted", lookup=lambda kid: None)
    assert text == "write=False;" and pending == []


def test_watchers_see_every_chats_events_and_how_long_a_reply_took(tmp_path):
    r = make_runner(tmp_path, FakeAgent([{"type": "text", "text": "Hel"}]))
    seen = []
    r.watchers.append(lambda sid, ev: seen.append((sid, ev["type"])))
    r.watchers.append(lambda sid, ev: 1 / 0)               # a broken watcher never breaks a chat

    async def go():
        return await drain(r.start_chat("chat1", "hello", "m1"))

    evs = asyncio.run(go())
    assert ("chat1", "text") in seen and any(e["type"] == "text" for e in evs)
    end = [ev for sid, ev in [(s, e) for s, e in seen] if ev == "run_end"]
    assert end, seen


def test_run_end_carries_the_model_title_time_and_reply(tmp_path):
    r = make_runner(tmp_path, FakeAgent([{"type": "text", "text": "Hel"}]))
    got = []
    r.watchers.append(lambda sid, ev: got.append(ev) if ev["type"] == "run_end" else None)
    async def go():
        return await drain(r.start_chat("chat1", "make a shop", "m1"))

    asyncio.run(go())
    ev = got[0]
    assert ev["model"] == "M1" and ev["title"] == "make a shop" and ev["text"] == "hi" and ev["seconds"] >= 0
