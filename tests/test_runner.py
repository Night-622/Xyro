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
