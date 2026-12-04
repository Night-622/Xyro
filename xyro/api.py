"""The API other apps use, with the keys the owner creates on the site.

- OpenAI-compatible: GET /v1/models, POST /v1/chat/completions. Without `tools` the full Xyro agent
  answers; with `tools` the request goes straight to the model, for clients that run their own tool loop.
- Native: POST /v1/xyro/chat streams the same events the site gets (progress, tools, questions, approvals).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from pathlib import Path
from typing import AsyncIterator, Awaitable, Callable

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from . import personality
from .apikeys import KeyStore
from .config import Config
from .progress import with_heartbeats
from .prompt import chat_context
from .runner import TRUSTED_KINDS, Runner, busy_conflict

# Model ids from before the rename (2026-12-03) keep working.
ALIASES = {"xyro-mini": "xyro"}
EFFORTS = {"none": "low", "minimal": "low", "low": "low", "medium": "medium", "high": "high", "max": "max"}
Proxy = Callable[[str, dict], Awaitable[dict | AsyncIterator[bytes]]]


def _err(status: int, message: str, type_: str, code: str | None = None) -> JSONResponse:
    return JSONResponse({"error": {"message": message, "type": type_, "code": code}}, status_code=status)


def _sse(obj) -> str:
    return f"data: {obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False)}\n\n"


def make_router(runner: Runner, keys: KeyStore, cfg: Config, proxy: Proxy | None = None) -> APIRouter:
    router = APIRouter()

    def key_of(request: Request) -> dict | None:
        auth = request.headers.get("authorization", "")
        plain = auth[7:].strip() if auth.lower().startswith("bearer ") else request.headers.get("x-api-key")
        return keys.verify(plain)

    def unauthorized() -> JSONResponse:
        return _err(401, "Missing or invalid Xyro API key. Create one on the Xyro site (Keys).", "invalid_api_key",
                    "invalid_api_key")

    def available(model_id: str) -> bool:
        spec = cfg.models.get(model_id)
        return bool(spec and spec.available())

    def own_session(raw: str | None, key: dict, prefix: str = "api-"):
        """The chat for this key: ids are prefixed so they never clash with site chats."""
        sid = (raw or uuid.uuid4().hex[:12]).strip()
        sid = sid if sid.startswith("api-") else prefix + sid
        try:
            s = runner.session(sid)
        except ValueError as e:
            return None, _err(400, str(e), "invalid_request_error")
        if s.get("key_id") and s["key_id"] != key["id"]:
            return None, _err(403, "That chat belongs to another API key.", "permission_error")
        s["key_id"], s["key_name"] = key["id"], key["name"]
        return s, None

    def owns(key: dict, sid: str | None) -> bool:
        return bool(sid) and runner.sessions.get(sid, {}).get("key_id") == key["id"]

    # --- models ------------------------------------------------------------------------
    @router.get("/v1/models")
    async def models(request: Request):
        if not key_of(request):
            return unauthorized()
        # display/command: the model's current name (its chosen one when Personality is on).
        return {"object": "list", "data": [{"id": m.id, "object": "model", "created": 0, "owned_by": "xyro",
                                            "name": m.display, "display": m.display, "command": m.command,
                                            "greeting": (personality.persona(cfg, m.id) or {}).get("first_words", "")}
                                           for m in cfg.models.values() if m.available()]}

    # --- native -------------------------------------------------------------------------
    @router.post("/v1/xyro/chat")
    async def native_chat(request: Request):
        key = key_of(request)
        if not key:
            return unauthorized()
        body = await request.json()
        model_id = body.get("model") or cfg.default_model
        if model_id not in cfg.models:
            model_id = ALIASES.get(model_id, model_id)
        if not available(model_id):
            return _err(404, f"Model {model_id!r} isn't available.", "invalid_request_error", "model_not_found")
        s, error = own_session(body.get("session_id"), key)
        if error:
            return error
        if body.get("project"):
            folder = Path(str(body["project"])).expanduser().resolve()
            if not folder.is_dir():
                return _err(400, f"No such folder: {folder}", "invalid_request_error")
            # Relative paths go there, but writes in it still follow the key's policy (project_by).
            s["project"], s["project_by"], s["context"] = str(folder), "api", chat_context(cfg, folder)
        q = runner.start_chat(s["id"], str(body.get("message") or ""), model_id,
                              effort=EFFORTS.get(str(body.get("effort", "medium")), "medium"),
                              plan_mode=body.get("plan_mode"), source="api", key=key, key_lookup=keys.get,
                              # "questions": false = nobody is there to answer (a GitHub job, a script)
                              questions=body.get("questions", True) is not False)

        async def stream():
            # turn: this reply's number, for /v1/xyro/original and /v1/xyro/undo
            yield _sse({"type": "session", "id": s["id"], "title": s["title"], "turn": s.get("turn", 0)})
            if isinstance(q, dict):
                yield _sse(q["busy"])
            else:
                async for ev in with_heartbeats(q, 3.0):
                    yield _sse(ev)
            yield _sse({"type": "done"})
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    @router.post("/v1/xyro/approval/{aid}")
    async def native_approval(aid: str, request: Request):
        key = key_of(request)
        if not key:
            return unauthorized()
        p = runner.pending.get(aid)
        if not p or not owns(key, p["session"]):
            return _err(404, "No such approval for this key.", "invalid_request_error")
        if p["kind"] not in TRUSTED_KINDS:
            return _err(403, "Only the owner can approve this, on the Xyro site.", "permission_error")
        fut = runner.approvals.get(aid)
        if fut and not fut.done():
            fut.set_result((bool((await request.json()).get("approved")), False))
        return {"ok": True}

    @router.post("/v1/xyro/answer/{qid}")
    async def native_answer(qid: str, request: Request):
        key = key_of(request)
        if not key:
            return unauthorized()
        if not owns(key, runner.owner.get(qid)):
            return _err(404, "No such question for this key.", "invalid_request_error")
        body = await request.json()
        fut = runner.questions.get(qid)
        if fut and not fut.done():
            fut.set_result({"answers": [str(a) for a in body.get("answers", [])], "other": str(body.get("other", ""))})
        return {"ok": True}

    @router.post("/v1/xyro/notify")
    async def native_notify(request: Request):
        """Send the owner a message on their phone (Telegram, once paired in Settings)."""
        key = key_of(request)
        if not key:
            return unauthorized()
        from . import telegram
        text = str((await request.json()).get("text", "")).strip()[:4000]
        sent = bool(text) and telegram.BRIDGE is not None and await telegram.BRIDGE.notify(f"[{key.get('name', 'app')}] {text}")
        return {"sent": sent}

    @router.post("/v1/xyro/stop/{sid}")
    async def native_stop(sid: str, request: Request):
        key = key_of(request)
        if not key:
            return unauthorized()
        if not owns(key, sid):
            return _err(404, "No such chat for this key.", "invalid_request_error")
        runner.stop(sid)
        return {"ok": True}

    @router.post("/v1/xyro/undo/{sid}/{turn}")
    async def native_undo(sid: str, turn: int, request: Request):
        """Put back the files one turn of this key's chat changed (the `checkpoint` event's turn)."""
        key = key_of(request)
        if not key:
            return unauthorized()
        if not runner.known(sid) or runner.session(sid).get("key_id") != key["id"]:
            return _err(404, "No such chat for this key.", "invalid_request_error")
        if sid in runner.active:
            return _err(409, "Wait for this chat to finish, or stop it, before undoing.", "conflict")
        return {"restored": runner.undo(sid, turn)}

    @router.get("/v1/xyro/original/{sid}/{turn}")
    async def native_original(sid: str, turn: int, path: str, request: Request):
        """A text file as it was before one turn of this key's chat changed it (for showing a diff).
        Only files that turn saved a checkpoint of; nothing else can be read here."""
        key = key_of(request)
        if not key:
            return unauthorized()
        if not runner.known(sid) or runner.session(sid).get("key_id") != key["id"]:
            return _err(404, "No such chat for this key.", "invalid_request_error")
        found = runner.checkpoints.original(sid, turn, path)
        if found is None:
            return _err(404, "That reply didn't save a copy of this file.", "invalid_request_error")
        kind, backup = found
        text = ""
        if kind == "file":
            if backup.stat().st_size > 5 * 1024 * 1024:
                return _err(413, "That file is too big to show a diff for.", "invalid_request_error")
            data = backup.read_bytes()
            try:
                if b"\x00" in data:
                    raise UnicodeDecodeError("utf-8", data, 0, 1, "binary")
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                return _err(415, "That file isn't text, so it has no diff.", "invalid_request_error")
        return {"path": str(Path(path).resolve()), "existed": kind == "file", "text": text}

    # --- OpenAI-compatible ---------------------------------------------------------------------
    @router.post("/v1/chat/completions")
    async def chat_completions(request: Request):
        key = key_of(request)
        if not key:
            return unauthorized()
        body = await request.json()
        model_id = body.get("model") or cfg.default_model
        if model_id not in cfg.models:
            model_id = ALIASES.get(model_id, model_id)
        if not available(model_id):
            return _err(404, f"The model {model_id!r} does not exist here. Use one of: "
                        + ", ".join(m.id for m in cfg.models.values() if m.available()),
                        "invalid_request_error", "model_not_found")
        if body.get("tools"):
            return await passthrough(model_id, body)
        return await full_agent(model_id, body, key, request)

    async def passthrough(model_id: str, body: dict):
        """The client runs its own tools: give it the plain model, nothing of Xyro's."""
        other = busy_conflict(runner.active, "", model_id, runner.held)
        if other:
            return _err(409, f"{cfg.models[runner.active[other]].display} is busy with another chat.",
                        "server_busy", "model_busy")
        tag = "api-pass-" + uuid.uuid4().hex[:6]
        runner.active[tag] = model_id
        try:
            res = await (proxy or default_proxy)(model_id, body)
        except Exception:
            runner.active.pop(tag, None)
            raise
        if isinstance(res, dict):
            runner.active.pop(tag, None)
            return JSONResponse(res)

        async def relay():
            try:
                async for part in res:
                    yield part
            finally:
                runner.active.pop(tag, None)
        return StreamingResponse(relay(), media_type="text/event-stream")

    async def default_proxy(model_id: str, body: dict):
        await runner.models.ensure(model_id)
        url = f"{runner.models.base_url}/v1/chat/completions"
        if not body.get("stream"):
            async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10)) as client:
                return (await client.post(url, json=body)).json()

        async def chunks():
            async with httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10)) as client:
                async with client.stream("POST", url, json=body) as r:
                    async for part in r.aiter_raw():
                        yield part
        return chunks()

    async def full_agent(model_id: str, body: dict, key: dict, request: Request):
        msgs = [m for m in body.get("messages", []) if isinstance(m, dict)]
        system = "\n\n".join(_text(m) for m in msgs if m.get("role") in ("system", "developer"))
        convo = [m for m in msgs if m.get("role") in ("user", "assistant")]
        if not convo or convo[-1].get("role") != "user":
            return _err(400, "The last message must be from the user.", "invalid_request_error")
        # One chat per conversation: clients resend the whole history each turn.
        first_user = _text(convo[0]) if convo[0].get("role") == "user" else ""
        conv_id = hashlib.sha256("|".join((key["id"], system, first_user)).encode("utf-8")).hexdigest()[:16]
        s, error = own_session(conv_id, key, prefix="api-oa-")
        if error:
            return error
        s["messages"] = [{"role": m["role"], "content": _text(m)} for m in convo[:-1]]
        message = _text(convo[-1])
        if system:  # the caller's instructions travel with the conversation, not Xyro's own
            first = next((m for m in s["messages"] if m["role"] == "user"), None)
            note = f"[Caller's instructions]\n{system}\n[/Caller's instructions]\n\n"
            if first:
                first["content"] = note + first["content"]
            else:
                message = note + message
        q = runner.start_chat(s["id"], message, model_id,
                              effort=EFFORTS.get(str(body.get("reasoning_effort", "medium")), "medium"),
                              source="api-openai", key=key, key_lookup=keys.get, questions=False)
        if isinstance(q, dict):
            return _err(409, f"{q['busy']['model']} is busy with another chat.", "server_busy", "model_busy")
        cid, created = "chatcmpl-" + uuid.uuid4().hex[:16], int(time.time())

        def chunk(delta: dict, finish: str | None = None) -> dict:
            return {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model_id,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}

        headers = {"Cache-Control": "no-cache", "x-xyro-session": s["id"]}
        if body.get("stream"):
            async def stream():
                finished = False
                try:
                    yield _sse(chunk({"role": "assistant", "content": ""}))
                    while (ev := await q.get()) is not None:
                        d = _delta(ev)
                        if d:
                            yield _sse(chunk(d))
                    finished = True
                    yield _sse(chunk({}, "stop"))
                    yield _sse("[DONE]")
                finally:
                    if not finished:              # the client hung up: don't keep the model busy for nobody
                        runner.stop(s["id"])
            return StreamingResponse(stream(), media_type="text/event-stream", headers=headers)

        text = ""
        while True:
            try:
                ev = await asyncio.wait_for(q.get(), timeout=2)
            except TimeoutError:
                if await request.is_disconnected():
                    runner.stop(s["id"])
                    return JSONResponse({"error": {"message": "client disconnected", "type": "cancelled"}},
                                        status_code=499)
                continue
            if ev is None:
                break
            text += _delta(ev).get("content", "")
        completion = max(1, len(text) // 4)                    # estimate: the agent may run several steps
        used = int(s.get("ctx_used", 0))
        return JSONResponse({"id": cid, "object": "chat.completion", "created": created, "model": model_id,
                             "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                                          "finish_reason": "stop"}],
                             "usage": {"prompt_tokens": max(0, used - completion), "completion_tokens": completion,
                                       "total_tokens": max(used, completion)}}, headers=headers)

    return router


def _text(m: dict) -> str:
    c = m.get("content")
    if isinstance(c, list):
        return "\n".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text")
    return str(c or "")


def _delta(ev: dict) -> dict:
    """One Xyro event as an OpenAI delta: answer text as content, tool activity as reasoning."""
    t = ev.get("type")
    if t == "text":
        return {"content": ev["text"]}
    if t == "tool_start":
        return {"reasoning_content": f"\n[{ev['name']}] "}
    if t == "tool_end":
        return {"reasoning_content": "done" if ev.get("ok") else f"failed: {str(ev.get('text', ''))[:200]}"}
    if t == "error":
        return {"content": f"\n[Xyro error: {ev['text']}]"}
    return {}
