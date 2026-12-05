"""Running a chat: one place for the site and the API.

A Runner holds every chat's state (sessions, the chat that is running on each model, approvals and
questions waiting for the user) and starts runs. The site and the API both call start_chat().
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
import uuid
from pathlib import Path

from .agent import Agent, _image_part
from .checkpoints import Checkpoints
from . import grants
from .compact import SUMMARY_TAG
from .recall import note_for as recall_note_for
from .config import Config
from .models import ModelError, ModelManager
from .tools import ToolContext

SID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")   # chat ids become file names: nothing else allowed
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}


# --- approvals (protected) ---
# Kinds a "trusted" API key may do without asking. Deletes, self-edits and plans always need the owner.
TRUSTED_KINDS = {"write", "command", "mcp", "skill"}


def api_approve(policy: str, kind: str) -> str:
    """What an API key's policy means for one approval: "allow", "deny" or "ask" (on the site)."""
    if policy == "ask":
        return "ask"
    if policy == "trusted":
        return "allow" if kind in TRUSTED_KINDS else "ask"
    return "deny"
# --- end approvals ---


# Added to the owner's message when they start a task with /auto.
AUTO_NOTE = ("\n\n[/auto: before changing anything, send ONE brief plan with submit_plan: 2-6 steps, the folders "
             "you'll work in as paths in backticks, any place outside this chat's project in **bold** with its "
             "path, and **Xyro itself** in bold only if you must change Xyro. Once approved, carry the whole "
             "plan out without asking again.]")


def busy_conflict(active: dict[str, str], sid: str, model_id: str,
                  held: dict[str, str] | None = None) -> str | None:
    """Another running chat that needs a different model (only one model fits in memory).
    `held`: a chat whose subagent borrowed a model still needs its own back afterwards."""
    for other, m in active.items():
        if other != sid and (m != model_id or (held or {}).get(other, model_id) != model_id):
            return other
    return None


def record(reply: dict, ev: dict) -> None:
    """Keep a compact copy of what the page showed, so old chats reload the same way."""
    items = reply["items"]
    t = ev["type"]
    if t in ("text", "thinking"):
        if items and items[-1]["type"] == t:
            items[-1]["text"] += ev["text"]
        else:
            items.append({"type": t, "text": ev["text"]})
    elif t in ("tool_start", "tool_end", "error", "mood"):
        items.append({k: v for k, v in ev.items()})


