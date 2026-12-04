"""Recall: Xyro's searchable archive on disk — its "HDD" next to the context (its RAM).

Every finished turn of every chat goes in, split into pieces. A small SQLite FTS5 index (contentless:
it knows where words occur, not the text) finds pieces fast; the text itself lives per chat in
chats/<id>.jsonl while the chat is in use and is compressed with zstd (chats/<id>.jsonl.zst) once it has
been idle for a while, then unpacked again when needed.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

from compression import zstd

PIECE = 1200                   # characters per archived piece
OVERLAP = 150
STOP = set("""a an and are as at be been but by can could did do does doing done for from had has have
having he her here him his how i if in into is it its just me might more most my no nor not now of on
once only or other our out over please same she should so some such than that the their them then there
these they this those through to too under until up very was we were what when where which while who
whom why will with would you your yours about above after again against all am any because before
being below between both down during each few further own let lets like make made also get got use
used using want need tell show give look last earlier remember way thing things""".split())

ARCHIVE: "Recall | None" = None    # set by the site; the recall tool and the runner use it


def query_words(text: str, limit: int = 12) -> list[str]:
    """The meaningful words of a message, in order, without filler."""
    out: list[str] = []
    for w in re.findall(r"[A-Za-z0-9_#.]{3,}", (text or "").lower()):
        w = w.strip(".")
        if len(w) >= 3 and w not in STOP and w not in out:
            out.append(w)
    return out[:limit]


def _pieces(text: str) -> list[str]:
    text = text.strip()
    if len(text) <= PIECE:
        return [text] if text else []
    return [text[i:i + PIECE] for i in range(0, len(text), PIECE - OVERLAP)]


class Recall:
    def __init__(self, root: Path):
        self.root = Path(root)
        (self.root / "chats").mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(str(self.root / "index.db"), check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS pieces (id INTEGER PRIMARY KEY, chat TEXT, title TEXT, "
                        "role TEXT, time REAL, gone INTEGER DEFAULT 0)")
        self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(text, content='')")
        self.db.commit()

    # --- files: in use (.jsonl) or packed (.jsonl.zst) -------------------------------------------------
    def _hot(self, chat: str) -> Path:
        return self.root / "chats" / f"{chat}.jsonl"

    def _cold(self, chat: str) -> Path:
        return self.root / "chats" / f"{chat}.jsonl.zst"

    def _unpack(self, chat: str) -> None:
        cold, hot = self._cold(chat), self._hot(chat)
        if cold.exists():
            data = zstd.decompress(cold.read_bytes())
            with open(hot, "ab") as f:          # (a hot file can't exist alongside, but never lose text)
                f.write(data)
            cold.unlink()

    def _read(self, chat: str) -> dict[int, str]:
        hot, cold = self._hot(chat), self._cold(chat)
        if hot.exists():
            raw = hot.read_bytes()
        elif cold.exists():
            raw = zstd.decompress(cold.read_bytes())          # read packed without unpacking the file
        else:
            return {}
        out = {}
        for line in raw.decode("utf-8", "replace").splitlines():
            try:
                d = json.loads(line)
                out[int(d["id"])] = d["text"]
            except (ValueError, KeyError):
                continue
        return out

    # --- in ------------------------------------------------------------------------------------------
    def add(self, chat: str, title: str, role: str, text: str) -> int:
        pieces = _pieces(text or "")
        if not pieces:
            return 0
        with self._lock:
            self._unpack(chat)                                 # in use again
            with open(self._hot(chat), "a", encoding="utf-8") as f:
                for p in pieces:
                    cur = self.db.execute("INSERT INTO pieces (chat, title, role, time) VALUES (?, ?, ?, ?)",
                                          (chat, title[:120], role, time.time()))
                    pid = cur.lastrowid
                    self.db.execute("INSERT INTO words (rowid, text) VALUES (?, ?)", (pid, p))
                    f.write(json.dumps({"id": pid, "role": role, "text": p}, ensure_ascii=False) + "\n")
            self.db.commit()
        return len(pieces)

    # --- out -----------------------------------------------------------------------------------------
    def search(self, query: str, k: int = 5, exclude: str | None = None, min_words: int = 1) -> list[dict]:
        words = query_words(query)
        if not words:
            return []
        match = " OR ".join('"' + w.replace('"', "") + '"' for w in words)
        with self._lock:
            rows = self.db.execute(
                "SELECT p.id, p.chat, p.title, p.role, p.time FROM words JOIN pieces p ON p.id = words.rowid "
                "WHERE words MATCH ? AND p.gone = 0 ORDER BY bm25(words) LIMIT ?", (match, k * 6)).fetchall()
            texts: dict[str, dict[int, str]] = {}
            out = []
            for pid, chat, title, role, t in rows:
                if exclude and chat == exclude:
                    continue
                if chat not in texts:
                    texts[chat] = self._read(chat)
                text = texts[chat].get(pid)
                if not text:
                    continue
                low = text.lower()
                if sum(1 for w in words if w in low) < min_words:
                    continue
                out.append({"chat": chat, "title": title, "role": role, "time": t, "text": text})
                if len(out) >= k:
                    break
        return out

    # --- packing and forgetting ------------------------------------------------------------------------
    def compress_idle(self, idle_seconds: float, active: set[str]) -> int:
        """Pack the text of chats nobody has touched for `idle_seconds`. Returns how many were packed."""
        n, now = 0, time.time()
        with self._lock:
            for hot in (self.root / "chats").glob("*.jsonl"):
                chat = hot.name[:-len(".jsonl")]
                if chat in active or now - hot.stat().st_mtime < idle_seconds:
                    continue
                cold = self._cold(chat)
                data = hot.read_bytes()
                if cold.exists():                              # never lose text already packed
                    data = zstd.decompress(cold.read_bytes()) + data
                tmp = cold.with_suffix(".tmp")
                tmp.write_bytes(zstd.compress(data, level=10))
                os.replace(tmp, cold)
                hot.unlink()
                n += 1
        return n

    def imported(self) -> bool:
        """Have the chats from before Recall existed been put in (once)?"""
        return (self.root / "imported").exists()

    def mark_imported(self) -> None:
        (self.root / "imported").write_text("existing chats are in the archive\n", encoding="utf-8")

    def forget(self, chat: str) -> None:
        with self._lock:
            self.db.execute("UPDATE pieces SET gone = 1 WHERE chat = ?", (chat,))
            self.db.commit()
            for p in (self._hot(chat), self._cold(chat)):
                if p.exists():
                    p.unlink()

    def close(self) -> None:
        self.db.close()


def note_for(results: list[dict]) -> str:
    """The short note added to the owner's message: relevant pieces from the archive."""
    if not results:
        return ""
    lines = []
    for r in results:
        when = time.strftime("%d %b", time.localtime(r["time"]))
        text = " ".join(r["text"].split())[:700]
        lines.append(f'- from "{r["title"]}" ({when}, {r["role"]}): {text}')
    return ("\n\n[From Xyro's archive of earlier chats, in case it's relevant (use it only if it helps):\n"
            + "\n".join(lines) + "]")
