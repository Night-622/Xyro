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

    async def approve(title, detail, kind):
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
