"""Long chats must shrink before they overflow the model's memory, even when one tool result is huge."""
import asyncio
import json

from xyro import agent as A


def test_the_estimate_counts_what_was_added_since_the_last_measurement():
    session = {"messages": [{"role": "user", "content": "x" * 300}], "ctx_used": 11830}
    session["ctx_msgs"] = len(session["messages"])
    assert A.estimate_tokens(session) == 11830
    session["messages"].append({"role": "tool", "tool_call_id": "c", "content": "y" * 46700})   # a big file read
    assert A.estimate_tokens(session) > 0.75 * 16384                                            # time to shrink
    fresh = {"messages": [{"role": "user", "content": "z" * 3000}]}                              # never measured
    assert A.estimate_tokens(fresh) >= 1000


def test_one_tool_result_can_use_at_most_a_quarter_of_the_memory():
    short = "hello"
    assert A.fit_tool_result(short, 16384) == short
    long = "line\n" * 20000                                       # 100k characters
    cut = A.fit_tool_result(long, 16384)
    assert len(cut) <= 16384 * 3 // 4 + 400
    assert "cut" in cut and "offset" in cut                       # tells the model how to read the rest
    assert cut.startswith("line") and cut.rstrip().endswith("line")


# --- the loop: shrink and retry when the model still says it's too long ---------------------------
class FakeModels:
    base_url = "http://fake-model"
    progress = {"state": "ready", "stage": "", "fraction": 1.0, "elapsed": 0.0}

    async def ensure(self, model_id):
        pass

    async def restore_prompt(self, key):
        return False

    async def save_prompt(self, key):
        pass


def fake_client(replies, seen):
    class Resp:
        def __init__(self, body):
            self.body = body

        async def __aenter__(self):
            seen.append(self.body)
            r = replies.pop(0)
            self.status_code, self.lines, self.raw = r.get("status", 200), r.get("lines", []), r.get("raw", b"")
            return self

        async def __aexit__(self, *a):
            return False

        async def aread(self):
            return self.raw

        async def aiter_lines(self):
            for line in self.lines:
                yield line

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def stream(self, method, url, json=None):
            return Resp(json)

    return Client


def test_too_long_for_the_model_shrinks_the_chat_and_tries_again(tmp_path, monkeypatch):
    from xyro.config import Config, ModelSpec
    from xyro.tools.base import ToolContext
    cfg = Config(workspace=tmp_path / "ws")
    cfg.workspace.mkdir(parents=True)
    cfg.models["m"] = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "x", kind="dense", role="", ctx=16384)
    too_long = json.dumps({"error": {"code": 400, "type": "exceed_context_size_error",
                                     "message": "request (31374 tokens) exceeds the available context size (16384 tokens)"}})
    ok = ["data: " + json.dumps({"choices": [{"delta": {"content": "Fits now."}}]}), "data: [DONE]"]
    replies, seen = [{"status": 400, "raw": too_long.encode()}, {"lines": ok}], []
    monkeypatch.setattr(A.httpx, "AsyncClient", fake_client(replies, seen))
    shrunk = []

    async def fake_compact(base_url, session, limit, force=False):
        shrunk.append(force)
        session["messages"] = session["messages"][-1:]
        return "summary"
    monkeypatch.setattr(A, "compact", fake_compact)

    async def approve(*a): return True
    async def emit(ev): pass
    session = {"id": "s", "messages": [{"role": "user", "content": "old " * 100}, {"role": "user", "content": "hi"}]}
    ctx = ToolContext(cfg=cfg, session=session, approve=approve, emit=emit)

    async def go():
        return [ev async for ev in A.Agent(cfg, FakeModels()).run(session, "m", "low", ctx)]

    evs = asyncio.run(go())
    assert shrunk and len(seen) == 2                                  # shrank, then asked again
    assert not any(e["type"] == "error" for e in evs)
    assert "Fits now." in "".join(e.get("text", "") for e in evs if e["type"] == "text")


