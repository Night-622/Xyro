#include "xyro_prefetch.h"
#include "xyro_stream.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <mutex>
#include <thread>

#ifdef _WIN32
#include <windows.h>
#endif

namespace {

// A router choice touching more experts than this is a long prompt: it reads nearly every expert of the
// layer anyway, and prefetching gigabytes ahead would only push other data out of RAM.
constexpr size_t MAX_EXPERTS = 64;

std::mutex mtx;
std::map<int, std::vector<const ggml_tensor *>> weights_by_layer;   // layer -> its expert weight tensors
xyro_prefetch_stats stats = {0, 0, 0, 0};
std::vector<xyro_range> in_use;           // the experts of the layer being computed right now

bool starts_with(const char * s, const char * prefix) {
    return std::strncmp(s, prefix, std::strlen(prefix)) == 0;
}

void prefetch(const std::vector<xyro_range> & ranges) {
#ifdef _WIN32
    using fn_t = BOOL(WINAPI *)(HANDLE, ULONG_PTR, PWIN32_MEMORY_RANGE_ENTRY, ULONG);
    static fn_t fn = (fn_t) (void *) GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "PrefetchVirtualMemory");
    if (!fn || ranges.empty()) {
        return;
    }
    std::vector<WIN32_MEMORY_RANGE_ENTRY> entries(ranges.size());
    for (size_t i = 0; i < ranges.size(); i++) {
        entries[i].VirtualAddress = (PVOID) ranges[i].addr;
        entries[i].NumberOfBytes = ranges[i].size;
    }
    fn(GetCurrentProcess(), (ULONG_PTR) entries.size(), entries.data(), 0);
#else
    (void) ranges;
#endif
}

// Map every page of the ranges into this process now, with a few threads, so the matrix code's 16
// threads don't each take a page fault per 4 KB (measured: ~520k faults/s, more kernel time than math).
int touch_threads() {
    static int n = [] {
        const char * v = std::getenv("XYRO_TOUCH_THREADS");
        return v ? std::atoi(v) : 16;      // measured on Ultra: 1: 4.5 s/word, 4: 3.8, 8: 3.5, 16: 3.4
    }();
    return n;
}

void touch(const std::vector<xyro_range> & ranges) {
    xyro_touch_ranges(ranges, touch_threads());
}

}  // namespace

void xyro_touch_ranges(const std::vector<xyro_range> & ranges, int n) {
    if (n <= 0 || ranges.empty()) {
        return;
    }
    std::vector<std::pair<const char *, const char *>> pages;   // (begin, end) per range
    size_t total = 0;
    for (const xyro_range & r : ranges) {
        pages.push_back({r.addr, r.addr + r.size});
        total += r.size;
    }
    auto work = [&](size_t lo, size_t hi) {      // byte offsets lo..hi across all ranges
        volatile char sink = 0;
        size_t off = 0;
        for (const auto & pr : pages) {
            const size_t len = (size_t) (pr.second - pr.first);
            if (hi <= off) {
                break;                                   // this thread's share ended before this range
            }
            if (lo < off + len) {
                const size_t a = lo > off ? lo - off : 0, b = hi < off + len ? hi - off : len;
                for (size_t i = a; i < b; i += 4096) sink = sink + pr.first[i];
            }
            off += len;
        }
        (void) sink;
    };
    std::vector<std::thread> pool;
    const size_t step = (total / n + 4095) / 4096 * 4096;
    for (int i = 1; i < n; i++) pool.emplace_back(work, step * i, i + 1 == n ? total : step * (i + 1));
    work(0, step < total ? step : total);
    for (std::thread & t : pool) t.join();
}

namespace {

// Take pages out of this process's working set; they move to Windows' standby list (still cached).
// VirtualUnlock on pages that were never locked does exactly that (it then reports ERROR_NOT_LOCKED).
uint64_t release(const std::vector<xyro_range> & ranges) {
    static const bool on = [] {
        const char * v = std::getenv("XYRO_RELEASE");
        return !(v && std::strcmp(v, "0") == 0);
    }();
    if (!on) {
        return 0;
    }
    uint64_t bytes = 0;
    for (const xyro_range & r : ranges) {
#ifdef _WIN32
        VirtualUnlock((LPVOID) r.addr, r.size);
#endif
        bytes += r.size;
    }
    return bytes;
}

}  // namespace

int xyro_layer_of(const char * name) {
    if (!name) {
        return -1;
    }
    const char * digits = nullptr;
    if (starts_with(name, "blk.")) {
        digits = name + 4;
    } else if (starts_with(name, "ffn_moe_topk-")) {
        digits = name + std::strlen("ffn_moe_topk-");
    } else {
        return -1;
    }
    if (*digits < '0' || *digits > '9') {
        return -1;
    }
    return std::atoi(digits);
}

std::vector<xyro_range> xyro_expert_ranges(const std::vector<const ggml_tensor *> & weights, const std::set<int> & experts) {
    std::vector<xyro_range> out;
    for (const ggml_tensor * w : weights) {
        if (!w || !w->data) {
            continue;
        }
        const size_t stride = w->nb[2];
        int run_start = -1, prev = -2;
        auto flush = [&](int last) {
            if (run_start >= 0) {
                out.push_back({(const char *) w->data + (size_t) run_start * stride, (size_t) (last - run_start + 1) * stride});
            }
        };
        for (int e : experts) {               // std::set: ascending
            if (e < 0 || e >= w->ne[2]) {
                continue;
            }
            if (e != prev + 1) {
                flush(prev);
                run_start = e;
            }
            prev = e;
        }
        flush(prev);
    }
    return out;
}

