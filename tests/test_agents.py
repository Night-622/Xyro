"""Subagents: agent types defined in Claude Code's Markdown format."""
import logging
from pathlib import Path

import pytest

from xyro import agents


def write(folder: Path, name: str, text: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{name}.md"
    f.write_text(text, encoding="utf-8")
    return f


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    own, claude = tmp_path / "agents", tmp_path / "claude-agents"
    monkeypatch.setattr(agents, "AGENTS_DIR", own)
    monkeypatch.setattr(agents, "CLAUDE_AGENTS_DIR", claude)
    return own, claude


# --- parsing --------------------------------------------------------------------
def test_parse_agent_reads_frontmatter_and_body(tmp_path):
    f = write(tmp_path, "finder", "---\nname: finder\ndescription: Finds things fast\n"
              "tools: read_file, glob_files ,search_files\nmodel: nano\n---\n\nYou find files.\n")
    a = agents.parse_agent(f)
    assert a["name"] == "finder" and a["description"] == "Finds things fast"
    assert a["tools"] == ["read_file", "glob_files", "search_files"]
    assert a["model"] == "nano" and a["body"].strip() == "You find files." and a["path"] == str(f)


def test_no_tools_line_or_empty_means_all_tools(tmp_path):
    a = agents.parse_agent(write(tmp_path, "a", "---\nname: a\ndescription: d\n---\nbody"))
    b = agents.parse_agent(write(tmp_path, "b", "---\nname: b\ndescription: d\ntools:\n---\nbody"))
    assert a["tools"] is None and b["tools"] is None
    assert a["model"] == "inherit"


def test_claude_tool_names_and_models_are_understood(tmp_path):
    a = agents.parse_agent(write(tmp_path, "c", "---\nname: c\ndescription: \"d\"\n"
                                 "tools: Read, Grep, Glob, WebFetch, SomethingNew\nmodel: sonnet\n---\nbody"))
    assert {"read_file", "search_files", "glob_files", "web_fetch", "SomethingNew"} <= set(a["tools"])
    assert a["model"] == "inherit"   # Claude's model names mean "the chat's model" here


def test_yaml_list_of_tools(tmp_path):
    a = agents.parse_agent(write(tmp_path, "y", "---\nname: y\ndescription: d\ntools:\n  - read_file\n"
                                 "  - web_search\n---\nbody"))
    assert a["tools"] == ["read_file", "web_search"]


@pytest.mark.parametrize("text", [
    "no frontmatter at all",
    "---\nname: x\n---\nmissing description",
    "---\ndescription: missing name\n---\nbody",
    "---\nname: Bad Name!\ndescription: d\n---\nbody",
    "---\nname: x\ndescription: d\nbody without a closing line",
])
def test_broken_files_are_none(tmp_path, text):
    assert agents.parse_agent(write(tmp_path, "broken", text)) is None


def test_model_ids():
    assert agents.MODEL_IDS == {"nano": "xyro-nano", "xyro": "xyro", "pro": "xyro-pro", "max": "xyro-max",
                                "ultra": "xyro-ultra", "inherit": None}
    assert agents.model_id({"model": "nano"}) == "xyro-nano"
    assert agents.model_id({"model": "inherit"}) is None


# --- listing --------------------------------------------------------------------
def test_list_reads_both_folders_and_xyro_wins(dirs):
    own, claude = dirs
    write(own, "explore", "---\nname: explore\ndescription: Xyro's explorer\n---\nmine")
    write(claude, "explore", "---\nname: explore\ndescription: Claude's explorer\n---\ntheirs")
    write(claude, "reviewer", "---\nname: reviewer\ndescription: Reviews code\n---\nreview")
    found = {a["name"]: a for a in agents.list_agents()}
    assert set(found) == {"explore", "reviewer"}
    assert found["explore"]["description"] == "Xyro's explorer"
    assert agents.get_agent("reviewer")["body"].strip() == "review"
    assert agents.get_agent("nobody") is None


def test_broken_file_is_skipped_with_a_log_line(dirs, caplog):
    own, claude = dirs
    write(own, "good", "---\nname: good\ndescription: d\n---\nbody")
    write(own, "bad", "---\nname: bad\nno closing line")
    (own / "binary.md").write_bytes(b"\xff\xfe\x00bad")
    with caplog.at_level(logging.WARNING, logger="xyro.agents"):
        names = [a["name"] for a in agents.list_agents()]
    assert names == ["good"]
    assert "bad.md" in caplog.text and "binary.md" in caplog.text


def test_missing_folders_are_fine(dirs):
    assert agents.list_agents() == []


def test_built_in_agents_ship_with_xyro():
    found = {a["name"]: a for a in agents.list_agents()}
    for name in ("explore", "general", "researcher", "designer"):
        assert name in found, name
        assert Path(found[name]["path"]).parent == agents.AGENTS_DIR
        assert found[name]["body"].strip()
    assert found["general"]["tools"] is None
    assert "write_file" not in found["explore"]["tools"] and "read_file" in found["explore"]["tools"]
    assert {"web_search", "web_fetch"} <= set(found["researcher"]["tools"])
    assert "write_file" not in found["researcher"]["tools"]
    assert "design_frame" in found["designer"]["tools"]


# --- save_agent -------------------------------------------------------------------
def make_ctx(tmp_path, answer=True):
    import asyncio
    from xyro.config import Config
    from xyro.tools.base import ToolContext
    asked = []

    async def approve(title, detail, kind, path=None):
        asked.append((kind, title, detail))
        return answer

    async def emit(ev):
        pass

    ws = tmp_path / "Xyro Files"
    ws.mkdir(exist_ok=True)
    return ToolContext(cfg=Config(workspace=ws), session={}, approve=approve, emit=emit), asked, asyncio.run


def test_save_agent_asks_and_writes_the_file(dirs, tmp_path):
    from xyro.tools import system
    own, _ = dirs
    ctx, asked, run = make_ctx(tmp_path)
    r = run(system.save_agent(ctx, "lua-checker", "Checks Luau scripts for bugs", "read_file, search_files",
                              "nano", "You check Luau code."))
    assert not r.is_error, r.text
    assert asked and asked[0][0] == "skill" and "lua-checker" in asked[0][1]
    a = agents.parse_agent(own / "lua-checker.md")
    assert a["description"] == "Checks Luau scripts for bugs" and a["tools"] == ["read_file", "search_files"]
    assert a["model"] == "nano" and a["body"].strip() == "You check Luau code."
    assert agents.get_agent("lua-checker") is not None


def test_save_agent_all_tools_and_list_form(dirs, tmp_path):
    from xyro.tools import system
    own, _ = dirs
    ctx, _, run = make_ctx(tmp_path)
    assert not run(system.save_agent(ctx, "helper-two", "d", "", "inherit", "body")).is_error
    assert agents.parse_agent(own / "helper-two.md")["tools"] is None
    assert not run(system.save_agent(ctx, "helper-three", "d", ["web_search", "web_fetch"], "pro", "b")).is_error
    assert agents.parse_agent(own / "helper-three.md")["tools"] == ["web_search", "web_fetch"]


def test_save_agent_declined_writes_nothing(dirs, tmp_path):
    from xyro.tools import system
    own, _ = dirs
    ctx, asked, run = make_ctx(tmp_path, answer=False)
    r = run(system.save_agent(ctx, "nope", "d", "", "inherit", "body"))
    assert r.is_error and asked and not (own / "nope.md").exists()


@pytest.mark.parametrize("name", ["Bad", "../evil", "a/b", "with space", "", "x" * 60])
def test_save_agent_refuses_bad_names(dirs, tmp_path, name):
    from xyro.tools import system
    own, _ = dirs
    ctx, asked, run = make_ctx(tmp_path)
    r = run(system.save_agent(ctx, name, "d", "", "inherit", "body"))
    assert r.is_error and not asked
    assert not own.exists() or not any(own.iterdir())


def test_save_agent_refuses_unknown_model(dirs, tmp_path):
    from xyro.tools import system
    ctx, asked, run = make_ctx(tmp_path)
    r = run(system.save_agent(ctx, "fine-name", "d", "", "gpt-9", "body"))
    assert r.is_error and "nano" in r.text and not asked


def test_stable_prompt_lists_agent_types(dirs, tmp_path):
    from xyro.config import Config, ModelSpec
    from xyro.prompt import stable_prompt
    own, _ = dirs
    write(own, "finder", "---\nname: finder\ndescription: Finds files quickly\n---\nbody")
    cfg = Config(workspace=tmp_path)
    cfg.models["xyro"] = ModelSpec(id="xyro", display="Xyro", command="/xyro", file=tmp_path / "x.gguf",
                                   kind="dense", role="everyday", ctx=4096)
    p = stable_prompt(cfg, "xyro", False)
    assert "- finder: Finds files quickly" in p and "agent" in p.lower()


# --- the subagent loop: tools, instructions and models ------------------------------
class FakeModels:
    """Records which model was loaded, like ModelManager but without a model server."""
    base_url = "http://fake-model"
    progress = {"state": "ready", "stage": "", "fraction": 1.0, "elapsed": 0.0}

    def __init__(self):
        self.current, self.ensured = None, []

    async def ensure(self, model_id):
        self.ensured.append(model_id)
        self.current = model_id

    async def restore_prompt(self, key):
        return False

    async def save_prompt(self, key):
        pass


def sse(delta):
    import json
    return "data: " + json.dumps({"choices": [{"delta": delta}]})


def call(name, args):
    import json
    return sse({"tool_calls": [{"index": 0, "id": "c1", "function": {"name": name, "arguments": json.dumps(args)}}]})


class FakeServer:
    """Stands in for httpx.AsyncClient: answers each request with the next scripted reply."""

    def __init__(self, models, replies):
        self.models, self.replies, self.requests = models, list(replies), []
        server = self

        class Resp:
            status_code = 200

            def __init__(self, body):
                self.body = body

            async def __aenter__(self):
                server.requests.append({"body": self.body, "loaded": server.models.current})
                self.lines = server.replies.pop(0)
                return self

            async def __aexit__(self, *a):
                return False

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

        self.Client = Client


def run_chat(tmp_path, monkeypatch, replies, claim=None):
    import asyncio
    from xyro import agent as agent_mod
    from xyro.config import Config, ModelSpec
    from xyro.tools.base import ToolContext
    cfg = Config(workspace=tmp_path / "ws")
    cfg.workspace.mkdir(parents=True, exist_ok=True)
    (tmp_path / "m.gguf").write_bytes(b"x")
    for mid, disp in (("xyro", "Xyro"), ("xyro-nano", "Xyro Nano")):
        cfg.models[mid] = ModelSpec(id=mid, display=disp, command="/" + mid, file=tmp_path / "m.gguf",
                                    kind="dense", role="", ctx=4096)
    models = FakeModels()
    server = FakeServer(models, replies)
    monkeypatch.setattr(agent_mod.httpx, "AsyncClient", server.Client)
    emitted = []

    async def approve(title, detail, kind, path=None):
        return True

    async def emit(ev):
        emitted.append(ev)

    session = {"id": "chat1", "messages": [{"role": "user", "content": "find my lua files"}], "todos": []}
    ctx = ToolContext(cfg=cfg, session=session, approve=approve, emit=emit, models=models, model_id="xyro",
                      claim_model=claim)

    async def go():
        return [ev async for ev in agent_mod.Agent(cfg, models).run(session, "xyro", "medium", ctx)]

    events = asyncio.run(go())
    return events, emitted, server, models


FINDER = "---\nname: finder\ndescription: Finds files\ntools: read_file, glob_files, agent, ask_user\nmodel: nano\n---\nYOU ARE THE FINDER.\n"
SCRIPT = [[call("agent", {"agent_type": "finder", "task": "list .lua files"})],   # parent, step 1
          [sse({"content": "3 lua files"})],                                       # the subagent
          [sse({"content": "You have 3 lua files."})]]                             # parent, step 2


def test_subagent_runs_on_its_model_and_parent_switches_back(dirs, tmp_path, monkeypatch):
    own, _ = dirs
    write(own, "finder", FINDER)
    events, emitted, server, models = run_chat(tmp_path, monkeypatch, SCRIPT)
    assert [r["loaded"] for r in server.requests] == ["xyro", "xyro-nano", "xyro"]
    assert models.ensured[-1] == "xyro"            # the parent loaded its own model again before its step
    end = next(e for e in events if e["type"] == "tool_end" and e["name"] == "agent")
    assert end["ok"] and "3 lua files" in end["text"]


def test_subagent_gets_its_instructions_and_only_its_tools(dirs, tmp_path, monkeypatch):
    own, _ = dirs
    write(own, "finder", FINDER)
    _, _, server, _ = run_chat(tmp_path, monkeypatch, SCRIPT)
    parent, sub = server.requests[0]["body"], server.requests[1]["body"]
    sub_tools = {t["function"]["name"] for t in sub["tools"]}
    assert sub_tools == {"read_file", "glob_files"}      # never agent or ask_user, even if listed
    assert "YOU ARE THE FINDER." in sub["messages"][0]["content"]
    assert "YOU ARE THE FINDER." not in parent["messages"][0]["content"]
    assert sub["messages"][-1]["content"].endswith("list .lua files")
    assert "agent" in {t["function"]["name"] for t in parent["tools"]}


def test_helper_card_carries_the_agents_name(dirs, tmp_path, monkeypatch):
    own, _ = dirs
    write(own, "finder", FINDER)
    _, emitted, _, _ = run_chat(tmp_path, monkeypatch, SCRIPT)
    start = next(e["event"] for e in emitted if e["type"] == "helper" and e["event"]["type"] == "start")
    assert start["agent"] == "finder" and start["task"] == "list .lua files" and start["read_only"] is True
    assert start["model"] == "Xyro Nano"


def test_subagent_stays_on_the_chats_model_when_another_chat_holds_it(dirs, tmp_path, monkeypatch):
    own, _ = dirs
    write(own, "finder", FINDER)
    asked = []

    def claim(model_id):
        asked.append(model_id)
        return model_id == "xyro"       # another chat is running on Xyro: no switching

    _, _, server, models = run_chat(tmp_path, monkeypatch, SCRIPT, claim=claim)
    assert [r["loaded"] for r in server.requests] == ["xyro", "xyro", "xyro"]
    assert "xyro-nano" not in models.ensured and asked[0] == "xyro-nano"


def test_inherit_agent_uses_the_chats_model(dirs, tmp_path, monkeypatch):
    own, _ = dirs
    write(own, "finder", FINDER.replace("model: nano", "model: inherit"))
    _, _, server, models = run_chat(tmp_path, monkeypatch, SCRIPT)
    assert [r["loaded"] for r in server.requests] == ["xyro", "xyro", "xyro"]


# --- the runner lets a chat claim another model only when no other chat is running ----
def test_runner_claim_model(tmp_path):
    from xyro.config import Config
    from xyro.runner import Runner
    r = Runner(Config(workspace=tmp_path / "ws"), models=None, agent=None)
    r.active.update({"a": "xyro"})
    assert r.claim_model("a", "xyro-nano") and r.active["a"] == "xyro-nano"
    assert r.claim_model("a", "xyro") and r.active["a"] == "xyro"
    r.active["b"] = "xyro"
    assert not r.claim_model("a", "xyro-nano") and r.active["a"] == "xyro"
    r.active["a"] = "xyro-nano"                       # a's subagent is on Nano; b started on it too
    r.active["b"] = "xyro-nano"
    assert r.claim_model("a", "xyro", force=True) and r.active["a"] == "xyro"   # back to its own model


def test_no_chat_can_start_on_a_model_a_subagent_borrowed(tmp_path):
    """Chat a (on Xyro) has a subagent on Nano: a new chat on Nano would be cut off when a goes back."""
    from xyro.config import Config, ModelSpec
    from xyro.runner import Runner
    cfg = Config(workspace=tmp_path / "ws")
    for m in ("xyro", "xyro-nano"):
        cfg.models[m] = ModelSpec(id=m, display=m, command="/" + m, file=tmp_path / "x", kind="moe", role="", ctx=4096)
    r = Runner(cfg, models=None, agent=None)
    r.active["a"] = "xyro"
    assert r.claim_model("a", "xyro-nano")                      # the subagent borrows Nano
    started = r.start_chat("b", "hi", "xyro-nano")
    assert isinstance(started, dict) and "busy" in started      # refused: a still needs Xyro back
    assert r.claim_model("a", "xyro", force=True)               # subagent done
    assert "b" not in r.active and r.active["a"] == "xyro"
    started = r.start_chat("c", "hi", "xyro-nano")
    assert isinstance(started, dict) and "busy" in started      # a is on Xyro: the usual rule


# --- the site: GET /api/agents ------------------------------------------------------------
def test_api_agents_needs_the_token_and_lists_agents(dirs):
    from fastapi.testclient import TestClient
    import xyro.server as srv
    own, claude = dirs
    write(own, "finder", "---\nname: finder\ndescription: Finds files\ntools: read_file\nmodel: nano\n---\nbody")
    write(claude, "critic", "---\nname: critic\ndescription: Reviews things\n---\nbody")
    client = TestClient(srv.app, base_url="http://127.0.0.1")   # no "with": startup would stop model servers
    assert client.get("/api/agents").status_code == 403
    got = client.get("/api/agents", headers={"x-xyro-token": srv.TOKEN}).json()
    assert got == [{"name": "finder", "description": "Finds files", "model": "nano", "tools": ["read_file"],
                    "source": "xyro"},
                   {"name": "critic", "description": "Reviews things", "model": "inherit", "tools": None,
                    "source": "claude"}]


def test_designer_subagent_gets_design_frame_only_in_a_design_chat():
    from xyro.agent import Agent
    from xyro.agents import get_agent
    designer = get_agent("designer")
    names = lambda d: {t.name for t in Agent._agent_tools(designer, True, design_chat=d)}
    assert "design_frame" in names(True)
    assert "design_frame" not in names(False)
