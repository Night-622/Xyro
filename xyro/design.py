"""Xyro Design: design projects made of HTML frames, and the /api/design routes the Design page uses.

A project is a folder  Xyro Files/Designs/<project>/  holding one .html file per frame version
("<frame>.v<N>.html") and design.json (frames, devices, positions, version history, notes).
Design HTML comes from a model, so it is untrusted: the page only ever shows it inside a sandboxed
iframe, and exports are sent with a sandbox Content-Security-Policy.
"""
from __future__ import annotations

import base64
import html as htmllib
import json
import mimetypes
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable
from urllib.parse import quote, unquote, urlparse
from urllib.request import url2pathname

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from .config import ROOT

DEVICES: dict[str, tuple[int, int]] = {"desktop": (1440, 900), "tablet": (768, 1024), "phone": (390, 844)}
GAP = 120                                   # space between frames on the canvas
MAX_NAME = 80
MAX_HTML = 3_000_000                        # characters in one frame
MAX_IMAGE = 15_000_000                      # bytes of one inlined image
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".avif", ".bmp"}
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(10)), *(f"LPT{n}" for n in range(10))}
BAD_CHARS = set('<>:"/\\|?*')
DESIGN_SKILL = ROOT / "skills" / "design" / "SKILL.md"

_LOCK = threading.RLock()                   # design.json is read, changed and written under this


def safe_name(name: str, what: str = "name") -> str:
    """A project or frame name that is safe as a Windows file name. Raises ValueError otherwise."""
    raw = str(name or "")
    if any(ord(c) < 32 for c in raw):
        raise ValueError(f"The {what} can't contain tabs or line breaks.")
    clean = " ".join(raw.split())
    if not clean:
        raise ValueError(f"The {what} can't be empty.")
    if len(clean) > MAX_NAME:
        raise ValueError(f"The {what} is too long (at most {MAX_NAME} characters).")
    if BAD_CHARS & set(clean):
        raise ValueError(f'The {what} can\'t contain any of  < > : " / \\ | ? *')
    if clean.startswith(".") or clean.endswith("."):
        raise ValueError(f"The {what} can't start or end with a dot.")
    if clean.split(".")[0].strip().upper() in RESERVED:
        raise ValueError(f"{clean!r} is a name Windows keeps for itself; pick another {what}.")
    return clean


def _inside(p: Path, root: Path) -> bool:
    try:
        p.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def design_instructions() -> str:
    """What a design chat is told on top of the usual instructions: the design skill's guidance."""
    try:
        text = DESIGN_SKILL.read_text(encoding="utf-8")
    except OSError:
        text = ""
    body = re.sub(r"(?s)^---\s*\n.*?\n---\s*\n?", "", text).strip()
    sizes = ", ".join(f"{k} {w}x{h}" for k, (w, h) in DEVICES.items())
    return ("\n\n# DESIGN MODE\nThis chat belongs to a project on the Design page. Every design you make is a "
            "frame: call design_frame(name, html, device) with one complete, self-contained HTML document "
            f"per frame. Devices: {sizes}. To change an existing frame, call design_frame with the same "
            "name; the old version is kept for undo. Keep your chat replies short: the frames are the answer."
            + (f"\n\n{body}" if body else ""))


