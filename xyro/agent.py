"""The Xyro agent loop: model <-> tools, streamed to the site as events."""
from __future__ import annotations

import base64
import json
import mimetypes
import traceback
from pathlib import Path
from typing import AsyncIterator

import httpx

from .config import Config
from .models import ModelManager
from .tools import ALL_TOOLS, ToolContext, ToolResult, tools_for
from .prompt import build_messages, chat_context

MAX_STEPS = 60

# effort -> llama-server request fields (Qwen/MiMo thinking).
EFFORT = {
    "low":    {"reasoning_effort": "none"},
    "medium": {"thinking_budget_tokens": 2048},
    "high":   {"thinking_budget_tokens": 8192},
    "max":    {"thinking_budget_tokens": -1},
}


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
        session.setdefault("context", chat_context(self.cfg))

        for step in range(MAX_STEPS):
            if session.get("stop"):
                yield {"type": "status", "text": "Stopped."}
                return
            tools = tools_for(spec.media, bool(session.get("plan_mode")))
            messages = build_messages(self.cfg, model_id, session)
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
