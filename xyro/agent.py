"""The Xyro agent loop: model <-> tools, streamed to the site as events."""
from __future__ import annotations

import asyncio
import base64
import json
import mimetypes
import time
import traceback
from pathlib import Path
from typing import AsyncIterator

import httpx

from .config import Config
from .compact import _chars, compact
from .models import ModelManager, cache_key, effective_ctx
from .tools import ToolContext, ToolResult, tools_for
from .tools.base import Refused
from . import personality
from .progress import reading_event, speed_event, until_stopped, wait_or_stop
from .agents import model_id as model_id_for
from .prompt import build_messages, chat_context, system_prompt

MAX_STEPS = 60


def streak_note(fails: int) -> str:
    """After several failed tool calls in a row, make the model stop and choose a method instead of
    trying one workaround after another."""
    if fails == 3:
        return ("\n\n[Xyro: 3 tool calls in a row failed. Stop guessing. Re-read the error messages: they say "
                "what to do. Pick ONE method from \"Choosing a method\" in your instructions, say in one line "
                "which one and why, then follow it. Never work around a refusal with another tool or a script.]")
    if fails >= 5 and fails % 5 == 0:
        return (f"\n\n[Xyro: {fails} tool calls in a row failed. Don't try again on your own: tell the owner "
                "plainly what failed and what you'd need, and wait for them.]")
    return ""
CHARS_PER_TOKEN = 3          # a cautious guess (code and paths often tokenize at ~3 characters)


def estimate_tokens(session: dict) -> int:
    """The next request's size: the last measured size plus what was added since (tool results, files).
    Measured on the model's own numbers when it can, so it only guesses for the new part."""
    msgs = session.get("messages", [])
    used, n = int(session.get("ctx_used") or 0), session.get("ctx_msgs")
    if not used or n is None or n > len(msgs):
        return sum(_chars(m) for m in msgs) // CHARS_PER_TOKEN
    return used + sum(_chars(m) for m in msgs[n:]) // CHARS_PER_TOKEN


