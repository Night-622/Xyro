"""Undo checkpoints: before a tool changes a file or folder, its old state is saved here.

Layout: <root>/<chat id>/<turn>/manifest.json plus one backup per changed path.
The first save of a path in a turn wins, so undo always goes back to how it was before the turn.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

MAX_DIR_BYTES = 200 * 1024 * 1024   # bigger folders are noted, not copied
MAX_FILE_BYTES = 200 * 1024 * 1024  # same for single files (a 20 GB model must not be copied)


def _over(p: Path, limit: int) -> bool:
    """True as soon as the folder passes `limit` bytes (stops walking early)."""
    total = 0
    for f in p.rglob("*"):
        if f.is_file():
            total += f.stat().st_size
            if total > limit:
                return True
    return False


def _changed_after(folder: Path, ended: float | None) -> bool:
    """Anything in `folder` changed after `ended` (with no time recorded: assume yes, keep it)."""
    if ended is None:
        return True
    return any(f.stat().st_mtime > ended + 2 for f in folder.rglob("*"))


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
            root = self.root.resolve()
            if path == root or path in root.parents or _over(path, MAX_DIR_BYTES):
                kind = "too-big"     # never copy the store into itself, nor huge folders
            else:
                kind = "dir"
                shutil.copytree(path, d / backup)
        elif path.stat().st_size > MAX_FILE_BYTES:
            kind = "too-big"
        else:
            kind = "file"
            shutil.copy2(path, d / backup)
        entries.append({"path": str(path), "kind": kind, "backup": backup})
        (d / "manifest.json").write_text(json.dumps(entries, indent=1), encoding="utf-8")

    def prune(self, days: int = 30) -> int:
        """Delete checkpoints of chats untouched for `days` days. Returns how many chats were pruned."""
        if not self.root.is_dir():
            return 0
        cutoff, n = time.time() - days * 86400, 0
        for chat in self.root.iterdir():
            if chat.is_dir() and chat.stat().st_mtime < cutoff:
                shutil.rmtree(chat, ignore_errors=True)
                n += 1
        return n

    def changed(self, sid: str, turn: int) -> list[str]:
        return [e["path"] for e in self._manifest(sid, turn)]

    def original(self, sid: str, turn: int, path: str | Path) -> tuple[str, Path | None] | None:
        """How one file was before the turn: ("absent", None), ("file", backup path), or None if this turn
        saved nothing for it (or only noted it: too big, a folder)."""
        path = str(path)
        if path.startswith(("\\\\", "//")):     # a network path: never let a caller make us contact a host
            return None
        want = os.path.normcase(os.path.abspath(path))
        for e in self._manifest(sid, turn):
            if not str(e.get("backup", "")).isdigit():
                continue
            have = os.path.normcase(e["path"])
            if e["kind"] == "absent" and want.startswith(have.rstrip("\\/") + os.sep):
                return "absent", None          # inside a folder the turn created
            if have != want:
                continue
            if e["kind"] == "absent":
                return "absent", None
            if e["kind"] == "file":
                return "file", self._dir(sid, turn) / e["backup"]
            return None
        return None

    def restore(self, sid: str, turn: int, only: list[str] | None = None, ended: float | None = None) -> list[str]:
        """Put saved paths back, newest change first. `only`: the paths recorded when the turn ended;
        anything else in the manifest is ignored (the manifest is a file, so don't trust it alone).
        `ended`: when the turn ended; a folder the turn created is kept if anything in it changed later
        (that's the owner's work, and undo must never become a delete)."""
        d, done = self._dir(sid, turn), []
        allowed = None if only is None else {os.path.normcase(str(Path(x).resolve())) for x in only}
        for e in reversed(self._manifest(sid, turn)):
            p = Path(e["path"])
            if e["kind"] == "too-big" or not str(e.get("backup", "")).isdigit():
                continue
            if allowed is not None and os.path.normcase(str(p.resolve())) not in allowed:
                continue
            if p.is_dir():
                if e["kind"] == "absent" and _changed_after(p, ended):
                    continue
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
