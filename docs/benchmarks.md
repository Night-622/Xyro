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

## Xyro Engine: expert prefetch, page touching and release (2026-12-04)

Ultra needs about 9 GB of experts from the E: NVMe per word. Measured while it writes (before these
changes): E: delivered 2.1 GB/s and was **idle 59% of the time**, free memory was **0.2 GB**, and the CPU
took **about 520,000 page faults a second**, spending more time in the Windows kernel (38%) than on the
math (31%). The disk itself can do 5.2 GB/s with plain reads of expert-sized chunks.

`xyro-server` now hooks llama.cpp's scheduler eval callback (`engine/xyro/xyro_prefetch.cpp`): when a
layer's router has picked its experts it prefetches them in large reads, 16 helper threads touch their
pages so the 16 math threads don't each fault per 4 KB, and the previous layer's experts go back to
Windows' standby cache (free memory now stays at about 4 GB). Answers are identical with it on and off.

| Ultra, 60 words, one-line prompt | Seconds per word |
|---|---|
| plain llama-server | 11.7 |
| Xyro Engine, pinned dense weights (before tonight) | 3.86 |
| + prefetch | 3.77 |
| + release used experts | 3.75 |
| + 4 / 8 / 16 touch threads | 3.83 / 3.53 / **3.43** |
| 16 touch threads, release off | 3.58 |

Tried and rejected:
- **Fewer experts per word** (`--override-kv mimo2.expert_used_count=int:N`): 4 experts is 3.7x faster
  but writes gibberish; 6 is 1.4x faster but misreads the question. Ultra keeps 8.
- **Flash attention off:** same output, 40x slower.
- **Max on Xyro Engine's prefetch:** 10.2 tok/s vs 10.8 on llama-server; Max stays on llama-server.

What would go further: the page faults themselves. Reading experts straight into locked memory (no
memory map) needs Windows' "Lock pages in memory" right for this account (an admin setting, then sign
out and in).

## Xyro Pro: Qwen3.8's own MTP head (2026-12-04)

| Setting | Writing |
|---|---|
| Before | 4.4 tok/s |
| **MTP head** (`MTP/mtp-Qwen3.8-27B-Q4_0.gguf`, 1.4 GB, loaded with `-md`) | **5.3 tok/s** (51% of guesses kept) |

Pro is dense and half on the CPU, so checking a guessed word costs almost nothing extra: unlike Xyro
(experts in RAM), MTP pays off here.

## Xyro Ultra: answer quality (2026-12-04)

Ultra's current file (plain Q2_K, 419 GB) is damaged by its compression, with or without Xyro Engine
(temperature-0 answers are identical on plain llama-server):
- chat, "Write about 150 words about Roblox." -> "The concept of a is a is a is a is cornerstone of modern
  life, yet digital-age convenience..." (it never mentions Roblox)
- plain text, "The capital of France is" -> " Paris. The city is located in the, the north-C"
- plain text, "Roblox is an online platform where" -> " you can buy and sell Bitcoin and Ethereum."

Plain Q2_K squeezes every tensor equally, including attention and the expert router. Candidates that
keep the sensitive parts at higher precision (importance-matrix guided) and are also smaller, so faster:
AesSedai/MiMo-V2.6-Pro-MOPD-GGUF **BPW2.5 (320 GB)** or BPW2.0 (256 GB). Switching needs the owner's OK:
E: has 85 GB free, so the current E: copy would be replaced (the D: copy stays).

## Xyro Ultra: new file, BPW2.5 (2026-12-04)

Replaced the plain Q2_K (419 GB, damaged answers; still on D:) with AesSedai's importance-guided
MiMo-V2.6-Pro-MOPD **BPW2.5** (322 GB: dense weights Q6_K, 16 GiB pinned; experts about 2.4 bits).

| One-line prompt, 60 words | Old Q2_K | **BPW2.5** |
|---|---|---|
| Writing | 3.43 s per word | **2.82 s per word** |
| "Write about 150 words about Roblox." | "The concept of a is a is a is a is cornerstone..." | "Roblox is a massive online platform and game creation system that allows users to design, share, and play games created by other users. Launched in 2006, ..." |

## Xyro Engine: expert streaming through locked pages (2026-12-04)

With the "Lock pages in memory" right granted, `xyro-server` keeps a 6 GB pool of locked physical pages
(AWE) and maps each layer's chosen experts into a window that mirrors the model file, reading missing
pages with unbuffered parallel reads (`engine/xyro/xyro_stream.cpp`). No page faults, and pages stay as a
cache. Answers are identical with it on and off.

| | Memory map + prefetch | Streaming |
|---|---|---|
| Xyro (35B) fully on the CPU | 3.61 tok/s | **4.47 tok/s** (74% of pages from the cache) |
| Ultra BPW2.5 | 2.84 s per word | 2.82 s per word (22% from the cache, ~5.4 GB read per word) |

For Ultra the reading still waits for each layer's router, so disk and math take turns (about 1.9 GB/s
effective of the drive's 5.2). Next: guess the next layer's experts early and read them while the
current layer computes.

## Bigger memory (context) for every model (2026-12-04)

The KV cache ("memory notes") is stored at 8 bits (`kv_type = "q8_0"`): half the size of f16, so a
bigger context fits, and measured no slower (Nyx at 32k: 93.6 tok/s f16, 95.0 q8; at 128k q8 is faster
than f16, 35.8 vs 25.2). These models keep full attention on only 1 layer in 4, so the notes are small.
Very large contexts (128k+) crowd the GPU and slow writing; the old hard 8k cap on streamed models
(from the hard-drive days) is gone. Writing speed, one-line prompt, warm runs:

| Model | Before | Now | Writing |
|---|---|---|---|
| Nyx (Nano) | 32k | **64k** | 79 tok/s (95 at 32k; 36 at 128k) |
| Elara (Xyro) | 32k | **64k** | 32 tok/s, same as 32k (19–23 at 128k) |
| Sable (Pro) | 16k | **64k** | 4.7 tok/s (5.3 at 16k) |
| Vesper (Max) | 8k | **32k** | 9.8 tok/s, same as 8k (7.2 at 64k, first run) |
| Lumen (Ultra) | 8k | **32k** | 3.1 s/word (2.8 at 8k) |

Note: the first run after switching models is slower while the model's files come into memory
(Elara 21 tok/s cold vs 32 warm at the same settings).