class DesignStore:
    def __init__(self, root: Path, files_root: Path | None = None):
        self.root = Path(root)
        self._files_root = files_root

    @property
    def files_root(self) -> Path:
        """Where images a frame may use can live (Xyro Files): the parent of Designs by default."""
        return Path(self._files_root) if self._files_root else self.root.parent

    # --- projects -------------------------------------------------------------------------------
    def _dir(self, project: str) -> Path:
        d = self.root / safe_name(project, "project name")
        if not _inside(d, self.root):
            raise ValueError("That project name isn't allowed.")
        return d

    def _load(self, project: str) -> dict:
        f = self._dir(project) / "design.json"
        if not f.is_file():
            raise KeyError(f"No design project called {project!r}.")
        return json.loads(f.read_text(encoding="utf-8"))

    def _save(self, project: str, data: dict) -> None:
        data["updated"] = time.time()
        f = self._dir(project) / "design.json"
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)

    def list_projects(self) -> list[dict]:
        out = []
        if self.root.is_dir():
            for d in self.root.iterdir():
                f = d / "design.json"
                if not f.is_file():
                    continue
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                out.append({"name": d.name, "frames": len(data.get("frames", [])),
                            "updated": data.get("updated", f.stat().st_mtime)})
        return sorted(out, key=lambda p: p["updated"], reverse=True)

    def create(self, name: str) -> dict:
        with _LOCK:
            d = self._dir(name)
            if (d / "design.json").exists():
                raise FileExistsError(f"There is already a project called {d.name!r}.")
            d.mkdir(parents=True, exist_ok=True)
            data = {"name": d.name, "created": time.time(), "notes": "", "chat": None, "frames": []}
            self._save(d.name, data)
            return data

    def ensure(self, name: str) -> dict:
        with _LOCK:
            try:
                return self._load(name)
            except KeyError:
                return self.create(name)

    def get(self, project: str) -> dict:
        with _LOCK:
            data = self._load(project)
        data["name"] = self._dir(project).name
        return data

    def set_notes(self, project: str, notes: str) -> None:
        with _LOCK:
            data = self._load(project)
            data["notes"] = str(notes)[:4000]
            self._save(project, data)

    def set_chat(self, project: str, chat_id: str) -> None:
        with _LOCK:
            data = self._load(project)
            data["chat"] = chat_id
            self._save(project, data)

    def delete(self, project: str) -> None:
        with _LOCK:
            d = self._dir(project)
            self._load(project)                      # only real projects
            shutil.rmtree(d)

    # --- frames ---------------------------------------------------------------------------------
    @staticmethod
    def _find(data: dict, frame: str) -> dict:
        name = safe_name(frame, "frame name").lower()
        for f in data["frames"]:
            if f["name"].lower() == name:
                return f
        raise KeyError(f"No frame called {frame!r}.")

    def _file(self, project: str, frame_name: str, version: int) -> Path:
        p = self._dir(project) / f"{safe_name(frame_name, 'frame name')}.v{int(version)}.html"
        if not _inside(p, self.root):
            raise ValueError("That frame name isn't allowed.")
        return p

    @staticmethod
    def _next_x(data: dict) -> int:
        return max((f["x"] + DEVICES.get(f["device"], DEVICES["desktop"])[0] + GAP for f in data["frames"]),
                   default=0)

    def save_frame(self, project: str, frame: str, html: str, device: str | None = None) -> int:
        """Save a new version of a frame (made if new). Returns its version number."""
        name = safe_name(frame, "frame name")
        if device is not None and device not in DEVICES:
            raise ValueError(f"Device must be one of: {', '.join(DEVICES)}.")
        html = str(html or "")
        if not html.strip():
            raise ValueError("The frame's HTML is empty.")
        if len(html) > MAX_HTML:
            raise ValueError("The frame's HTML is too big (over 3 million characters).")
        with _LOCK:
            data = self._load(project)
            try:
                f = self._find(data, name)
            except KeyError:
                f = {"name": name, "device": device or "desktop", "x": self._next_x(data), "y": 0,
                     "versions": [], "next": 1, "current": None}
                data["frames"].append(f)
            if device:
                f["device"] = device
            v = f["next"]
            self._file(project, f["name"], v).write_text(html, encoding="utf-8")
            f["versions"].append(v)
            f["next"], f["current"] = v + 1, v
            self._save(project, data)
            return v

    def frame(self, project: str, frame: str) -> dict:
        with _LOCK:
            return dict(self._find(self._load(project), frame))

    def frame_path(self, project: str, frame: str, version: int | None = None) -> Path:
        with _LOCK:
            f = self._find(self._load(project), frame)
        v = f["current"] if version is None else int(version)
        if v not in f["versions"]:
            raise KeyError(f"Frame {frame!r} has no version {v}.")
        return self._file(project, f["name"], v)

    def undo(self, project: str, frame: str) -> int:
        """Drop the frame's latest version: the one before it is current again. Returns that version."""
        with _LOCK:
            data = self._load(project)
            f = self._find(data, frame)
            if len(f["versions"]) < 2:
                raise ValueError("There is no earlier version of this frame to go back to.")
            dropped = f["versions"].pop()
            f["current"] = f["versions"][-1]
            self._save(project, data)
            self._file(project, f["name"], dropped).unlink(missing_ok=True)
            return f["current"]

    def rename_frame(self, project: str, frame: str, new: str) -> str:
        new = safe_name(new, "frame name")
        with _LOCK:
            data = self._load(project)
            f = self._find(data, frame)
            if new.lower() != f["name"].lower() and any(g["name"].lower() == new.lower() for g in data["frames"]):
                raise FileExistsError(f"There is already a frame called {new!r}.")
            moves = [(self._file(project, f["name"], v), self._file(project, new, v)) for v in f["versions"]]
            tmp = [(a, a.with_name(f".rename-{i}-{a.name}")) for i, (a, _) in enumerate(moves)]
            for a, t in tmp:                         # two steps, so "Hero" -> "hero" works on Windows
                a.replace(t)
            for (_, b), (_, t) in zip(moves, tmp):
                t.replace(b)
            f["name"] = new
            self._save(project, data)
            return new

    def duplicate_frame(self, project: str, frame: str) -> str:
        """A copy of the frame's current version, as a new frame with its own history."""
        with _LOCK:
            data = self._load(project)
            f = self._find(data, frame)
            taken = {g["name"].lower() for g in data["frames"]}
            base = f"{f['name']} copy"[:MAX_NAME - 3].rstrip()
            name, n = base, 2
            while name.lower() in taken:
                name, n = f"{base} {n}", n + 1
            name = safe_name(name, "frame name")
            shutil.copyfile(self._file(project, f["name"], f["current"]), self._file(project, name, 1))
            data["frames"].append({"name": name, "device": f["device"], "x": self._next_x(data), "y": f["y"],
                                   "versions": [1], "next": 2, "current": 1})
            self._save(project, data)
            return name

    def delete_frame(self, project: str, frame: str) -> None:
        with _LOCK:
            data = self._load(project)
            f = self._find(data, frame)
            data["frames"].remove(f)
            self._save(project, data)
            for v in f["versions"]:
                self._file(project, f["name"], v).unlink(missing_ok=True)

    def move_frame(self, project: str, frame: str, x: float, y: float) -> None:
        with _LOCK:
            data = self._load(project)
            f = self._find(data, frame)
            f["x"], f["y"] = int(max(-1e6, min(1e6, float(x)))), int(max(-1e6, min(1e6, float(y))))
            self._save(project, data)

    # --- rendering ------------------------------------------------------------------------------
    def render(self, project: str, frame: str, version: int | None = None) -> str:
        """The frame's HTML with its local images (inside Xyro Files) put inline as data: URLs, so it
        is one self-contained file that works in a sandboxed iframe, a download or a screenshot."""
        path = self.frame_path(project, frame, version)
        return inline_images(path.read_text(encoding="utf-8"), path.parent, self.files_root)


