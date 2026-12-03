"""Turning llama-server's progress reports into events for the site."""
import asyncio
import json

from xyro.progress import parse_load_event, reading_event, with_heartbeats


def sse(payload: dict) -> str:
    return "data: " + json.dumps(payload)


def test_parse_load_progress():
    line = sse({"model": "m", "event": "status_change", "data": {
        "status": "loading", "progress": {"stages": ["text_model"], "current": "text_model", "value": 0.42}}})
    assert parse_load_event(line) == {"stage": "text_model", "fraction": 0.42}


def test_parse_loaded():
    assert parse_load_event(sse({"model": "m", "event": "status_change", "data": {"status": "loaded"}})) == {"loaded": True}


def test_parse_ignores_other_lines():
    assert parse_load_event(": ping") is None
    assert parse_load_event("") is None
    assert parse_load_event("data: not json") is None
    assert parse_load_event(sse({"model": "m", "event": "status_change", "data": {"status": "loading"}})) is None


def test_reading_eta():
    ev = reading_event({"total": 3400, "cache": 0, "processed": 1700, "time_ms": 10000})
    assert ev == {"type": "reading", "processed": 1700, "total": 3400, "cached": 0, "eta_s": 10.0}


def test_reading_fully_cached_has_no_eta():
    ev = reading_event({"total": 3400, "cache": 3400, "processed": 3400, "time_ms": 5})
    assert ev["eta_s"] is None and ev["cached"] == 3400


def test_heartbeat_fills_silence():
    async def go():
        q: asyncio.Queue = asyncio.Queue()

        async def feed():
            await q.put("a")
            await asyncio.sleep(0.25)
            await q.put("b")
            await q.put(None)

        asyncio.create_task(feed())
        return [x async for x in with_heartbeats(q, 0.1)]

    out = asyncio.run(go())
    assert out[0] == "a" and out[-1] == "b"
    beats = [x for x in out if isinstance(x, dict) and x.get("type") == "heartbeat"]
    assert beats and all(b["elapsed"] >= 0 for b in beats)


def test_speed_waits_for_a_real_rate():
    from xyro.progress import speed_event
    assert speed_event({"predicted_n": 1, "predicted_per_second": 0.0}) is None
    assert speed_event({}) is None
    assert speed_event({"predicted_n": 12, "predicted_per_second": 41.26}) == {"type": "speed", "tps": 41.3}
