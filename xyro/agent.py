"""The Xyro agent loop: model <-> tools, streamed to the site as events."""
from __future__ import annotations

import base64
import json
import mimetypes
import platform
import traceback
from datetime import datetime
from pathlib import Path
from typing import AsyncIterator

import httpx

from .config import Config
from .models import ModelManager
from .tools import ALL_TOOLS, ToolContext, ToolResult, tools_for
from .tools.system import list_skills

MAX_STEPS = 60

# effort -> llama-server request fields (Qwen/MiMo thinking).
EFFORT = {
    "low":    {"reasoning_effort": "none"},
    "medium": {"thinking_budget_tokens": 2048},
    "high":   {"thinking_budget_tokens": 8192},
    "max":    {"thinking_budget_tokens": -1},
}


def system_prompt(cfg: Config, model_id: str, session: dict) -> str:
    spec = cfg.models[model_id]
    skills = "\n".join(f"- {s['name']}: {s['description']}" for s in list_skills()) or "(none yet)"
    mem_path = cfg.workspace / ".xyro" / "memory.md"
    memory = mem_path.read_text(encoding="utf-8").strip() if mem_path.exists() else "(empty)"
    names = ", ".join(f"{m.display} ({m.command})" for m in cfg.models.values())
    media = ("You can make images, short videos and 3D models, look at video frames and inspect 3D files "
             "with your media tools." if spec.media else
             "You cannot make images, video or 3D. If asked, suggest switching to Xyro, Xyro Max or Xyro Ultra.")
    vision = ("You can see images the user attaches or that tools return." if spec.vision and spec.vision.is_file()
              else "You cannot see images in this model; say so if the user sends one.")
    plan = ""
    if session.get("plan_mode"):
        plan = ("\n\n# PLANNING MODE IS ON\nYou may only look: read files, search, browse the web, load skills. "
                "Do NOT change anything. Investigate, ask questions if something is unclear, then write a clear "
                "step-by-step plan and call submit_plan with it. Only after the user approves may you act.")
    return f"""You are {spec.display}, one of the Xyro models ({names}), a local AI assistant running entirely on the user's own Windows PC (RTX 3060 Ti 8 GB, 32 GB RAM, i9-12900KF). Your role: {spec.role}.

Today is {datetime.now():%A %d %B %Y, %H:%M}. OS: {platform.platform()}.

# How you work
- You can do real work with tools: read/write/edit any kind of file, make folders, zip and unzip, search, run PowerShell commands, fetch web pages and search the web, keep a to-do list, load skills, and remember facts.
- Your own folder is "Xyro Files": {cfg.workspace}. Relative paths go there. Writing anywhere else, deleting anything, and running commands all ask the user first; the user can say no, so explain briefly why you need it.
- For multi-step tasks, keep a to-do list with todo_write and update it as you go.
- Read a file before editing it. Prefer edit_file for small changes.
- Be direct and concise. Use Markdown. When you make a file, say where it is.
- {media}
- {vision}
- The user also works in VS Code and Roblox Studio (Luau). Write code that fits those tools.

# Skills
Skills are expert instructions for specific jobs. When a task matches one, call load_skill first.
{skills}

# Long-term memory (facts you saved earlier)
{memory}{plan}"""


def _image_part(path: str) -> dict:
    mime = mimetypes.guess_type(path)[0] or "image/png"
    data = base64.b64encode(Path(path).read_bytes()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}}


