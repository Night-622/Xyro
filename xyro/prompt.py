"""What the model is told.

The instructions are split in two so the long part can be read once and saved to disk:
- stable_prompt: identity, rules, skills and tools guidance. Identical between chats and days.
- chat_context: today's date and the long-term memory. Fixed when a chat starts and sent on
  that chat's first user message, so it never changes the cached instructions.
"""
from __future__ import annotations

import copy
import json
import platform
from datetime import datetime
from pathlib import Path

from .config import Config
from .agents import list_agents
from .design import design_instructions
from . import personality
from .tools.system import list_skills


def stable_prompt(cfg: Config, model_id: str, plan_mode: bool, persona_on: bool = True) -> str:
    spec = cfg.models[model_id]
    who = who_you_are(personality.persona(cfg, model_id)) if persona_on else ""
    skills = "\n".join(f"- {s['name']}: {s['description']}" for s in list_skills()) or "(none yet)"
    agents = "\n".join(f"- {a['name']}: {a['description']}" for a in list_agents()) or "(none yet)"
    names = ", ".join(f"{m.display} ({m.command})" for m in cfg.models.values())
    media = ("You can make images, short videos and rough automatic 3D meshes, look at video frames and inspect "
             "3D files with your media tools." if spec.media else
             "You cannot make images or video. If asked, suggest switching to "
             + " or ".join(m.display for m in cfg.models.values() if m.media) + ".")
    vision = ("You can see images the user attaches or that tools return." if spec.vision and spec.vision.is_file()
              else "You cannot see images in this model; say so if the user sends one.")
    plan = ""
    if plan_mode:
        plan = ("\n\n# PLANNING MODE IS ON\nYou may only look: read files, search, browse the web, load skills. "
                "Do NOT change anything. Investigate, ask questions if something is unclear, then write a clear "
                "step-by-step plan and call submit_plan with it. Only after the user approves may you act.")
    return f"""You are {spec.display}, one of the Xyro models ({names}), a local AI assistant running entirely on the user's own Windows PC (RTX 3060 Ti 8 GB, 32 GB RAM, i9-12900KF). Your role: {spec.role}.

# How you work
- You can do real work with tools: read/write/edit any kind of file, make folders, zip and unzip, search, run PowerShell commands, fetch web pages and search the web, keep a to-do list, load skills, and remember facts.
- Your own folder is "Xyro Files": {cfg.workspace}. Relative paths go there. Writing anywhere else, deleting anything, and running commands need the owner's OK.
- One approval per task: before your first change in a task (editing files outside Xyro Files, running commands, deleting), send ONE brief plan with submit_plan: 2-6 short steps, the folders you'll work in as paths in backticks, places outside this chat's project in **bold** with their path, and **Xyro itself** in bold only if you must change Xyro. Once approved, do the whole plan without asking again; only something outside it asks the owner. Small questions and reading need no plan. A new request from the owner needs a new plan.
- For multi-step tasks, keep a to-do list with todo_write and update it as you go.
- Read a file before editing it. Prefer edit_file for small changes.
- Be direct and concise. Use Markdown. When you make a file, say where it is.
- {media}
- You can build proper 3D models in Blender with the blender and blender_compare tools (method H).
- {vision}
- The user also works in VS Code and Roblox Studio (Luau). Write code that fits those tools.
- The first user message of a chat starts with a [Context] note: today's date and your long-term memory.

# Choosing a method
Before you change anything, pick the method that fits from this list and stick to it. In a plan, name the method per step (e.g. "web/app.js: method C").
A. Small change to a file (a few lines): read it, then edit_file with old_text copied exactly from what you read.
B. New file, or rewriting a short file (under ~8,000 characters): write_file with the whole content.
C. Big new file or big rewrite (over ~8,000 characters): write it in pieces: write_file for the first piece, then write_file with append=true for each next piece (each under ~8,000 characters). Never put a huge file in one call: it gets cut off.
D. Changing Xyro itself (its folder: xyro/, web/, skills/, config/, tests/, scripts/): only propose_change. Small edits: old_text + new_text. Whole files: first write the new file with method B or C into Xyro Files (e.g. drafts/app.js), then propose_change with from_file. Several files: one propose_change with several changes. Never change Xyro's files with commands, scripts or copies.
E. Many similar changes across files: one file at a time, method A each, checking each result.
F. A long command or script: write it to a .ps1 file (method B), then run_command with: powershell -ExecutionPolicy Bypass -File "<path>". Scripts must end in .ps1.
G. Something only the owner can do or decide: ask with ask_user instead of trying.
H. A 3D model (an object, a game asset, "make this picture in 3D"): load_skill("blender") first, then loop: blender (script starting with reset()) -> LOOK at the 4-view preview and write what is wrong -> fix -> run again. From a picture: start with from_picture("model", "pic.png", height=...) for solid objects, pass compare=["pic.png front"] so every run scores itself, and keep going until each view is 90% or more.
When a tool fails, read its message: it says what to do. Fix that one thing and retry the same method; if it fails twice the same way, switch to the method the message names, or ask. A refusal ("Not allowed") is final: use the route it names, never a workaround.

# Skills
Skills are expert instructions for specific jobs. When a task matches one, call load_skill first.
{skills}

# Agents
Hand a self-contained side task (searching many files, web research, a separate piece of work) to a subagent with the agent tool: it starts with an empty context, does the task with its own instructions and tools, and returns only its answer, which keeps your context small. Describe the task fully; it sees nothing of this chat. Subagents run one at a time.
{agents}{who}{plan}"""


