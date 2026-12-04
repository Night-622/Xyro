"""One approval per task: an approved plan becomes a grant, and actions inside it don't ask again.

A plan names the folders it works in (in backticks or brackets). A normal grant covers editing files and
running commands inside those folders; a grant from an /auto task also covers deletes and outside
services inside them, and changes to Xyro itself only when the plan names Xyro itself in bold.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

NORMAL = {"write", "command"}
AUTO = NORMAL | {"delete", "mcp"}
SELF = {"self_edit", "skill"}          # changing Xyro itself (code, skills, agents)

_SELF_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_SELF_WORDS = re.compile(r"\b(itself|structure|code|engine|self)\b", re.I)
_PATHS = [re.compile(r"`([^`\n]+)`"), re.compile(r"\(([A-Za-z]:[\\/][^()\n]*)\)"),
          re.compile(r"(?<![`(\w])([A-Za-z]:[\\/][^\s`*\"'<>|(),;]+)")]


def _norm(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def _forbidden(folder: Path) -> bool:
    """Folders a plan may never grant as a whole: a drive, Windows, Program Files, the home folder."""
    f = _norm(folder)
    if len(Path(f).parts) <= 1:                                   # C:\
        return True
    windir = os.environ.get("WINDIR", r"C:\Windows")
    blocked = [windir, os.environ.get("ProgramFiles", r"C:\Program Files"),
               os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), str(Path.home()),
               str(Path.home().parent)]
    return f in {_norm(b) for b in blocked}


def parse_plan(text: str) -> dict:
    """The folders a plan names (existing ones only) and whether it names Xyro itself in bold."""
    folders: list[str] = []
    for rx in _PATHS:
        for m in rx.finditer(text or ""):
            raw = m.group(1).strip().strip('"').rstrip(".,;:")
            if not re.match(r"^[A-Za-z]:[\\/]", raw):
                continue
            p = Path(os.path.expandvars(raw))
            if p.is_dir() or (not p.exists() and not p.suffix and p.parent.is_dir()):
                folder = p                       # a folder, or a new one to create: only its own contents
            elif p.suffix and p.parent.is_dir():
                folder = p.parent                # a file (new or existing): the folder it's in
            else:
                continue
            if _forbidden(folder):
                continue
            f = str(folder.resolve())
            if f not in folders:
                folders.append(f)
    self_ = False
    for m in _SELF_BOLD.finditer(text or ""):
        bold = m.group(1).strip().lower()
        if re.search(r"\bxyro\b", bold) and (bold == "xyro" or _SELF_WORDS.search(bold)):
            self_ = True
    return {"folders": folders, "self": self_}


def inside(path, folder) -> bool:
    p, f = _norm(path), _norm(folder)
    return p == f or p.startswith(f.rstrip("\\/") + os.sep)


def covers(grant: dict | None, kind: str, path=None) -> bool:
    """Does this approved plan already allow this action?"""
    if not grant:
        return False
    auto = bool(grant.get("auto"))
    if kind in SELF:
        return auto and bool(grant.get("self"))
    if kind not in (AUTO if auto else NORMAL):
        return False
    if kind == "mcp":
        return True                                              # outside services: auto plans only
    if path is None:
        return False
    return any(inside(path, f) for f in grant.get("folders", []))