_SRC = re.compile(r"""(\b(?:src|poster)\s*=\s*)(["'])(.*?)\2""", re.I | re.S)
_URL = re.compile(r"""(url\(\s*)(["']?)([^"')]*?)\2(\s*\))""", re.I)


def inline_images(html: str, base: Path, files_root: Path) -> str:
    cache: dict[str, str | None] = {}

    def data_url(ref: str) -> str | None:
        if ref in cache:
            return cache[ref]
        cache[ref] = None
        r = htmllib.unescape(ref).strip()
        low = r.lower()
        if not r or low.startswith(("data:", "http:", "https:", "//", "#", "blob:", "about:", "javascript:")):
            return None
        try:
            if low.startswith("file:"):
                p = Path(url2pathname(urlparse(r).path))
            else:
                p = Path(unquote(r.split("?")[0].split("#")[0]))
            if not p.is_absolute():
                p = next((c for c in (base / p, files_root / p) if c.is_file()), base / p)
            p = p.resolve()
            if (p.suffix.lower() not in IMAGE_EXT or not _inside(p, files_root)
                    or _inside(p, files_root / ".xyro") or not p.is_file() or p.stat().st_size > MAX_IMAGE):
                return None
            mime = "image/svg+xml" if p.suffix.lower() == ".svg" else (mimetypes.guess_type(p.name)[0] or "image/png")
            cache[ref] = f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"
        except (OSError, ValueError):
            return None
        return cache[ref]

    def sub_src(m: re.Match) -> str:
        d = data_url(m.group(3))
        return m.group(0) if d is None else f"{m.group(1)}{m.group(2)}{d}{m.group(2)}"

    def sub_url(m: re.Match) -> str:
        d = data_url(m.group(3))
        return m.group(0) if d is None else f"{m.group(1)}{m.group(2)}{d}{m.group(2)}{m.group(4)}"

    return _URL.sub(sub_url, _SRC.sub(sub_src, html))


