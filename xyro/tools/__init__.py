from .base import Tool, ToolContext, ToolResult
from . import files, media, system

ALL_TOOLS: dict[str, Tool] = {t.name: t for t in files.TOOLS + system.TOOLS + media.TOOLS}


# Helpers work alone on one task: they can't start helpers, ask the user, plan, or change Xyro itself.
HELPER_BANNED = {"agent", "save_agent", "ask_user", "submit_plan", "propose_change"}


def tools_for(model_media: bool, plan_mode: bool, helper: bool = False) -> list[Tool]:
    """Media tools only for Xyro / Max / Ultra; planning mode only gets look-but-don't-touch tools."""
    out = []
    for t in ALL_TOOLS.values():
        if helper and t.name in HELPER_BANNED:
            continue
        if t.media and not model_media:
            continue
        if plan_mode and not t.read_only:
            continue
        if not plan_mode and t.name == "submit_plan":
            continue
        out.append(t)
    if not plan_mode:  # MCP tools may change things, so they're left out of planning mode
        from ..mcp import HUB
        out += HUB.tools()
    return out


__all__ = ["ALL_TOOLS", "Tool", "ToolContext", "ToolResult", "tools_for"]
