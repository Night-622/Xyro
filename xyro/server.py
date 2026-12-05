"""The Xyro site: http://127.0.0.1:8800 . Run with  python -m xyro.server"""
from __future__ import annotations

import asyncio
import json
import re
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
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import config, personality, recall, telegram
from .agent import Agent
from .agents import list_agents
from .models import ModelError, ModelManager
from .api import make_router
from .apikeys import KeyStore
from .design import DesignStore, design_message, make_router as make_design_router
from .runner import Runner, busy_conflict  # noqa: F401 (busy_conflict re-exported)
from .mcp import HUB
from .selfedit import rollback
from .progress import with_heartbeats
from .prompt import chat_context
from .tools.system import list_skills

CFG = config.load()
personality.apply(CFG)            # each model's chosen name (Settings → Personality)
MODELS = ModelManager(CFG)
AGENT = Agent(CFG, MODELS)
WEB = config.ROOT / "web"
RUNNER = Runner(CFG, MODELS, AGENT)
TELEGRAM = telegram.TelegramBridge(CFG, RUNNER)   # Xyro on the owner's phone
_recall_dir = Path(os.environ["XYRO_RECALL_DIR"]) if os.environ.get("XYRO_RECALL_DIR") else CFG.recall_dir
ARCHIVE = recall.Recall(_recall_dir if _recall_dir and _recall_dir.anchor and Path(_recall_dir.anchor).exists()
                        else CFG.workspace / ".xyro" / "recall")
recall.ARCHIVE = RUNNER.recall = ARCHIVE      # Xyro's "HDD": every chat, searchable; idle chats packed
telegram.BRIDGE = TELEGRAM
RUNNER.watchers.append(lambda sid, ev: TELEGRAM.watch(sid, ev))
CHATS, CHECKPOINTS = RUNNER.chats, RUNNER.checkpoints
SESSIONS, ACTIVE, APPROVALS, QUESTIONS, SERVABLE = (RUNNER.sessions, RUNNER.active, RUNNER.approvals,
                                                    RUNNER.questions, RUNNER.servable)

# A fresh secret per run. Only the Xyro page gets it, so other websites open in the
# browser cannot drive Xyro through localhost (custom headers force a CORS preflight,
# which this server never approves).
TOKEN = secrets.token_urlsafe(24)


def _kill_stray_backends() -> None:
    """If Xyro was closed without a clean shutdown, its model server may still hold the port."""
    import subprocess
    exe = str(config.LLAMA_BIN / "llama-server.exe").replace("'", "''")
    subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                    f"Get-CimInstance Win32_Process -Filter \"Name='llama-server.exe'\" | "
                    f"Where-Object {{ $_.ExecutablePath -eq '{exe}' }} | "
                    f"ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force }}"],
                   capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


