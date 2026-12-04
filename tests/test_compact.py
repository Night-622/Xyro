"""Shrinking long chats without breaking tool-call pairs, and without re-summarising summaries."""
from xyro.compact import SUMMARY_TAG, split_for_compaction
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


def tool(cid, text="ok"):
    return {"role": "tool", "tool_call_id": cid, "content": text}


def paired(recent):
    ids = {m["tool_call_id"] for m in recent if m["role"] == "tool"}
    called = {c["id"] for m in recent if m.get("tool_calls") for c in m["tool_calls"]}
    return ids <= called


def test_split_keeps_tool_pairs():
    msgs = [u("q1"), a("", ["c1"]), tool("c1", "x" * 3000), a("done 1"),
            u("q2"), a("", ["c2"]), tool("c2", "y" * 3000), a("done 2"),
            u("q3"), a("", ["c3"]), tool("c3", "z" * 100), a("done 3")]
    old, recent = split_for_compaction(msgs, keep_chars=500)
    assert old and recent and old + recent == msgs
    assert recent[0]["role"] != "tool" and paired(recent)


def test_split_short_chat_keeps_everything():
    msgs = [u("q1"), a("a1"), u("q2"), a("a2")]
    assert split_for_compaction(msgs, keep_chars=10_000) == ([], msgs)


def test_cut_inside_one_long_turn():
    # One request that made many tool calls: the only user message is the first one.
    msgs = [u("research this")]
    for i in range(6):
        msgs += [a("", [f"c{i}"]), tool(f"c{i}", "r" * 2000)]
    old, recent = split_for_compaction(msgs, keep_chars=4500)
    assert old and recent and paired(recent) and recent[0]["role"] == "assistant"


def test_no_recompaction_of_a_lone_summary():
    # The only possible cut leaves just the earlier summary as "old": summarising it again would loop.
    msgs = [u(f"{SUMMARY_TAG}\n- goal: an obby"), a("", ["c1"]), tool("c1", "x" * 5000)]
    old, recent = split_for_compaction(msgs, keep_chars=1000)
    assert old == [] and recent == msgs


def test_effective_ctx_is_the_models_own_setting(tmp_path):
    # streamed models used to be capped at 8k; each model's setting now says (measured per model)
    s = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "m.gguf", kind="moe-streamed", role="", ctx=65536)
    assert effective_ctx(s) == 65536