MAX_ATTACHED = 120_000                      # characters of a selected frame's HTML sent with a message


def _tokens_of(html: str) -> str:
    """The :root { ... } block of a frame: its colours, fonts and spacing (the project's design tokens)."""
    m = re.search(r":root\s*\{[^{}]{1,4000}\}", html)
    return m.group(0) if m else ""


def _pointed(p: dict) -> str:
    """What the owner pointed at on the canvas, from the frame's own (untrusted) report: text only, capped."""
    def clean(v, n):
        return " ".join(str(v or "").split())[:n]

    def num(v):
        return int(v) if isinstance(v, (int, float)) and abs(v) < 100000 else 0
    return (f'The owner pointed at this element: <{clean(p.get("tag"), 20)}> "{clean(p.get("text"), 200)}" '
            f'(CSS path: {clean(p.get("path"), 300)}), at x {num(p.get("x"))}, y {num(p.get("y"))}, size '
            f'{num(p.get("w"))}x{num(p.get("h"))} px. Apply the instruction to that element.')


def design_message(store: DesignStore, project: str, message: str, frame: str | None, device: str,
                   variations: int, pointed: dict | None = None) -> str:
    """The message a design chat sends: the owner's words first (they become the chat's title), then
    notes for Xyro: the project, the device, how many variations, the project notes, and the selected
    frame's current HTML when the owner is changing a frame."""
    data = store.get(project)
    device = device if device in DEVICES else "desktop"
    n = max(1, min(4, int(variations or 1)))
    w, h = DEVICES[device]
    notes = [f'[Design page: project "{data["name"]}".']
    if frame:
        f = store.frame(project, frame)
        fw, fh = DEVICES[f["device"]]
        src = store.frame_path(project, f["name"]).read_text(encoding="utf-8")
        if len(src) > MAX_ATTACHED:
            src = src[:MAX_ATTACHED] + "\n<!-- (cut: the frame is longer than this) -->"
        if n == 1:
            notes.append(f'Change the selected frame "{f["name"]}" (version {f["current"]}, {f["device"]} '
                         f'{fw}x{fh}): call design_frame with name "{f["name"]}" and the whole new HTML.')
        else:
            notes.append(f'Make {n} variations of the selected frame "{f["name"]}" ({f["device"]} {fw}x{fh}) '
                         f'with this change, as new frames named "{f["name"]} – A", "{f["name"]} – B" and so '
                         f'on, each a clearly different take. Leave "{f["name"]}" itself as it is.')
        notes.append(f"Its current HTML:\n```html\n{src}\n```")
        if isinstance(pointed, dict):
            notes.append(_pointed(pointed))
    else:
        notes.append(f"Device for new frames: {device} ({w}x{h}).")
        if n > 1:
            notes.append(f"Make {n} variations: call design_frame {n} times, each a clearly different "
                         "direction (layout, colour, type), named with a short name plus A, B, C….")
        if data.get("frames"):           # one design system per project: reuse the tokens already chosen
            newest = data["frames"][-1]
            tokens = _tokens_of(store.frame_path(project, newest["name"]).read_text(encoding="utf-8"))
            if tokens:
                notes.append("Reuse this project's design tokens exactly (put the same :root block in the new "
                             f"frame, so every screen matches):\n```css\n{tokens}\n```")
    if data.get("notes", "").strip():
        notes.append(f"Project notes (follow these): {data['notes'].strip()}")
    return f"{(message or '').strip()}\n\n" + "\n".join(notes) + "]"


