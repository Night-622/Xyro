# Xyro Engine: our own memory tiering on top of ggml — design

## Why
The owner asked for Xyro's own engine (design phases 2–3) next, first in his order, to make the big
models faster. He handed over the how.

What limits the big models today, measured on this PC (32 GB RAM, RTX 3060 Ti 8 GB, E: NVMe 5.4 GB/s):

- **Ultra (MiMo-V2.6 Pro, 419 GB) writes at about 11 s per word.** Its dense weights (attention,
  21 GiB) are used for every word. They sit in the same Windows file cache as the 369 GiB of experts,
  so Windows keeps evicting them (0.1 GB RAM free while running) and reads them back from E: at about
  2.3 GB/s: roughly 9 of every 11 seconds.
- **Max (80 GB) writes at about 11 words/s** and reads prompts at 48 tok/s. It also streams experts
  through the file cache, which knows nothing about which experts matter.

llama.cpp can't fix this with options: its file cache is all-or-nothing (`mlock` would try to lock
419 GB), and its lazy-loading mode covers only per-layer token embeddings, not experts.

## Goals
- **Ultra: from about 11 s to about 2–4 s per word** on today's 32 GB, by keeping its dense weights
  locked in RAM and streaming only the experts each word needs.
- **Max: faster prompt reading and writing** through an expert cache that keeps the most-used
  experts resident (target: beat 48 tok/s reading and 10.8 tok/s writing; measured, not promised).
- **No slowdown for Mini or Xyro**, which keep today's settings unless the engine measures faster.
- Usage statistics saved per model, so a restart starts with the right experts warm (as colibri does).

## Non-goals
- Our own maths kernels or HTTP server: ggml does the maths and llama-server the API, unchanged.
- Hot experts in spare VRAM (the CUDA expert kernels need every chosen expert on one device): later.
- Multi-GPU (decided: no second GPU).

## Anti-goals
- Patching llama.cpp's files: the submodule stays pinned and untouched, so it can be updated.
- An engine that can corrupt answers: a wrong or missing expert must be impossible, not unlikely.
- Breaking the site: Xyro keeps working with plain llama-server if the engine is missing.

## Approaches considered
1. **Tune llama.cpp only** (load modes, `--repack`, `-ot`). Measured and read the code: no setting
   separates dense from expert caching. Not enough.
2. **Xyro device + memory types on ggml (chosen).** A small C++ module registers a "Xyro" device whose
   memory types can be chosen with `-ot`, exactly like `CPU`:
   - `XYRO_PINNED`: private RAM, locked with VirtualLock, filled once at load. For dense weights that
     don't fit on the GPU.
   - for experts, Xyro pins and prefetches inside the normal file mapping (see "Rejected during the
     build" below for why it does not load them itself).
   llama.cpp already supports this: overrides to a non-CPU memory type are used as given, the loader
   hands non-default buffers a pointer into the file mapping without reading it, and devices typed as
   accelerators are never used for GPU offload.
3. **A whole new inference engine.** Months of work to re-create what ggml already does well.

## Design
- **`engine/xyro/`** (our code, CMake, links the pinned llama.cpp build):
  - `xyro_tiers.cpp/.h`: the device and the two memory types.
  - `xyro_cache.cpp/.h`: expert slice table (tensor, expert → file, offset, size), residency,
    LRU+frequency eviction, direct-I/O reader threads, prefetch queue, stats file.
  - `xyro_main.cpp`: `xyro-server.exe` = llama-server's own sources built with `main` renamed, plus our
    registration and flags (`--xyro-pinned-gb`, `--xyro-cache-gb`, `--xyro-stats PATH`) read before
    handing the rest of the command line to llama-server.
- **Experts stay in the operating system's file mapping** (changed during the build, see below). Windows
  fills each page atomically on first touch, so a thread can never see a half-loaded expert. Xyro's
  control on top: **pin** the most-used experts in RAM (VirtualLock on their mapped pages, within a
  budget from free RAM), **prefetch** the experts the previous word used in the next layer
  (PrefetchVirtualMemory), and save usage stats so a restart pins the right ones at once.
- **Rejected during the build: loading experts ourselves on first touch.** A fault handler that
  commits memory and then fills it leaves a window in which another compute thread can read zeros
  without faulting (the unit test with eight threads caught it). Windows offers no way to publish a
  filled private page atomically, and the alternatives (pagefile sections, placeholders) need 64 KB
  alignment that expert tensors don't have or can't release memory. Wrong expert data is an
  anti-goal, so this approach was dropped.
- **The planner** (`xyro/models.py`): for models with `engine = "xyro"`, start `xyro-server` with
  `-ot` rules from measured sizes: dense to GPU (as `--fit` decides) or `XYRO_PINNED`, experts to
  `XYRO_STREAM`, the cache budget from free RAM.
- **Phases**, each measured before the next:
  1. Spike: the device registers, `-ot attn=XYRO_PINNED` runs Mini correctly.
  2. Pinned dense: Ultra with dense in `XYRO_PINNED` and experts left in the file cache. This alone
     should remove most of the 9 s per word.
  3. Expert pinning and prefetch with stats, on Mini, then Max and Ultra.
  4. Planner and site integration, benchmarks, docs.

## Risks
- Faults inside driver code (CUDA copies) must be handled reliably: tested with large prompts.
- Windows limits how much a process can lock; the engine raises its working-set size first and falls
  back to unlocked memory with a warning.
- With 32 GB, Ultra's 21 GiB pinned plus a cache leaves little for Windows; the budget is computed
  from free RAM at start, not fixed.

## Left to the builder
Thread counts for the reader pool, prefetch depth, stats file format.
