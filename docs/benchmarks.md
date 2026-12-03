# Benchmarks on this PC

These are the baseline numbers Xyro Engine has to match (design phase 1).

- **Hardware:** RTX 3060 Ti 8 GB, i9-12900KF, 32 GB RAM, Samsung 990 PRO (C:), Seagate HDD (D:)
- **Build:** llama.cpp `ee46715` with CUDA 13.5 (sm_86) and MSVC 14.50 (VS 2026)

| Model | Quant | Placement | Prompt (pp512) | Generation (tg128) | Date |
|-------|-------|-----------|----------------|--------------------|------|
| Xyro Mini (Qwen3.6-35B-A3B) | UD-Q4_K_XL, 20.8 GiB | experts in RAM (`-ot exps=CPU`), rest on GPU, flash attention, 8 threads | 124 ± 46 tok/s | **40.6 tok/s** | 2026-12-03 |
| Xyro (Qwen3.8-27B) | UD-Q4_K_XL, 16.4 GiB | `--fit` (partial GPU layers) | not yet measured | not yet measured | |
| Xyro Max (Qwen3.8-Flash-Next) | UD-Q2_K_XL, 80 GB | experts streamed from NVMe | not yet measured | not yet measured | |
| Xyro Ultra (MiMo-V2.6 Pro) | Q2_K, 419 GB | experts streamed from HDD | not yet measured | not yet measured | |

In real chats through the Xyro site, Xyro Mini sustained **37–47 tok/s** across multi-step tool use.

## Creators

| Job | Model | Time | Notes |
|-----|-------|------|-------|
| Image 768×768 | Z-Image-Turbo Q4_K, 8 steps | **12 s** (including load) | about 6.2 GB of weights, all on the GPU |
| Video | Wan2.2 TI2V 5B Q4_K_M | not yet measured | text encoder on the CPU |
| 3D | TripoSR | not yet measured | |

## Notes

- Both the chat model and the creator models need the GPU, so Xyro pauses the chat model while a creator runs.
- Close other GPU apps (for example colibri's `qwen36.exe`) to get the full 8 GB.
