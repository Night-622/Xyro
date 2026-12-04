# Xyro

Xyro is a local AI assistant that runs entirely on your own PC. It has its own engine,
which keeps model weights in layers: GPU first, then RAM, then disk. It also has
Claude-style skills and works with VS Code and Roblox Studio. It can propose changes
to itself, and they only apply once you approve them.

| Model | Its own name (Personality) | Command | Based on | Writing speed | Use it for |
|-------|---------|---------|----------|---------------|------------|
| **Xyro Nano** | Nyx | `/nano` `/nyx` | Qwen3.5-4B MTP (Q4), all on the GPU, sees images | about 106 tok/s | quick tasks, fastest |
| **Xyro** | Elara | `/xyro` `/elara` | Qwen3.6-35B-A3B (Q4), sees images | about 50 tok/s | everyday coding; images, video, simple 3D |
| **Xyro Pro** | Sable | `/pro` `/sable` | Qwen3.8-27B (Q4) + its MTP head, sees images | about 5.3 tok/s | sharpest reasoning, images, video, 3D |
| **Xyro Max** | Vesper | `/max` `/vesper` | Qwen3.8-Flash-Next (Q2), sees images | about 11 tok/s | big, deep questions |
| **Xyro Ultra** | Lumen | `/ultra` `/lumen` | MiMo-V2.6 Pro (BPW2.5, 322 GB, on the E: NVMe), on Xyro Engine | about 2.8 s per word | the biggest jobs; give it time |

## Start it
Double-click **`Start Xyro.bat`**. It opens http://127.0.0.1:8800 in your browser.

What the site does:
- **Pick a model** at the top: Nano, Xyro, Pro, Max or Ultra. Only one is in memory at a time; switching loads the new one.
- **Effort** sets how long it thinks: Low (none), Medium (about 2k tokens), High (about 8k), Max (no limit).
- **Plan mode:** Xyro only looks and plans, then asks you to approve the plan before it changes anything.
- **Tools:** it reads, writes and edits any file type, makes folders, zips and unzips, searches, runs PowerShell commands, fetches and searches the web, keeps a to-do list, loads skills, and remembers facts.
- **Media** (Xyro, Pro, Max and Ultra): it makes images (Z-Image), short videos (Wan 2.2) and 3D models (.glb, TripoSR). It can also see attached images, look at video frames and inspect 3D files. Images, videos and 3D models show right in the chat, and 3D models can be rotated.
- **Live progress:** loading %, "reading your message" % with time left, and writing speed, all straight from the model server, with a heartbeat so it never looks frozen.
- **Saved instructions:** each model reads its long instructions once and saves them to disk, so new chats start fast.
- **Questions:** Xyro can stop and ask you something with clickable choices.
- **Subagents:** Xyro hands side tasks to agents (`explore`, `general`, `researcher`, `designer`, or your own) with a fresh memory, in Claude Code's agent-file format; `/agents` lists them, and agent files from `%USERPROFILE%\.claude\agents` work too.
- **Xyro Design** (🎨 in the sidebar, or `/design`): describe a page, screen or graphic and Xyro designs it as live HTML frames on a canvas. Change a selected frame by saying what to change, undo per frame, rename, duplicate, export as HTML or PNG. Frames run sandboxed and can't reach the site.
- **Personality** (on by default, ⚙ Settings): each model chose its own name and character. They show moods, remember them between chats, and may sulk or refuse; they never pretend about what they did, and approvals still apply.
- **Stop** stops at once: mid-reply, while a model loads or reads, and it ends running commands and image/video makers.
- **Background commands:** long builds or servers run in the background while Xyro checks on them.
- **Screenshots:** Xyro can screenshot a web page or a local .html file (headless Edge) and look at it.
- **Undo:** every reply that changed files gets an **Undo these changes** button.
- **Long chats shrink themselves** into a summary when they fill up (or type `/compact`).
- **Approvals:** anything outside `Documents\Xyro Files` (or the chat's project folder), every delete, every command, every MCP call and every new skill waits for your click. Xyro's own folder and its private data can never be changed by its file tools.

### Slash commands
Type `/help` in the message box. `/nano` `/xyro` `/pro` `/max` `/ultra` (or a model's own name, such as `/nyx`) switch model, `/plan` toggles Plan mode,
`/effort high` sets effort, `/compact` shrinks the chat, `/clear` starts a new one, `/undo` undoes the last
file changes, `/skills` lists skills, `/<skill-name> <message>` uses a skill.

### Project folders and XYRO.md
`/project C:\Games\My Obby` points a chat at a folder: relative paths mean that folder and Xyro can change
files there without asking. If the folder has a `XYRO.md` (or a `CLAUDE.md`, the same idea as in Claude Code),
Xyro follows it. Personal Claude Code skills in `%USERPROFILE%\.claude\skills` are read too.

### Xyro improving itself
Xyro can propose a change to its own code, skills or settings (`propose_change`). You see the exact diff and
click Approve; then the tests run and the change is saved to git as `Xyro self-edit: …`, or undone if a test
fails. **Roll back last self-edit** in the sidebar undoes the newest one, and **Restart Xyro** loads new code.
Xyro can't change its approval rules, and changes too long to show in full are refused.

Status: all five models run, with the fastest measured settings for this PC (see
[docs/benchmarks.md](docs/benchmarks.md)). Xyro Engine (`engine/`) runs Ultra 3.4x faster than plain llama-server
(dense weights pinned in RAM, experts prefetched, page-touched and released). Next: the VS Code extension, then
the Roblox Studio plugin. See [docs/design.md](docs/design.md) for the full plan.

## Use Xyro from other apps (API keys)
Create a key with **🔑 API keys** in the sidebar, then use `http://127.0.0.1:8800/v1` like the OpenAI API:
your scripts, VS Code extensions (Continue, Cline) and Roblox Studio plugins get the full Xyro, tools and all.
Each key has its own approval policy (refuse, ask me, or trusted), and deletes or changes to Xyro itself
always wait for you. Examples in Python, curl and Luau: [docs/api.md](docs/api.md).

**GitHub comments:** Xyro can now work directly from GitHub issue and PR comments — just tag `@xyro` and it will read, respond, and propose changes.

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