def fit_tool_result(text: str, ctx_tokens: int) -> str:
    """One tool result may use at most a quarter of the model's memory; the middle of a longer one is cut."""
    max_chars = ctx_tokens * CHARS_PER_TOKEN // 4
    if len(text) <= max_chars:
        return text
    head, tail = text[: max_chars * 3 // 4], text[-(max_chars // 4):]
    left_out = len(text) - len(head) - len(tail)
    return (f"{head}\n\n…(cut: {left_out:,} characters left out so this fits in your memory. Read smaller parts, "
            f"e.g. read_file with offset and limit, or search for what you need.)…\n\n{tail}")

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

    def _subagent_model(self, agent_def: dict, model_id: str, ctx: ToolContext) -> str:
        """The agent's own model if it is set up and this chat may switch to it, else the chat's model."""
        want = model_id_for(agent_def) or model_id
        spec = self.cfg.models.get(want)
        if want == model_id or spec is None or not spec.available():
            return model_id
        if ctx.claim_model is not None and not ctx.claim_model(want):
            return model_id   # another chat is running: switching models would cut it off
        return want

    def _helper_runner(self, session: dict, model_id: str, effort: str, ctx: ToolContext):
        """A subagent: fresh context, its type's instructions, tools and model, one task. Shown in a Helper card."""
        async def run_helper(agent_def: dict, task: str) -> str:
            sub_model = self._subagent_model(agent_def, model_id, ctx)
            sub = {"id": f"{session.get('id', 'chat')}-helper", "messages": [{"role": "user", "content": task}],
                   "context": session.get("context"), "project": session.get("project"), "todos": [],
                   "agent": agent_def,
                   "design_project": session.get("design_project")}   # a designer subagent can save frames
            sub_ctx = ToolContext(cfg=ctx.cfg, session=sub, approve=ctx.approve, emit=ctx.emit,
                                  models=ctx.models, model_id=sub_model, checkpoint=ctx.checkpoint,
                                  stop_event=ctx.stop_event)
            spec = self.cfg.models[sub_model]
            read_only = all(t.read_only for t in self._agent_tools(agent_def, spec.media,
                                                                    design_chat=bool(sub["design_project"])))
            await ctx.emit({"type": "helper", "event": {"type": "start", "agent": agent_def["name"], "task": task,
                                                        "read_only": read_only, "model": spec.display}})
            try:
                async for ev in self.run(sub, sub_model, effort, sub_ctx, helper=True):
                    if session.get("stop"):
                        sub["stop"] = True
                    await ctx.emit({"type": "helper", "event": ev})
            finally:
                if sub_model != model_id and ctx.claim_model is not None:
                    ctx.claim_model(model_id)   # the chat is back on its own model (loaded before its next step)
            last = next((m for m in reversed(sub["messages"]) if m.get("role") == "assistant"), {})
            return str(last.get("content") or "")
        return run_helper

    @staticmethod
    def _agent_tools(agent_def: dict | None, media: bool, plan_mode: bool = False, helper: bool = True,
                     design_chat: bool = False, personality: bool = False):
        """The tools a run may use: a subagent gets only its type's list (never agent, ask_user...)."""
        tools = tools_for(media, plan_mode, helper=helper, design_chat=design_chat, personality=personality)
        allowed = (agent_def or {}).get("tools")
        if allowed is not None:
            tools = [t for t in tools if t.name in allowed]
        return tools

    async def _grow(self, model_id: str, spec, ctx: ToolContext) -> bool:
        """Reload the model with its bigger memory, if it has one and no other chat is running."""
        can_grow, grow = getattr(self.models, "can_grow", None), getattr(self.models, "grow", None)
        if not can_grow or not grow or not can_grow(spec):
            return False
        if ctx.can_reload is not None and not ctx.can_reload():
            return False                             # another chat is using the model: summarise instead
        try:
            return bool(await grow(model_id))
        except Exception:
            return False

    async def _ensure(self, model_id: str, stop: asyncio.Event | None) -> AsyncIterator[dict]:
        """Load `model_id` if another one is in memory (a subagent may have switched), showing progress.
        Pressing Stop ends the wait at once (the caller checks ctx.stopped afterwards)."""
        spec = self.cfg.models[model_id]
        loading = asyncio.create_task(self.models.ensure(model_id))
        while not loading.done():
            if await wait_or_stop(asyncio.shield(loading), stop, 1) == "stopped":
                # The load carries on in the background (half-started servers are worse than a
                # finished load), so the next message on this model starts sooner.
                loading.add_done_callback(lambda t: t.cancelled() or t.exception())
                yield {"type": "status", "text": "Stopped."}
                return
            p = self.models.progress
            if not loading.done() and p["state"] == "loading":
                yield {"type": "loading", "model": spec.display, "stage": p["stage"],
                       "fraction": p["fraction"], "elapsed": p["elapsed"]}
        loading.result()  # re-raises a load failure

    async def run(self, session: dict, model_id: str, effort: str, ctx: ToolContext,
                  command: str | None = None, helper: bool = False) -> AsyncIterator[dict]:
        if not helper:
            ctx.run_helper = self._helper_runner(session, model_id, effort, ctx)
        spec = self.cfg.models[model_id]
        async for ev in self._ensure(model_id, ctx.stop_event):
            yield ev
        if ctx.stopped:
            return
        yield {"type": "status", "text": ""}
        sees = bool(spec.vision and spec.vision.is_file())
        session.setdefault("context", chat_context(
            self.cfg, Path(session["project"]) if session.get("project") else None))
        if not helper:
            personality.start_chat_mood(self.cfg, model_id, session)
        sizes = getattr(self.models, "ctx_size", None)
        limit = sizes(model_id, spec) if sizes else effective_ctx(spec)
        if command == "compact":
            yield {"type": "status", "text": "Shrinking the chat…"}
            done = await compact(self.models.base_url, session, limit)
            yield {"type": "text", "text": "Chat shrunk: older messages are now a summary." if done
                   else "This chat is already short; nothing to shrink."}
            yield {"type": "status", "text": ""}
            return

        shrunk_for_overflow = False
        fails = 0                                  # tool calls that failed in a row
        for step in range(MAX_STEPS):
            if session.get("stop"):
                yield {"type": "status", "text": "Stopped."}
                return
            if step:   # only one model fits in memory: a subagent may have loaded another since the last step
                async for ev in self._ensure(model_id, ctx.stop_event):
                    yield ev
                if ctx.stopped:
                    return
            if estimate_tokens(session) > 0.75 * limit and await self._grow(model_id, spec, ctx):
                limit = self.models.ctx_size(model_id, spec)   # more memory instead of a summary
                yield {"type": "status", "text": f"Gave {spec.display} more memory ({limit // 1024}k)."}
            if estimate_tokens(session) > 0.75 * limit:    # the next request might not fit
                yield {"type": "status", "text": "Shrinking the chat to fit…"}
                # the chat only changes once the summary is done, so stopping half-way is safe
                if await wait_or_stop(compact(self.models.base_url, session, limit), ctx.stop_event) == "stopped":
                    yield {"type": "status", "text": "Stopped."}
                    return
                yield {"type": "status", "text": ""}
            plan_mode = bool(session.get("plan_mode"))
            tools = self._agent_tools(session.get("agent"), spec.media, plan_mode, helper,
                                      design_chat=bool(session.get("design_project")),
                                      personality=personality.enabled(self.cfg))
            schemas = [t.schema() for t in tools]
            # saved instructions depend on the memory size too (a grown model can't restore a small one's)
            key = cache_key(f"{model_id}-{limit}", system_prompt(self.cfg, model_id, session), schemas)
            if await self.models.restore_prompt(key):
                yield {"type": "status", "text": "Loaded saved instructions"}
            messages = build_messages(self.cfg, model_id, session)
            body = {"model": model_id, "messages": messages, "stream": True,
                    "tools": schemas, "temperature": 0.6, "top_p": 0.95,
                    "return_progress": True, "timings_per_token": True,
                    **EFFORT.get(effort, EFFORT["medium"])}

            text, thinking, calls = "", "", {}
            last_speed, last_t = 0.0, {}
            async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10)) as client:
                async with client.stream("POST", f"{self.models.base_url}/v1/chat/completions", json=body) as r:
                    if r.status_code != 200:
                        err = (await r.aread()).decode("utf-8", "replace")
                        if r.status_code == 400 and "exceed_context_size" in err and not shrunk_for_overflow:
                            # Still too long for this model (e.g. after switching to one with less memory):
                            # cut big tool results, shrink the chat, and ask again once.
                            shrunk_for_overflow = True
                            if await self._grow(model_id, spec, ctx):     # more memory first, if it can
                                limit = self.models.ctx_size(model_id, spec)
                                yield {"type": "status", "text": f"Gave {spec.display} more memory ({limit // 1024}k)."}
                                continue
                            yield {"type": "status", "text": "Too long for this model: shrinking the chat…"}
                            for m in session["messages"]:
                                if m.get("role") == "tool" and isinstance(m.get("content"), str):
                                    m["content"] = fit_tool_result(m["content"], limit // 2)
                            await compact(self.models.base_url, session, limit)
                            session.pop("ctx_msgs", None)
                            yield {"type": "status", "text": ""}
                            continue
                        yield {"type": "error", "text": f"Model server error {r.status_code}: {err[:500]}"}
                        return
                    # Stop ends the stream at once, even mid-prompt-reading; leaving this block
                    # closes the connection, which makes llama-server stop working on it too.
                    async for line in until_stopped(r.aiter_lines(), ctx.stop_event):
                        if session.get("stop"):
                            break
                        if not line.startswith("data: ") or line == "data: [DONE]":
                            continue
                        chunk = json.loads(line[6:])
                        if "prompt_progress" in chunk:
                            yield reading_event(chunk["prompt_progress"])
                        last_t = chunk.get("timings") or last_t
                        sp = speed_event(chunk.get("timings") or {})
                        if sp and time.monotonic() - last_speed >= 1:
                            last_speed = time.monotonic()
                            yield sp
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

            session["ctx_used"] = sum(int(last_t.get(k) or 0) for k in ("cache_n", "prompt_n", "predicted_n"))
            stopped = bool(session.get("stop") or ctx.stopped)
            if stopped:
                calls = {}                       # half-written tool calls must never run
            msg: dict = {"role": "assistant", "content": text}
            if thinking:
                msg["reasoning_content"] = thinking
            cut_off: dict[str, int] = {}         # call id -> characters written before the reply ran out
            if calls:
                msg["tool_calls"] = []
                for k, c in sorted(calls.items()):
                    cid, args_text = c["id"] or f"call_{step}_{k}", c["args"] or "{}"
                    try:
                        json.loads(args_text)
                    except json.JSONDecodeError:
                        # Cut off mid-way: never keep broken JSON in the chat (the model server would
                        # refuse every later request); the tool result below tells the model.
                        cut_off[cid] = len(args_text)
                        args_text = "{}"
                    msg["tool_calls"].append({"id": cid, "type": "function",
                                              "function": {"name": c["name"], "arguments": args_text}})
            session["messages"].append(msg)
            session["ctx_msgs"] = len(session["messages"])   # ctx_used covers everything up to here
            if not stopped:
                await self.models.save_prompt(key)  # no-op once these instructions are saved
            yield {"type": "turn_end"}
            if stopped:
                yield {"type": "status", "text": "Stopped."}
                return
            if not calls:
                return

            pending_images: list[str] = []
            for call in msg["tool_calls"]:
                name = call["function"]["name"]
                if call["id"] in cut_off:
                    args, result = {}, ToolResult(
                        f"Your {name} call was cut off before it finished (your reply ran out of room after "
                        f"{cut_off[call['id']]:,} characters), so nothing was done. Send big content in parts: "
                        "design_frame with part and parts (e.g. part 1 of 3), write_file with append=true for "
                        "each next piece of a file, and keep each part under about 8,000 characters.",
                        is_error=True)
                else:
                    try:
                        args = json.loads(call["function"]["arguments"] or "{}")
                    except json.JSONDecodeError as e:
                        args, result = {}, ToolResult(f"Arguments were not valid JSON: {e}", is_error=True)
                    else:
                        result = None
                yield {"type": "tool_start", "id": call["id"], "name": name, "args": args}
                if result is None and (session.get("stop") or ctx.stopped):
                    result = ToolResult("Stopped by the user; this tool did not run.", is_error=True)
                if result is None:
                    tool = {t.name: t for t in tools}.get(name)   # includes MCP tools
                    if tool is None:
                        result = ToolResult(f"Tool {name!r} is not available"
                                            f"{' in planning mode' if session.get('plan_mode') else ''}.",
                                            is_error=True)
                    else:
                        try:
                            out = await tool.handler(ctx, **args)
                            result = out if isinstance(out, ToolResult) else ToolResult(str(out))
                        except Refused as e:
                            result = ToolResult(f"Not allowed: {e}", is_error=True)
                        except TypeError as e:
                            result = ToolResult(f"Bad arguments for {name}: {e}", is_error=True)
                        except Exception as e:  # a tool crash must not kill the chat
                            result = ToolResult(f"{name} failed: {e}\n{traceback.format_exc(limit=3)}",
                                                is_error=True)
                yield {"type": "tool_end", "id": call["id"], "name": name, "ok": not result.is_error,
                       "text": result.text[:4000], "files": result.files}
                fails = fails + 1 if result.is_error else 0
                session["messages"].append({"role": "tool", "tool_call_id": call["id"],
                                            "content": fit_tool_result(result.text, limit) + streak_note(fails)})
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
