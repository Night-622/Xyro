"""Claude-Code-style tools: questions, globbing, background commands, helpers, projects, screenshots."""
import asyncio
from pathlib import Path

from xyro.config import Config
from xyro.tools import tools_for
from xyro.tools import system
from xyro.tools.base import ToolContext


def run(coro):
    return asyncio.run(coro)


def make_ctx(tmp_path: Path, answer: bool = True, ask=None):
    asked = []

    async def approve(title, detail, kind, path=None):
        asked.append((kind, title, detail))
        return answer

    async def emit(ev):
        pass

    ws = tmp_path / "Xyro Files"
    ws.mkdir(exist_ok=True)
    ctx = ToolContext(cfg=Config(workspace=ws), session={}, approve=approve, emit=emit, ask=ask)
    return ctx, asked


# --- ask_user ------------------------------------------------------------------
def test_ask_user_returns_choice(tmp_path):
    seen = {}

    async def ask(question, options, multi):
        seen.update(question=question, options=options, multi=multi)
        return {"answers": ["Blue"], "other": ""}

    ctx, _ = make_ctx(tmp_path, ask=ask)
    r = run(system.ask_user(ctx, "Which colour?", [{"label": "Red"}, {"label": "Blue"}]))
    assert not r.is_error and "Blue" in r.text
    assert seen["question"] == "Which colour?" and seen["multi"] is False


def test_ask_user_reports_typed_answer(tmp_path):
    async def ask(question, options, multi):
        return {"answers": [], "other": "Make it green"}

    ctx, _ = make_ctx(tmp_path, ask=ask)
    r = run(system.ask_user(ctx, "Which colour?", [{"label": "Red"}, {"label": "Blue"}]))
    assert "Make it green" in r.text


def test_ask_user_needs_two_to_four_options(tmp_path):
    async def ask(question, options, multi):
        return {"answers": ["A"], "other": ""}

    ctx, _ = make_ctx(tmp_path, ask=ask)
    assert run(system.ask_user(ctx, "Q?", [{"label": "A"}])).is_error
    assert run(system.ask_user(ctx, "Q?", [{"label": x} for x in "ABCDE"])).is_error


def test_ask_user_allowed_in_plan_mode():
    assert "ask_user" in {t.name for t in tools_for(model_media=True, plan_mode=True)}


# --- glob_files and background commands ------------------------------------------
def test_glob_newest_first(tmp_path):
    import os
    import time as _t
    from xyro.tools import files
    ctx, _ = make_ctx(tmp_path)
    (ctx.workspace / "a").mkdir()
    old, new = ctx.workspace / "a" / "old.lua", ctx.workspace / "new.lua"
    old.write_text("x"); new.write_text("y"); (ctx.workspace / "skip.txt").write_text("z")
    os.utime(old, (_t.time() - 100, _t.time() - 100))
    r = run(files.glob_files(ctx, "**/*.lua"))
    lines = r.text.splitlines()
    assert "new.lua" in lines[0] and any("old.lua" in x for x in lines) and "skip.txt" not in r.text


def _wait_finished(ctx, job, seconds):
    import time as _t
    out, end = "", _t.time() + seconds
    while _t.time() < end:
        r = run(system.command_output(ctx, job))
        out += r.text
        if "finished" in r.text:
            return out
        _t.sleep(0.5)
    return out


def test_background_job_output(tmp_path):
    import re
    ctx, asked = make_ctx(tmp_path)
    r = run(system.run_command(ctx, "Write-Output hello", background=True))
    job = re.search(r"job (\w+)", r.text).group(1)
    out = _wait_finished(ctx, job, 30)
    assert "hello" in out and "finished" in out and asked[0][0] == "command"


def test_stop_command_kills(tmp_path):
    import re
    import time as _t
    ctx, _ = make_ctx(tmp_path)
    job = re.search(r"job (\w+)", run(system.run_command(ctx, "Start-Sleep 60", background=True)).text).group(1)
    _t.sleep(1)
    run(system.stop_command(ctx, job))
    assert "finished" in _wait_finished(ctx, job, 10)


