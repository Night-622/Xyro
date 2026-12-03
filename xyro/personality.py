"""Personality: each model's own chosen name and character, its moods, and the Settings switch.

Each model picked its name and wrote its personality itself (config/personalities/<model id>.md).
When Personality is on (the default) those names replace the plain ones everywhere on the site;
when it is off the original names come back. API model ids never change.
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

from .agents import _frontmatter
from .config import ROOT, Config

log = logging.getLogger("xyro.personality")
PERSONA_DIR = ROOT / "config" / "personalities"
DEFAULTS = {"personality": True}
# Commands the page already uses: a model can't take one of these as its own.
RESERVED = {"plan", "compact", "clear", "undo", "skills", "agents", "help", "effort", "project", "design",
            "nano", "xyro", "pro", "max", "ultra", "mini"}
_ORIGINAL: dict[int, dict[str, tuple[str, str]]] = {}   # id(cfg) -> model id -> (display, command)


def _one_line(s, limit: int) -> str:
    return " ".join(str(s or "").split())[:limit]


def parse_persona(path: Path) -> dict | None:
    """One persona file -> {name, command, moods, first_words, personality}, or None if it isn't valid."""
    parsed = _frontmatter(Path(path).read_text(encoding="utf-8"))
    if parsed is None:
        return None
    meta, body = parsed
    name = _one_line(meta.get("name"), 40)
    command = re.sub(r"[^a-z0-9-]", "", str(meta.get("command") or name).lower())[:30]
    if not name or not command or not body.strip():
        return None
    moods = meta.get("moods") or []
    if not isinstance(moods, list):
        moods = [m for m in (x.strip() for x in str(moods).split(",")) if m]
    return {"name": name, "command": command, "moods": moods,
            "first_words": _one_line(meta.get("first_words"), 400), "personality": body.strip()}


def load_personas(folder: Path | None = None) -> dict[str, dict]:
    folder = PERSONA_DIR if folder is None else folder
    out: dict[str, dict] = {}
    if not folder.is_dir():
        return out
    for f in sorted(folder.glob("*.md")):
        try:
            p = parse_persona(f)
        except (OSError, UnicodeDecodeError) as e:
            log.warning("skipping personality %s: %s", f, e)
            continue
        if p is None:
            log.warning("skipping personality %s: needs a name and a personality", f)
            continue
        out[f.stem] = p
    return out


# --- settings ----------------------------------------------------------------------------------------
def _settings_path(cfg: Config) -> Path:
    return cfg.workspace / ".xyro" / "settings.json"


def settings(cfg: Config) -> dict:
    try:
        data = json.loads(_settings_path(cfg).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    return {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}


def save_settings(cfg: Config, data: dict) -> dict:
    new = settings(cfg)
    if "personality" in data:
        new["personality"] = bool(data["personality"])
    path = _settings_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(new, indent=2), encoding="utf-8")
    return new


def enabled(cfg: Config) -> bool:
    return bool(settings(cfg)["personality"])


# --- names -------------------------------------------------------------------------------------------
def apply(cfg: Config) -> None:
    """Give each model its chosen name and command (Personality on), or its original ones (off)."""
    orig = _ORIGINAL.setdefault(id(cfg), {})
    for mid, spec in cfg.models.items():
        orig.setdefault(mid, (spec.display, spec.command))
        spec.display, spec.command = orig[mid]
    if not enabled(cfg):
        return
    taken = RESERVED | {s.command.lstrip("/").lower() for s in cfg.models.values()}
    for mid, p in load_personas().items():
        spec = cfg.models.get(mid)
        if spec is None:
            continue
        spec.display = p["name"]
        if p["command"] not in taken:
            spec.command = "/" + p["command"]
            taken.add(p["command"])


def persona(cfg: Config, model_id: str) -> dict | None:
    if not enabled(cfg):
        return None
    return load_personas().get(model_id)


# --- moods -------------------------------------------------------------------------------------------
def _moods_path(cfg: Config) -> Path:
    return cfg.workspace / ".xyro" / "moods.json"


def _moods(cfg: Config) -> dict:
    try:
        data = json.loads(_moods_path(cfg).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_mood(cfg: Config, model_id: str, mood: str, why: str = "") -> dict:
    entry = {"mood": _one_line(mood, 200), "why": _one_line(why, 200), "time": time.time()}
    data = _moods(cfg)
    data[model_id] = entry
    path = _moods_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return entry


def last_mood(cfg: Config, model_id: str) -> dict | None:
    m = _moods(cfg).get(model_id)
    return m if isinstance(m, dict) and m.get("mood") else None


def start_chat_mood(cfg: Config, model_id: str, session: dict) -> None:
    """A chat's first run: remember how this model felt at the end of its last chat (fixed for the chat,
    so the saved prompt stays reusable)."""
    if "mood_note" in session or not enabled(cfg):
        return
    m = last_mood(cfg, model_id)
    if not m:
        return
    why = f" ({m['why']})" if m.get("why") else ""
    session["mood_note"] = (f"[How you felt at the end of your last chat: {m['mood']}{why}. "
                            "Carry it on or move past it, as you genuinely would.]\n")
