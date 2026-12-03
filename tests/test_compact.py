"""Shrinking long chats without breaking tool-call pairs."""
from pathlib import Path

from xyro.compact import split_for_compaction
from xyro.config import ModelSpec
from xyro.models import effective_ctx


def u(t):
    return {"role": "user", "content": t}


def a(t, calls=None):
    m = {"role": "assistant", "content": t}
    if calls:
        m["tool_calls"] = [{"id": c, "type": "function", "function": {"name": "read_file", "arguments": "{}"}}
                           for c in calls]
    return m


def tool(cid):
    return {"role": "tool", "tool_call_id": cid, "content": "ok"}


def test_split_keeps_tool_pairs():
    msgs = [u("q1"), a("", ["c1"]), tool("c1"), a("done 1"),
            u("q2"), a("", ["c2"]), tool("c2"), a("done 2"),
            u("q3"), a("", ["c3"]), tool("c3"), a("done 3")]
    old, recent = split_for_compaction(msgs, keep_user_turns=2)
    assert old == msgs[:4] and recent == msgs[4:]
    assert recent[0]["role"] == "user"
    ids = {m["tool_call_id"] for m in recent if m["role"] == "tool"}
    called = {c["id"] for m in recent if m.get("tool_calls") for c in m["tool_calls"]}
    assert ids <= called


def test_split_short_chat_keeps_everything():
    msgs = [u("q1"), a("a1"), u("q2"), a("a2")]
    assert split_for_compaction(msgs, keep_user_turns=2) == ([], msgs)


def test_effective_ctx_caps_streamed_models(tmp_path):
    s = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "m.gguf", kind="moe-streamed", role="", ctx=32768)
    assert effective_ctx(s) == 8192
    s.kind = "moe"
    assert effective_ctx(s) == 32768
