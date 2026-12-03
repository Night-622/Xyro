"""Undo checkpoints: before a tool changes a file or folder, its old state is saved here.

Layout: <root>/<chat id>/<turn>/manifest.json plus one backup per changed path.
The first save of a path in a turn wins, so undo always goes back to how it was before the turn.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

MAX_DIR_BYTES = 200 * 1024 * 1024  # bigger folders are noted, not copied


def _size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


class Checkpoints:
    def __init__(self, root: Path):
        self.root = root

    def _dir(self, sid: str, turn: int) -> Path:
        return self.root / sid / str(turn)

    def _manifest(self, sid: str, turn: int) -> list[dict]:
        m = self._dir(sid, turn) / "manifest.json"
        return json.loads(m.read_text(encoding="utf-8")) if m.exists() else []

    def save(self, sid: str, turn: int, path: Path) -> None:
        path = Path(path).resolve()
        while not path.parent.exists() and path.parent != path:   # the change will create folders too:
            path = path.parent                                     # remember the topmost new one
        entries = self._manifest(sid, turn)
        if any(e["path"] == str(path) for e in entries):
            return
        d = self._dir(sid, turn)
        d.mkdir(parents=True, exist_ok=True)
        backup = str(len(entries))
        if not path.exists():
            kind = "absent"
        elif path.is_dir():
            if _size(path) > MAX_DIR_BYTES:
                kind = "too-big"
            else:
                kind = "dir"
                shutil.copytree(path, d / backup)
        else:
            kind = "file"
            shutil.copy2(path, d / backup)
        entries.append({"path": str(path), "kind": kind, "backup": backup})
        (d / "manifest.json").write_text(json.dumps(entries, indent=1), encoding="utf-8")

    def changed(self, sid: str, turn: int) -> list[str]:
        return [e["path"] for e in self._manifest(sid, turn)]

    def restore(self, sid: str, turn: int, only: list[str] | None = None) -> list[str]:
        """Put saved paths back, newest change first. `only`: the paths recorded when the turn ended;
        anything else in the manifest is ignored (the manifest is a file, so don't trust it alone)."""
        d, done = self._dir(sid, turn), []
        allowed = None if only is None else {os.path.normcase(str(Path(x).resolve())) for x in only}
        for e in reversed(self._manifest(sid, turn)):
            p = Path(e["path"])
            if e["kind"] == "too-big" or not str(e.get("backup", "")).isdigit():
                continue
            if allowed is not None and os.path.normcase(str(p.resolve())) not in allowed:
                continue
            if p.is_dir():
                shutil.rmtree(p)
            elif p.exists():
                p.unlink()
            if e["kind"] == "file":
                p.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(d / e["backup"], p)
            elif e["kind"] == "dir":
                shutil.copytree(d / e["backup"], p)
            done.append(str(p))
        return list(reversed(done))
