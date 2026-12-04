"""Tests for the safety-critical parts of Xyro's tools. Run:  .venv\\Scripts\\python -m pytest -q"""
import asyncio
import zipfile
from pathlib import Path

import pytest

from xyro.config import Config
from xyro.tools import tools_for
from xyro.tools import files, system
from xyro.tools.base import ToolContext


def make_ctx(tmp_path: Path, answer: bool = True):
    asked = []

    async def approve(title, detail, kind, path=None):
        asked.append((kind, title, detail))
        return answer

    async def emit(ev):
        pass

    ws = tmp_path / "Xyro Files"
    ws.mkdir()
    ctx = ToolContext(cfg=Config(workspace=ws), session={}, approve=approve, emit=emit)
    return ctx, asked


def run(coro):
    return asyncio.run(coro)


def test_relative_paths_land_in_workspace_even_with_folder_prefix(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    assert ctx.resolve("a/b.txt") == (ctx.workspace / "a" / "b.txt").resolve()
    assert ctx.resolve("Xyro Files/a/b.txt") == (ctx.workspace / "a" / "b.txt").resolve()


def test_write_inside_workspace_needs_no_approval(tmp_path):
    ctx, asked = make_ctx(tmp_path)
    r = run(files.write_file(ctx, "notes/hello.txt", "hi"))
    assert not r.is_error and (ctx.workspace / "notes" / "hello.txt").read_text() == "hi"
    assert asked == []


def test_write_outside_workspace_asks_and_respects_no(tmp_path):
    ctx, asked = make_ctx(tmp_path, answer=False)
    target = tmp_path / "elsewhere" / "x.txt"
    r = run(files.write_file(ctx, str(target), "nope"))
    assert r.is_error and not target.exists()
    assert asked and asked[0][0] == "write"


def test_dotdot_cannot_sneak_out_of_workspace(tmp_path):
    ctx, asked = make_ctx(tmp_path, answer=False)
    r = run(files.write_file(ctx, "../escape.txt", "x"))
    assert r.is_error and not (tmp_path / "escape.txt").exists() and asked


def test_delete_always_asks_even_inside_workspace(tmp_path):
    ctx, asked = make_ctx(tmp_path, answer=False)
    (ctx.workspace / "keep.txt").write_text("x")
    r = run(files.delete_path(ctx, "keep.txt"))
    assert r.is_error and (ctx.workspace / "keep.txt").exists()
    assert asked[0][0] == "delete"


def test_edit_requires_unique_match(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    (ctx.workspace / "f.lua").write_text("a = 1\na = 1\n")
    assert run(files.edit_file(ctx, "f.lua", "a = 1", "a = 2")).is_error
    r = run(files.edit_file(ctx, "f.lua", "a = 1", "a = 2", replace_all=True))
    assert not r.is_error and (ctx.workspace / "f.lua").read_text() == "a = 2\na = 2\n"


def test_zip_roundtrip_and_zip_slip_refused(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    (ctx.workspace / "proj").mkdir()
    (ctx.workspace / "proj" / "main.lua").write_text('print("hi")')
    assert not run(files.zip_create(ctx, ["proj"], "proj.zip")).is_error
    assert not run(files.zip_extract(ctx, "proj.zip", "out")).is_error
    assert (ctx.workspace / "out" / "proj" / "main.lua").read_text() == 'print("hi")'

    evil = ctx.workspace / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../../pwned.txt", "x")
    assert run(files.zip_extract(ctx, "evil.zip", "x")).is_error
    assert not (tmp_path / "pwned.txt").exists()


def test_commands_always_ask(tmp_path):
    ctx, asked = make_ctx(tmp_path, answer=False)
    r = run(system.run_command(ctx, "echo hi"))
    assert r.is_error and asked[0][0] == "command"


def test_plan_mode_only_offers_read_only_tools():
    names = {t.name for t in tools_for(model_media=True, plan_mode=True)}
    assert "submit_plan" in names and "read_file" in names
    for forbidden in ("write_file", "edit_file", "delete_path", "run_command", "generate_image", "save_skill"):
        assert forbidden not in names


def test_media_tools_only_for_media_models():
    mini = {t.name for t in tools_for(model_media=False, plan_mode=False)}
    big = {t.name for t in tools_for(model_media=True, plan_mode=False)}
    assert "generate_image" not in mini and "generate_image" in big
    assert "submit_plan" in big            # one plan per task, in any chat (not only Plan mode)


def test_submit_plan_turns_plan_mode_off_only_when_approved(tmp_path):
    ctx, _ = make_ctx(tmp_path, answer=False)
    ctx.session["plan_mode"] = True
    run(system.submit_plan(ctx, "1. do it"))
    assert ctx.session["plan_mode"] is True
    ctx2, _ = make_ctx(tmp_path / "b", answer=True) if (tmp_path / "b").mkdir() is None else (None, None)
    ctx2.session["plan_mode"] = True
    run(system.submit_plan(ctx2, "1. do it"))
    assert ctx2.session["plan_mode"] is False


def test_skills_parse():
    names = {s["name"] for s in system.list_skills()}
    assert {"skill-creator", "roblox-luau", "vscode-coding"} <= names


# --- review fixes: I3, I4 — Xyro's own folder and its private data are off-limits to file tools ---
def test_file_tools_cannot_change_xyro_itself(tmp_path):
    from xyro.config import ROOT
    from xyro.tools.base import Refused
    ctx, asked = make_ctx(tmp_path, answer=True)
    target = ROOT / "xyro" / "zz_should_never_exist.py"
    with pytest.raises(Refused, match="propose_change"):
        run(files.write_file(ctx, str(target), "x = 1"))
    assert not target.exists() and asked == []
    ctx.session["project"] = str(ROOT)          # even when Xyro's folder is the chat's project
    with pytest.raises(Refused):
        run(files.edit_file(ctx, str(ROOT / "README.md"), "Xyro", "Hacked", replace_all=True))
    with pytest.raises(Refused):
        run(files.move_path(ctx, str(ROOT / "README.md"), str(tmp_path / "moved.md")))


def test_file_tools_cannot_touch_private_data(tmp_path):
    from xyro.tools.base import Refused
    ctx, asked = make_ctx(tmp_path, answer=True)
    for p in (".xyro/checkpoints/s/3/manifest.json", ".XYRO/chats/x.json"):
        with pytest.raises(Refused, match="private"):
            run(files.write_file(ctx, p, "[]"))
    assert not (ctx.workspace / ".xyro" / "checkpoints").exists() and asked == []
