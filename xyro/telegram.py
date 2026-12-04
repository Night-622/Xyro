"""Xyro on the owner's phone: a Telegram bot, paired to one chat, that sends approvals, questions and
finished long replies to the phone and turns messages from the phone into Xyro chats.

Long polling (getUpdates) from the site itself, so nothing on this PC is exposed to the internet. The
token and the paired chat live in .xyro/telegram.json; the token is never logged or shown again.
"""
from __future__ import annotations

import asyncio
import json
import re
import secrets
import time
from pathlib import Path
from typing import Awaitable, Callable

from .config import Config

TOKEN_RE = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{30,}$")
LONG_REPLY_S = 60              # replies that took longer than this are sent to the phone when they finish
PHONE_SAFE = {"write", "command", "mcp", "skill", "plan"}   # approval kinds the phone may answer
MAX_TEXT = 4000                # Telegram allows 4,096 characters per message

Api = Callable[[str, dict], Awaitable]


def split_text(text: str) -> list[str]:
    text = text.strip()
    if not text:
        return ["(no reply)"]
    return [text[i:i + MAX_TEXT] for i in range(0, len(text), MAX_TEXT)]


class TelegramBridge:
    def __init__(self, cfg: Config, runner, api: Api | None = None):
        self.cfg, self.runner = cfg, runner
        self.path = cfg.workspace / ".xyro" / "telegram.json"
        self.state = self._load()
        self.api = api or self._http_api
        self.offset = 0
        self.kinds: dict[str, str] = {}          # approval id -> kind, for the ones sent to the phone
        self.options: dict[str, list[str]] = {}  # question id -> option labels
        self.task: asyncio.Task | None = None
        self._client = None

    # --- settings ---------------------------------------------------------------------------------
    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.state, indent=1), encoding="utf-8")

    def status(self) -> dict:
        s = self.state
        return {"configured": bool(s.get("token")), "paired": bool(s.get("chat_id")),
                "pair_code": s.get("pair_code") if s.get("token") and not s.get("chat_id") else None,
                "enabled": bool(s.get("enabled", True))}

    def set_token(self, token: str) -> None:
        token = (token or "").strip()
        if not TOKEN_RE.match(token):
            raise ValueError("That doesn't look like a bot token from @BotFather (numbers, a colon, then letters).")
        self.state = {"token": token, "pair_code": f"{secrets.randbelow(10**6):06d}", "enabled": True}
        self._save()
        self.offset = 0
        self._restart()

    def unpair(self) -> None:
        if self.state.get("token"):
            self.state.pop("chat_id", None)
            self.state["pair_code"] = f"{secrets.randbelow(10**6):06d}"
            self._save()

    def set_enabled(self, on: bool) -> None:
        self.state["enabled"] = bool(on)
        self._save()

    def _live(self) -> bool:
        return bool(self.state.get("token") and self.state.get("chat_id") and self.state.get("enabled", True))

    # --- Telegram ----------------------------------------------------------------------------------
    async def _http_api(self, method: str, params: dict):
        import httpx
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(40, connect=15))
        r = await self._client.post(f"https://api.telegram.org/bot{self.state['token']}/{method}", json=params)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method}: {data.get('description', r.status_code)}")
        return data["result"]

    async def send(self, text: str, **extra) -> bool:
        if not self._live():
            return False
        try:
            for part in split_text(text):
                await self.api("sendMessage", {"chat_id": self.state["chat_id"], "text": part, **extra})
                extra = {}                       # buttons only on the first part
            return True
        except Exception:
            return False

    async def notify(self, text: str) -> bool:
        return await self.send(text)

    # --- polling -----------------------------------------------------------------------------------
    def start(self) -> None:
        if self.state.get("token") and (self.task is None or self.task.done()):
            self.task = asyncio.get_running_loop().create_task(self._loop())

    def _restart(self) -> None:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return                               # not inside the site (tests): polling is driven by hand
        if self.task and not self.task.done():
            self.task.cancel()
        self.task = None
        self.start()

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
        if self._client is not None:
            await self._client.aclose()

    async def _loop(self) -> None:
        while self.state.get("token"):
            began = time.monotonic()
            try:
                await self.poll_once(timeout=25)
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(5)           # offline or Telegram down: try again later
            if time.monotonic() - began < 1:     # Telegram normally waits up to 25 s: never spin
                await asyncio.sleep(1)

    async def poll_once(self, timeout: int = 0) -> None:
        updates = await self.api("getUpdates", {"offset": self.offset, "timeout": timeout,
                                                "allowed_updates": ["message", "callback_query"]})
        for u in updates or []:
            self.offset = max(self.offset, int(u.get("update_id", 0)) + 1)
            try:
                await self._handle(u)
            except Exception:
                pass

    async def _handle(self, u: dict) -> None:
        if "callback_query" in u:
            await self._button(u["callback_query"])
            return
        m = u.get("message") or {}
        chat, text = (m.get("chat") or {}).get("id"), (m.get("text") or "").strip()
        if chat is None or not text:
            return
        if not self.state.get("chat_id"):
            code = self.state.get("pair_code")
            if code and text == f"/start {code}":
                self.state["chat_id"] = chat
                self.state.pop("pair_code", None)
                self._save()
                await self.send("Paired! I'm Xyro. Message me any time; I'll also tell you when I need you "
                                "or finish something long. /new starts a fresh chat, /model <name> switches "
                                "model, /stop stops me.")
            return                               # anyone else, or a wrong code: silence
        if chat != self.state["chat_id"]:
            return
        if text in ("/start", "/help"):
            await self.send("I'm here. Send a message to talk to me. /new starts a fresh chat, "
                            "/model <name> switches model, /stop stops me.")
        elif text == "/new":
            self.state["chat_n"] = int(self.state.get("chat_n", 0)) + 1
            self._save()
            await self.send("New chat started.")
        elif text.startswith("/auto"):
            task = text[5:].strip()
            if not task:
                await self.send("Say what to do after /auto, for example: /auto tidy my game's scripts")
            else:
                asyncio.get_running_loop().create_task(self._chat(task, auto=True))
                await asyncio.sleep(0)
        elif text == "/stop":
            self.runner.stop(self._sid())
            await self.send("Stopping.")
        elif text.startswith("/model"):
            want = text[6:].strip().lower().lstrip("/")
            hit = next((m for m in self.cfg.models.values()
                        if want in (m.id.lower(), m.display.lower(), m.command.lower().lstrip("/"))), None)
            if hit:
                self.state["model"] = hit.id
                self._save()
                await self.send(f"Now using {hit.display}.")
            else:
                await self.send("Models: " + ", ".join(m.display for m in self.cfg.models.values()))
        else:
            asyncio.get_running_loop().create_task(self._chat(text))
            await asyncio.sleep(0)

    def _sid(self) -> str:
        return f"tg-{abs(int(self.state['chat_id']))}-{int(self.state.get('chat_n', 0))}"

    async def _chat(self, text: str, auto: bool = False) -> None:
        model = self.state.get("model") if self.state.get("model") in self.cfg.models else self.cfg.default_model
        q = self.runner.start_chat(self._sid(), text, model, source="telegram", **({"auto": True} if auto else {}))
        if isinstance(q, dict):
            ev = q.get("busy", {})
            await self.send(f"{ev.get('model', 'Another model')} is busy with another chat right now; try again soon.")
            return
        reply, errors = "", []
        while (ev := await q.get()) is not None:
            if ev.get("type") == "text":
                reply += ev.get("text", "")
            elif ev.get("type") == "turn_end":
                reply += "\n\n"
            elif ev.get("type") == "error":
                errors.append(ev.get("text", ""))
        reply = re.sub(r"\n{3,}", "\n\n", reply).strip()
        if errors and not reply:
            reply = "Something went wrong: " + "; ".join(errors)[:500]
        await self.send(reply)

    async def _button(self, cq: dict) -> None:
        chat = ((cq.get("message") or {}).get("chat") or {}).get("id")
        if not self.state.get("chat_id") or chat != self.state["chat_id"]:
            return
        kind, ident, value = (str(cq.get("data", "")).split(":") + ["", "", ""])[:3]
        note = "That's already been answered."
        if kind == "a" and self.kinds.get(ident) in PHONE_SAFE:
            fut = self.runner.approvals.get(ident)
            if fut is not None and not fut.done():
                fut.set_result((value == "1", False))
                note = "Allowed." if value == "1" else "Denied."
        elif kind == "q" and ident in self.options:
            fut = self.runner.questions.get(ident)
            labels = self.options[ident]
            if fut is not None and not fut.done() and value.isdigit() and int(value) < len(labels):
                fut.set_result({"answers": [labels[int(value)]], "other": ""})
                note = f"Answered: {labels[int(value)]}"
        try:
            await self.api("answerCallbackQuery", {"callback_query_id": cq.get("id"), "text": note})
            await self.api("editMessageReplyMarkup", {"chat_id": chat, "message_id": cq["message"]["message_id"],
                                                      "reply_markup": {"inline_keyboard": []}})
        except Exception:
            pass

    # --- events from every Xyro chat -----------------------------------------------------------------
    def watch(self, sid: str, ev: dict) -> None:
        """Called by the runner for each event; sends what the owner should see on the phone."""
        if not self._live():
            return
        t = ev.get("type")
        coro = None
        if t == "approval":
            aid, kind = ev.get("id", ""), ev.get("kind", "")
            text = f"Xyro wants to: {ev.get('title', '')}\n\n{str(ev.get('detail', ''))[:1500]}"
            if kind in PHONE_SAFE:
                self.kinds[aid] = kind
                coro = self.send(text, reply_markup={"inline_keyboard": [[
                    {"text": "Allow", "callback_data": f"a:{aid}:1"},
                    {"text": "Deny", "callback_data": f"a:{aid}:0"}]]})
            else:
                coro = self.send(text + "\n\nThis kind can only be approved on the Xyro site.")
        elif t == "question":
            qid = ev.get("id", "")
            labels = [str(o.get("label", "")) for o in ev.get("options", [])][:10]
            self.options[qid] = labels
            coro = self.send(f"Xyro asks: {ev.get('question', '')}", reply_markup={"inline_keyboard": [
                [{"text": lab[:60], "callback_data": f"q:{qid}:{i}"}] for i, lab in enumerate(labels)]})
        elif t == "run_end" and not sid.startswith("tg-") and float(ev.get("seconds", 0)) > LONG_REPLY_S:
            mins = float(ev["seconds"]) / 60
            text = str(ev.get("text", "")).strip()
            text = text[:1000] + ("…" if len(text) > 1000 else "")
            coro = self.send(f"{ev.get('model', 'Xyro')} finished \"{ev.get('title', 'a chat')}\" "
                             f"after {mins:.0f} min:\n\n{text or '(no text)'}")
        if coro is not None:
            try:
                asyncio.get_running_loop().create_task(coro)
            except RuntimeError:
                coro.close()


BRIDGE: TelegramBridge | None = None     # set by the site; the notify tool uses it
