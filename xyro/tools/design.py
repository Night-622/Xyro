"""The design_frame tool: Xyro's way of putting a design on the Design page's canvas.

Only offered in design chats (chats started from the Design page, which set session["design_project"]).
"""
from __future__ import annotations

import asyncio
import re

from ..design import DEVICES, DesignStore, screenshot_html
from .base import Tool, ToolContext, ToolResult, params, s


async def design_frame(ctx: ToolContext, name: str, html: str, device: str = "", part: int = 0,
                       parts: int = 0) -> ToolResult:
    project = ctx.session.get("design_project")
    if not project:
        return ToolResult("design_frame only works in chats started from the Design page. To make a design "
                          "here, write an .html file with write_file instead.", is_error=True)
    try:
        part, parts = int(part or 0), int(parts or 0)
    except (TypeError, ValueError):
        return ToolResult(f"part and parts must be numbers (got part={part!r}, parts={parts!r}).", is_error=True)
    if parts > 1:                        # a big frame sent in pieces: saved once the last one arrives
        if not (1 <= part <= parts <= 20):
            return ToolResult(f"Got part {part} of {parts}: part must be 1 to {parts}, and parts at most 20 "
                              "(e.g. part=1, parts=3). Leave both out for a page in one piece.", is_error=True)
        drafts = ctx.session.setdefault("frame_parts", {})
        draft = drafts.get(name)
        if part == 1 or not draft or draft.get("parts") != parts:
            draft = drafts[name] = {"parts": parts, "pieces": {}}
        draft["pieces"][str(part)] = html
        if len(draft["pieces"]) < parts:
            missing = [str(i) for i in range(1, parts + 1) if str(i) not in draft["pieces"]]
            return ToolResult(f"Got part {part} of {parts} of '{name}'. Send part(s) {', '.join(missing)} next; "
                              "the frame is saved when all parts are in.")
        html = "".join(draft["pieces"][str(i)] for i in range(1, parts + 1))
        drafts.pop(name, None)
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


async def design_look(ctx: ToolContext, name: str) -> ToolResult:
    """Render a frame at its real size and show the picture to the model, to check it and improve it."""
    project = ctx.session.get("design_project")
    if not project:
        return ToolResult("design_look only works in chats started from the Design page.", is_error=True)
    store = DesignStore(ctx.workspace / "Designs")
    try:
        f = await asyncio.to_thread(store.frame, project, name)
        html = await asyncio.to_thread(store.render, project, f["name"])
    except (ValueError, KeyError) as e:
        return ToolResult(f"No frame to look at: {e.args[0] if e.args else e}", is_error=True)
    w, h = DEVICES[f["device"]]
    try:
        png = await asyncio.to_thread(screenshot_html, html, w, h)
    except Exception as e:
        return ToolResult(f"Couldn't render the frame: {e}", is_error=True)
    looks = store.frame_path(project, f["name"]).parent / ".looks"
    looks.mkdir(exist_ok=True)
    out = looks / f"{re.sub(r'[^A-Za-z0-9_-]+', '-', f['name'])[:60]}-v{f['current']}.png"
    out.write_bytes(png)
    return ToolResult(f"Here is '{f['name']}' (version {f['current']}) as it looks at {w}x{h}, top of the page. "
                      "Check it like a designer: alignment and spacing, text that's cut off or overlapping, "
                      "contrast, empty or crowded areas, anything that looks broken or generic. If something's "
                      "off, send the whole fixed page with design_frame (same name; in parts if it's big). Its "
                      f"current HTML is in {store.frame_path(project, f['name'])} if you need to read it "
                      "(don't edit that file directly). If it's good, say so briefly.",
                      images=[str(out)])


TOOLS = [
    Tool("design_frame", "Put a design on the Design page's canvas: one complete, self-contained HTML document "
         "(inline CSS, no outside files except images you made) shown live at its device size. A new name makes "
         "a new frame; an existing name saves a new version of that frame (the old one is kept for undo).",
         params(["name", "html"], name=s("short frame name, e.g. 'Landing – neon'"),
                html=s("the whole HTML document, starting with <!DOCTYPE html>"),
                device={"type": "string", "enum": list(DEVICES),
                        "description": "desktop 1440 px, tablet 768 px or phone 390 px wide. Leave out when "
                                       "changing a frame to keep its device; new frames default to desktop."},
                part={"type": "integer", "description": "For a big page (over about 8,000 characters): which "
                                                        "piece this is, 1 to parts. Leave out for a small page."},
                parts={"type": "integer", "description": "How many pieces the page is sent in (2-20). The frame "
                                                         "is saved when the last piece arrives."}),
         design_frame),
    Tool("design_look", "See a frame the way the owner sees it: renders it at its device size and shows you "
         "the picture. Use it after saving a frame, then fix what looks off (one or two rounds).",
         params(["name"], name=s("the frame's name")), design_look, read_only=True),
]
