"""The tool framework: what a tool is, the context it runs in, and the approval rules."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from ..config import Config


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
    approve: Callable[[str, str, str], Awaitable[bool]]   # (title, detail, kind) -> approved?
    emit: Callable[[dict], Awaitable[None]]          # push a progress event to the site
    models: Any = None                               # ModelManager (pause/resume around media work)
    model_id: str = ""
    # (question, options [{label, description}], multi) -> {"answers": [labels], "other": text}
    ask: Callable[[str, list[dict], bool], Awaitable[dict]] | None = None
    checkpoint: Callable[[Path], None] | None = None  # saves a path's old state for Undo

    def save_checkpoint(self, path: Path) -> None:
        if self.checkpoint is not None:
            self.checkpoint(path)

    @property
    def workspace(self) -> Path:
        return self.cfg.workspace

    def resolve(self, p: str) -> Path:
        """Relative paths are inside Xyro Files; absolute paths are taken as given."""
        path = Path(os.path.expandvars(os.path.expanduser(p.strip().strip('"'))))
        if not path.is_absolute():
            parts = path.parts
            # Models often write "Xyro Files/x" meaning "x inside Xyro Files".
            if parts and parts[0].lower() == self.workspace.name.lower():
                path = Path(*parts[1:]) if len(parts) > 1 else Path(".")
            path = self.workspace / path
        return path.resolve()

    def in_workspace(self, path: Path) -> bool:
        try:
            path.resolve().relative_to(self.workspace.resolve())
            return True
        except ValueError:
            return False

    async def allow_write(self, path: Path, action: str) -> bool:
        """Writes inside Xyro Files are free; anywhere else needs the user's click."""
        if self.in_workspace(path):
            return True
        return await self.approve(f"{action} outside Xyro Files", str(path), "write")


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
