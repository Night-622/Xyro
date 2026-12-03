"""The Xyro site: http://127.0.0.1:8800 . Run with  python -m xyro.server"""
from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import secrets
import shutil
import subprocess
import sys
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .agent import Agent
from .models import ModelError, ModelManager
from .checkpoints import Checkpoints
from .mcp import HUB
from .selfedit import rollback
from .progress import with_heartbeats
from .prompt import chat_context
from .tools import ToolContext
from .tools.system import list_skills

CFG = config.load()
MODELS = ModelManager(CFG)
AGENT = Agent(CFG, MODELS)
WEB = config.ROOT / "web"
CHATS = CFG.workspace / ".xyro" / "chats"
CHATS.mkdir(parents=True, exist_ok=True)
CHECKPOINTS = Checkpoints(CFG.workspace / ".xyro" / "checkpoints")

# A fresh secret per run. Only the Xyro page gets it, so other websites open in the
# browser cannot drive Xyro through localhost (custom headers force a CORS preflight,
# which this server never approves).
TOKEN = secrets.token_urlsafe(24)
SESSIONS: dict[str, dict] = {}
APPROVALS: dict[str, asyncio.Future] = {}
QUESTIONS: dict[str, asyncio.Future] = {}
SERVABLE: set[str] = set()   # files outside Xyro Files that tools produced or the user attached


def _kill_stray_backends() -> None:
    """If Xyro was closed without a clean shutdown, its model server may still hold the port."""
    import subprocess
    exe = str(config.LLAMA_BIN / "llama-server.exe").replace("'", "''")
    subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                    f"Get-CimInstance Win32_Process -Filter \"Name='llama-server.exe'\" | "
                    f"Where-Object {{ $_.ExecutablePath -eq '{exe}' }} | "
                    f"ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force }}"],
                   capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _kill_stray_backends()
    CHECKPOINTS.prune(days=30)
    try:  # MCP is optional: a broken config or server must never stop Xyro from starting
        await HUB.load(config.ROOT / "config" / "mcp.json", log=CFG.workspace / ".xyro" / "mcp.log")
    except Exception as e:
        print(f"MCP servers not loaded: {type(e).__name__}: {e}")
    yield
    await HUB.stop()
    await MODELS.shutdown()

app = FastAPI(title="Xyro", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB), name="static")


def check(request: Request) -> None:
    if request.headers.get("x-xyro-token") != TOKEN:
        raise HTTPException(403, "missing or wrong Xyro token")


def session(sid: str) -> dict:
    if sid not in SESSIONS:
        f = CHATS / f"{sid}.json"
        if f.exists():
            SESSIONS[sid] = json.loads(f.read_text(encoding="utf-8"))
        else:
            SESSIONS[sid] = {"id": sid, "title": "New chat", "created": time.time(), "messages": [],
                             "todos": [], "plan_mode": False, "auto": {}, "ui": []}
    s = SESSIONS[sid]
    s["stop"] = False
    return s


