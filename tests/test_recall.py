"""Recall: Xyro's searchable archive on disk (its "HDD"); compressed when a chat isn't in use."""
import asyncio
import os
import time

from xyro.recall import Recall, query_words


def test_what_goes_in_can_be_found_again(tmp_path):
    r = Recall(tmp_path)
    r.add("c1", "Shop UI", "assistant", "The shop uses amber #f5a524 on charcoal, with rounded 12px cards.")
    r.add("c2", "Jump bug", "user", "The double jump fires twice because the input isn't debounced.")
    hits = r.search("what colour was the shop accent amber?")
    assert hits and hits[0]["chat"] == "c1" and "amber" in hits[0]["text"] and hits[0]["title"] == "Shop UI"
    assert r.search("nothing about this here zebra") == []


def test_long_text_is_split_into_pieces(tmp_path):
    r = Recall(tmp_path)
    r.add("c1", "t", "tool", ("alpha " * 400) + "needle " + ("omega " * 400))
    hits = r.search("needle omega")
    assert hits and len(hits[0]["text"]) <= 1600


def test_idle_chats_are_compressed_and_still_searchable(tmp_path):
    r = Recall(tmp_path)
    r.add("c1", "Shop", "assistant", "amber accent with charcoal background for the shop")
    hot = tmp_path / "chats" / "c1.jsonl"
    old = time.time() - 3600
    os.utime(hot, (old, old))
    assert r.compress_idle(300, active=set()) == 1
    assert not hot.exists() and (tmp_path / "chats" / "c1.jsonl.zst").exists()
    assert r.search("amber charcoal")[0]["chat"] == "c1"            # unpacked on the fly
    r.add("c1", "Shop", "user", "make the buttons bigger please")    # in use again: unpacked
    assert hot.exists() and not (tmp_path / "chats" / "c1.jsonl.zst").exists()
    assert len(r.search("amber charcoal buttons bigger")) >= 1


def test_chats_in_use_are_not_compressed(tmp_path):
    r = Recall(tmp_path)
    r.add("c1", "t", "user", "running chat text here")
    old = time.time() - 3600
    os.utime(tmp_path / "chats" / "c1.jsonl", (old, old))
    assert r.compress_idle(300, active={"c1"}) == 0


def test_search_can_leave_out_a_chat_and_forget_one(tmp_path):
    r = Recall(tmp_path)
    r.add("c1", "a", "user", "neon obby lobby design with purple glow")
    r.add("c2", "b", "user", "neon obby lobby layout notes purple")
    assert {h["chat"] for h in r.search("neon obby lobby purple", exclude="c1")} == {"c2"}
    r.forget("c2")
    assert {h["chat"] for h in r.search("neon obby lobby purple")} == {"c1"}


def test_query_words_drop_filler():
    assert query_words("What did we decide about the jump height?") == ["decide", "jump", "height"]


# --- in real chats -----------------------------------------------------------------------------------
from xyro.config import Config, ModelSpec  # noqa: E402
from xyro.runner import Runner  # noqa: E402


class Echo:
    def __init__(self, reply):
        self.reply = reply

    async def run(self, session, model_id, effort, ctx, command=None):
        yield {"type": "text", "text": self.reply}
        session["messages"].append({"role": "assistant", "content": self.reply})


def runner(tmp_path, reply):
    cfg = Config(workspace=tmp_path / "ws")
    cfg.models["m"] = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "x", kind="moe", role="", ctx=4096)
    r = Runner(cfg, models=None, agent=Echo(reply))
    r.recall = Recall(tmp_path / "recall")
    return r


def chat(r, sid, text):
    async def go():
        q = r.start_chat(sid, text, "m")
        while await q.get() is not None:
            pass
    asyncio.run(go())


def test_finished_turns_are_archived_and_come_back_in_another_chat(tmp_path):
    r = runner(tmp_path, "Use amber #f5a524 as the shop accent on charcoal cards.")
    chat(r, "c1", "pick colours for the shop page")
    assert r.recall.search("amber shop accent")[0]["chat"] == "c1"
    chat(r, "c2", "make the inventory page match the shop accent colours")
    note = r.sessions["c2"].get("recall_note", "")
    assert "amber" in note and "pick colours for the shop page" in note           # from chat c1, with its title


def test_the_recall_note_rides_on_the_last_message_only(tmp_path):
    from xyro.prompt import build_messages
    cfg = Config(workspace=tmp_path / "ws")
    cfg.models["m"] = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "x", kind="moe", role="", ctx=4096)
    session = {"messages": [{"role": "user", "content": "first"}, {"role": "assistant", "content": "ok"},
                            {"role": "user", "content": "second"}], "recall_note": "[From earlier: amber]"}
    msgs = build_messages(cfg, "m", session)
    assert "amber" in msgs[-1]["content"] and "amber" not in msgs[1]["content"]
    assert session["messages"][-1]["content"] == "second"                          # the chat itself unchanged


def test_the_recall_tool_searches_the_archive(tmp_path, monkeypatch):
    from xyro import recall as R
    from xyro.tools import system
    from xyro.tools.base import ToolContext
    store = Recall(tmp_path / "recall")
    store.add("c9", "Jump", "assistant", "We set the jump height to 7.2 studs and gravity to 196.2.")
    monkeypatch.setattr(R, "ARCHIVE", store)

    async def approve(*a): return True
    async def emit(ev): pass
    ctx = ToolContext(cfg=Config(workspace=tmp_path / "ws"), session={}, approve=approve, emit=emit)
    out = asyncio.run(system.recall(ctx, "jump height gravity"))
    assert "7.2 studs" in out.text and "Jump" in out.text
    monkeypatch.setattr(R, "ARCHIVE", None)
    assert asyncio.run(system.recall(ctx, "x")).is_error


def test_the_tests_use_a_throwaway_archive():
    import xyro.server as srv
    assert "xyro-recall-tests-" in str(srv.ARCHIVE.root)


def test_the_first_import_runs_once_even_if_something_got_in_first(tmp_path):
    r = Recall(tmp_path)
    r.add("live", "t", "user", "a chat that started before the import")
    assert not r.imported()
    r.mark_imported()
    assert r.imported() and Recall(tmp_path).imported()
