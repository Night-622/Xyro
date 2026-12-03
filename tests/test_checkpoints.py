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
    import time
    cp.restore("s", 1, ended=time.time())        # nothing changed in it since the turn ended
    assert not (tmp_path / "made").exists() and tmp_path.exists()


def test_restore_keeps_a_created_folder_when_it_cant_tell_when_the_turn_ended(tmp_path):
    cp = Checkpoints(tmp_path / "cp")
    f = tmp_path / "made" / "xyro.txt"
    cp.save("s", 1, f)
    f.parent.mkdir(parents=True)
    f.write_text("x")
    cp.restore("s", 1)                            # old records: no end time, so never delete
    assert f.exists()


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


# --- review fix I5: checkpoints must stay cheap and never copy into themselves ---------------
def test_big_files_are_noted_not_copied(tmp_path, monkeypatch):
    import xyro.checkpoints as cps
    monkeypatch.setattr(cps, "MAX_FILE_BYTES", 10)
    cp, f = Checkpoints(tmp_path / "cp"), tmp_path / "model.gguf"
    f.write_bytes(b"x" * 100)
    cp.save("s", 1, f)
    assert not any((tmp_path / "cp" / "s" / "1").glob("[0-9]*"))   # no backup copy
    assert cp.changed("s", 1) == [str(f.resolve())]


def test_folder_holding_the_store_is_never_copied(tmp_path):
    ws = tmp_path / "ws"
    cp = Checkpoints(ws / ".xyro" / "checkpoints")
    (ws / "a.txt").parent.mkdir(parents=True)
    (ws / "a.txt").write_text("x")
    cp.save("s", 1, ws)                       # e.g. make_folder(".") or zip_extract into the workspace
    assert not (ws / ".xyro" / "checkpoints" / "s" / "1" / "0").exists()


def test_make_folder_on_existing_folder_saves_nothing(tmp_path):
    from xyro.config import Config
    from xyro.tools.base import ToolContext
    ws = tmp_path / "Xyro Files"
    (ws / "proj").mkdir(parents=True)
    saved = []

    async def approve(*a):
        return True

    async def emit(ev):
        pass

    ctx = ToolContext(cfg=Config(workspace=ws), session={}, approve=approve, emit=emit, checkpoint=saved.append)
    asyncio.run(files.make_folder(ctx, "proj"))
    assert saved == []
    asyncio.run(files.make_folder(ctx, "new-one"))
    assert len(saved) == 1


def test_prune_removes_old_checkpoints(tmp_path):
    import os
    import time as _t
    cp, f = Checkpoints(tmp_path / "cp"), tmp_path / "a.txt"
    f.write_text("x")
    cp.save("old-chat", 1, f)
    cp.save("new-chat", 1, f)
    old = tmp_path / "cp" / "old-chat"
    os.utime(old, (_t.time() - 40 * 86400, _t.time() - 40 * 86400))
    assert cp.prune(days=30) == 1
    assert not old.exists() and (tmp_path / "cp" / "new-chat").exists()
