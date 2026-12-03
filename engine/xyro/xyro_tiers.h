#pragma once
// Xyro Engine: memory tiers for llama.cpp models.
//
// xyro_register() adds a "XYRO" device to ggml. Its memory type XYRO_PINNED is ordinary CPU memory
// locked in RAM (VirtualLock), so Windows never pushes those weights out to make room for the file
// cache. Choose it per tensor with llama.cpp's own flag, for example  -ot "attn=XYRO_PINNED".
// The device does no maths itself: weights in XYRO_PINNED are computed by the CPU backend (or copied
// to the GPU for large batches) exactly like weights in normal CPU memory.
#include <cstddef>

struct ggml_backend_buffer_type;

const char * xyro_engine_version();

void xyro_register();                                       // safe to call more than once
struct ggml_backend_buffer_type * xyro_pinned_buffer_type();
size_t xyro_pinned_locked_bytes();                          // locked in RAM
size_t xyro_pinned_unlocked_bytes();                        // allocated, but Windows refused to lock
