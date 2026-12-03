# Xyro — a local AI assistant with its own layered engine

## Context
The owner wants **Xyro**: a local AI that runs on his own PC under its own name. It should have:
- Claude-style **skills**, including a **skill-creator** skill.
- A **layered engine** like colibri: GPU first, then RAM, then disk.
- Close integration with **VS Code** and **Roblox Studio**.
- The ability to **change itself, but only with his approval**.

The GitHub repo (github.com/Night-622/Xyro) and the local folder `C:\Users\Other user\Desktop\Xyro` are both empty. We start from nothing.

**His PC:**
- **CPU:** i9-12900KF (16 cores).
- **GPU:** RTX 3060 Ti with **8 GB** of video memory, compute capability 8.6, driver 610.
- **RAM:** **32 GB**.
- **C: drive:** Samsung 990 PRO NVMe, 1 TB, **35 GB free**. He'll free up about 50 GB.
- **D: drive:** a 2 TB spinning hard drive with 1.5 TB free. Models go here **for now**.
- **Software:** Python 3.14, Node, VS Code, cmake and gcc (winlibs), Ollama. **There is no CUDA toolkit and no MSVC compiler on PATH.**

**Decisions made:**
- **Models.** Xyro runs **three models** and a switcher picks between them:
  1. **Fast:** Qwen3.6-35B-A3B (a mixture of experts with 3 billion active parameters), Q4 GGUF, about 21 GB, roughly 20–45 tokens/s. This is the everyday coding model.
  2. **Smart:** Qwen3.8-27B (dense), Q4 GGUF, about 16 GB, roughly 4 tokens/s. For harder reasoning.
  3. **Big:** Qwen3.8-Flash-Next, a low-bit GGUF (about 60–75 GB), streamed from disk. He chose it as the fallback for MiMo-V2.6 Pro, which is about 1.02 trillion parameters and over 500 GB at 4-bit, so it can't fit or run usefully here. A nearly identical PC measured about 1 token/s for this model from NVMe (colibri issue #1900). From the D: hard drive it will be **much slower**, so it's an "ask, then come back later" mode until it moves to NVMe.
- **Names.** Users see these names, and commands use them:

  | Name | Command | Underlying model | Role |
  |------|---------|------------------|------|
  | **Xyro Mini** | `/mini` | Qwen3.6-35B-A3B | fast, everyday |
  | **Xyro** | `/xyro` | Qwen3.8-27B | main smart model |
  | **Xyro Max** | `/max` | Qwen3.8-Flash-Next | big, slow, deep |
  | **Xyro Ultra** | `/ultra` | MiMo-V2.6 Pro RL, Q2_K (418.8 GB, ggml-org) on the D: HDD | overnight jobs |

  Xyro Ultra was added on 2026-12-03 at the owner's request. It is about 42B active parameters, so it reads about 15 GB from the HDD per token, roughly 1–2 minutes per token. On NVMe it would be about 20–40× faster.
- **Model locations (updated):** Mini, Xyro and Max live on `C:\XyroModels` (NVMe), and Ultra lives on `D:\XyroModels`.

  The engine also serves them under the API ids `xyro-mini`, `xyro` and `xyro-max`.
- **Storage.** The fast and smart models load completely into RAM plus video memory. Keeping them on D: only makes startup slower; generation runs at full speed. Only the big model depends on disk speed.
- **Engine.** We write **our own engine in C++** for this PC: the placement across GPU, RAM and disk, the expert cache and prefetch, the model switcher, and the server. It links **llama.cpp's libllama + ggml** (MIT license) for the model graphs and the CUDA and CPU math routines. We don't write the math routines from scratch.

## Architecture (repo layout)
```
Xyro/
  engine/                 C++ / CMake. Xyro Engine (our code)
    third_party/llama.cpp   git submodule, pinned (libllama + ggml, CUDA on)
    src/hw_probe.*          measures free VRAM/RAM, disk read speed, CPU threads
    src/tier_planner.*      decides, per tensor, where it lives: VRAM / RAM / mmap-disk
    src/expert_cache.*      hot-expert VRAM cache + usage stats + prefetch thread (phase 3)
    src/router.*            loads/unloads fast|smart|big; one model in memory at a time
    src/server.*            OpenAI-style /v1/chat/completions (+streaming, tools) on :8800
  xyro/                   Python harness ("the assistant")
    agent.py                tool-calling loop, picks model by task or /fast /smart /big
    tools/                  files, shell (approval needed), search, skills, memory, self_edit
    skills.py               loads skills/*/SKILL.md, only descriptions in the prompt
    approvals.py            pending-change queue, diff view, apply/reject/rollback (git)
    memory/                 long-term notes as markdown on disk
    cli.py                  `xyro chat`, `xyro approve`, `xyro rollback`, `xyro models`
  skills/
    skill-creator/SKILL.md  interviews the user → drafts SKILL.md → tests → submits for approval
    roblox-luau/SKILL.md    Luau/Roblox API conventions, services, client/server rules
    vscode-coding/SKILL.md  how to edit a workspace safely, run tests
  integrations/
    vscode/                 TypeScript extension: chat panel, "apply diff" with approval
    roblox/                 Luau Studio plugin (Rojo project) talking to localhost:8800
  config/xyro.toml        hardware profile, model paths (D:\XyroModels\...), ports
  docs/                   design doc, benchmarks
```