def save(s: dict) -> None:
    data = {k: v for k, v in s.items() if k != "stop"}
    (CHATS / f"{s['id']}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


# --- pages -------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
async def index():
    return (WEB / "index.html").read_text(encoding="utf-8").replace("__XYRO_TOKEN__", TOKEN)


@app.get("/api/models")
async def models():
    return {"default": CFG.default_model, "status": MODELS.status(), "workspace": str(CFG.workspace),
            "models": [{"id": m.id, "display": m.display, "command": m.command, "role": m.role,
                        "available": m.available(), "media": m.media,
                        "vision": bool(m.vision and m.vision.is_file()), "kind": m.kind}
                       for m in CFG.models.values()]}


@app.get("/api/skills")
async def skills():
    return [{"name": k["name"], "description": k["description"]} for k in list_skills()]


@app.get("/api/sessions")
async def sessions():
    out = []
    for f in sorted(CHATS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:100]:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            out.append({"id": d["id"], "title": d.get("title", "Chat"), "updated": f.stat().st_mtime})
        except (OSError, json.JSONDecodeError, KeyError):
            continue
    return out


@app.get("/api/session/{sid}")
async def get_session(sid: str):
    s = session(sid)
    return {"id": sid, "title": s["title"], "ui": s.get("ui", []), "todos": s.get("todos", []),
            "plan_mode": s.get("plan_mode", False)}


@app.delete("/api/session/{sid}")
async def delete_session(sid: str, request: Request):
    check(request)
    SESSIONS.pop(sid, None)
    (CHATS / f"{sid}.json").unlink(missing_ok=True)
    return {"ok": True}


# --- chat --------------------------------------------------------------------
ACTIVE: dict[str, str] = {}  # session id -> model id, for chats that are running right now


def busy_conflict(active: dict[str, str], sid: str, model_id: str) -> str | None:
    """Another running chat that needs a different model (only one model fits in memory)."""
    return next((other for other, m in active.items() if other != sid and m != model_id), None)


def _busy_response(sid: str, title: str, other: str) -> StreamingResponse:
    o = SESSIONS.get(other, {})
    ev = {"type": "busy", "model": CFG.models[ACTIVE[other]].display, "session": other,
          "title": o.get("title", "another chat")}

    async def stream():
        yield _sse({"type": "session", "id": sid, "title": title})
        yield _sse(ev)
        yield _sse({"type": "done"})
    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/api/chat")
async def chat(request: Request):
    check(request)
    body = await request.json()
    sid = body.get("session_id") or uuid.uuid4().hex[:12]
    s = session(sid)
    model_id = body.get("model") or CFG.default_model
    if model_id not in CFG.models:
        raise HTTPException(400, "unknown model")
    other = busy_conflict(ACTIVE, sid, model_id)
    if other:  # don't switch models under a running chat; let the user decide
        return _busy_response(sid, s["title"], other)
    effort = body.get("effort", "medium")
    command = body.get("command")  # "compact": only shrink the chat
    s["plan_mode"] = bool(body.get("plan_mode", s.get("plan_mode")))
    text = (body.get("message") or "").strip()
    attachments = [a for a in body.get("attachments", []) if Path(a).is_file()]
    if not s["messages"] and text:
        s["title"] = text[:60]

    spec = CFG.models[model_id]
    sees = bool(spec.vision and spec.vision.is_file())
    parts: list = [{"type": "text", "text": text or "(see attachments)"}]
    notes = []
    from .agent import _image_part
    for a in attachments:
        SERVABLE.add(str(Path(a).resolve()))
        ext = Path(a).suffix.lower()
        if ext in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"} and sees:
            parts.append(_image_part(a))
            notes.append(f"image {a} (attached, you can see it)")
        else:
            notes.append(f"file {a}")
    if notes:
        parts[0]["text"] += "\n\n[Attached: " + "; ".join(notes) + "]"
    if command != "compact":
        s["messages"].append({"role": "user", "content": parts if len(parts) > 1 else parts[0]["text"]})
    s["turn"] = turn = s.get("turn", 0) + 1
    s.setdefault("ui", []).append({"role": "user", "text": text, "files": attachments, "model": model_id})

    queue: asyncio.Queue = asyncio.Queue()

    async def emit(ev: dict) -> None:
        await queue.put(ev)

    # --- approvals (protected) ---
    # Xyro's self-edits can't change this block (see selfedit.py).
    async def approve(title: str, detail: str, kind: str) -> bool:
        if s.get("auto", {}).get(kind) and kind not in ("delete", "plan", "self_edit"):
            return True
        aid = uuid.uuid4().hex[:10]
        fut = asyncio.get_running_loop().create_future()
        APPROVALS[aid] = fut
        await emit({"type": "approval", "id": aid, "title": title, "detail": detail, "kind": kind})
        try:
            ok, always = await fut
        finally:
            APPROVALS.pop(aid, None)
        if ok and always:
            s.setdefault("auto", {})[kind] = True
        await emit({"type": "approval_done", "id": aid, "approved": ok})
        return ok
    # --- end approvals ---

    async def ask(question: str, options: list[dict], multi: bool) -> dict:
        qid = uuid.uuid4().hex[:10]
        fut = asyncio.get_running_loop().create_future()
        QUESTIONS[qid] = fut
        await emit({"type": "question", "id": qid, "question": question, "options": options, "multi": multi})
        try:
            reply = await fut
        finally:
            QUESTIONS.pop(qid, None)
        await emit({"type": "question_done", "id": qid, **reply})
        return reply

    ctx = ToolContext(cfg=CFG, session=s, approve=approve, emit=emit, models=MODELS, model_id=model_id, ask=ask,
                      checkpoint=lambda p: CHECKPOINTS.save(sid, turn, p))

    async def worker():
        reply = {"role": "assistant", "model": model_id, "items": []}
        ACTIVE[sid] = model_id
        try:
            async for ev in AGENT.run(s, model_id, effort, ctx, command=command):
                await queue.put(ev)
                _record(reply, ev)
        except ModelError as e:
            await queue.put({"type": "error", "text": str(e)})
        except Exception as e:  # report, never hang the page
            await queue.put({"type": "error", "text": f"{type(e).__name__}: {e}"})
        finally:
            ACTIVE.pop(sid, None)
            changed = CHECKPOINTS.changed(sid, turn)
            if changed:
                reply["checkpoint"] = {"turn": turn, "files": changed}
                await queue.put({"type": "checkpoint", "turn": turn, "files": changed})
            s["ui"].append(reply)
            save(s)
            await queue.put(None)

    task = asyncio.create_task(worker())

    async def stream():
        yield _sse({"type": "session", "id": sid, "title": s["title"]})
        async for ev in with_heartbeats(queue, 3.0):
            for f in ev.get("files", []) or []:
                SERVABLE.add(str(Path(f).resolve()))
            yield _sse(ev)
        yield _sse({"type": "done"})

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _record(reply: dict, ev: dict) -> None:
    """Keep a compact copy of what the page showed, so old chats reload the same way."""
    items = reply["items"]
    t = ev["type"]
    if t in ("text", "thinking"):
        if items and items[-1]["type"] == t:
            items[-1]["text"] += ev["text"]
        else:
            items.append({"type": t, "text": ev["text"]})
    elif t in ("tool_start", "tool_end", "error"):
        items.append({k: v for k, v in ev.items()})


def _sse(ev: dict) -> str:
    return f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"


# --- approvals (protected) ---
@app.post("/api/approval/{aid}")
async def approval(aid: str, request: Request):
    check(request)
    body = await request.json()
    fut = APPROVALS.get(aid)
    if fut and not fut.done():
        fut.set_result((bool(body.get("approved")), bool(body.get("always"))))
    return {"ok": bool(fut)}
# --- end approvals ---


@app.post("/api/selfedit/rollback")
async def selfedit_rollback(request: Request):
    check(request)
    return {"message": await asyncio.to_thread(rollback)}


@app.post("/api/restart")
async def restart(request: Request):
    """Start a fresh Xyro (to load new code), then quit this one."""
    check(request)
    env = {**os.environ, "XYRO_RESTART_DELAY": "2"}
    subprocess.Popen([sys.executable, "-m", "xyro.server"], cwd=str(config.ROOT), env=env,
                     creationflags=subprocess.CREATE_NO_WINDOW)

    async def quit_soon():
        await asyncio.sleep(0.5)
        await MODELS.shutdown()
        os._exit(0)
    asyncio.create_task(quit_soon())
    return {"ok": True}


@app.post("/api/answer/{qid}")
async def answer(qid: str, request: Request):
    check(request)
    body = await request.json()
    fut = QUESTIONS.get(qid)
    if fut and not fut.done():
        fut.set_result({"answers": [str(a) for a in body.get("answers", [])], "other": str(body.get("other", ""))})
    return {"ok": bool(fut)}


@app.post("/api/project/{sid}")
async def set_project(sid: str, request: Request):
    """Point a chat at a folder (the user typed /project). Empty path clears it."""
    check(request)
    raw = str((await request.json()).get("path", "")).strip().strip('"')
    s = session(sid)
    if raw:
        folder = Path(os.path.expandvars(os.path.expanduser(raw))).resolve()
        if not folder.is_dir():
            raise HTTPException(400, f"No such folder: {folder}")
        s["project"] = str(folder)
    else:
        s.pop("project", None)
    s["context"] = chat_context(CFG, Path(s["project"]) if s.get("project") else None)
    save(s)
    return {"project": s.get("project")}


@app.post("/api/undo/{sid}/{turn}")
async def undo(sid: str, turn: int, request: Request):
    check(request)
    if sid in ACTIVE:
        raise HTTPException(409, "Wait for this chat to finish, or stop it, before undoing.")
    s = session(sid)
    recorded = next((r["checkpoint"]["files"] for r in s.get("ui", [])
                     if r.get("checkpoint", {}).get("turn") == turn), [])
    restored = CHECKPOINTS.restore(sid, turn, only=recorded)
    if not restored:
        return {"restored": []}
    for r in s.get("ui", []):
        if r.get("checkpoint", {}).get("turn") == turn:
            r["checkpoint"]["undone"] = True
    s["messages"].append({"role": "user", "content": f"[The user undid your file changes from turn {turn}: "
                          + ", ".join(restored) + " are back as they were.]"})
    save(s)
    return {"restored": restored}


@app.post("/api/stop/{sid}")
async def stop(sid: str, request: Request):
    check(request)
    if sid in SESSIONS:
        SESSIONS[sid]["stop"] = True
    for fut in list(APPROVALS.values()):
        if not fut.done():
            fut.set_result((False, False))
    for fut in list(QUESTIONS.values()):  # a waiting question must not hang a stopped chat
        if not fut.done():
            fut.set_result({"answers": [], "other": ""})
    return {"ok": True}


@app.post("/api/plan_mode/{sid}")
async def plan_mode(sid: str, request: Request):
    check(request)
    s = session(sid)
    s["plan_mode"] = bool((await request.json()).get("on"))
    save(s)
    return {"plan_mode": s["plan_mode"]}


@app.post("/api/model/{model_id}")
async def load_model(model_id: str, request: Request):
    check(request)
    other = busy_conflict(ACTIVE, "", model_id)
    if other:
        raise HTTPException(409, f"{CFG.models[ACTIVE[other]].display} is busy with another chat.")
    try:
        await MODELS.ensure(model_id)
    except ModelError as e:
        raise HTTPException(400, str(e))
    return MODELS.status()


# --- files -------------------------------------------------------------------
@app.post("/api/upload")
async def upload(request: Request, file: UploadFile = File(...)):
    check(request)
    d = CFG.workspace / "uploads"
    d.mkdir(parents=True, exist_ok=True)
    name = Path(file.filename or "upload").name
    dest = d / name
    n = 1
    while dest.exists():
        dest = d / f"{Path(name).stem} ({n}){Path(name).suffix}"
        n += 1
    with dest.open("wb") as fh:
        shutil.copyfileobj(file.file, fh)
    return {"path": str(dest), "name": dest.name, "size": dest.stat().st_size}


@app.get("/api/files")
async def list_files(path: str = ""):
    root = (CFG.workspace / path).resolve()
    if not str(root).startswith(str(CFG.workspace.resolve())) or not root.is_dir():
        raise HTTPException(404)
    items = []
    for p in sorted(root.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if p.name.startswith("."):
            continue
        items.append({"name": p.name, "dir": p.is_dir(), "size": p.stat().st_size if p.is_file() else None,
                      "path": str(p), "rel": str(p.relative_to(CFG.workspace))})
    return {"path": str(root), "rel": str(root.relative_to(CFG.workspace.resolve())), "items": items}


@app.get("/file")
async def get_file(path: str, download: bool = False):
    p = Path(path).resolve()
    inside = str(p).startswith(str(CFG.workspace.resolve()))
    if not p.is_file() or not (inside or str(p) in SERVABLE):
        raise HTTPException(404)
    media = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    if p.suffix.lower() == ".glb":
        media = "model/gltf-binary"
    return FileResponse(p, media_type=media, filename=p.name if download else None)


def main() -> None:
    delay = float(os.environ.pop("XYRO_RESTART_DELAY", "0") or 0)
    if delay:  # restarting: give the old Xyro time to free the port
        time.sleep(delay)
    print(f"Xyro is running at http://{CFG.host}:{CFG.port}  (files: {CFG.workspace})")
    uvicorn.run(app, host=CFG.host, port=CFG.port, log_level="warning")


if __name__ == "__main__":
    main()
