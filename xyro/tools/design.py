"""The design_frame tool: Xyro's way of putting a design on the Design page's canvas.

Only offered in design chats (chats started from the Design page, which set session["design_project"]).
"""
from __future__ import annotations

import asyncio

from ..design import DEVICES, DesignStore
from .base import Tool, ToolContext, ToolResult, params, s


async def design_frame(ctx: ToolContext, name: str, html: str, device: str = "") -> ToolResult:
    project = ctx.session.get("design_project")
    if not project:
        return ToolResult("design_frame only works in chats started from the Design page. To make a design "
                          "here, write an .html file with write_file instead.", is_error=True)
    store = DesignStore(ctx.workspace / "Designs")
    device = (device or "").strip().lower() or None     # empty: keep the frame's device (desktop if new)
    try:
        await asyncio.to_thread(store.ensure, project)
        version = await asyncio.to_thread(store.save_frame, project, name, html, device)
        f = store.frame(project, name)
    except (ValueError, KeyError, FileExistsError) as e:
        return ToolResult(f"Frame not saved: {e.args[0] if e.args else e}", is_error=True)
    await ctx.emit({"type": "design_frame", "project": project, "frame": f["name"], "version": version,
                    "device": f["device"]})
    w, h = DEVICES[f["device"]]
    return ToolResult(f"Saved frame '{f['name']}' version {version} ({f['device']}, {w}x{h}) in design project "
                      f"'{project}'. It is on the canvas now; the owner can see it.")


TOOLS = [
    Tool("design_frame", "Put a design on the Design page's canvas: one complete, self-contained HTML document "
         "(inline CSS, no outside files except images you made) shown live at its device size. A new name makes "
         "a new frame; an existing name saves a new version of that frame (the old one is kept for undo).",
         params(["name", "html"], name=s("short frame name, e.g. 'Landing – neon'"),
                html=s("the whole HTML document, starting with <!DOCTYPE html>"),
                device={"type": "string", "enum": list(DEVICES),
                        "description": "desktop 1440 px, tablet 768 px or phone 390 px wide. Leave out when "
                                       "changing a frame to keep its device; new frames default to desktop."}),
         design_frame),
]
