"""The tool framework: what a tool is, the context it runs in, and the approval rules."""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from ..config import ROOT, Config


class Refused(Exception):
    """A tool action that is never allowed, whatever the user clicked before. The model is told why."""


def _inside(path: Path, root: Path) -> bool:
    a, b = os.path.normcase(str(path.resolve())), os.path.normcase(str(root.resolve()))
    return a == b or a.startswith(b.rstrip("\\/") + os.sep)


@dataclass
class ToolResult:
    text: str
    files: list[str] = field(default_factory=list)   # paths the site should show (image/video/3D/any)
    images: list[str] = field(default_factory=list)  # images to put in front of a vision model
    is_error: bool = False


@dataclass
class ToolContext:
    cfg: Config
    session: dict                                    # per-chat state: todos, plan_mode, approved_all...
    approve: Callable[..., Awaitable[bool]]          # (title, detail, kind[, path]) -> approved?
    emit: Callable[[dict], Awaitable[None]]          # push a progress event to the site
    models: Any = None                               # ModelManager (pause/resume around media work)
    model_id: str = ""
    # (question, options [{label, description}], multi) -> {"answers": [labels], "other": text}
    ask: Callable[[str, list[dict], bool], Awaitable[dict]] | None = None
    checkpoint: Callable[[Path], None] | None = None  # saves a path's old state for Undo
    run_helper: Callable[[dict, str], Awaitable[str]] | None = None  # (agent type, task) -> subagent's answer
    # (model id) -> may this chat switch to that model now? (No while another chat is running.) None = yes.
    claim_model: Callable[[str], bool] | None = None
    stop_event: asyncio.Event | None = None          # set when the user presses Stop
    can_reload: Callable[[], bool] | None = None     # may the model be reloaded now (no other chat running)?

    @property
    def stopped(self) -> bool:
        return self.stop_event is not None and self.stop_event.is_set()

    async def save_checkpoint(self, path: Path) -> None:
        if self.checkpoint is not None:       # copying can take a while: keep the site responsive
            await asyncio.to_thread(self.checkpoint, path)

    @property
    def workspace(self) -> Path:
        return self.cfg.workspace

    @property
    def project(self) -> Path | None:
        """The folder this chat works in (set by the user with /project), if any."""
        p = self.session.get("project")
        return Path(p) if p else None

    def resolve(self, p: str) -> Path:
        """Relative paths are inside the chat's project folder, else Xyro Files; absolute paths as given."""
        path = Path(os.path.expandvars(os.path.expanduser(p.strip().strip('"'))))
        if not path.is_absolute():
            parts = path.parts
            # Models often write "Xyro Files/x" meaning "x inside Xyro Files".
            if parts and parts[0].lower() == self.workspace.name.lower():
                path = self.workspace / (Path(*parts[1:]) if len(parts) > 1 else Path("."))
            else:
                path = (self.project or self.workspace) / path
        return path.resolve()

    def off_limits(self, path: Path) -> str | None:
        """Places the file tools must never change: Xyro itself, and its private data."""
        if _inside(path, ROOT):
            return ("That's Xyro's own folder. Changes to Xyro go through propose_change, so the user "
                    "can review the exact diff and the tests run. Small change: propose_change with old_text and "
                    "new_text. Whole file or big rewrite: write the new file into Xyro Files first (e.g. "
                    "drafts/app.js, in pieces with write_file append=true if it's long), then propose_change with "
                    "from_file. Don't try to get around this with commands or scripts.")
        if _inside(path, self.workspace / ".xyro"):
            return ("That's Xyro's private data folder (chats, memory, undo history, caches); "
                    "tools can't change it.")
        return None

    def check_read(self, path: Path) -> None:
        """Xyro's private data (chats, keys, undo history) can't be read by tools; its memory file can."""
        priv = self.workspace / ".xyro"
        if _inside(path, priv) and not _inside(path, priv / "memory.md"):
            raise Refused("That's Xyro's private data folder (chats, keys, undo history); tools can't read it.")

    def in_workspace(self, path: Path) -> bool:
        """Inside Xyro Files or a project folder the owner chose: places Xyro may change freely.
        A project an app chose through the API only sets where relative paths go; writes there still ask."""
        free_project = self.project if self.session.get("project_by", "site") == "site" else None
        for root in filter(None, (self.workspace, free_project)):
            try:
                path.resolve().relative_to(root.resolve())
                return True
            except ValueError:
                continue
        return False

    async def allow_write(self, path: Path, action: str) -> bool:
        """Writes inside Xyro Files or the project folder are free; anywhere else needs the user's click.
        Xyro's own folder and its private data are never writable here (raises Refused)."""
        reason = self.off_limits(path)
        if reason:
            raise Refused(reason)
        if self.in_workspace(path):
            return True
        return await self.approve(f"{action} outside Xyro Files", str(path), "write", path)


Handler = Callable[..., Awaitable[ToolResult | str]]


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    handler: Handler
    read_only: bool = False      # allowed in planning mode
    media: bool = False          # only for models with media = true

    def schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description, "parameters": self.parameters}}


def params(required: list[str] | None = None, **props: dict) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


def s(desc: str) -> dict:
    return {"type": "string", "description": desc}


def i(desc: str) -> dict:
    return {"type": "integer", "description": desc}


def b(desc: str) -> dict:
    return {"type": "boolean", "description": desc}
