"""One approval per task: what an approved plan allows."""
import os
from pathlib import Path

from xyro import grants as G


def test_folders_come_from_backticks_and_brackets(tmp_path):
    game = tmp_path / "Project 10"
    game.mkdir()
    other = tmp_path / "apex racing"
    other.mkdir()
    plan = (f"1. Edit the jump script in `{game}`\n"
            f"2. Copy the logo from **apex-racing-game** ({other})\n"
            "3. Run the tests")
    got = G.parse_plan(plan)
    assert {Path(f) for f in got["folders"]} == {game.resolve(), other.resolve()}
    assert got["self"] is False


def test_only_a_bold_mention_of_xyro_itself_allows_self_changes():
    assert G.parse_plan("Change **Xyro itself**: the approval code")["self"] is True
    assert G.parse_plan("Tidy the **Xyro structure**")["self"] is True
    assert G.parse_plan("Change Xyro itself (not bold)")["self"] is False
    assert G.parse_plan("Save it in **Xyro Files**")["self"] is False
    assert G.parse_plan("Make frames in **Xyro Design**")["self"] is False


def test_whole_drives_and_system_folders_are_never_granted(tmp_path):
    home = Path.home()
    plan = f"Work in `C:\\` and `C:\\Windows` and `{home}` and `C:\\Program Files`"
    assert G.parse_plan(plan)["folders"] == []


def test_a_new_folder_grants_only_itself_and_a_new_file_its_folder(tmp_path):
    new = tmp_path / "NewGame"
    assert G.parse_plan(f"Create `{new}`")["folders"] == [str(new.resolve())]   # not its parent
    assert G.parse_plan(f"Write `{tmp_path / 'notes.txt'}`")["folders"] == [str(tmp_path.resolve())]
    assert G.parse_plan(f"Write `{tmp_path / 'a' / 'b' / 'c.txt'}`")["folders"] == []   # its folder doesn't exist


def grant(tmp_path, auto=False, self_=False):
    proj = tmp_path / "proj"
    proj.mkdir(exist_ok=True)
    return {"folders": [str(proj.resolve())], "self": self_, "auto": auto}, proj


def test_a_normal_plan_covers_edits_and_commands_inside_it(tmp_path):
    g, proj = grant(tmp_path)
    assert G.covers(g, "write", proj / "src" / "a.lua")
    assert G.covers(g, "command", proj)
    assert not G.covers(g, "write", tmp_path / "elsewhere" / "a.lua")       # outside: ask again
    assert not G.covers(g, "delete", proj / "a.lua")                        # deletes still ask
    assert not G.covers(g, "mcp", None)
    assert not G.covers(g, "self_edit", None)
    assert not G.covers(g, "plan", None)                                    # a new plan always asks


def test_an_auto_plan_covers_more_but_not_xyro_itself_unless_named(tmp_path):
    g, proj = grant(tmp_path, auto=True)
    assert G.covers(g, "delete", proj / "old.lua") and G.covers(g, "mcp", None)
    assert not G.covers(g, "delete", tmp_path / "other.lua")
    assert not G.covers(g, "self_edit", None) and not G.covers(g, "skill", None)
    g2, _ = grant(tmp_path, auto=True, self_=True)
    assert G.covers(g2, "self_edit", None) and G.covers(g2, "skill", None)
    g3, _ = grant(tmp_path, auto=False, self_=True)
    assert not G.covers(g3, "self_edit", None)                              # self only in /auto


def test_no_grant_covers_nothing(tmp_path):
    assert not G.covers(None, "write", tmp_path / "a")
    assert not G.covers({}, "write", tmp_path / "a")


def test_paths_compare_without_case_and_tricks(tmp_path):
    g, proj = grant(tmp_path)
    assert G.covers(g, "write", Path(str(proj).upper()) / "a.lua")
    assert not G.covers(g, "write", proj / ".." / "escape.lua")
    sibling = Path(str(proj) + "-evil")
    assert not G.covers(g, "write", sibling / "a.lua")


# --- in a real chat ------------------------------------------------------------------------------
import asyncio  # noqa: E402

from xyro.config import Config, ModelSpec  # noqa: E402
from xyro.runner import Runner  # noqa: E402


class PlanAgent:
    """Submits a plan, then asks for a write inside it and one outside it."""
    def __init__(self, plan, inside, outside, auto_delete=None):
        self.plan, self.inside, self.outside, self.auto_delete = plan, inside, outside, auto_delete
        self.results = []

    async def run(self, session, model_id, effort, ctx, command=None):
        from xyro.tools import system
        r = await system.submit_plan(ctx, self.plan)
        self.results.append(("plan", not r.is_error))
        self.results.append(("inside", await ctx.approve("Write", str(self.inside), "write", self.inside)))
        if self.auto_delete is not None:
            self.results.append(("delete", await ctx.approve("Delete", str(self.auto_delete), "delete", self.auto_delete)))
        self.results.append(("outside", await ctx.approve("Write", str(self.outside), "write", self.outside)))
        yield {"type": "text", "text": "done"}
        session["messages"].append({"role": "assistant", "content": "done"})


