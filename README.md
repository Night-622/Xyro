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

Status: **Phase 0, setup.** See [docs/design.md](docs/design.md) for the full plan.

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
