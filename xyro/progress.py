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
