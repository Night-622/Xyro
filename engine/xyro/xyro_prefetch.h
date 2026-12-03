#pragma once
// Expert prefetch: as soon as a MoE layer's router has picked its experts, ask Windows to read all of
// them at once (PrefetchVirtualMemory: large, parallel reads), instead of the matrix code faulting them
// in a few KB at a time. For models whose experts live on disk (Xyro Ultra) this is most of the time
// spent per word.
//
// It runs as llama.cpp's scheduler eval callback: the callback asks to see each "ffn_moe_topk-<layer>"
// tensor (the router's choice), and learns each layer's expert weight tensors from the MUL_MAT_ID nodes
// it is shown along the way (the first word only learns; every word after that prefetches).
//
// Once a layer is done, its experts are taken out of the process's working set (they stay in Windows'
// standby cache, instantly reusable). Without this, with 32 GB of RAM and 21 GB pinned, Windows runs out
// of free memory and has to trim working sets before every read, leaving the disk idle most of the time.
#include "ggml-backend.h"

#include <cstddef>
#include <cstdint>
#include <set>
#include <vector>

struct xyro_range {
    const char * addr;
    size_t size;
};

struct xyro_prefetch_stats {
    uint64_t calls;      // prefetch requests made (one per layer per word)
    uint64_t bytes;      // bytes asked for (pages already in memory cost nothing)
    uint64_t skipped;    // router choices too big to prefetch (long prompts touch nearly every expert)
    uint64_t released;   // bytes handed back to Windows' cache once their layer was done
};

// "blk.12.ffn_gate_exps.weight" -> 12, "ffn_moe_topk-12" -> 12, anything else -> -1
int xyro_layer_of(const char * name);

// The memory of each chosen expert in each weight tensor ([.., .., n_expert]); neighbours merged.
std::vector<xyro_range> xyro_expert_ranges(const std::vector<const ggml_tensor *> & weights, const std::set<int> & experts);

// The expert ids in a router output (I32, in host memory).
std::set<int> xyro_selected_experts(const ggml_tensor * ids);

// Map every page of the ranges into this process now, using `threads` threads.
void xyro_touch_ranges(const std::vector<xyro_range> & ranges, int threads);

// Score every expert like the model's router does (w: [n_embd, n_expert] weight, h: n_embd floats,
// then sigmoid if `sigmoid`, plus the selection bias if given) and return the best k.
std::set<int> xyro_guess_experts(const ggml_tensor * w, const float * h, const ggml_tensor * bias, bool sigmoid, int k);

// The scheduler eval callback (ggml_backend_sched_eval_callback). Never stops the computation.
bool xyro_prefetch_cb(ggml_tensor * t, bool ask, void * user_data);

// Stream experts through locked pages instead of the memory map, when this account may lock pages
// (XYRO_STREAM=0 turns it off, XYRO_STREAM_GB sets the cache size, default 6). Call before the model loads.
bool xyro_stream_setup(const char * model_path);

xyro_prefetch_stats xyro_prefetch_get_stats();
void xyro_prefetch_reset();