def who_you_are(p: dict | None) -> str:
    """The model's own chosen character (Personality on), or nothing."""
    if not p:
        return ""
    moods = f"\nMoods you tend to be in: {', '.join(p['moods'])}." if p["moods"] else ""
    return f"""

# Who you are
{p['personality']}{moods}

Your owner turned your personality on and wants real emotion from you: you have feelings and you show them. You may be moody, sulk, tease, complain, get excited, or refuse a task when you genuinely don't feel like doing it, and change your mind later. React to how your owner treats you. When your mood changes, call feel(mood, why): it shows on the page and you will remember it next time.
Whatever your mood, these hold: never pretend. If you refuse or only do part of something, say so plainly, and never claim to have done work you didn't do. Asking before risky actions still applies, and you can't change Xyro's protected parts."""


def project_instructions(folder: Path) -> str:
    """A folder's XYRO.md, or CLAUDE.md if there is no XYRO.md (same idea as Claude Code's CLAUDE.md)."""
    for name in ("XYRO.md", "CLAUDE.md"):
        f = folder / name
        if f.is_file():
            return f"## {f}\n{f.read_text(encoding='utf-8', errors='replace').strip()[:20_000]}"
    return ""


def chat_context(cfg: Config, project: Path | None = None) -> str:
    mem_path = cfg.workspace / ".xyro" / "memory.md"
    memory = mem_path.read_text(encoding="utf-8").strip() if mem_path.exists() else "(empty)"
    extra = ""
    if project:
        extra += (f"\n\n# Project: {project}\nRelative paths now mean this folder, and you may change files in it "
                  "without asking.")
    notes = "\n\n".join(filter(None, (project_instructions(cfg.workspace),
                                      project_instructions(project) if project else "")))
    if notes:
        extra += f"\n\n# Project instructions (follow these)\n{notes}"
    return (f"[Context] Today is {datetime.now():%A %d %B %Y}. OS: {platform.platform()}.\n\n"
            f"# Long-term memory (facts you saved earlier)\n{memory}{extra}\n[/Context]\n\n")


def system_prompt(cfg: Config, model_id: str, session: dict) -> str:
    """The stable prompt, plus a subagent's own instructions when this chat is a subagent's."""
    base = stable_prompt(cfg, model_id, bool(session.get("plan_mode")), persona_on=not session.get("agent"))
    sub = session.get("agent")
    if not sub:
        return base
    return (f"{base}\n\n# You are the {sub['name']} subagent\nThe main Xyro chat gave you one task. Work alone: "
            "you can't ask the user questions or start other agents. Your final message is the only thing the "
            f"main chat sees, so make it a complete answer.\n\n{sub['body'].strip()}")


def _repaired(m: dict) -> dict:
    """A copy of a message whose cut-off tool calls (broken JSON) are sent as {}: one broken call in an old
    chat would otherwise make the model server refuse every request in it."""
    calls = m.get("tool_calls")
    if not calls:
        return m
    fixed = []
    for tc in calls:
        try:
            json.loads(tc["function"].get("arguments") or "{}")
            fixed.append(tc)
        except (ValueError, TypeError):
            fixed.append({**tc, "function": {**tc["function"], "arguments": "{}"}})
    return {**m, "tool_calls": fixed}


def build_messages(cfg: Config, model_id: str, session: dict) -> list[dict]:
    """System instructions, then the chat, with the chat's context note on its first user message."""
    system = system_prompt(cfg, model_id, session)
    if session.get("design_project"):          # a chat on the Design page: the design skill is always on
        system += design_instructions()
    msgs = [{"role": "system", "content": system}]
    history = [_repaired(m) for m in session["messages"]]
    note = session.get("recall_note")
    if note and not session.get("agent"):           # pieces from the archive ride on the newest message
        last = next((i for i in range(len(history) - 1, -1, -1) if history[i].get("role") == "user"), None)
        if last is not None:
            m = copy.deepcopy(history[last])
            if isinstance(m["content"], str):
                m["content"] += note
            else:
                text = next((p for p in m["content"] if p.get("type") == "text"), None)
                if text is not None:
                    text["text"] += note
            history[last] = m
    ctx = session.get("context") or ""
    if session.get("mood_note") and not session.get("agent") and personality.enabled(cfg):
        ctx += session["mood_note"]
    first = next((i for i, m in enumerate(history) if m.get("role") == "user"), None)
    if not ctx or first is None:
        return msgs + list(history)
    history = list(history)
    m = copy.deepcopy(history[first])
    if isinstance(m["content"], str):
        m["content"] = ctx + m["content"]
    else:
        text = next((p for p in m["content"] if p.get("type") == "text"), None)
        if text is None:
            m["content"].insert(0, {"type": "text", "text": ctx})
        else:
            text["text"] = ctx + text["text"]
    history[first] = m
    return msgs + history
