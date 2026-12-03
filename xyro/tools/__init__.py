from .base import Tool, ToolContext, ToolResult
from . import files, media, system

ALL_TOOLS: dict[str, Tool] = {t.name: t for t in files.TOOLS + system.TOOLS + media.TOOLS}


def tools_for(model_media: bool, plan_mode: bool) -> list[Tool]:
    """Media tools only for Xyro / Max / Ultra; planning mode only gets look-but-don't-touch tools."""
    out = []
    for t in ALL_TOOLS.values():
        if t.media and not model_media:
            continue
        if plan_mode and not t.read_only:
            continue
        if not plan_mode and t.name == "submit_plan":
            continue
        out.append(t)
    return out


__all__ = ["ALL_TOOLS", "Tool", "ToolContext", "ToolResult", "tools_for"]