async def _archive_upkeep() -> None:
    """Recall upkeep: the first time, put existing chats in the archive; then pack idle chats (5 min)."""
    try:
        if not ARCHIVE.imported():
            for f in sorted(RUNNER.chats.glob("*.json")):
                try:
                    s = json.loads(f.read_text(encoding="utf-8"))
                    s = RUNNER.sessions.get(s["id"], s)        # the live copy if the chat is open
                    await asyncio.to_thread(RUNNER._archive, s["id"], s)
                    RUNNER.save(s)                             # remembers how far it was archived
                except Exception:
                    continue
            ARCHIVE.mark_imported()
        while True:
            await asyncio.to_thread(ARCHIVE.compress_idle, 300, set(RUNNER.active))
            await asyncio.sleep(60)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        print(f"Recall upkeep stopped: {type(e).__name__}: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    _kill_stray_backends()
    CHECKPOINTS.prune(days=30)
    try:  # MCP is optional: a broken config or server must never stop Xyro from starting
        await HUB.load(config.ROOT / "config" / "mcp.json", log=CFG.workspace / ".xyro" / "mcp.log")
    except Exception as e:
        print(f"MCP servers not loaded: {type(e).__name__}: {e}")
    TELEGRAM.start()                 # the phone bridge (only once a bot token is set)
    archive_task = asyncio.create_task(_archive_upkeep())
    yield
    await TELEGRAM.stop()
    await HUB.stop()
    await MODELS.shutdown()

app = FastAPI(title="Xyro", lifespan=lifespan)
# Only requests addressed to this PC: stops "DNS rebinding" web pages from reaching the site as if local.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.mount("/static", StaticFiles(directory=WEB), name="static")
KEYS = KeyStore(CFG.workspace / ".xyro" / "api-keys.json")
app.include_router(make_router(RUNNER, KEYS, CFG))   # /v1/... for other apps, with API keys


def check(request: Request) -> None:
    if request.headers.get("x-xyro-token") != TOKEN:
        raise HTTPException(403, "missing or wrong Xyro token")


def session(sid: str) -> dict:
    try:
        return RUNNER.session(sid)
    except ValueError as e:
        raise HTTPException(400, str(e))


save = RUNNER.save


# --- pages -------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
async def index():
    return (WEB / "index.html").read_text(encoding="utf-8").replace("__XYRO_TOKEN__", TOKEN)


@app.get("/api/models")
async def models():
    moods = personality.enabled(CFG)
    return {"default": CFG.default_model, "status": MODELS.status(), "workspace": str(CFG.workspace),
            "queued": len(RUNNER._queue), "gpu": gpu_name(),
            "models": [{"id": m.id, "display": m.display, "command": m.command, "role": m.role,
                        "available": m.available(), "media": m.media, "ctx": MODELS.ctx_size(m.id, m), "max_ctx": m.max_ctx,
                        "greeting": (personality.persona(CFG, m.id) or {}).get("first_words", ""),
                        "mood": ((personality.last_mood(CFG, m.id) or {}).get("mood", "") if moods else ""),
                        "vision": bool(m.vision and m.vision.is_file()), "kind": m.kind}
                       for m in CFG.models.values()]}


_GPU: list[str] = []


def gpu_name() -> str:
    """The graphics card's name, for the status line (asked once)."""
    if not _GPU:
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True,
                                 text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            _GPU.append(out.stdout.strip().splitlines()[0].replace("NVIDIA GeForce ", "") if out.returncode == 0
                        and out.stdout.strip() else "")
        except (OSError, subprocess.SubprocessError, IndexError):
            _GPU.append("")
    return _GPU[0]


@app.get("/api/telegram")
async def telegram_status(request: Request):
    check(request)
    return TELEGRAM.status()


@app.post("/api/telegram")
async def telegram_settings(request: Request):
    """Settings → Phone: {"token": "..."} sets the bot (then pair with the code), {"enabled": bool},
    {"unpair": true}. The token is never sent back."""
    check(request)
    body = await request.json()
    try:
        if body.get("token"):
            TELEGRAM.set_token(str(body["token"]))
        if "enabled" in body:
            TELEGRAM.set_enabled(bool(body["enabled"]))
        if body.get("unpair"):
            TELEGRAM.unpair()
    except ValueError as e:
        raise HTTPException(400, str(e))
    return TELEGRAM.status()


@app.get("/api/settings")
async def get_settings(request: Request):
    check(request)
    return personality.settings(CFG)


@app.post("/api/settings")
async def set_settings(request: Request):
    check(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "send a JSON object")
    new = personality.save_settings(CFG, body)
    personality.apply(CFG)               # names change at once
    return new


@app.get("/api/skills")
async def skills():
    return [{"name": k["name"], "description": k["description"]} for k in list_skills()]


@app.get("/api/agents")
async def agent_types(request: Request):
    check(request)
    return [{k: a[k] for k in ("name", "description", "model", "tools", "source")} for a in list_agents()]


def _chat_files(limit: int = 300):
    """Saved chats, newest first, as (file, data)."""
    for f in sorted(RUNNER.chats.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        try:
            yield f, json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue


@app.get("/api/sessions")
def sessions(request: Request):       # plain def: FastAPI runs it in a worker thread (it reads many files)
    check(request)
    return [{"id": d["id"], "title": d.get("title", "Chat"), "updated": f.stat().st_mtime,
             "pinned": bool(d.get("pinned")), "source": d.get("source", "site"), "key_name": d.get("key_name")}
            for f, d in _chat_files() if "id" in d]


@app.patch("/api/session/{sid}")
async def update_session(sid: str, request: Request):
    """Rename or pin a chat. An empty title is ignored."""
    check(request)
    body = await request.json()
    s = session(sid)
    title = " ".join(str(body.get("title", "")).split())[:80]
    if title:
        s["title"] = title
    if "pinned" in body:
        s["pinned"] = bool(body["pinned"])
    f = RUNNER.chats / f"{sid}.json"
    when = f.stat().st_mtime if f.exists() else None
    save(s)
    if when is not None:               # renaming or pinning doesn't make an old chat "new"
        os.utime(f, (when, when))
    return {"id": sid, "title": s["title"], "pinned": bool(s.get("pinned"))}


def _message_text(m: dict) -> str:
    c = m.get("content")
    return c if isinstance(c, str) else " ".join(p.get("text", "") for p in (c or []) if isinstance(p, dict))


@app.get("/api/search")
def search(request: Request, q: str = ""):     # plain def: runs in a worker thread
    """Chats whose title or messages contain `q` (plain text, any case), newest first."""
    check(request)
    needle = q.strip().lower()
    if not needle:
        return []
    hits = []
    quick = '"' not in needle and "\\" not in needle and needle.isprintable()   # same text in the raw JSON file
    files = sorted(RUNNER.chats.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:1000]
    for f in files:
        try:
            raw = f.read_text(encoding="utf-8")
            if quick and needle not in raw.lower():
                continue                        # skip parsing chats that can't match
            d = json.loads(raw)
        except (OSError, ValueError):
            continue
        texts = [d.get("title", "")] + [_message_text(m) for m in d.get("messages", []) if isinstance(m, dict)]
        for t in texts:
            i = t.lower().find(needle)
            if i >= 0:
                snippet = ("…" if i > 60 else "") + " ".join(t[max(0, i - 60):i + len(needle) + 60].split())
                hits.append({"id": d.get("id"), "title": d.get("title", "Chat"), "snippet": snippet,
                             "updated": f.stat().st_mtime})
                break
        if len(hits) >= 30:
            break
    return hits


def _open_in_explorer(folder: Path) -> None:
    subprocess.Popen(["explorer.exe", str(folder)])


@app.post("/api/reveal")
async def reveal(request: Request):
    """Open a folder inside Xyro Files in Windows Explorer."""
    check(request)
    p = Path(str((await request.json()).get("path", ""))).resolve()
    folder = p if p.is_dir() else p.parent
    if not _inside(folder, CFG.workspace) or _inside(folder, CFG.workspace / ".xyro") or not folder.is_dir():
        raise HTTPException(404)
    _open_in_explorer(folder)
    return {"ok": True}


@app.get("/api/session/{sid}")
async def get_session(sid: str, request: Request):
    check(request)
    s = session(sid)
    return {"id": sid, "title": s["title"], "ui": s.get("ui", []), "todos": s.get("todos", []),
            "plan_mode": s.get("plan_mode", False), "ctx_used": int(s.get("ctx_used") or 0),
            "running": sid in RUNNER.active}


@app.delete("/api/session/{sid}")
async def delete_session(sid: str, request: Request):
    check(request)
    session(sid)                       # validates the id (it becomes a file name)
    SESSIONS.pop(sid, None)
    (RUNNER.chats / f"{sid}.json").unlink(missing_ok=True)
    await asyncio.to_thread(ARCHIVE.forget, sid)
    return {"ok": True}


# --- chat --------------------------------------------------------------------
@app.post("/api/chat")
async def chat(request: Request):
    check(request)
    body = await request.json()
    sid = body.get("session_id") or uuid.uuid4().hex[:12]
    message = body.get("message") or ""
    model_id = body.get("model") or CFG.default_model
    urgent = bool(body.get("urgent"))
    hand = re.match(r"\s*/urgent\b", message, re.I)   # typed by hand (the page strips it itself)
    if hand:
        message = message[hand.end():].strip()
        urgent = True
    item = {"sid": sid, "message": message, "model": model_id, "effort": body.get("effort", "medium"),
            "plan_mode": body.get("plan_mode"), "attachments": body.get("attachments", []),
            "command": body.get("command"), "auto": bool(body.get("auto")), "urgent": urgent}
    if urgent:
        # /urgent: stop what's running (its reply so far is kept), then this goes first, before the queue
        RUNNER._urgent += 1
        try:
            if not await RUNNER.interrupt():
                async with RUNNER._queue_lock:
                    RUNNER._queue.insert(0, item)
                asyncio.create_task(RUNNER._process_queue())
                return {"queued": True, "position": 1, "session": sid}
            if not message and not body.get("attachments"):
                return {"stopped": True, "session": sid}
            return _start_stream(sid, message, model_id, body)
        finally:
            RUNNER._urgent -= 1
    if RUNNER.active:                    # a model is busy: queue the message
        async with RUNNER._queue_lock:
            RUNNER._queue.append(item)
            pos = len(RUNNER._queue)
        return {"queued": True, "position": pos, "session": sid}
    return _start_stream(sid, message, model_id, body)


def _start_stream(sid: str, message: str, model_id: str, body: dict):
    try:
        q = RUNNER.start_chat(sid, message, model_id,
                              effort=body.get("effort", "medium"), plan_mode=body.get("plan_mode"),
                              attachments=body.get("attachments", []), command=body.get("command"),
                              auto=bool(body.get("auto")))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return StreamingResponse(event_stream(sid, RUNNER.sessions[sid]["title"], q), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


async def event_stream(sid: str, title: str, q):
    yield _sse({"type": "session", "id": sid, "title": title})
    if isinstance(q, dict):           # another model is busy
        yield _sse(q["busy"])
    else:
        async for ev in with_heartbeats(q, 3.0):
            yield _sse(ev)
    yield _sse({"type": "done"})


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


# --- API keys (managed on the site only) ---------------------------------------------------
@app.get("/api/keys")
async def list_keys(request: Request):
    check(request)
    return KEYS.list()


@app.post("/api/keys")
async def create_key(request: Request):
    check(request)
    body = await request.json()
    try:
        record, plain = KEYS.create(str(body.get("name", "")), str(body.get("policy", "deny")))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"record": record, "key": plain}     # the only time the key itself is shown


@app.post("/api/keys/{key_id}/revoke")
async def revoke_key(key_id: str, request: Request):
    check(request)
    if not KEYS.revoke(key_id):
        raise HTTPException(404)
    for sid, s in list(RUNNER.sessions.items()):   # its running chats stop now, and their cards say no
        if s.get("key_id") == key_id:
            RUNNER.stop(sid)
    return {"ok": True}


@app.post("/api/keys/{key_id}/policy")
async def key_policy(key_id: str, request: Request):
    check(request)
    try:
        ok = KEYS.set_policy(key_id, str((await request.json()).get("policy", "")))
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not ok:
        raise HTTPException(404)
    if str((await request.json()).get("policy")) == "deny":      # tightened: waiting requests are refused
        for aid, p in list(RUNNER.pending.items()):
            if RUNNER.sessions.get(p["session"], {}).get("key_id") == key_id:
                fut = RUNNER.approvals.get(aid)
                if fut and not fut.done():
                    fut.set_result((False, False))
    return {"ok": True}


@app.get("/api/pending")
async def pending(request: Request):
    """Approvals from API chats, waiting for the owner on the site."""
    check(request)
    return sorted(RUNNER.pending.values(), key=lambda p: p["created"])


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
    session(sid)                       # a bad chat id is refused here, as before
    return {"restored": RUNNER.undo(sid, turn)}


@app.post("/api/grant/{sid}/end")
async def end_grant(sid: str, request: Request):
    """End plan: actions ask again until the next approved plan."""
    check(request)
    try:
        s = RUNNER.session(sid)
    except ValueError as e:
        raise HTTPException(400, str(e))
    had = s.pop("grant", None) is not None
    RUNNER.save(s)
    return {"ended": had}


@app.post("/api/stop/{sid}")
async def stop(sid: str, request: Request):
    check(request)
    RUNNER.stop(sid)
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
    other = busy_conflict(ACTIVE, "", model_id, RUNNER.held)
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


def _inside(p: Path, root: Path) -> bool:
    try:
        p.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


@app.get("/api/files")
async def list_files(request: Request, path: str = ""):
    check(request)
    root = (CFG.workspace / path).resolve()
    if not _inside(root, CFG.workspace) or _inside(root, CFG.workspace / ".xyro") or not root.is_dir():
        raise HTTPException(404)
    items = []
    for p in sorted(root.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if p.name.startswith("."):
            continue
        items.append({"name": p.name, "dir": p.is_dir(), "size": p.stat().st_size if p.is_file() else None,
                      "path": str(p), "rel": str(p.relative_to(CFG.workspace))})
    return {"path": str(root), "rel": str(root.relative_to(CFG.workspace.resolve())), "items": items}


@app.get("/file")
async def get_file(request: Request, path: str, t: str = "", download: bool = False):
    # <img>/<video> tags can't send headers, so the page passes its token as ?t=
    if not secrets.compare_digest(t or request.headers.get("x-xyro-token", ""), TOKEN):
        raise HTTPException(403, "missing or wrong Xyro token")
    p = Path(path).resolve()
    inside = _inside(p, CFG.workspace) and not _inside(p, CFG.workspace / ".xyro")
    if not p.is_file() or not (inside or str(p) in SERVABLE):
        raise HTTPException(404)
    media = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    if p.suffix.lower() == ".glb":
        media = "model/gltf-binary"
    return FileResponse(p, media_type=media, filename=p.name if download else None)


# --- Xyro Design (the /design page, its projects and design chats) ----------------------------------
DESIGNS = DesignStore(CFG.workspace / "Designs")
app.include_router(make_design_router(DESIGNS, check))     # /api/design/... (token on every route)


@app.get("/design", response_class=HTMLResponse)
async def design_page():
    return (WEB / "design.html").read_text(encoding="utf-8").replace("__XYRO_TOKEN__", TOKEN)


@app.post("/api/design/chat")
async def design_chat(request: Request):
    """A normal chat run, in a design project: Xyro gets the design instructions and design_frame."""
    check(request)
    body = await request.json()
    project = str(body.get("project", ""))
    if not str(body.get("message") or "").strip():
        raise HTTPException(400, "Say what to design.")
    try:
        data = DESIGNS.get(project)
        text = design_message(DESIGNS, project, str(body.get("message") or ""), body.get("frame") or None,
                              str(body.get("device") or "desktop"), int(body.get("variations") or 1),
                              pointed=body.get("pointed") if isinstance(body.get("pointed"), dict) else None)
        sid = body.get("session_id") or data.get("chat") or uuid.uuid4().hex[:12]
        s = RUNNER.session(sid)
    except KeyError as e:
        raise HTTPException(404, str(e.args[0]) if e.args else "not found")
    except ValueError as e:
        raise HTTPException(400, str(e))
    # Only this project's own chat, or a fresh one, may become its design chat: an ordinary chat
    # (or another project's) must not suddenly get the design tools.
    if sid != data.get("chat") and s.get("design_project") != data["name"] and s["messages"]:
        raise HTTPException(409, "That chat isn't this design project's chat.")
    if not s["messages"]:
        s.setdefault("source", "design")
    try:
        q = RUNNER.start_chat(sid, text, body.get("model") or CFG.default_model, effort=body.get("effort", "medium"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not isinstance(q, dict):          # started (not busy): from now on it's this project's design chat
        s["design_project"] = data["name"]   # set before the run's task first reads it
        if data.get("chat") != sid:
            DESIGNS.set_chat(project, sid)
    return StreamingResponse(event_stream(sid, s["title"], q), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def main() -> None:
    delay =float(os.environ.pop("XYRO_RESTART_DELAY", "0") or 0)
    if delay:  # restarting: give the old Xyro time to free the port
        time.sleep(delay)
    print(f"Xyro is running at http://{CFG.host}:{CFG.port}  (files: {CFG.workspace})")
    uvicorn.run(app, host=CFG.host, port=CFG.port, log_level="warning")


if __name__ == "__main__":
    main()
