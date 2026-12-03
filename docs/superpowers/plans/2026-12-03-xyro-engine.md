# Xyro Engine — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `xyro-server.exe`: llama-server plus Xyro's own memory tiers (pinned dense weights, streamed experts with a cache), making Ultra and Max faster on this PC.

**Architecture:** `engine/CMakeLists.txt` builds the pinned llama.cpp (unchanged) as a subdirectory, plus `engine/xyro/`: a static library `xyro-tiers` (device, memory types, expert cache), `xyro-server` (`main` registers the device then calls llama.cpp's `llama_server(argc, argv)`), and `xyro-tests` (C++ unit tests run by CTest). The Python site starts `xyro-server` for models with `engine = "xyro"`.

**Tech Stack:** C++17, MSVC 14.50 (VS 2026 generator), CUDA 13.5, ggml backend API (`ggml-backend-impl.h`), Win32 (VirtualAlloc, VirtualLock, AddVectoredExceptionHandler, unbuffered ReadFile); Python for integration.

**Spec:** `docs/superpowers/specs/2026-12-03-xyro-engine-design.md`

## Global Constraints

- Never edit files under `engine/third_party/`; build options match `engine/build/baseline` (CUDA on, sm_86).
- C++ code and comments in plain ASCII, short comments only where the code isn't self-explanatory.
- Output correctness: at temperature 0 with a fixed seed, `xyro-server` must produce the same tokens as `llama-server` for the same model and prompt (Mini at least).
- Every speed claim comes from `scripts/bench_models.py` runs recorded in `docs/benchmarks.md`.
- If `xyro-server.exe` is missing, the site keeps using `llama-server` (no breakage).

## Review Focus

1. A fault on an address inside the reserved range but outside any known slice must not be swallowed: it crashes as before (no silent wrong data).
2. Two threads touching the same uncommitted slice at once load it once; neither sees half-read data.
3. Eviction never removes a slice that a running matmul may still read (only between graph evaluations, or slices not touched this evaluation).
4. VirtualLock failure (quota) falls back to unlocked memory with one warning, never a crash.
5. Reading past the end of a shard file, or a short read, is an error the user sees, not zeros.

---

### Task 1: Engine build and xyro-server passthrough

**Files:** Create `engine/CMakeLists.txt`, `engine/xyro/CMakeLists.txt`, `engine/xyro/xyro_main.cpp`, `engine/xyro/tests/test_main.cpp`; `scripts/build_engine.ps1`.

- [ ] `xyro-server.exe --version` and `--help` work; `xyro-tests.exe` runs (one trivial test). Build into `engine/build/xyro`.
- [ ] Parity: Mini via `xyro-server` with the site's normal arguments answers a temperature-0 prompt with exactly the same tokens as `llama-server` (script `scripts/engine_parity.py`).
- [ ] Commit.

### Task 2: Expert slice table and cache policy (pure C++)

**Files:** `engine/xyro/xyro_cache.h/.cpp`; tests in `engine/xyro/tests/test_cache.cpp`.

**Interfaces:** `struct Slice { int file; uint64_t offset; size_t size; void * addr; }`; `class CachePolicy { CachePolicy(size_t budget); void touched(slice_id); std::vector<slice_id> to_evict(size_t needed); void loaded(slice_id, size_t); void evicted(slice_id); }` (frequency-weighted LRU; never evicts slices pinned for the current evaluation).

- [ ] Tests first: budget respected; hot slices outlive cold ones; pinned-for-eval slices never evicted; stats save/load round trip. FAIL → implement → PASS. Commit.

### Task 3: On-demand region (fault handler + direct I/O)

**Files:** `engine/xyro/xyro_region.h/.cpp`; tests `engine/xyro/tests/test_region.cpp`.

**Interfaces:** `class StreamRegion { StreamRegion(size_t bytes); void add_slice(Slice); void * base(); size_t resident_bytes(); void evict(slice_id); }`; one process-wide vectored handler routes faults to the region owning the address.

- [ ] Tests first (temp file with a known byte pattern): touching any byte loads the whole slice with the right content; concurrent touches from 8 threads load once (Review Focus 2); eviction decommits and a later touch reloads; an address outside all slices is not handled (Focus 1, checked in a child process); short read is reported (Focus 5). FAIL → implement → PASS. Commit.

### Task 4: Xyro device, XYRO_PINNED and XYRO_STREAM memory types

**Files:** `engine/xyro/xyro_tiers.h/.cpp`; `xyro_main.cpp` (register before `llama_server`).

- [ ] Device registered as an accelerator that supports no ops (never chosen automatically); `-ot "attn=XYRO_PINNED"` and `-ot "exps=XYRO_STREAM"` accepted. PINNED: VirtualAlloc + VirtualLock with raised working set, fallback with a warning (Focus 4). STREAM: `set_tensor` records the slice table from the loader's mapping pointer without reading it.
- [ ] Parity on Mini with each memory type, and both together (Global Constraint). Commit.

### Task 5: Ultra with pinned dense weights

- [ ] Ultra via `xyro-server` with dense on GPU as `--fit` chooses and the rest of the dense weights in `XYRO_PINNED`, experts in the normal file cache. Measure load, prompt, writing (90 s window as before). Record in `docs/benchmarks.md`. Commit.

### Task 6: Streamed experts with cache, prefetch and stats

- [ ] Experts in `XYRO_STREAM` with a budget from free RAM; prefetch of the previous word's experts for the next layer; stats saved on exit and pre-loaded at start. Parity on Mini; then measure Max and Ultra against Task 5 and the current settings. Keep whichever is faster per model. Commit.

### Task 7: Planner and site integration

**Files:** `xyro/config.py` (`ModelSpec.engine`), `xyro/models.py` (start `xyro-server` with the planned `-ot` rules and cache budget when `engine = "xyro"` and the exe exists), `config/xyro.toml`, `docs/benchmarks.md`, `README.md`; tests in `tests/test_models.py`.

- [ ] Tests first: args for an `engine = "xyro"` model use `xyro-server.exe` and the expected `-ot`/budget flags; a missing exe falls back to `llama-server`. FAIL → implement → PASS. Live: two-message chats on each changed model through the site. Commit.
