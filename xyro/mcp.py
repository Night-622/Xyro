"""MCP servers, configured the same way as Claude: config/mcp.json -> {"mcpServers": {name: {command, args, env}}}.

A small stdio client: JSON-RPC 2.0, one message per line. Xyro only needs initialize, tools/list
and tools/call. Every call asks the user first (kind "mcp"), like commands.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

from .tools.base import Tool, ToolContext, ToolResult

PROTOCOL = "2025-06-18"


class MCPError(RuntimeError):
    pass


class MCPServer:
    def __init__(self, name: str, command: str, args: list[str] | tuple = (), env: dict | None = None,
                 timeout: float = 120):
        self.name, self.command, self.args, self.env, self.timeout = name, command, list(args), env or {}, timeout
        self.proc: asyncio.subprocess.Process | None = None
        self._id = 0
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        exe = shutil.which(self.command) or self.command      # finds npx.cmd, uvx.exe ...
        env = {**os.environ, **{k: str(v) for k, v in self.env.items()}}
        self.proc = await asyncio.create_subprocess_exec(
            exe, *self.args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, env=env, limit=16 * 1024 * 1024)
        await self._request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                           "clientInfo": {"name": "xyro", "version": "0.2"}})
        await self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    async def _send(self, msg: dict) -> None:
        self.proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
        await self.proc.stdin.drain()

    async def _request(self, method: str, params: dict) -> dict:
        async with self._lock:
            self._id += 1
            rid = self._id
            await self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
            deadline = time.monotonic() + self.timeout
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise MCPError(f"{self.name}: no answer to {method} in {self.timeout:.0f} s")
                line = await asyncio.wait_for(self.proc.stdout.readline(), timeout=left)
                if not line:
                    raise MCPError(f"{self.name} closed")
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue                                    # stray log output
                if msg.get("id") != rid:
                    continue                                    # notifications, server requests
                if "error" in msg:
                    raise MCPError(f"{self.name}: {msg['error'].get('message', msg['error'])}")
                return msg.get("result", {})

    async def list_tools(self) -> list[dict]:
        return (await self._request("tools/list", {})).get("tools", [])

    async def call(self, tool: str, arguments: dict, image_dir: Path | None = None) -> ToolResult:
        res = await self._request("tools/call", {"name": tool, "arguments": arguments})
        texts, images = [], []
        for part in res.get("content", []):
            if part.get("type") == "text":
                texts.append(part.get("text", ""))
            elif part.get("type") == "image" and image_dir is not None:
                image_dir.mkdir(parents=True, exist_ok=True)
                ext = (part.get("mimeType", "image/png").split("/")[-1] or "png").replace("jpeg", "jpg")
                p = image_dir / f"{self.name}-{uuid.uuid4().hex[:8]}.{ext}"
                p.write_bytes(base64.b64decode(part.get("data", "")))
                images.append(str(p))
            elif part.get("type") == "resource":
                texts.append(json.dumps(part.get("resource", {}))[:5000])
        text = "\n".join(texts) or ("(image)" if images else "(no output)")
        return ToolResult(text, files=images, images=images, is_error=bool(res.get("isError")))

    async def stop(self) -> None:
        if self.proc is None:
            return
        if self.proc.stdin and not self.proc.stdin.is_closing():
            self.proc.stdin.close()
        if self.proc.returncode is None:
            self.proc.kill()
        await self.proc.wait()
        self.proc._transport.close()  # release the pipes now, not when garbage-collected
        self.proc = None


def _safe(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "_", name)


class MCPHub:
    """All configured MCP servers, and their tools as Xyro tools named mcp__<server>__<tool>."""

    def __init__(self):
        self.servers: list[MCPServer] = []
        self._tools: list[Tool] = []

    async def load(self, path: Path, log: Path) -> None:
        if not path.is_file():
            return
        log.parent.mkdir(parents=True, exist_ok=True)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            self._log(log, f"can't read {path}: {e}")
            return
        config = raw.get("mcpServers", {}) if isinstance(raw, dict) else None
        if not isinstance(config, dict):
            self._log(log, f'{path}: expected {{"mcpServers": {{"name": {{"command": ..., "args": [...]}}}}}}')
            return
        for name, spec in config.items():
            if not isinstance(spec, dict):
                self._log(log, f"{name}: expected an object with command and args")
                continue
            if spec.get("type") in ("http", "sse", "streamable-http") or "url" in spec:
                self._log(log, f"{name}: only stdio servers (command + args) are supported for now")
                continue
            command, args, env = spec.get("command"), spec.get("args", []), spec.get("env") or {}
            if not isinstance(command, str) or not command or not isinstance(args, list) \
                    or not isinstance(env, dict):
                self._log(log, f"{name}: command must be text, args a list and env an object")
                continue
            srv = MCPServer(name, command, [str(a) for a in args], env)
            try:
                await asyncio.wait_for(srv.start(), timeout=60)
                tools = await asyncio.wait_for(srv.list_tools(), timeout=60)
            except (OSError, MCPError, TimeoutError, ValueError) as e:
                self._log(log, f"{name}: didn't start ({type(e).__name__}: {e})")
                await srv.stop()
                continue
            self.servers.append(srv)
            self._tools += [self._wrap(srv, t) for t in tools]
            self._log(log, f"{name}: {len(tools)} tools")

    @staticmethod
    def _log(log: Path, line: str) -> None:
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")

    @staticmethod
    def _wrap(srv: MCPServer, t: dict) -> Tool:
        tool_name = t["name"]

        async def handler(ctx: ToolContext, **arguments) -> ToolResult:
            detail = f"{srv.name} → {tool_name}\n{json.dumps(arguments, indent=1, ensure_ascii=False)[:3000]}"
            if not await ctx.approve(f"Use the {srv.name} MCP server", detail, "mcp"):
                return ToolResult("The user declined this MCP call.", is_error=True)
            try:
                return await srv.call(tool_name, arguments, image_dir=ctx.workspace / ".xyro" / "mcp-images")
            except (MCPError, TimeoutError, OSError) as e:
                return ToolResult(f"MCP call failed: {e}", is_error=True)

        schema = t.get("inputSchema") or {"type": "object", "properties": {}}
        return Tool(f"mcp__{_safe(srv.name)}__{_safe(tool_name)}",
                    f"[MCP: {srv.name}] {t.get('description', '')}".strip()[:1000], schema, handler)

    def tools(self) -> list[Tool]:
        return list(self._tools)

    async def stop(self) -> None:
        for srv in self.servers:
            await srv.stop()
        self.servers, self._tools = [], []


HUB = MCPHub()
