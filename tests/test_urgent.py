"""/urgent: stop what's running (its reply so far is kept) and go first, ahead of the queue."""
import asyncio

from tests.test_runner import drain, make_runner


class SlowAgent:
    """Writes a word, then works until stopped (like a long tool run)."""
    async def run(self, session, model_id, effort, ctx, command=None):
        yield {"type": "text", "text": "working"}
        await ctx.stop_event.wait()
        session["messages"].append({"role": "assistant", "content": "working"})


def test_interrupt_stops_every_running_chat_and_keeps_its_reply(tmp_path):
    r = make_runner(tmp_path, SlowAgent())

    async def go():
        q = r.start_chat("busy1", "long job", "m1")
        task = asyncio.create_task(drain(q))
        await asyncio.sleep(0.05)
        assert r.active
        ok = await r.interrupt(timeout=5)
        return ok, await task

    ok, evs = asyncio.run(go())
    assert ok and not r.active
    assert any(e.get("text") == "working" for e in evs)
    s = r.session("busy1")
    assert s["ui"][-1]["role"] == "assistant"            # its answer so far was saved


def test_chat_counts_as_running_until_its_reply_is_saved(tmp_path):
    """A message sent right after Stop must come after the stopped reply, never in the middle of it."""
    r = make_runner(tmp_path, SlowAgent())

    async def go():
        q = r.start_chat("c", "first", "m1")
        task = asyncio.create_task(drain(q))
        await asyncio.sleep(0.05)
        await r.interrupt(timeout=5)
        await task
        r.agent = type("Quick", (), {"run": _quick})()
        await drain(r.start_chat("c", "second", "m1"))

    asyncio.run(go())
    roles = [(u["role"], u.get("text")) for u in r.session("c")["ui"]]
    assert roles == [("user", "first"), ("assistant", None), ("user", "second"), ("assistant", None)]


async def _quick(session, model_id, effort, ctx, command=None):
    yield {"type": "text", "text": "ok"}
    session["messages"].append({"role": "assistant", "content": "ok"})


def test_queue_waits_while_an_urgent_message_is_starting(tmp_path):
    r = make_runner(tmp_path, type("Quick", (), {"run": _quick})())

    async def go():
        r._queue.append({"sid": "queued", "message": "later", "model": "m1"})
        r._urgent = 1
        loop = asyncio.create_task(r._process_queue())   # waits: the urgent one goes first
        await asyncio.sleep(0.3)
        assert r._queue and "queued" not in r.sessions
        q = r.start_chat("urgent", "now", "m1")
        r._urgent = 0
        await drain(q)
        await asyncio.wait_for(loop, 5)
        for _ in range(50):
            if not r.active and "queued" in r.sessions and r.session("queued")["ui"][-1]["role"] == "assistant":
                break
            await asyncio.sleep(0.05)

    asyncio.run(go())
    assert not r._queue
    assert r.session("queued")["ui"][0]["text"] == "later"


def test_urgent_is_a_slash_command():
    import subprocess
    out = subprocess.run(["node", "--input-type=module", "-e",
                          "import {parseSlash, SLASH_HELP} from './web/slash.js';"
                          "console.log(JSON.stringify(parseSlash('/urgent use the other folder')),"
                          " SLASH_HELP.includes('/urgent'), JSON.stringify(parseSlash('/urgently')))"],
                         capture_output=True, text=True, check=True).stdout
    assert '{"action":"urgent","arg":"","rest":"use the other folder"}' in out
    assert "true" in out and '"action":"unknown"' in out
