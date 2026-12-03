"""The Stop button must stop quickly: mid-reply, mid-tool, and while a model loads."""
import asyncio
import sys
import time
from pathlib import Path

from xyro.config import Config, ModelSpec
from xyro.progress import until_stopped
from xyro.tools import system
from xyro.tools.base import ToolContext


def make_ctx(tmp_path, stop):
    async def approve(*a):
        return True

    async def emit(ev):
        pass

    ws = tmp_path / "Xyro Files"
    ws.mkdir(exist_ok=True)
    return ToolContext(cfg=Config(workspace=ws), session={}, approve=approve, emit=emit, stop_event=stop)


def test_until_stopped_ends_a_silent_stream_at_once():
    async def silent():                     # a model reading a long prompt sends nothing for minutes
        yield "first"
        await asyncio.sleep(60)
        yield "never"

    async def go():
        stop = asyncio.Event()
        asyncio.get_running_loop().call_later(0.3, stop.set)
        got, t = [], time.monotonic()
        async for item in until_stopped(silent(), stop):
            got.append(item)
        return got, time.monotonic() - t

    got, took = asyncio.run(go())
    assert got == ["first"] and took < 2


def test_until_stopped_passes_everything_when_not_stopped():
    async def three():
        for i in range(3):
            yield i

    async def go():
        return [x async for x in until_stopped(three(), asyncio.Event())]

    assert asyncio.run(go()) == [0, 1, 2]


def test_stop_kills_a_running_command(tmp_path):
    async def go():
        stop = asyncio.Event()
        ctx = make_ctx(tmp_path, stop)
        asyncio.get_running_loop().call_later(1.0, stop.set)
        t = time.monotonic()
        r = await system.run_command(ctx, "Start-Sleep 60", timeout_seconds=120)
        return r, time.monotonic() - t

    r, took = asyncio.run(go())
    assert took < 8 and r.is_error and "stopped" in r.text.lower()


def test_stop_kills_a_media_creator(tmp_path):
    from xyro.tools import media

    async def go():
        stop = asyncio.Event()
        ctx = make_ctx(tmp_path, stop)
        asyncio.get_running_loop().call_later(1.0, stop.set)
        t = time.monotonic()
        code, out = await media._run(ctx, [sys.executable, "-c", "import time; time.sleep(60)"], "Image", 120)
        return code, out, time.monotonic() - t

    code, out, took = asyncio.run(go())
    assert took < 8 and code != 0 and "stopped" in out.lower()


def test_runner_stop_fires_the_event(tmp_path):
    from xyro.runner import Runner

    class Agent:
        async def run(self, session, model_id, effort, ctx, command=None):
            await ctx.stop_event.wait()          # a long step that only ends on Stop
            yield {"type": "text", "text": "stopped"}

    cfg = Config(workspace=tmp_path / "ws")
    cfg.models["m"] = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "x", kind="moe", role="", ctx=4096)
    r = Runner(cfg, models=None, agent=Agent())

    async def go():
        q = r.start_chat("chat1", "hi", "m")
        asyncio.get_running_loop().call_later(0.2, r.stop, "chat1")
        t = time.monotonic()
        while await q.get() is not None:
            pass
        return time.monotonic() - t

    assert asyncio.run(go()) < 2


def test_stop_while_a_model_loads(tmp_path):
    from xyro.agent import Agent

    class SlowModels:
        base_url = "http://127.0.0.1:1"
        progress = {"state": "loading", "stage": "text_model", "fraction": 0.1, "elapsed": 1.0}

        async def ensure(self, model_id):
            await asyncio.sleep(60)

    cfg = Config(workspace=tmp_path / "ws")
    cfg.workspace.mkdir(parents=True)
    cfg.models["m"] = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "x", kind="moe", role="", ctx=4096)

    async def go():
        stop = asyncio.Event()
        ctx = make_ctx(tmp_path, stop)
        session = {"id": "s", "messages": [{"role": "user", "content": "hi"}]}
        asyncio.get_running_loop().call_later(0.5, stop.set)
        t = time.monotonic()
        events = [ev async for ev in Agent(cfg, SlowModels()).run(session, "m", "low", ctx)]
        return events, time.monotonic() - t

    events, took = asyncio.run(go())
    assert took < 4 and any("Stopped" in str(e.get("text", "")) for e in events)


def test_wait_or_stop_cancels_its_work_when_the_caller_is_cancelled():
    from xyro.progress import wait_or_stop

    async def go():
        work_cancelled = asyncio.Event()

        async def work():
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                work_cancelled.set()
                raise

        caller = asyncio.ensure_future(wait_or_stop(work(), asyncio.Event(), 60))
        await asyncio.sleep(0.1)
        caller.cancel()
        try:
            await caller
        except asyncio.CancelledError:
            pass
        await asyncio.sleep(0.05)
        return work_cancelled.is_set(), caller.cancelled()

    assert asyncio.run(go()) == (True, True)


def test_media_skips_reloading_the_chat_model_after_stop(tmp_path):
    from xyro.tools import media

    class Models:
        resumed = []
        async def pause(self): return "xyro"
        async def resume(self, m): self.resumed.append(m)

    async def go():
        stop = asyncio.Event()
        ctx = make_ctx(tmp_path, stop)
        ctx.models = Models()
        asyncio.get_running_loop().call_later(0.5, stop.set)
        await media._run(ctx, [sys.executable, "-c", "import time; time.sleep(60)"], "Image", 120)
        return ctx.models.resumed

    assert asyncio.run(go()) == []      # the next message loads the model anyway; Stop shouldn't wait for it