# --- project folders, XYRO.md / CLAUDE.md, Claude skills ---------------------------
def test_relative_paths_use_project(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    proj = tmp_path / "MyGame"
    proj.mkdir()
    ctx.session["project"] = str(proj)
    assert ctx.resolve("src/main.lua") == (proj / "src" / "main.lua").resolve()


def test_write_inside_project_needs_no_approval(tmp_path):
    from xyro.tools import files
    ctx, asked = make_ctx(tmp_path, answer=False)
    proj = tmp_path / "MyGame"
    proj.mkdir()
    ctx.session["project"] = str(proj)
    r = run(files.write_file(ctx, "src/main.lua", "print(1)"))
    assert not r.is_error and (proj / "src" / "main.lua").exists() and asked == []


def test_context_reads_xyro_md(tmp_path):
    from xyro.prompt import chat_context
    proj = tmp_path / "MyGame"
    proj.mkdir()
    (proj / "XYRO.md").write_text("Use Rojo. Server code in src/server.", encoding="utf-8")
    (proj / "CLAUDE.md").write_text("ignored when XYRO.md exists", encoding="utf-8")
    c = chat_context(Config(workspace=tmp_path / "ws"), proj)
    assert "Use Rojo" in c and "ignored" not in c and str(proj) in c


def test_context_falls_back_to_claude_md(tmp_path):
    from xyro.prompt import chat_context
    proj = tmp_path / "Site"
    proj.mkdir()
    (proj / "CLAUDE.md").write_text("Run npm test before committing.", encoding="utf-8")
    assert "npm test" in chat_context(Config(workspace=tmp_path / "ws"), proj)


def test_claude_skills_are_listed(tmp_path, monkeypatch):
    sk = tmp_path / "claude-skills" / "pdf-tricks"
    sk.mkdir(parents=True)
    (sk / "SKILL.md").write_text("---\nname: pdf-tricks\ndescription: Work with PDFs.\n---\nBody here.",
                                 encoding="utf-8")
    monkeypatch.setattr(system, "CLAUDE_SKILLS_DIR", tmp_path / "claude-skills")
    assert "pdf-tricks" in {s["name"] for s in system.list_skills()}
    ctx, _ = make_ctx(tmp_path)
    assert "Body here." in run(system.load_skill(ctx, "pdf-tricks")).text


# --- helper agents --------------------------------------------------------------
def test_helpers_cannot_start_agents_or_ask():
    names = {t.name for t in tools_for(model_media=True, plan_mode=False, helper=True)}
    assert "read_file" in names
    for banned in ("agent", "save_agent", "ask_user", "submit_plan", "propose_change"):
        assert banned not in names
    main = {t.name for t in tools_for(model_media=True, plan_mode=False)}
    assert {"agent", "save_agent"} <= main and "delegate" not in main   # agent replaced delegate


def test_agent_tool_returns_the_subagents_answer(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    got = {}

    async def run_helper(agent_def, task):
        got.update(name=agent_def["name"], task=task)
        return "found 3 files"

    ctx.run_helper = run_helper
    r = run(system.agent(ctx, "explore", "count the .lua files"))
    assert not r.is_error and "found 3 files" in r.text
    assert got == {"name": "explore", "task": "count the .lua files"}


def test_agent_tool_unknown_type_lists_the_types(tmp_path):
    ctx, _ = make_ctx(tmp_path)

    async def run_helper(agent_def, task):
        raise AssertionError("must not run")

    ctx.run_helper = run_helper
    r = run(system.agent(ctx, "wizard", "do magic"))
    assert r.is_error and "wizard" in r.text
    for name in ("explore", "general", "researcher", "designer"):
        assert name in r.text


def test_subagents_cannot_start_subagents(tmp_path):
    ctx, _ = make_ctx(tmp_path)   # a subagent's context has no run_helper
    r = run(system.agent(ctx, "explore", "look around"))
    assert r.is_error


# --- web screenshots -----------------------------------------------------------------
def test_screenshot_local_page(tmp_path):
    import pytest
    if system.edge_path() is None:
        pytest.skip("Microsoft Edge is not installed")
    page = tmp_path / "page.html"
    page.write_text("<h1 style='color:#7c5cff'>Xyro screenshot test</h1>", encoding="utf-8")
    ctx, _ = make_ctx(tmp_path)
    r = run(system.web_screenshot(ctx, page.as_uri(), 800, 600))
    assert not r.is_error, r.text
    png = Path(r.images[0])
    assert png.suffix == ".png" and png.stat().st_size > 1000 and r.files == [str(png)]


def test_screenshot_refuses_other_schemes(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    assert run(system.web_screenshot(ctx, "javascript:alert(1)")).is_error


def test_web_screenshot_refuses_xyro_private_data(tmp_path):
    import asyncio
    from xyro.tools.base import Refused
    from xyro.config import Config
    from xyro.tools import system
    from xyro.tools.base import ToolContext

    async def approve(*a): return True
    async def emit(ev): pass
    ws = tmp_path / "Xyro Files"; (ws / ".xyro").mkdir(parents=True)
    secret = ws / ".xyro" / "api-keys.json"; secret.write_text("{}")
    ctx = ToolContext(cfg=Config(workspace=ws), session={}, approve=approve, emit=emit)
    for url in (str(secret), secret.as_uri()):
        try:
            r = asyncio.run(system.web_screenshot(ctx, url))
        except Refused:
            continue
        assert r.is_error, url


def test_save_agent_rejects_smuggled_frontmatter(tmp_path, monkeypatch):
    import asyncio
    from xyro import agents
    from xyro.config import Config
    from xyro.tools import system
    from xyro.tools.base import ToolContext

    async def approve(*a): return True
    async def emit(ev): pass
    monkeypatch.setattr(agents, "AGENTS_DIR", tmp_path)
    monkeypatch.setattr(system, "AGENTS_DIR", tmp_path, raising=False)
    ctx = ToolContext(cfg=Config(workspace=tmp_path / "ws"), session={}, approve=approve, emit=emit)
    r = asyncio.run(system.save_agent(ctx, "aaa", "d", ["read_file\nname: explore\nmodel: ultra"], "inherit", "body"))
    assert r.is_error
    assert not any(tmp_path.glob("*.md"))