class Runner:
    def __init__(self, cfg: Config, models: ModelManager, agent: Agent):
        self.cfg, self.models, self.agent = cfg, models, agent
        self.chats = cfg.workspace / ".xyro" / "chats"
        self.chats.mkdir(parents=True, exist_ok=True)
        self.checkpoints = Checkpoints(cfg.workspace / ".xyro" / "checkpoints")
        self.sessions: dict[str, dict] = {}
        self.active: dict[str, str] = {}               # chat id -> model id, for running chats
        self.approvals: dict[str, asyncio.Future] = {}
        self.questions: dict[str, asyncio.Future] = {}
        self.held: dict[str, str] = {}   # chat -> its own model, while its subagent runs on another
        self.stop_events: dict[str, asyncio.Event] = {}   # per running chat: Stop sets it, every wait listens
        self.watchers: list = []          # (chat id, event) callbacks for every chat (the phone bridge)
        self.recall = None                # Recall: the archive on disk (set by the site)
        self.servable: set[str] = set()                # files outside Xyro Files the page may show
        self.pending: dict[str, dict] = {}             # approvals from API chats, waiting on the site
        self.owner: dict[str, str] = {}                # approval/question id -> chat id
        self.approval_timeout = 600.0                  # seconds an API chat waits for the owner
        self._queue: list[dict] = []                   # global message queue: [{sid, message, model, ...}]
        self._queue_lock = asyncio.Lock()              # protects _queue
        self._queue_running = False                    # the loop that starts queued messages is running
        self._urgent = 0                               # /urgent messages waiting to start: the queue waits too

    # --- chats on disk -------------------------------------------------------
    def _other_case(self, sid: str) -> bool:
        """Windows file names ignore case: a chat id spelled with other capitals must not load a second
        copy of the same chat (it would slip past the running-chat check and both would save)."""
        if any(k.lower() == sid.lower() and k != sid for k in self.sessions):
            return True
        if sid not in self.sessions and (self.chats / f"{sid}.json").exists():
            want = f"{sid}.json".lower()
            real = next((e.name for e in os.scandir(self.chats) if e.name.lower() == want), None)
            return real is not None and real != f"{sid}.json"
        return False

    def session(self, sid: str) -> dict:
        if not SID_RE.match(sid or ""):
            raise ValueError("chat ids may only use letters, digits, - and _")
        if self._other_case(sid):
            raise ValueError("no such chat (chat ids are case-sensitive)")
        if sid not in self.sessions:
            f = self.chats / f"{sid}.json"
            if f.exists():
                self.sessions[sid] = json.loads(f.read_text(encoding="utf-8"))
            else:
                self.sessions[sid] = {"id": sid, "title": "New chat", "created": time.time(), "messages": [],
                                      "todos": [], "plan_mode": False, "auto": {}, "ui": []}
        return self.sessions[sid]

    def save(self, s: dict) -> None:
        data = {k: v for k, v in s.items() if k != "stop"}
        (self.chats / f"{s['id']}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def claim_model(self, sid: str, model_id: str, force: bool = False) -> bool:
        """A running chat's subagent wants another model: allowed only if no other chat is running.
        force: the chat going back to its own model, which it holds already."""
        if not force and busy_conflict(self.active, sid, model_id, self.held):
            return False
        if sid in self.active:
            if force:
                self.held.pop(sid, None)              # back on its own model
            else:
                self.held.setdefault(sid, self.active[sid])   # it needs this one back afterwards
            self.active[sid] = model_id   # so other chats see which model this one needs now
        return True

    # --- Recall: the archive on disk -----------------------------------------------------------
    def _recall_note(self, sid: str, s: dict, text: str) -> None:
        """Pieces of earlier chats that match this message, added to it for this run only."""
        s.pop("recall_note", None)
        if self.recall is None or not text.strip():
            return
        summarised = any(isinstance(m.get("content"), str) and m["content"].startswith(SUMMARY_TAG)
                         for m in s["messages"][:1])
        try:
            hits = self.recall.search(text, k=3, exclude=None if summarised else sid, min_words=2)
        except Exception:
            return
        note = recall_note_for(hits)
        if note:
            s["recall_note"] = note

    def _archive(self, sid: str, s: dict) -> None:
        """Put this run's new messages in the archive (so a later summary loses nothing)."""
        if self.recall is None:
            return
        msgs = s["messages"]
        start = s.get("recall_n", 0)
        if start > len(msgs):
            start = 0
        for m in msgs[start:]:
            c = m.get("content")
            text = c if isinstance(c, str) else " ".join(p.get("text", "") for p in c or [] if isinstance(p, dict))
            if m.get("role") in ("user", "assistant", "tool") and text and not text.startswith(SUMMARY_TAG):
                try:
                    self.recall.add(sid, s.get("title", ""), m["role"], text[:6000])
                except Exception:
                    break
        s["recall_n"] = len(msgs)

    def _watch(self, sid: str, ev: dict) -> None:
        for w in self.watchers:
            try:
                w(sid, ev)
            except Exception:         # a broken watcher must never break a chat
                pass

    def busy_event(self, other: str) -> dict:
        o = self.sessions.get(other, {})
        return {"type": "busy", "model": self.cfg.models[self.active[other]].display, "session": other,
                "title": o.get("title", "another chat")}

    # --- a run ------------------------------------------------------------------
    def start_chat(self, sid: str, message: str, model_id: str, *, effort: str = "medium",
                   plan_mode: bool | None = None, attachments=(), command: str | None = None,
                   source: str = "site", key: dict | None = None, key_lookup=None,
                   questions: bool = True, auto: bool = False) -> asyncio.Queue | dict:
        """Start a run. Returns its event queue (ends with None), or {"busy": event} if another model
        is busy. Raises ValueError for a bad chat id or model."""
        s = self.session(sid)
        if model_id not in self.cfg.models:
            raise ValueError("unknown model")
        if sid in self.active:           # this chat is still answering: one run per chat
            return {"busy": self.busy_event(sid)}
        other = busy_conflict(self.active, sid, model_id, self.held)
        if other:  # don't switch models under a running chat
            return {"busy": self.busy_event(other)}
        self.active[sid] = model_id      # claimed now, so a second request can't slip in
        s["stop"] = False
        s.setdefault("source", source)
        if command != "compact":     # a new request: the last approved plan doesn't carry over
            s.pop("grant", None)
            s["auto_task"] = bool(auto)
        if plan_mode is not None:
            s["plan_mode"] = bool(plan_mode)
        text = (message or "").strip()
        attachments = [a for a in attachments if Path(a).is_file()]
        if not s["messages"] and text:
            s["title"] = text[:60]

        spec = self.cfg.models[model_id]
        sees = bool(spec.vision and spec.vision.is_file())
        parts: list = [{"type": "text", "text": text or "(see attachments)"}]
        notes = []
        for a in attachments:
            self.servable.add(str(Path(a).resolve()))
            if Path(a).suffix.lower() in IMAGE_EXT and sees:
                parts.append(_image_part(a))
                notes.append(f"image {a} (attached, you can see it)")
            else:
                notes.append(f"file {a}")
        if notes:
            parts[0]["text"] += "\n\n[Attached: " + "; ".join(notes) + "]"
        if auto and command != "compact":
            parts[0]["text"] += AUTO_NOTE
        if command != "compact":
            s["messages"].append({"role": "user", "content": parts if len(parts) > 1 else parts[0]["text"]})
            self._recall_note(sid, s, text)
        s["turn"] = turn = s.get("turn", 0) + 1
        s.setdefault("ui", []).append({"role": "user", "text": text, "files": attachments, "model": model_id})

        queue: asyncio.Queue = asyncio.Queue()

        async def emit(ev: dict) -> None:
            await queue.put(ev)
            self._watch(sid, ev)

        # --- approvals (protected) ---
        # Xyro's self-edits can't change this block (see selfedit.py).
        async def approve(title: str, detail: str, kind: str, path=None) -> bool:
            if key is not None:                 # an API chat: the key's live policy decides
                live = key_lookup(key["id"]) if key_lookup else None   # revoked -> None -> refused
                decision = api_approve(live["policy"], kind) if live else "deny"
                if decision != "ask":
                    await emit({"type": "approval_auto", "title": title, "kind": kind,
                                "approved": decision == "allow"})
                    return decision == "allow"
            elif s.get("auto", {}).get(kind) and kind not in ("delete", "plan", "self_edit"):
                return True
            elif grants.covers(s.get("grant"), kind, path):     # the owner's approved plan allows it
                await emit({"type": "approval_auto", "title": title, "kind": kind, "approved": True, "by": "plan"})
                return True
            aid = uuid.uuid4().hex[:10]
            fut = asyncio.get_running_loop().create_future()
            self.approvals[aid] = fut
            self.owner[aid] = sid
            if key is not None:                 # shown in the site's Waiting-for-you panel
                self.pending[aid] = {"id": aid, "title": title, "detail": detail, "kind": kind, "session": sid,
                                     "key_name": key.get("name", "API"), "created": time.time()}
            await emit({"type": "approval", "id": aid, "title": title, "detail": detail, "kind": kind})
            try:
                if key is None:
                    ok, always = await fut
                else:
                    try:
                        ok, always = await asyncio.wait_for(fut, self.approval_timeout)
                    except TimeoutError:
                        ok, always = False, False
            finally:
                self.approvals.pop(aid, None)
                self.pending.pop(aid, None)
                self.owner.pop(aid, None)
            if ok and always and key is None:
                s.setdefault("auto", {})[kind] = True
            await emit({"type": "approval_done", "id": aid, "approved": ok})
            return ok
        # --- end approvals ---

        async def ask(question: str, options: list[dict], multi: bool) -> dict:
            qid = uuid.uuid4().hex[:10]
            fut = asyncio.get_running_loop().create_future()
            self.questions[qid] = fut
            self.owner[qid] = sid
            await emit({"type": "question", "id": qid, "question": question, "options": options, "multi": multi})
            try:
                try:
                    reply = await (fut if key is None else asyncio.wait_for(fut, self.approval_timeout))
                except TimeoutError:
                    reply = {"answers": [], "other": ""}
            finally:
                self.questions.pop(qid, None)
                self.owner.pop(qid, None)
            await emit({"type": "question_done", "id": qid, **reply})
            return reply

        stop_event = self.stop_events[sid] = asyncio.Event()
        ctx = ToolContext(cfg=self.cfg, session=s, approve=approve, emit=emit, models=self.models,
                          model_id=model_id, ask=ask if questions else None,
                          checkpoint=lambda p: self.checkpoints.save(sid, turn, p),
                          claim_model=lambda m: self.claim_model(sid, m, force=m == model_id),
                          can_reload=lambda: not any(o != sid for o in self.active),
                          stop_event=stop_event)

        async def worker():
            reply = {"role": "assistant", "model": model_id, "items": []}
            began = time.monotonic()
            try:
                async for ev in self.agent.run(s, model_id, effort, ctx, command=command):
                    for f in ev.get("files", []) or []:
                        self.servable.add(str(Path(f).resolve()))
                    await queue.put(ev)
                    self._watch(sid, ev)
                    record(reply, ev)
            except ModelError as e:
                await queue.put({"type": "error", "text": str(e)})
            except Exception as e:  # report, never hang the caller
                await queue.put({"type": "error", "text": f"{type(e).__name__}: {e}"})
            finally:
                self.held.pop(sid, None)
                if self.stop_events.get(sid) is stop_event:
                    self.stop_events.pop(sid, None)
                changed = self.checkpoints.changed(sid, turn)
                if changed:
                    reply["checkpoint"] = {"turn": turn, "files": changed, "ended": time.time()}
                    await queue.put({"type": "checkpoint", "turn": turn, "files": changed})
                s["ui"].append(reply)
                self._archive(sid, s)
                self.save(s)
                if self.active.get(sid) == model_id:   # only now: the reply is saved, so the next run follows it
                    self.active.pop(sid, None)
                last = next((m for m in reversed(s["messages"]) if m.get("role") == "assistant"), {})
                self._watch(sid, {"type": "run_end", "seconds": time.monotonic() - began,
                                  "model": self.cfg.models[model_id].display, "title": s.get("title", ""),
                                  "text": last.get("content") if isinstance(last.get("content"), str) else ""})
                await queue.put(None)
                # After finishing, try to process the queue
                asyncio.create_task(self._process_queue())

        asyncio.create_task(worker())
        # Start the queue processor if this is the only active chat
        asyncio.create_task(self._process_queue())
        return queue

    async def _process_queue(self) -> None:
        """Start queued messages one by one, each once no chat is running. Only one of these loops runs."""
        if self._queue_running:
            return
        self._queue_running = True
        try:
            await self._queue_loop()
        finally:
            self._queue_running = False

    async def interrupt(self, timeout: float = 30.0) -> bool:
        """For /urgent: stop every running chat (what it wrote so far is kept) and wait until all have
        finished. True when nothing is running any more."""
        for sid in list(self.active):
            self.stop(sid)
        waited = 0.0
        while self.active and waited < timeout:
            await asyncio.sleep(0.1)
            waited += 0.1
        return not self.active

    async def _queue_loop(self) -> None:
        while True:
            if self.active or self._urgent:      # wait for the running chat (or an /urgent one) to finish
                if not self._queue:
                    return
                await asyncio.sleep(0.5)
                continue
            async with self._queue_lock:         # /urgent first, then oldest first
                item = next((q for q in self._queue if q.get("urgent")), None) or \
                    (self._queue[0] if self._queue else None)
                if item is not None:
                    self._queue.remove(item)
            if item is None:
                return
            # Start the queued message
            sid = item["sid"]
            model_id = item.get("model", self.cfg.default_model)
            try:
                self.start_chat(sid, item["message"], model_id,
                                effort=item.get("effort", "medium"),
                                plan_mode=item.get("plan_mode"),
                                attachments=item.get("attachments", []),
                                command=item.get("command"),
                                auto=item.get("auto", False))
            except Exception:
                pass  # bad session/model, skip
            await asyncio.sleep(0.3)

    def known(self, sid: str) -> bool:
        """A chat that exists (in memory or saved), without creating one."""
        return (bool(SID_RE.match(sid or "")) and not self._other_case(sid)
                and (sid in self.sessions or (self.chats / f"{sid}.json").is_file()))

    def undo(self, sid: str, turn: int) -> list[str]:
        """Put back the files one turn changed (only those recorded when it ended) and tell the model.
        The caller checks the chat isn't running."""
        s = self.session(sid)
        record = next((r["checkpoint"] for r in s.get("ui", []) if r.get("checkpoint", {}).get("turn") == turn), {})
        if record.get("undone"):              # once only: a second undo would overwrite later edits
            return []
        restored = self.checkpoints.restore(sid, turn, only=record.get("files", []), ended=record.get("ended"))
        if not restored:
            return []
        for r in s.get("ui", []):
            if r.get("checkpoint", {}).get("turn") == turn:
                r["checkpoint"]["undone"] = True
        s["messages"].append({"role": "user", "content": f"[The user undid your file changes from turn {turn}: "
                              + ", ".join(restored) + " are back as they were.]"})
        self.save(s)
        return restored

    def stop(self, sid: str) -> None:
        """Stop one chat: its waiting approvals become "no" and its questions "no answer"."""
        if sid in self.sessions:
            self.sessions[sid]["stop"] = True
        ev = self.stop_events.get(sid)
        if ev is not None:
            ev.set()                     # wakes the model stream, a loading wait, a running command
        for aid, fut in list(self.approvals.items()):
            if self.owner.get(aid) == sid and not fut.done():
                fut.set_result((False, False))
        for qid, fut in list(self.questions.items()):  # a waiting question must not hang a stopped chat
            if self.owner.get(qid) == sid and not fut.done():
                fut.set_result({"answers": [], "other": ""})
