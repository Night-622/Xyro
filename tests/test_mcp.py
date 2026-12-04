"""MCP servers in Claude's mcpServers format."""
import asyncio
import json
import sys
from pathlib import Path

from xyro.config import Config
from xyro.mcp import MCPHub, MCPServer
from xyro.tools.base import ToolContext

FAKE = str(Path(__file__).parent / "fixtures" / "fake_mcp.py")


def test_fake_server_lists_and_calls():
    async def go():
        srv = MCPServer("fake", sys.executable, [FAKE])
        await srv.start()
        try:
            tools = await srv.list_tools()
            r = await srv.call("echo", {"text": "hi"})
        finally:
            await srv.stop()
        return tools, r

    tools, r = asyncio.run(go())
    assert [t["name"] for t in tools] == ["echo"]
    assert r.text == "echo: hi" and not r.is_error


def write_cfg(tmp_path, servers):
    p = tmp_path / "mcp.json"
    p.write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
    return p


def test_bad_server_is_skipped(tmp_path):
    async def go():
        hub = MCPHub()
        await hub.load(write_cfg(tmp_path, {"broken": {"command": "does-not-exist-xyro"},
                                            "fake": {"command": sys.executable, "args": [FAKE]}}),
                       log=tmp_path / "mcp.log")
        names = [t.name for t in hub.tools()]
        await hub.stop()
        return names

    assert asyncio.run(go()) == ["mcp__fake__echo"]
    assert "broken" in (tmp_path / "mcp.log").read_text(encoding="utf-8")


def test_mcp_tool_asks_first(tmp_path):
    asked = []

    async def approve(title, detail, kind, path=None):
        asked.append(kind)
        return False

    async def emit(ev):
        pass

    async def go():
        hub = MCPHub()
        await hub.load(write_cfg(tmp_path, {"fake": {"command": sys.executable, "args": [FAKE]}}),
                       log=tmp_path / "mcp.log")
        ws = tmp_path / "ws"
        ws.mkdir()
        ctx = ToolContext(cfg=Config(workspace=ws), session={}, approve=approve, emit=emit)
        r = await hub.tools()[0].handler(ctx, text="hi")
        await hub.stop()
        return r

    r = asyncio.run(go())
    assert r.is_error and asked == ["mcp"]


def test_missing_config_means_no_tools(tmp_path):
    async def go():
        hub = MCPHub()
        await hub.load(tmp_path / "nope.json", log=tmp_path / "mcp.log")
        return hub.tools()

    assert asyncio.run(go()) == []


# --- review fix I7: a bad mcp.json must never stop the site --------------------------------
def test_malformed_config_is_logged_not_raised(tmp_path):
    async def go(text):
        p = tmp_path / "mcp.json"
        p.write_text(text, encoding="utf-8")
        hub = MCPHub()
        await hub.load(p, log=tmp_path / "mcp.log")
        return hub.tools()

    for bad in ('{"mcpServers": {"bad": "npx foo"}}', '["not", "an", "object"]', '{"mcpServers": ["x"]}',
                '{"mcpServers": {"s": {"command": 42}}}', "not json at all"):
        assert asyncio.run(go(bad)) == [], bad
    assert (tmp_path / "mcp.log").exists()


def test_http_servers_are_explained(tmp_path):
    async def go():
        hub = MCPHub()
        await hub.load(write_cfg(tmp_path, {"web": {"type": "http", "url": "https://example.com/mcp"}}),
                       log=tmp_path / "mcp.log")
        return hub.tools()

    assert asyncio.run(go()) == []
    assert "only stdio" in (tmp_path / "mcp.log").read_text(encoding="utf-8")


def test_real_config_file_loads():
    from xyro.config import ROOT

    async def go():
        hub = MCPHub()
        await hub.load(ROOT / "config" / "mcp.json", log=Path(__file__).parent / "_mcp_test.log")
        names = [t.name for t in hub.tools()]
        await hub.stop()
        return names

    try:
        assert isinstance(asyncio.run(go()), list)   # a self-edit that breaks mcp.json fails the tests
    finally:
        (Path(__file__).parent / "_mcp_test.log").unlink(missing_ok=True)
