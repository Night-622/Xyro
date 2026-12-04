"""Design chats: the design_frame tool, the design instructions, and POST /api/design/chat."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from xyro.config import Config
from xyro.design import DesignStore, design_message
from xyro.prompt import build_messages
from xyro.tools import tools_for
from xyro.tools.base import ToolContext
from xyro.tools.design import design_frame

PAGE = "<!DOCTYPE html><html><body><h1>{}</h1></body></html>"


def make_ctx(tmp_path, session):
    events = []

    async def approve(title, detail, kind, path=None):
        return True

    async def emit(ev):
        events.append(ev)

    ws = tmp_path / "Xyro Files"
    ws.mkdir(exist_ok=True)
    return ToolContext(cfg=Config(workspace=ws), session=session, approve=approve, emit=emit), events


def run(coro):
    return asyncio.run(coro)


def test_design_frame_refuses_outside_design_chats(tmp_path):
    ctx, events = make_ctx(tmp_path, {})
    r = run(design_frame(ctx, name="Hero", html=PAGE.format("x")))
    assert r.is_error and "Design page" in r.text
    assert events == [] and not (ctx.workspace / "Designs").exists()


def test_design_frame_saves_a_new_version_and_tells_the_page(tmp_path):
    ctx, events = make_ctx(tmp_path, {"design_project": "Obby"})
    r1 = run(design_frame(ctx, name="Hero", html=PAGE.format("one"), device="phone"))
    r2 = run(design_frame(ctx, name="Hero", html=PAGE.format("two")))        # keeps the frame's device
    assert not r1.is_error and not r2.is_error and "version 2" in r2.text
    assert events == [
        {"type": "design_frame", "project": "Obby", "frame": "Hero", "version": 1, "device": "phone"},
        {"type": "design_frame", "project": "Obby", "frame": "Hero", "version": 2, "device": "phone"}]
    store = DesignStore(ctx.workspace / "Designs")
    assert "two" in store.frame_path("Obby", "Hero").read_text(encoding="utf-8")
    assert run(design_frame(ctx, name="../x", html=PAGE.format("x"))).is_error
    assert run(design_frame(ctx, name="Hero", html=PAGE.format("x"), device="watch")).is_error
    assert run(design_frame(ctx, name="Hero", html="   ")).is_error
    assert len(events) == 2


def names(tools):
    return {t.name for t in tools}


def test_design_frame_is_only_offered_in_design_chats():
    assert "design_frame" not in names(tools_for(True, False))
    assert "design_frame" not in names(tools_for(False, False))
    assert "design_frame" in names(tools_for(True, False, design_chat=True))
    assert "design_frame" in names(tools_for(False, False, design_chat=True))    # any model can design
    assert "design_frame" not in names(tools_for(True, True, design_chat=True))  # planning mode only looks


def test_the_agent_offers_design_tools_to_design_chats(tmp_path, monkeypatch):
    import xyro.agent as agent_mod
    from xyro.config import ModelSpec

    seen = []
    real = agent_mod.tools_for

    def spy(*a, **kw):
        seen.append(kw.get("design_chat"))
        return real(*a, **kw)

    class FakeModels:
        base_url = "http://127.0.0.1:9"          # nothing listens: the run stops after choosing tools
        progress = {"state": "ready"}

        async def ensure(self, model_id):
            pass

        async def restore_prompt(self, key):
            return False

    monkeypatch.setattr(agent_mod, "tools_for", spy)
    cfg = Config(workspace=tmp_path / "ws")
    (tmp_path / "ws").mkdir()
    cfg.models["m"] = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "m.gguf", kind="moe", role="",
                                ctx=4096)
    ag = agent_mod.Agent(cfg, FakeModels())
    ctx, _ = make_ctx(tmp_path, {})

    async def go(session):
        try:
            async for _ in ag.run(session, "m", "low", ctx):
                pass
        except Exception:
            pass

    run(go({"id": "a", "messages": [{"role": "user", "content": "hi"}], "design_project": "P"}))
    run(go({"id": "b", "messages": [{"role": "user", "content": "hi"}]}))
    assert seen == [True, False]


def test_design_chats_get_the_design_skill_in_their_instructions(tmp_path):
    from xyro.config import ModelSpec
    cfg = Config(workspace=tmp_path)
    cfg.models["m"] = ModelSpec(id="m", display="M", command="/m", file=tmp_path / "m.gguf", kind="moe", role="",
                                ctx=4096)
    design = build_messages(cfg, "m", {"messages": [], "design_project": "Obby"})[0]["content"]
    normal = build_messages(cfg, "m", {"messages": []})[0]["content"]
    assert "DESIGN MODE" in design and "design_frame" in design
    assert "self-contained" in design.lower()                      # the skill's own guidance is included
    assert "DESIGN MODE" not in normal


def test_design_message_attaches_the_selected_frame(tmp_path):
    store = DesignStore(tmp_path / "Designs")
    store.create("Obby")
    store.set_notes("Obby", "Neon green on black")
    store.save_frame("Obby", "Hero", PAGE.format("old hero"), device="tablet")
    plain = design_message(store, "Obby", "A shop page", None, "phone", 3)
    assert plain.startswith("A shop page")
    assert "phone" in plain and "390" in plain and "3 variations" in plain and "Neon green" in plain
    assert "old hero" not in plain
    edit = design_message(store, "Obby", "Make the title bigger", "Hero", "desktop", 1)
    assert "old hero" in edit and '"Hero"' in edit and "tablet" in edit
    with pytest.raises(KeyError):
        design_message(store, "Obby", "x", "Nope", "desktop", 1)


# --- POST /api/design/chat ------------------------------------------------------------------------
class FakeAgent:
    def __init__(self):
        self.sessions = []

    async def run(self, session, model_id, effort, ctx, command=None):
        self.sessions.append({"design_project": session.get("design_project"),
                              "last": session["messages"][-1]["content"]})
        await ctx.emit({"type": "text", "text": "ok"})
        yield {"type": "design_frame", "project": "Obby", "frame": "Hero", "version": 2, "device": "desktop"}
        yield {"type": "turn_end"}


@pytest.fixture
def site(tmp_path, monkeypatch):
    import xyro.server as srv
    chats = tmp_path / "chats"
    chats.mkdir()
    monkeypatch.setattr(srv.RUNNER, "chats", chats)
    monkeypatch.setattr(srv.RUNNER, "sessions", {})
    monkeypatch.setattr(srv.RUNNER, "active", {})
    fake = FakeAgent()
    monkeypatch.setattr(srv.RUNNER, "agent", fake)
    monkeypatch.setattr(srv.DESIGNS, "root", tmp_path / "Designs")
    srv.DESIGNS.create("Obby")
    srv.DESIGNS.save_frame("Obby", "Hero", PAGE.format("the old hero"))
    return TestClient(srv.app, base_url="http://127.0.0.1"), srv, fake, {"x-xyro-token": srv.TOKEN}


def test_design_chat_needs_the_token(site):
    c, srv, fake, h = site
    assert c.post("/api/design/chat", json={"project": "Obby", "message": "x"}).status_code == 403
    assert fake.sessions == []


def test_design_chat_runs_a_chat_in_the_project(site):
    c, srv, fake, h = site
    r = c.post("/api/design/chat", headers=h, json={"project": "Obby", "message": "Make the title bigger",
                                                      "frame": "Hero", "device": "desktop", "variations": 1})
    assert r.status_code == 200
    assert '"type": "design_frame"' in r.text and '"type": "done"' in r.text
    got = fake.sessions[0]
    assert got["design_project"] == "Obby"
    assert got["last"].startswith("Make the title bigger") and "the old hero" in got["last"]
    sid = srv.DESIGNS.get("Obby")["chat"]                        # the project remembers its chat
    assert sid and srv.RUNNER.sessions[sid]["design_project"] == "Obby"
    c.post("/api/design/chat", headers=h, json={"project": "Obby", "message": "Now a footer"})
    assert srv.DESIGNS.get("Obby")["chat"] == sid and len(fake.sessions) == 2


def test_design_chat_refuses_unknown_projects_and_frames(site):
    c, srv, fake, h = site
    assert c.post("/api/design/chat", headers=h, json={"project": "Nope", "message": "x"}).status_code == 404
    assert c.post("/api/design/chat", headers=h, json={"project": "../x", "message": "x"}).status_code == 400
    assert c.post("/api/design/chat", headers=h, json={"project": "Obby", "message": "x",
                                                        "frame": "Nope"}).status_code == 404
    assert fake.sessions == []


# --- the Design page --------------------------------------------------------------------------------
WEB = __import__("pathlib").Path(__file__).resolve().parent.parent / "web"


def test_design_page_is_served_with_the_token():
    import xyro.server as srv
    c = TestClient(srv.app, base_url="http://127.0.0.1")
    r = c.get("/design")
    assert r.status_code == 200 and srv.TOKEN in r.text and "__XYRO_TOKEN__" not in r.text
    assert "/static/design.js" in r.text and "/static/design.css" in r.text


def test_the_main_page_links_to_design():
    assert 'href="/design"' in (WEB / "index.html").read_text(encoding="utf-8")


def test_design_html_only_goes_into_sandboxed_iframes():
    src = (WEB / "design.js").read_text(encoding="utf-8")
    assert "allow-same-origin" not in src                  # a frame must never be same-origin with the site
    assert 'sandbox = "allow-scripts"' in src or "setAttribute(\"sandbox\", \"allow-scripts\")" in src
    assert ".srcdoc" in src
    assert "innerHTML" not in src and "outerHTML" not in src and "insertAdjacentHTML" not in src


def test_design_chat_cannot_take_over_an_ordinary_chat(site):
    c, srv, fake, h = site
    s = srv.RUNNER.session("plainchat")
    s["messages"].append({"role": "user", "content": "hello"})        # an ordinary chat with history
    r = c.post("/api/design/chat", headers=h, json={"project": "Obby", "message": "x", "session_id": "plainchat"})
    assert r.status_code == 409
    assert "design_project" not in srv.RUNNER.sessions["plainchat"] and fake.sessions == []


def test_design_chat_on_a_busy_chat_leaves_it_alone(site):
    c, srv, fake, h = site
    srv.RUNNER.active["other"] = "xyro-pro"                           # another chat holds another model
    r = c.post("/api/design/chat", headers=h, json={"project": "Obby", "message": "x", "model": "xyro"})
    assert '"type": "busy"' in r.text
    sid = srv.DESIGNS.get("Obby").get("chat")
    assert not sid or "design_project" not in srv.RUNNER.sessions.get(sid, {})


def test_a_big_frame_can_come_in_parts(tmp_path):
    import asyncio
    from xyro.tools import design as D
    from xyro.config import Config
    from xyro.tools.base import ToolContext

    async def approve(*a): return True
    events = []
    async def emit(ev): events.append(ev)
    ws = tmp_path / "ws"
    ws.mkdir()
    ctx = ToolContext(cfg=Config(workspace=ws), session={"design_project": "Site"}, approve=approve, emit=emit)
    r1 = asyncio.run(D.design_frame(ctx, "Home", "<!DOCTYPE html><html><body>part one ", part=1, parts=2))
    assert not r1.is_error and "part 1 of 2" in r1.text and not events
    r2 = asyncio.run(D.design_frame(ctx, "Home", "part two</body></html>", part=2, parts=2))
    assert not r2.is_error and events and events[-1]["type"] == "design_frame"
    saved = (ws / "Designs" / "Site").rglob("Home*.html")
    html = next(iter(saved)).read_text(encoding="utf-8")
    assert "part one part two" in html
    bad = asyncio.run(D.design_frame(ctx, "X", "a", part=3, parts=2))
    assert bad.is_error


# --- working like Claude Design: pointing, a shared design system, looking at its own work -------
TOKENS = ("<!DOCTYPE html><html><head><style>:root { --bg: #0d1117; --accent: #2dd4bf; --font: 'Segoe UI'; }"
          "body { background: var(--bg); }</style></head><body>x</body></html>")


def test_pointing_at_an_element_goes_with_the_instruction(tmp_path):
    store = DesignStore(tmp_path / "Designs")
    store.create("Site")
    store.save_frame("Site", "Home", PAGE.format("hi"))
    pick = {"tag": "a", "text": "Sign up now", "path": "body > main > a.cta", "x": 120, "y": 40, "w": 160, "h": 44}
    text = design_message(store, "Site", "make this bigger", "Home", "desktop", 1, pointed=pick)
    assert "pointed at" in text and "Sign up now" in text and "a.cta" in text and "160x44" in text
    long = {"tag": "div", "text": "y" * 5000, "path": "z" * 5000, "x": 0, "y": 0, "w": 1, "h": 1}
    assert len(design_message(store, "Site", "x", "Home", "desktop", 1, pointed=long)) < 9000   # capped


def test_new_frames_reuse_the_projects_design_tokens(tmp_path):
    store = DesignStore(tmp_path / "Designs")
    store.create("Site")
    store.save_frame("Site", "Home", TOKENS)
    text = design_message(store, "Site", "now the pricing page", None, "desktop", 1)
    assert "--accent: #2dd4bf" in text and "reuse" in text.lower()


def test_design_look_shows_the_model_its_frame(tmp_path, monkeypatch):
    from xyro.tools import design as D
    ctx, _ = make_ctx(tmp_path, {"design_project": "Site"})
    store = DesignStore(ctx.workspace / "Designs")
    store.create("Site")
    store.save_frame("Site", "Home", PAGE.format("hello"))
    monkeypatch.setattr(D, "screenshot_html", lambda html, w, h: b"\x89PNG fake")
    r = run(D.design_look(ctx, "Home"))
    assert not r.is_error and r.images and r.images[0].endswith(".png")
    assert "1440" in r.text and "check" in r.text.lower()
    assert run(D.design_look(ctx, "Nope")).is_error
    outside, _ = make_ctx(tmp_path, {})
    assert run(D.design_look(outside, "Home")).is_error


def test_design_look_is_offered_with_design_frame():
    names = {t.name for t in tools_for(True, False, design_chat=True)}
    assert {"design_frame", "design_look"} <= names
    assert "design_look" not in {t.name for t in tools_for(True, False, design_chat=False)}


def test_part_numbers_are_forgiving(tmp_path):
    from xyro.tools import design as D
    ctx, events = make_ctx(tmp_path, {"design_project": "Site"})
    page = "<!DOCTYPE html><html><body>one piece</body></html>"
    r = run(D.design_frame(ctx, "Solo", page, part=1, parts=1))          # "part 1 of 1" = the whole page
    assert not r.is_error and events and events[-1]["frame"] == "Solo"
    r = run(D.design_frame(ctx, "Zero", page, part=0, parts=0))          # no parts at all
    assert not r.is_error
    r = run(D.design_frame(ctx, "Str", "<html><body>a", part="1", parts="2"))   # numbers sent as text
    assert not r.is_error and "part 1 of 2" in r.text
    r = run(D.design_frame(ctx, "Str", "b</body></html>", part="2", parts="2"))
    assert not r.is_error and events[-1]["frame"] == "Str"
    many = [run(D.design_frame(ctx, "Big", f"<p>{i}</p>", part=i, parts=12)) for i in range(1, 13)]
    assert not any(x.is_error for x in many) and events[-1]["frame"] == "Big"   # up to 20 parts
    bad = run(D.design_frame(ctx, "Bad", "x", part=5, parts=3))
    assert bad.is_error and "5" in bad.text and "3" in bad.text                    # says what it got
