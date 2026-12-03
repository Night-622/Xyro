# Benchmarks on this PC

These are the baseline numbers Xyro Engine has to match (design phase 1).

- **Hardware:** RTX 3060 Ti 8 GB, i9-12900KF, 32 GB RAM, Samsung 990 PRO (C:), Seagate HDD (D:)
- **Build:** llama.cpp `ee46715` with CUDA 13.5 (sm_86) and MSVC 14.50 (VS 2026)

| Model | Quant | Placement | Prompt (pp512) | Generation (tg128) | Date |
|-------|-------|-----------|----------------|--------------------|------|
| Xyro Mini (Qwen3.6-35B-A3B) | UD-Q4_K_XL, 20.8 GiB | experts in RAM (`-ot exps=CPU`), rest on GPU, flash attention, 8 threads | 124 ± 46 tok/s | **40.6 tok/s** | 2026-12-03 |
| Xyro (Qwen3.8-27B) + vision | UD-Q4_K_XL, 16.4 GiB | `--fit` (partial GPU layers; colibri was holding about 4 GB of VRAM) | 241 tok/s (3.4k-token prompt) | **3.5–3.7 tok/s** | 2026-12-03 |
| Xyro Max (Qwen3.8-Flash-Next) | UD-Q2_K_XL, 80 GB | experts streamed from NVMe, `-b/-ub 2048` | 22 tok/s (first 3.4k-token prompt, about 2.5 min); follow-ups reuse the cache | **5–10 tok/s** | 2026-12-03 |
| Xyro Ultra (MiMo-V2.6 Pro) | Q2_K, 419 GB | `--fit` (about 1–2 dense layers on the GPU), experts and most dense weights streamed from the E: NVMe, `-ub 4096`, 16 threads | 5.5 tok/s (4.2k-token prompt, 13 min) | **about 0.09 tok/s (11 s per token)** | 2026-12-03 |

In real chats through the Xyro site, Xyro Mini sustained **37–47 tok/s** across multi-step tool use.

## Creators

| Job | Model | Time | Notes |
|-----|-------|------|-------|
| Image 768×768 | Z-Image-Turbo Q4_K, 8 steps | **12 s** (including load) | about 6.2 GB of weights, all on the GPU |
| Video 640×384, 1 s (25 frames) | Wan2.2 TI2V 5B Q4_K_M, 20 steps | **71 s** | text encoder on the CPU. Quality is modest at this size; 832×480 is the default |
| 3D from an image | TripoSR (PyTorch 2.14 cu130, PyMCubes in place of torchmcubes) | **65 s** on the first run (includes helper downloads) | about 11k vertices, vertex colours, .glb |

## Notes