## Phases (each one ends with something that works)

**0. Setup**
- Run `git init`, add the remote Night-622/Xyro, and add `.gitignore` (models, build output).
- Install the **CUDA Toolkit** for compute capability 8.6, plus the **VS 2022 Build Tools** C++ workload (CUDA on Windows needs MSVC, not gcc).
- Create `D:\XyroModels`.
- Save this design to `docs/design.md`.
- Commands, which I'll run after approval:
  - `winget install Microsoft.VisualStudio.2022.BuildTools --override "--passive --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"`
  - `winget install Nvidia.CUDA`
  - `pip install -U huggingface_hub`
- Later, the owner does these himself: free about 50 GB on C:, then `gh auth login` before the first push.

**1. Baseline measurements**
- Check the exact GGUF repos and files, such as `unsloth/Qwen3.8-27B-GGUF` and `unsloth/Qwen3.8-Flash-Next-GGUF`. Then download them with `hf download <repo> --include "*Q4_K_M*" --local-dir D:\XyroModels\<name>`. That's about 100 GB in total, so it runs in the background.
- Build llama.cpp upstream and run `llama-bench` / `llama-server` on each model, recording tok/s and time to first token in `docs/benchmarks.md`. This is the bar our engine has to match.
- Confirm that llama.cpp supports Qwen3.8-Flash-Next's architecture. If its n-gram embedding isn't supported, that gets its own task.

**2. Xyro Engine v0** (C++, links libllama)
- `hw_probe` measures the machine.
- `tier_planner` builds the placement:
  - attention, shared weights and KV cache go in VRAM;
  - MoE experts go in RAM;
  - whatever doesn't fit is mmap'd from disk.
  - It uses libllama's tensor-buffer overrides and `n_gpu_layers`.
- `router` switches between models.
- `server` provides the OpenAI-style API with tool calls.
- Goal: match the baseline on all three models.

**3. Xyro tier engine v1** (the colibri-style part)
- Record which experts each layer uses, then keep the hottest ones pinned in spare VRAM and the warm ones in RAM.
- A prefetch thread reads the predicted next experts from disk.
- Load expert usage history from the last run (as colibri does).
- Goal: beat the v0 numbers on the fast and big models.

**4. Harness and skills**
- Python agent loop that talks to the engine.
- Skill format: a folder per skill with a `SKILL.md` that starts with YAML frontmatter (`name`, `description`). Only the descriptions go in the system prompt. The model calls `load_skill(name)` to read the full body.
- Write `skill-creator`, `roblox-luau` and `vscode-coding`.
- Persistent memory stored as markdown files.

**5. Self-modification with approval**
- The `self_edit` tool only *proposes* changes: a patch plus a reason, saved to `pending/`.
- `xyro approve` (or the VS Code panel) shows the diff. Approving applies it on a git branch, runs the tests, then commits and merges. Rejecting discards it.
- `xyro rollback` reverts the last change.
- `approvals.py` and the protected-paths list can't be changed by self-edit without a typed confirmation.
- New skills from skill-creator go through the same gate.

**6. VS Code extension**
- Chat panel, sending the open file or selection as context.
- Xyro's edits show as diffs with Accept/Reject buttons.
- Pending self-changes can be approved from the panel.
- The engine's OpenAI-style API also works with other extensions such as Continue and Cline.

**7. Roblox Studio plugin**
- Luau plugin with a dock widget for chat.
- It sends the selected Script or instance tree to Xyro over `HttpService` to localhost:8800.
- Generated code is shown before it's inserted, then applied with ChangeHistoryService so Ctrl+Z works.
- Optionally, sync through Rojo so VS Code and Studio share the same files.

**8. Later / optional**
- Move the big model to NVMe once there's room.
- Fine-tune a LoRA so the fast model has Xyro's personality.
- Swap in Qwen3.8-35B-A3B when it's released.

## Verification
- **Engine:** run `xyro-engine --bench` for each model and compare tok/s and time to first token against `docs/benchmarks.md`. Run `curl` against `/v1/chat/completions` with stream and tool-call requests.
- **Harness:** pytest for the skill loader, the approval queue (apply, reject, rollback on a temporary git repo) and the protected-path rule.
- **End to end:**
  - In VS Code, ask Xyro to fix a bug and accept the diff.
  - In Roblox Studio, ask for a part-spawner script, check it's inserted, and undo it with Ctrl+Z.
  - Ask Xyro to create a new skill with skill-creator, approve it, and check it's listed in a new session.