# --- a tool call cut off mid-way (the reply ran out of room) -------------------------------------
def test_a_cut_off_tool_call_is_never_kept_and_the_model_is_told(tmp_path, monkeypatch):
    from xyro.config import Config, ModelSpec
    from xyro.tools.base import ToolContext
    cfg = Config(workspace=tmp_path / "ws")
    cfg.workspace.mkdir(parents=True)
    cfg.models["m"] = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "x", kind="dense", role="", ctx=16384)
    cut = '{"name": "Hero", "html": "<!DOCTYPE html><html><head><style>:root { --bg: #0d1117'
    call = "data: " + json.dumps({"choices": [{"delta": {"tool_calls": [
        {"index": 0, "id": "c1", "function": {"name": "write_file", "arguments": cut}}]}}]})
    end = "data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "length"}]})
    ok = ["data: " + json.dumps({"choices": [{"delta": {"content": "I'll send it in parts."}}]}), "data: [DONE]"]
    replies, seen = [{"lines": [call, end, "data: [DONE]"]}, {"lines": ok}], []
    monkeypatch.setattr(A.httpx, "AsyncClient", fake_client(replies, seen))

    async def approve(*a): return True
    async def emit(ev): pass
    session = {"id": "s", "messages": [{"role": "user", "content": "design my site"}]}
    ctx = ToolContext(cfg=cfg, session=session, approve=approve, emit=emit)

    async def go():
        return [ev async for ev in A.Agent(cfg, FakeModels()).run(session, "m", "low", ctx)]

    asyncio.run(go())
    stored = [tc for m in session["messages"] for tc in m.get("tool_calls") or []]
    for tc in stored:
        json.loads(tc["function"]["arguments"])                        # always valid JSON in the history
    told = next(m["content"] for m in session["messages"] if m.get("role") == "tool")
    assert "cut off" in told and "parts" in told
    # the second request must not carry the broken text
    assert cut not in json.dumps(seen[1]["messages"])


def test_old_chats_with_a_broken_tool_call_are_repaired_when_sent(tmp_path):
    from xyro.config import Config, ModelSpec
    from xyro.prompt import build_messages
    cfg = Config(workspace=tmp_path / "ws")
    cfg.models["m"] = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "x", kind="dense", role="", ctx=16384)
    session = {"messages": [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "design_frame", "arguments": '{"html": "<html'}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "Arguments were not valid JSON"}]}
    msgs = build_messages(cfg, "m", session)
    args = msgs[2]["tool_calls"][0]["function"]["arguments"]
    assert json.loads(args) == {}
    assert session["messages"][1]["tool_calls"][0]["function"]["arguments"] == '{"html": "<html'   # chat file untouched


def run_with(tmp_path, monkeypatch, models, can_reload=True):
    from xyro.config import Config, ModelSpec
    from xyro.tools.base import ToolContext
    cfg = Config(workspace=tmp_path / "ws")
    cfg.workspace.mkdir(parents=True, exist_ok=True)
    cfg.models["m"] = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "x", kind="dense", role="",
                                ctx=16384, max_ctx=65536)
    ok = ["data: " + json.dumps({"choices": [{"delta": {"content": "done"}}]}), "data: [DONE]"]
    monkeypatch.setattr(A.httpx, "AsyncClient", fake_client([{"lines": ok}], []))
    shrunk = []

    async def fake_compact(base_url, session, limit, force=False):
        shrunk.append(limit)
        return "summary"
    monkeypatch.setattr(A, "compact", fake_compact)

    async def approve(*a): return True
    async def emit(ev): pass
    session = {"id": "s", "messages": [{"role": "user", "content": "x" * 40000}]}     # ~13k tokens: over 75% of 16k
    ctx = ToolContext(cfg=cfg, session=session, approve=approve, emit=emit,
                      can_reload=(lambda: can_reload))

    async def go():
        return [ev async for ev in A.Agent(cfg, models).run(session, "m", "low", ctx)]
    return asyncio.run(go()), shrunk


class GrowingModels(FakeModels):
    def __init__(self):
        self.grown, self.grew = set(), []

    def ctx_size(self, model_id, spec):
        return spec.max_ctx if model_id in self.grown else spec.ctx

    def can_grow(self, spec):
        return bool(spec.max_ctx) and spec.id not in self.grown and spec.max_ctx > spec.ctx

    async def grow(self, model_id):
        self.grown.add(model_id)
        self.grew.append(model_id)
        return True


def test_a_full_chat_gets_more_memory_instead_of_a_summary(tmp_path, monkeypatch):
    models = GrowingModels()
    evs, shrunk = run_with(tmp_path, monkeypatch, models)
    assert models.grew == ["m"] and shrunk == []
    assert any("more memory" in str(e.get("text", "")) for e in evs if e["type"] == "status")


def test_no_growing_while_another_chat_runs(tmp_path, monkeypatch):
    models = GrowingModels()
    evs, shrunk = run_with(tmp_path, monkeypatch, models, can_reload=False)
    assert models.grew == [] and shrunk == [16384]                         # summarised as before