class Agent:
    def __init__(self, cfg: Config, models: ModelManager):
        self.cfg, self.models = cfg, models

    async def run(self, session: dict, model_id: str, effort: str, ctx: ToolContext) -> AsyncIterator[dict]:
        spec = self.cfg.models[model_id]
        yield {"type": "status", "text": f"Loading {spec.display}..."}
        await self.models.ensure(model_id)
        yield {"type": "status", "text": ""}
        sees = bool(spec.vision and spec.vision.is_file())

        for step in range(MAX_STEPS):
            if session.get("stop"):
                yield {"type": "status", "text": "Stopped."}
                return
            tools = tools_for(spec.media, bool(session.get("plan_mode")))
            messages = [{"role": "system", "content": system_prompt(self.cfg, model_id, session)}]
            messages += session["messages"]
            body = {"model": model_id, "messages": messages, "stream": True,
                    "tools": [t.schema() for t in tools], "temperature": 0.6, "top_p": 0.95,
                    **EFFORT.get(effort, EFFORT["medium"])}

            text, thinking, calls = "", "", {}
            async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10)) as client:
                async with client.stream("POST", f"{self.models.base_url}/v1/chat/completions", json=body) as r:
                    if r.status_code != 200:
                        err = (await r.aread()).decode("utf-8", "replace")
                        yield {"type": "error", "text": f"Model server error {r.status_code}: {err[:500]}"}
                        return
                    async for line in r.aiter_lines():
                        if session.get("stop"):
                            break
                        if not line.startswith("data: ") or line == "data: [DONE]":
                            continue
                        chunk = json.loads(line[6:])
                        if "timings" in chunk:
                            t = chunk["timings"]
                            yield {"type": "speed", "tps": round(t.get("predicted_per_second", 0), 1)}
                        if not chunk.get("choices"):
                            continue
                        delta = chunk["choices"][0].get("delta", {})
                        if delta.get("reasoning_content"):
                            thinking += delta["reasoning_content"]
                            yield {"type": "thinking", "text": delta["reasoning_content"]}
                        if delta.get("content"):
                            text += delta["content"]
                            yield {"type": "text", "text": delta["content"]}
                        for tc in delta.get("tool_calls") or []:
                            c = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "args": ""})
                            c["id"] = tc.get("id") or c["id"]
                            fn = tc.get("function", {})
                            c["name"] += fn.get("name") or ""
                            c["args"] += fn.get("arguments") or ""

            msg: dict = {"role": "assistant", "content": text}
            if thinking:
                msg["reasoning_content"] = thinking
            if calls:
                msg["tool_calls"] = [{"id": c["id"] or f"call_{step}_{k}", "type": "function",
                                      "function": {"name": c["name"], "arguments": c["args"] or "{}"}}
                                     for k, c in sorted(calls.items())]
            session["messages"].append(msg)
            yield {"type": "turn_end"}
            if not calls:
                return

            pending_images: list[str] = []
            for call in msg["tool_calls"]:
                name = call["function"]["name"]
                try:
                    args = json.loads(call["function"]["arguments"] or "{}")
                except json.JSONDecodeError as e:
                    args, result = {}, ToolResult(f"Arguments were not valid JSON: {e}", is_error=True)
                else:
                    result = None
                yield {"type": "tool_start", "id": call["id"], "name": name, "args": args}
                if result is None:
                    tool = ALL_TOOLS.get(name)
                    allowed = {t.name for t in tools}
                    if tool is None or name not in allowed:
                        result = ToolResult(f"Tool {name!r} is not available"
                                            f"{' in planning mode' if session.get('plan_mode') else ''}.",
                                            is_error=True)
                    else:
                        try:
                            out = await tool.handler(ctx, **args)
                            result = out if isinstance(out, ToolResult) else ToolResult(str(out))
                        except TypeError as e:
                            result = ToolResult(f"Bad arguments for {name}: {e}", is_error=True)
                        except Exception as e:  # a tool crash must not kill the chat
                            result = ToolResult(f"{name} failed: {e}\n{traceback.format_exc(limit=3)}",
                                                is_error=True)
                yield {"type": "tool_end", "id": call["id"], "name": name, "ok": not result.is_error,
                       "text": result.text[:4000], "files": result.files}
                session["messages"].append({"role": "tool", "tool_call_id": call["id"], "content": result.text})
                pending_images += result.images
            if pending_images:
                if sees:
                    session["messages"].append({"role": "user", "content": [
                        {"type": "text", "text": "(Images returned by your tools, attached automatically.)"},
                        *[_image_part(p) for p in pending_images[:12]]]})
                else:
                    session["messages"].append({"role": "user", "content":
                        "(Your tools returned images, but this model can't see images.)"})
        yield {"type": "error", "text": f"Stopped after {MAX_STEPS} steps."}