# --- PNG export ----------------------------------------------------------------------------------
# Headless Edge renders the frame from a file:// page, outside the Design page's sandbox: without
# this policy a model-written frame could draw any local file (Xyro's private data too) into the PNG,
# or reach the network. Images are already inlined as data: URLs, so nothing else is needed.
_LOCKDOWN = ('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; '
             'style-src \'unsafe-inline\' data:; font-src data:; script-src \'unsafe-inline\'; '
             'media-src data:; frame-src \'none\'; connect-src \'none\'">')


def locked_down(html: str) -> str:
    """The frame with the lock-down policy as the first thing after <!DOCTYPE> (keeps standards mode)."""
    m = re.match(r"\s*<!doctype[^>]*>", html, flags=re.I)
    if m:
        return html[:m.end()] + _LOCKDOWN + html[m.end():]
    return _LOCKDOWN + html


def screenshot_html(html: str, width: int, height: int) -> bytes:
    """Render HTML in headless Edge at width x height and return the PNG (no local files, no network)."""
    html = locked_down(html)
    from .tools.system import edge_path
    edge = edge_path()
    if edge is None:
        raise RuntimeError("Microsoft Edge isn't installed, so I can't make a PNG.")
    with tempfile.TemporaryDirectory(prefix="xyro-design-") as tmp:
        page, out = Path(tmp) / "frame.html", Path(tmp) / "frame.png"
        page.write_text(html, encoding="utf-8")
        cmd = [str(edge), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
               f"--user-data-dir={Path(tmp) / 'profile'}", f"--window-size={width},{height}",
               "--virtual-time-budget=4000", "--host-resolver-rules=MAP * ~NOTFOUND",
               f"--screenshot={out}", page.as_uri()]
        try:
            subprocess.run(cmd, capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise RuntimeError("The frame took too long to render (60 s).")
        if not out.is_file() or out.stat().st_size == 0:
            raise RuntimeError("Edge didn't produce a picture of the frame.")
        return out.read_bytes()


# --- the API the Design page uses ------------------------------------------------------------------
def frame_info(f: dict) -> dict:
    w, h = DEVICES.get(f["device"], DEVICES["desktop"])
    return {"name": f["name"], "device": f["device"], "x": f["x"], "y": f["y"], "width": w, "height": h,
            "version": f["current"], "versions": len(f["versions"])}


def make_router(store: DesignStore, check: Callable[[Request], None],
                screenshot: Callable[[str, int, int], bytes] = screenshot_html) -> APIRouter:
    """Routes under /api/design. Every one needs the site token (check)."""
    r = APIRouter()

    def guarded(fn):
        try:
            return fn()
        except FileExistsError as e:
            raise HTTPException(409, str(e))
        except KeyError as e:
            raise HTTPException(404, str(e.args[0]) if e.args else "not found")
        except ValueError as e:
            raise HTTPException(400, str(e))

    async def body(request: Request) -> dict:
        try:
            b = await request.json()
        except ValueError:
            return {}
        return b if isinstance(b, dict) else {}

    def project_info(p: str) -> dict:
        data = store.get(p)
        return {"name": data["name"], "notes": data.get("notes", ""), "chat": data.get("chat"),
                "devices": {k: list(v) for k, v in DEVICES.items()},
                "frames": [frame_info(f) for f in data["frames"]]}

    @r.get("/api/design/projects")
    def projects(request: Request):
        check(request)
        return store.list_projects()

    @r.post("/api/design/projects")
    async def create(request: Request):
        check(request)
        name = str((await body(request)).get("name", ""))
        return guarded(lambda: (store.create(name), project_info(name))[1])

    @r.get("/api/design/project/{p}")
    def project(p: str, request: Request):
        check(request)
        return guarded(lambda: project_info(p))

    @r.patch("/api/design/project/{p}")
    async def update(p: str, request: Request):
        check(request)
        b = await body(request)
        return guarded(lambda: (store.set_notes(p, str(b.get("notes", ""))), project_info(p))[1])

    @r.delete("/api/design/project/{p}")
    def delete(p: str, request: Request):
        check(request)
        guarded(lambda: store.delete(p))
        return {"ok": True}

    @r.get("/api/design/frame/{p}/{f}")
    def frame(p: str, f: str, request: Request, version: int | None = None):
        """The frame's HTML as JSON text: the page puts it into a sandboxed iframe's srcdoc."""
        check(request)

        def go():
            info = frame_info(store.frame(p, f))
            v = info["version"] if version is None else version
            return {**info, "version": v, "html": store.render(p, f, v)}
        return guarded(go)

    @r.put("/api/design/frame/{p}/{f}")
    async def save(p: str, f: str, request: Request):
        """Save a frame by hand (pasted HTML, scripts, checks): a new version, like design_frame."""
        check(request)
        b = await body(request)
        device = str(b["device"]) if b.get("device") else None
        return guarded(lambda: {"version": store.save_frame(p, f, str(b.get("html", "")), device)})

    @r.post("/api/design/frame/{p}/{f}/{action}")
    async def frame_action(p: str, f: str, action: str, request: Request):
        check(request)
        b = await body(request)
        if action == "undo":
            return guarded(lambda: {"version": store.undo(p, f)})
        if action == "rename":
            return guarded(lambda: {"name": store.rename_frame(p, f, str(b.get("name", "")))})
        if action == "duplicate":
            return guarded(lambda: {"name": store.duplicate_frame(p, f)})
        if action == "delete":
            guarded(lambda: store.delete_frame(p, f))
            return {"ok": True}
        if action == "move":
            return guarded(lambda: (store.move_frame(p, f, float(b.get("x", 0)), float(b.get("y", 0))),
                                    {"ok": True})[1])
        raise HTTPException(404, "unknown action")

    @r.get("/api/design/export/{p}/{fname}")
    def export(p: str, fname: str, request: Request):
        check(request)
        stem, _, ext = fname.rpartition(".")
        if ext.lower() not in ("html", "png") or not stem:
            raise HTTPException(404)
        html = guarded(lambda: store.render(p, stem))
        info = guarded(lambda: frame_info(store.frame(p, stem)))
        name = info["name"]
        plain = "".join(c if c.isascii() and c != '"' else "_" for c in name)
        disposition = lambda ext: f"attachment; filename=\"{plain}.{ext}\"; filename*=UTF-8''{quote(name)}.{ext}"
        if ext.lower() == "html":
            return Response(html, media_type="text/html; charset=utf-8", headers={
                "Content-Disposition": disposition("html"),
                "Content-Security-Policy": "sandbox allow-scripts", "X-Content-Type-Options": "nosniff"})
        try:
            png = screenshot(html, info["width"], info["height"])
        except RuntimeError as e:
            raise HTTPException(500, str(e))
        return Response(png, media_type="image/png",
                        headers={"Content-Disposition": disposition("png")})

    return r
