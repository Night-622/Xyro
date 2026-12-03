"""Subagent types: Markdown files with frontmatter, in Claude Code's format.

    ---
    name: explore
    description: what it is for and when to use it
    tools: read_file, glob_files      (absent or empty = all tools)
    model: nano                       (nano, xyro, pro, max, ultra or inherit)
    ---
    The agent's instructions.

Xyro's own agents live in agents/; Claude Code's personal agents (~/.claude/agents) are read too,
read-only. Xyro's win on a name clash. A broken file is skipped with a log line, never a crash.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from .config import ROOT

AGENTS_DIR = ROOT / "agents"
CLAUDE_AGENTS_DIR = Path.home() / ".claude" / "agents"

# Short model names -> model ids. None = the chat's own model.
MODEL_IDS = {"nano": "xyro-nano", "xyro": "xyro", "pro": "xyro-pro", "max": "xyro-max",
             "ultra": "xyro-ultra", "inherit": None}

# Claude Code's tool names, so agents written for Claude work here too. Unknown names are ignored.
CLAUDE_TOOLS = {
    "Read": ["read_file"], "Write": ["write_file"], "Edit": ["edit_file"], "MultiEdit": ["edit_file"],
    "Glob": ["glob_files"], "Grep": ["search_files"], "LS": ["list_files"],
    "Bash": ["run_command", "command_output", "stop_command"],
    "PowerShell": ["run_command", "command_output", "stop_command"],
    "WebFetch": ["web_fetch"], "WebSearch": ["web_search"], "TodoWrite": ["todo_write"], "Skill": ["load_skill"],
}

NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,48}")
log = logging.getLogger("xyro.agents")


def _frontmatter(text: str) -> tuple[dict, str] | None:
    m = re.match(r"(?s)^﻿?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)(.*)$", text)
    if not m:
        return None
    meta: dict = {}
    key = None
    for line in m.group(1).splitlines():
        item = re.match(r"^\s+-\s*(.*)$", line)
        if item and key:                       # a YAML list under the last key
            prev = meta.get(key)
            meta[key] = (prev if isinstance(prev, list) else []) + [item.group(1).strip().strip("\"'")]
            continue
        if ":" in line and not line[:1].isspace():
            k, v = line.split(":", 1)
            key = k.strip()
            meta[key] = v.strip().strip('"').strip("'")
    return meta, m.group(2)


def _tools(raw) -> list[str] | None:
    if isinstance(raw, list):
        names = raw
    else:
        names = str(raw or "").strip().strip("[]").split(",")
    out: list[str] = []
    for n in (x.strip().strip("\"'") for x in names):
        for t in CLAUDE_TOOLS.get(n, [n] if n else []):
            if t not in out:
                out.append(t)
    return out or None


def parse_agent(path: Path) -> dict | None:
    """One agent file -> {name, description, tools, model, body, path}, or None if it isn't valid."""
    parsed = _frontmatter(Path(path).read_text(encoding="utf-8"))
    if parsed is None:
        return None
    meta, body = parsed
    name, desc = str(meta.get("name") or ""), str(meta.get("description") or "")
    if not NAME_RE.fullmatch(name) or not desc:
        return None
    model = str(meta.get("model") or "inherit").strip().lower()
    return {"name": name, "description": desc, "tools": _tools(meta.get("tools")),
            "model": model if model in MODEL_IDS else "inherit", "body": body, "path": str(path)}


def model_id(agent: dict) -> str | None:
    """The model id an agent runs on, or None for the chat's own model."""
    return MODEL_IDS.get(agent.get("model") or "inherit")


def list_agents() -> list[dict]:
    out, seen = [], set()
    for folder in (AGENTS_DIR, CLAUDE_AGENTS_DIR):
        if not folder.is_dir():
            continue
        for f in sorted(folder.glob("*.md")):
            try:
                a = parse_agent(f)
            except (OSError, UnicodeDecodeError) as e:
                log.warning("skipping agent file %s: %s", f, e)
                continue
            if a is None:
                log.warning("skipping agent file %s: needs frontmatter with a name and a description", f)
                continue
            if a["name"] not in seen:
                seen.add(a["name"])
                out.append({**a, "source": "xyro" if folder == AGENTS_DIR else "claude"})
    return out


def get_agent(name: str) -> dict | None:
    return next((a for a in list_agents() if a["name"] == name), None)