- Both the chat model and the creator models need the GPU, so Xyro pauses the chat model while a creator runs.
- Close other GPU apps (for example colibri's `qwen36.exe`) to get the full 8 GB.

## Xyro Max: what the fixes changed

| | Before | After |
|---|---|---|
| First message: reading the 3.4k-token instructions | 487 s (7 tok/s) | **153 s** (22 tok/s). Prompt batches went from 512 to 2048 tokens |
| Follow-up message in the same chat | the instructions were read again every time (the clock time in them changed every minute) | **7.5 s in total**. Only the new 25 tokens are read |

## Settings sweep (2026-12-03)

Each row loads the model with the site's real arguments, then sends Xyro's real instructions and
tools plus "Write about 150 words about Roblox." with prompt caching off
(`scripts/bench_models.py`). The prompt grew between the two rounds because new tools were added,
so the round 2 prompt column is larger. **Bold** rows are the settings now in `config/xyro.toml`.

| Model | Placement | Batch (-ub) | Threads | Load | Prompt | Writing |
|---|---|---|---|---|---|---|
| Xyro Mini | experts-in-ram | default | 8 | 8 s | 168 tok/s (2691 tokens) | 41.5 tok/s |
| Xyro Mini | experts-in-ram | 2048 | 8 | 5 s | 337 tok/s (2691 tokens) | 45.0 tok/s |
| Xyro Mini | fit | default | 8 | 11 s | 246 tok/s (2691 tokens) | 49.1 tok/s |
| Xyro Mini | fit | 2048 | 8 | 12 s | 354 tok/s (2691 tokens) | 48.7 tok/s |
| Xyro Mini | experts-in-ram | default | 16 | 6 s | 212 tok/s (2691 tokens) | 48.8 tok/s |
| Xyro | --fit (dense) | default | 8 | 15 s | 257 tok/s (3384 tokens) | 3.7 tok/s |
| Xyro | --fit (dense) | 2048 | 8 | 12 s | 376 tok/s (3384 tokens) | 3.7 tok/s |
| Xyro | --fit (dense) | default | 16 | 11 s | 230 tok/s (3384 tokens) | 4.1 tok/s |
| Xyro Max | experts-in-ram | 2048 | 8 | 17 s | 24 tok/s (3387 tokens) | 8.7 tok/s |
| Xyro Max | experts-in-ram | 4096 | 8 | 14 s | 43 tok/s (3387 tokens) | 9.0 tok/s |
| Xyro Max | fit | 2048 | 8 | 21 s | 22 tok/s (3387 tokens) | 6.5 tok/s |
| Xyro Max | experts-in-ram | 2048 | 16 | 17 s | 21 tok/s (3594 tokens) | 11.5 tok/s |
| **Xyro Mini** | fit | 2048 | 16 | 12 s | 410 tok/s (3171 tokens) | 50.2 tok/s |
| Xyro Mini | fit | 2048 | 24 | 9 s | 467 tok/s (3171 tokens) | 44.2 tok/s |
| **Xyro** | --fit (dense) | 2048 | 16 | 14 s | 363 tok/s (3864 tokens) | 3.9 tok/s |
| Xyro | --fit (dense) | 2048 | 24 | 11 s | 391 tok/s (3864 tokens) | 3.8 tok/s |
| **Xyro Max** | experts-in-ram | 4096 | 16 | 14 s | 48 tok/s (4010 tokens) | 10.8 tok/s |
| Xyro Max | experts-in-ram | 4096 | 24 | 14 s | 34 tok/s (4155 tokens) | 11.1 tok/s |

What it showed:
- **16 threads beats 8** for writing on every model. The earlier "8 P-cores only" assumption was wrong on this CPU. 24 threads is slower again.
- **Bigger prompt batches** read prompts much faster on streamed models: each batch passes over every expert once, so Max read at 24 → 48 tok/s with 4096.
- **Mini is faster with `--fit`**, which puts some experts in spare VRAM: 50 vs 41.5 tok/s.
- **Max is slower with `--fit`** (6.5 vs 8.7 tok/s), so it keeps the experts-in-RAM placement.

## Xyro Ultra: hard drive vs NVMe (2026-12-03)

| | D: hard drive (182 MB/s) | E: NVMe (5.4 GB/s sequential) |
|---|---|---|
| Load to ready | 38 min | **1 min 15 s** |
| Reading a 4.2k-token message | over an hour (stopped at 36 min) | **13 min** |
| Writing | about 45–60 s per token (estimated from disk speed) | **about 11 s per token** (measured) |

Why Ultra is still slow: **RAM**. Its dense weights (attention) are 21 GiB and are used for every
token. With 32 GB of RAM, Windows keeps evicting them (0.1 GB free while running) and reads them back
from E: at about 2.3 GB/s, roughly 9 s of each 11 s token. With 96 GB of RAM they would stay in
memory, leaving mainly the about 7 GB of experts per token to read: an estimated 2–4 s per token.

## Xyro Engine: Ultra with pinned dense weights (2026-12-03)

`xyro-server` (llama-server plus Xyro's XYRO_PINNED memory type) with Ultra's dense weights (attention,
norms, router, shared layers, output: about 21 GiB) locked in RAM and the experts left in the file mapping
(`-ngl 0 -ot exps=CPU,blk\.\d+\.=XYRO_PINNED,output\.weight=XYRO_PINNED`, `-ub 4096`, 16 threads):

| | llama-server (before) | **Xyro engine** |
|---|---|---|
| Load | 75 s | 90 s |
| Reading a 4.2k-token prompt | 5.5 tok/s (13 min) | 6.1 tok/s (11.5 min) |
| **Writing** | **11.2 s per word** | **4.1 s per word (2.7x faster)** |

The dense weights no longer leave RAM. What remains is mostly reading about 7 GB of experts per word
from E:, which the next engine step (pinning the most-used experts, prefetching the next ones) targets.

## Xyro Nano (Qwen3.5-4B MTP, all on the GPU) (2026-12-03)

| Setting | Load | Reading (3.7k-token prompt) | Writing |
|---|---|---|---|
| **MTP on** (kept) | 12 s | 2,380 tok/s | **106 tok/s** (MTP guesses accepted 36% of the time) |
| MTP off | 4 s | 3,247 tok/s | 97 tok/s |

MTP writes 9% faster and reads 27% slower; writing is what you feel, and saved instructions make most
prompt reading unnecessary, so MTP stays on. Nano writes about twice as fast as Xyro (50 tok/s).

## Xyro (Qwen3.6-35B-A3B): MTP version tested (2026-12-03)

| File | MTP | Writing |
|---|---|---|
| Original (kept) | off | **49.6 tok/s** (423 tok/s reading, warm) |
| MTP version | on | 45.0 tok/s (46% of guesses accepted) |
| MTP version | off | 49.1 tok/s |

MTP makes Xyro slower: its experts live in RAM, so checking the extra guessed tokens costs more than it
saves. Xyro keeps the original file; the 23 GB MTP download was removed. (A first run right after other
models read prompts at only 97 tok/s: that was a cold file cache, gone on the next run.)