def chat_runner(tmp_path, agent):
    cfg = Config(workspace=tmp_path / "ws")
    cfg.models["m"] = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "x", kind="moe", role="", ctx=4096)
    return Runner(cfg, models=None, agent=agent)


def drive(r, sid, text, answers, **kw):
    """Run one message; answer approval cards in order with `answers` (True/False)."""
    async def go():
        q = r.start_chat(sid, text, "m", **kw)
        seen = []
        while (ev := await q.get()) is not None:
            seen.append(ev)
            if ev["type"] == "approval":
                r.approvals[ev["id"]].set_result((answers.pop(0), False))
        return seen
    return asyncio.run(go())


def test_one_approval_then_actions_inside_the_plan_dont_ask(tmp_path):
    proj, other = tmp_path / "game", tmp_path / "other"
    proj.mkdir(), other.mkdir()
    agent = PlanAgent(f"Edit the scripts in `{proj}`", proj / "a.lua", other / "b.lua")
    r = chat_runner(tmp_path, agent)
    evs = drive(r, "c1", "fix my game", [True, False])          # approve the plan; deny the outside write
    cards = [e for e in evs if e["type"] == "approval"]
    assert [c["kind"] for c in cards] == ["plan", "write"]        # only the plan and the outside write asked
    assert agent.results == [("plan", True), ("inside", True), ("outside", False)]
    assert any(e["type"] == "approval_auto" and e.get("by") == "plan" for e in evs)
    assert any(e["type"] == "grant" for e in evs)


def test_a_new_message_ends_the_plan(tmp_path):
    proj, other = tmp_path / "game", tmp_path / "other"
    proj.mkdir(), other.mkdir()
    r = chat_runner(tmp_path, PlanAgent(f"Edit `{proj}`", proj / "a.lua", other / "b.lua"))
    drive(r, "c1", "first task", [True, False])
    assert r.sessions["c1"].get("grant")

    class Plain:
        async def run(self, session, model_id, effort, ctx, command=None):
            ok = await ctx.approve("Write", "x", "write", proj / "c.lua")
            yield {"type": "text", "text": str(ok)}
    r.agent = Plain()
    evs = drive(r, "c1", "another task", [False])
    assert [e["kind"] for e in evs if e["type"] == "approval"] == ["write"]   # asks again: new request


def test_auto_plans_cover_deletes_inside_them(tmp_path):
    proj, other = tmp_path / "game", tmp_path / "other"
    proj.mkdir(), other.mkdir()
    agent = PlanAgent(f"Clean up `{proj}`", proj / "a.lua", other / "b.lua", auto_delete=proj / "old.lua")
    r = chat_runner(tmp_path, agent)
    evs = drive(r, "c1", "tidy my game", [True, False], auto=True)
    assert [c["kind"] for c in evs if c["type"] == "approval"] == ["plan", "write"]
    assert ("delete", True) in agent.results


def test_without_auto_deletes_still_ask(tmp_path):
    proj, other = tmp_path / "game", tmp_path / "other"
    proj.mkdir(), other.mkdir()
    agent = PlanAgent(f"Clean up `{proj}`", proj / "a.lua", other / "b.lua", auto_delete=proj / "old.lua")
    r = chat_runner(tmp_path, agent)
    evs = drive(r, "c1", "tidy my game", [True, True, False])
    assert [c["kind"] for c in evs if c["type"] == "approval"] == ["plan", "delete", "write"]


def test_an_auto_task_tells_the_model_to_plan_first(tmp_path):
    r = chat_runner(tmp_path, PlanAgent("x", tmp_path / "a", tmp_path / "b"))
    drive(r, "c1", "build me a shop", [False, False, False], auto=True)
    first = r.sessions["c1"]["messages"][0]["content"]
    assert "build me a shop" in first and "/auto" in first


def test_the_site_starts_auto_tasks_and_ends_plans(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import xyro.server as srv
    seen = {}

    def fake_start(sid, message, model_id, **kw):
        seen.update(kw)
        srv.RUNNER.session(sid)                       # as the real one does
        return {"busy": {"type": "busy", "model": "M"}}
    monkeypatch.setattr(srv.RUNNER, "start_chat", fake_start)
    monkeypatch.setattr(srv.RUNNER, "chats", tmp_path)
    monkeypatch.setattr(srv.RUNNER, "sessions", {})
    c = TestClient(srv.app, base_url="http://127.0.0.1")
    h = {"x-xyro-token": srv.TOKEN}
    c.post("/api/chat", headers=h, json={"message": "tidy up", "session_id": "s1", "auto": True})
    assert seen.get("auto") is True
    srv.RUNNER.session("s1")["grant"] = {"folders": ["C:/x"], "auto": True}
    assert c.post("/api/grant/s1/end").status_code == 403
    assert c.post("/api/grant/s1/end", headers=h).json() == {"ended": True}
    assert "grant" not in srv.RUNNER.sessions["s1"]


def test_plans_can_be_approved_from_the_phone():
    from xyro import telegram
    assert "plan" in telegram.PHONE_SAFE and "delete" not in telegram.PHONE_SAFE
