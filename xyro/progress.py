"""Progress reporting: llama-server's own numbers, turned into events for the site."""
from __future__ import annotations

import asyncio
import json
import time
from typing import AsyncIterator


def parse_load_event(line: str) -> dict | None:
    """One SSE line from llama-server's /models/sse -> load progress, 'loaded', or None."""
    if not line.startswith("data:"):
        return None
    try:
        msg = json.loads(line[5:].strip())
    except json.JSONDecodeError:
        return None
    data = msg.get("data") if isinstance(msg, dict) else None
    if not isinstance(data, dict):
        return None
    if data.get("status") == "loaded":
        return {"loaded": True}
    prog = data.get("progress")
    if data.get("status") == "loading" and isinstance(prog, dict) and "value" in prog:
        return {"stage": str(prog.get("current", "")), "fraction": float(prog["value"])}
    return None


def reading_event(p: dict) -> dict:
    """llama-server's prompt_progress -> how far through the prompt it is, and time left."""
    total, cache, processed = int(p.get("total", 0)), int(p.get("cache", 0)), int(p.get("processed", 0))
    time_ms = float(p.get("time_ms", 0))
    eta = (total - processed) * time_ms / 1000 / (processed - cache) if processed > cache else None
    return {"type": "reading", "processed": processed, "total": total, "cached": cache, "eta_s": eta}


def speed_event(t: dict) -> dict | None:
    """llama-server's per-token timings -> writing speed, once it has a real rate."""
    tps = float(t.get("predicted_per_second") or 0)
    if int(t.get("predicted_n") or 0) < 2 or tps <= 0:
        return None
    return {"type": "speed", "tps": round(tps, 1)}


async def _cancel_and_wait(task: asyncio.Future) -> None:
    """Cancel `task` and let it finish; its own error or cancellation is dropped, ours is not."""
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        me = asyncio.current_task()
        if me is not None and me.cancelling():   # we are being cancelled too: pass it on
            raise
    except Exception:
        pass


async def until_stopped(source, stop: asyncio.Event | None) -> AsyncIterator:
    """Yield from `source` until it ends or `stop` is set; stopping does not wait for the next item.

    A model reading a long prompt can send nothing for minutes, so checking a flag between items
    is not enough: this races each item against the stop signal and closes the source when it fires.
    """
    it = source.__aiter__()
    if stop is None:
        async for item in it:
            yield item
        return
    stopper = asyncio.ensure_future(stop.wait())
    nxt: asyncio.Future | None = None
    try:
        while True:
            nxt = asyncio.ensure_future(it.__anext__())
            done, _ = await asyncio.wait({nxt, stopper}, return_when=asyncio.FIRST_COMPLETED)
            if nxt not in done:          # Stop pressed while waiting (the finally ends the read)
                return
            try:
                item = nxt.result()
            except StopAsyncIteration:
                return
            nxt = None
            yield item
    finally:
        stopper.cancel()
        if nxt is not None and not nxt.done():
            await _cancel_and_wait(nxt)
        aclose = getattr(it, "aclose", None)
        if aclose is not None:
            try:
                await aclose()
            except Exception:
                pass


async def wait_or_stop(aw, stop: asyncio.Event | None, timeout: float | None = None) -> str:
    """Wait for `aw`: returns "done", "stopped" (Stop pressed) or "timeout". `aw` is cancelled unless done
    (also when the caller itself is cancelled); a failure inside it is re-raised."""
    task = asyncio.ensure_future(aw)
    waiters = {task}
    stopper = asyncio.ensure_future(stop.wait()) if stop is not None else None
    if stopper is not None:
        waiters.add(stopper)
    try:
        done, _ = await asyncio.wait(waiters, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        task.cancel()
        raise
    finally:
        if stopper is not None:
            stopper.cancel()
    if task in done:
        task.result()
        return "done"
    await _cancel_and_wait(task)
    return "stopped" if stopper in done else "timeout"


def kill_tree(pid: int) -> None:
    """End a process and everything it started (PowerShell runs programs as children)."""
    import subprocess
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


async def with_heartbeats(queue: asyncio.Queue, interval: float) -> AsyncIterator:
    """Yield queue items until None; when nothing arrives for `interval` s, yield a heartbeat."""
    start = time.monotonic()
    while True:
        try:
            item = await asyncio.wait_for(queue.get(), timeout=interval)
        except TimeoutError:
            yield {"type": "heartbeat", "elapsed": round(time.monotonic() - start, 1)}
            continue
        if item is None:
            return
        yield item