std::set<int> xyro_selected_experts(const ggml_tensor * ids) {
    std::set<int> out;
    if (!ids || !ids->data || ids->type != GGML_TYPE_I32) {
        return out;
    }
    for (int64_t j = 0; j < ids->ne[1]; j++) {
        for (int64_t i = 0; i < ids->ne[0]; i++) {
            out.insert(*(const int32_t *) ((const char *) ids->data + i * ids->nb[0] + j * ids->nb[1]));
        }
    }
    return out;
}

xyro_streamer & streamer() {
    static xyro_streamer s;
    return s;
}

namespace {
void log_stream_stats() {
    const xyro_stream_stats st = streamer().stats();
    if (st.layers == 1 || st.layers % 2000 == 0) {
        std::fprintf(stderr, "xyro stream: %llu layers, %.1f GB read, %.0f%% of pages from the cache, %llu left on the map\n",
                     (unsigned long long) st.layers, st.bytes_read / 1e9,
                     100.0 * st.pages_hit / (double) (st.pages_hit + st.pages_read + 1), (unsigned long long) st.refused);
    }
}
}  // namespace

bool xyro_stream_setup(const char * model_path) {
    const char * off = std::getenv("XYRO_STREAM");
    if ((off && std::strcmp(off, "0") == 0) || !model_path || !*model_path) {
        return false;
    }
    if (!xyro_stream_available()) {
        std::fprintf(stderr, "xyro: expert streaming off (this account can't lock pages in memory)\n");
        return false;
    }
    const int n = streamer().index_model(model_path);
    if (n == 0) {
        return false;                        // not a MoE model
    }
    const char * gb = std::getenv("XYRO_STREAM_GB");
    const double pool_gb = gb ? std::atof(gb) : 6.0;
    if (!streamer().start((size_t) (pool_gb * 1024 * 1024 * 1024))) {
        std::fprintf(stderr, "xyro: expert streaming off (couldn't lock %.1f GB of memory)\n", pool_gb);
        return false;
    }
    std::fprintf(stderr, "xyro: expert streaming on (%d expert tensors, %.1f GB cache)\n", n, pool_gb);
    return true;
}

bool xyro_prefetch_cb(ggml_tensor * t, bool ask, void * /*user_data*/) {
    if (ask) {
        if (t->op == GGML_OP_MUL_MAT_ID) {     // learn this layer's expert weights (only those in host memory)
            const ggml_tensor * w = t->src[0];
            const int layer = xyro_layer_of(w ? w->name : nullptr);
            if (layer >= 0 && w->buffer && ggml_backend_buffer_is_host(w->buffer)) {
                std::lock_guard<std::mutex> lock(mtx);
                auto & list = weights_by_layer[layer];
                bool known = false;
                for (const ggml_tensor * k : list) known = known || k == w;
                if (!known) list.push_back(w);
            }
        }
        return starts_with(t->name, "ffn_moe_topk-");
    }
    // the router's choice for this layer is computed: fetch those experts now
    if (!t->buffer || !ggml_backend_buffer_is_host(t->buffer)) {
        return true;
    }
    const int layer = xyro_layer_of(t->name);
    std::vector<const ggml_tensor *> weights;
    {
        std::lock_guard<std::mutex> lock(mtx);
        auto it = weights_by_layer.find(layer);
        if (it == weights_by_layer.end()) {
            return true;
        }
        weights = it->second;
    }
    const std::set<int> experts = xyro_selected_experts(t);
    if (streamer().started()) {              // locked pages available: no memory map, no page faults
        if (t->ne[1] != 1) {
            // Several words at once (reading a prompt): llama.cpp may copy whole expert tensors, to the GPU
            // too, so every layer must read the memory map again before anything touches its experts.
            std::vector<ggml_tensor *> all;
            {
                std::lock_guard<std::mutex> lock(mtx);
                for (auto & kv : weights_by_layer)
                    for (const ggml_tensor * w : kv.second) all.push_back(const_cast<ggml_tensor *>(w));
            }
            streamer().restore(all);
        } else {
            std::vector<ggml_tensor *> ws;
            for (const ggml_tensor * w : weights) ws.push_back(const_cast<ggml_tensor *>(w));
            if (experts.size() <= MAX_EXPERTS && streamer().load_layer(layer, ws, experts)) {
                log_stream_stats();
                return true;
            }
            streamer().restore(ws);          // refused: this layer reads the memory map
        }
    }
    std::vector<xyro_range> ranges = xyro_expert_ranges(weights, experts);
    std::vector<xyro_range> done;
    {
        std::lock_guard<std::mutex> lock(mtx);
        done.swap(in_use);                 // the previous layer has finished with its experts
        in_use = ranges;
    }
    const uint64_t released = release(done);
    if (experts.size() > MAX_EXPERTS) {
        std::lock_guard<std::mutex> lock(mtx);
        stats.skipped++;
        stats.released += released;
        return true;
    }
    prefetch(ranges);
    touch(ranges);
    uint64_t bytes = 0;
    for (const xyro_range & r : ranges) bytes += r.size;
    std::lock_guard<std::mutex> lock(mtx);
    stats.calls++;
    stats.bytes += bytes;
    stats.released += released;
    if (stats.calls % 2000 == 0) {
        std::fprintf(stderr, "xyro prefetch: %llu requests, %.1f GB asked for, %.1f GB released, %llu long batches\n",
                     (unsigned long long) stats.calls, stats.bytes / 1e9, stats.released / 1e9,
                     (unsigned long long) stats.skipped);
    }
    return true;
}

xyro_prefetch_stats xyro_prefetch_get_stats() {
    std::lock_guard<std::mutex> lock(mtx);
    return stats;
}

void xyro_prefetch_reset() {
    std::lock_guard<std::mutex> lock(mtx);
    weights_by_layer.clear();
    in_use.clear();
    stats = {0, 0, 0, 0};
}
