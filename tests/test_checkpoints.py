"""Undo: every file Xyro changes in a turn can be put back the way it was."""
import asyncio
from pathlib import Path

from xyro.checkpoints import Checkpoints
from xyro.config import Config
from xyro.tools import files
from xyro.tools.base import ToolContext


def test_restore_overwritten_file(tmp_path):
    cp, f = Checkpoints(tmp_path / "cp"), tmp_path / "a.txt"
    f.write_text("before")
    cp.save("s", 1, f)
    f.write_text("after")
    assert cp.restore("s", 1) == [str(f)]
    assert f.read_text() == "before"


def test_restore_removes_new_file(tmp_path):
    cp, f = Checkpoints(tmp_path / "cp"), tmp_path / "new.txt"
    cp.save("s", 1, f)
    f.write_text("made by Xyro")
    cp.restore("s", 1)
    assert not f.exists()


def test_restore_deleted_folder(tmp_path):
    cp, d = Checkpoints(tmp_path / "cp"), tmp_path / "proj"
    (d / "sub").mkdir(parents=True)
    (d / "sub" / "main.lua").write_text('print("hi")')
    cp.save("s", 2, d)
    import shutil
    shutil.rmtree(d)
    cp.restore("s", 2)
    assert (d / "sub" / "main.lua").read_text() == 'print("hi")'


def test_two_edits_one_turn_restore_original(tmp_path):
    cp, f = Checkpoints(tmp_path / "cp"), tmp_path / "a.txt"
    f.write_text("v1")
    cp.save("s", 1, f)
    f.write_text("v2")
    cp.save("s", 1, f)  # second change in the same turn must not overwrite the saved original
    f.write_text("v3")
    cp.restore("s", 1)
    assert f.read_text() == "v1"
    assert cp.changed("s", 1) == [str(f)]


def test_tools_checkpoint_before_write(tmp_path):
    ws = tmp_path / "Xyro Files"
    ws.mkdir()
    cp = Checkpoints(ws / ".xyro" / "checkpoints")

    async def approve(*a):
        return True

    async def emit(ev):
        pass

    ctx = ToolContext(cfg=Config(workspace=ws), session={"id": "s", "turn": 3}, approve=approve, emit=emit,
                      checkpoint=lambda p: cp.save("s", 3, p))
    (ws / "notes.txt").write_text("original")
    asyncio.run(files.write_file(ctx, "notes.txt", "changed"))
    asyncio.run(files.edit_file(ctx, "notes.txt", "changed", "changed again"))
    asyncio.run(files.write_file(ctx, "brand-new.txt", "x"))
    cp.restore("s", 3)
    assert (ws / "notes.txt").read_text() == "original" and not (ws / "brand-new.txt").exists()


def test_restore_removes_folders_the_change_created(tmp_path):
    cp = Checkpoints(tmp_path / "cp")
    f = tmp_path / "made" / "by" / "xyro.txt"
    cp.save("s", 1, f)
    f.parent.mkdir(parents=True)
    f.write_text("x")
    cp.restore("s", 1)
    assert not (tmp_path / "made").exists() and tmp_path.exists()


def test_restore_only_touches_recorded_paths(tmp_path):
    import json
    cp, f, victim = Checkpoints(tmp_path / "cp"), tmp_path / "a.txt", tmp_path / "Documents"
    victim.mkdir()
    (victim / "precious.txt").write_text("keep me")
    f.write_text("before")
    cp.save("s", 1, f)
    f.write_text("after")
    m = tmp_path / "cp" / "s" / "1" / "manifest.json"          # a tampered manifest
    entries = json.loads(m.read_text()) + [{"path": str(victim), "kind": "absent", "backup": "9"}]
    m.write_text(json.dumps(entries))
    cp.restore("s", 1, only=[str(f)])
    assert (victim / "precious.txt").read_text() == "keep me" and f.read_text() == "before"
