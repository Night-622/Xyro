# Xyro

Xyro is a local AI assistant that runs entirely on your own PC. It has its own engine,
which keeps model weights in layers: GPU first, then RAM, then disk. It also has
Claude-style skills and works with VS Code and Roblox Studio. It can propose changes
to itself, and they only apply once you approve them.

| Model | Command | Based on | Use it for |
|-------|---------|----------|------------|
| **Xyro Mini** | `/mini` | Qwen3.6-35B-A3B (Q4) | fast everyday coding |
| **Xyro** | `/xyro` | Qwen3.8-27B (Q4) | harder reasoning |
| **Xyro Max** | `/max` | Qwen3.8-Flash-Next (Q2) | big, slow, deep questions |
| **Xyro Ultra** | `/ultra` | MiMo-V2.6 Pro (Q2_K, 419 GB, on HDD) | huge overnight jobs, about 1–2 min per word |

## Start it
Double-click **`Start Xyro.bat`**. It opens http://127.0.0.1:8800 in your browser.

What the site does:
- **Pick a model** at the top: Mini, Xyro, Max or Ultra. Only one is in memory at a time; switching loads the new one.
- **Effort** sets how long it thinks: Low (none), Medium (about 2k tokens), High (about 8k), Max (no limit).
- **Plan mode:** Xyro only looks and plans, then asks you to approve the plan before it changes anything.
- **Tools:** it reads, writes and edits any file type, makes folders, zips and unzips, searches, runs PowerShell commands, fetches and searches the web, keeps a to-do list, loads skills, and remembers facts.
- **Media** (Xyro, Max and Ultra): it makes images (Z-Image), short videos (Wan 2.2) and 3D models (.glb, TripoSR). It can also see attached images, look at video frames and inspect 3D files. Images, videos and 3D models show right in the chat, and 3D models can be rotated.
- **Approvals:** anything outside `Documents\Xyro Files`, every delete, every command and every new skill waits for your click.

Status: all four models are downloaded and appear in the site. Mini, Xyro and Max are tested end to end; see the benchmarks for Ultra. The colibri-style tier engine, the VS Code extension, the Roblox Studio plugin and approved self-edits are the next phases. See [docs/design.md](docs/design.md) for the full plan and [docs/benchmarks.md](docs/benchmarks.md) for speeds.

## MCP servers (same format as Claude)
Add servers to `config/mcp.json` exactly as you would for Claude Code or Claude Desktop, then restart Xyro:

```json
{
  "mcpServers": {
    "filesystem": { "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "C:/Users/you/Projects"] }
  }
}
```

Their tools show up as `mcp__<server>__<tool>`, and Xyro asks before every call. Startup problems are logged
in `Documents\Xyro Files\.xyro\mcp.log`.

## Layout
- `engine/`: Xyro Engine (C++). It decides where each part of the model lives (GPU, RAM or disk), switches models, and serves an OpenAI-style API on `127.0.0.1:8800`.
- `xyro/`: Python assistant: the agent loop, tools, skills, memory, and the approval queue for changes.
- `skills/`: one folder per skill, each with a `SKILL.md`.
- `integrations/vscode`, `integrations/roblox`: the VS Code extension and the Roblox Studio plugin.
- `config/xyro.toml`: hardware limits and model paths.

## Credits
Xyro Engine links [llama.cpp / ggml](https://github.com/ggml-org/llama.cpp) (MIT) for the model math.
Its layered GPU/RAM/disk design is inspired by [colibri](https://github.com/JustVugg/colibri).
The models are by the Qwen team (Alibaba), and the GGUF versions are by Unsloth.
