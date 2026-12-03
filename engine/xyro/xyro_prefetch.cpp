#include "xyro_prefetch.h"
#include "xyro_stream.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <mutex>
#include <thread>
#include <algorithm>
#include <cmath>
#include <condition_variable>
#include <memory>
#include <vector>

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

std::set<int> xyro_guess_experts(const ggml_tensor * w, const float * h, const ggml_tensor * bias, bool sigmoid, int k) {
    std::set<int> out;
    if (!w || !w->data || !h || k <= 0) {
        return out;
    }
    const int64_t n_embd = w->ne[0], n_exp = w->ne[1];
    const auto * traits = ggml_get_type_traits(w->type);
    if (w->type != GGML_TYPE_F32 && (!traits || !traits->to_float)) {
        return out;
    }
    const float * b = (bias && bias->type == GGML_TYPE_F32 && bias->data && bias->ne[0] == n_exp) ? (const float *) bias->data : nullptr;
    std::vector<float> row((size_t) n_embd);
    std::vector<std::pair<float, int>> score((size_t) n_exp);
    for (int64_t e = 0; e < n_exp; e++) {
        const char * src = (const char *) w->data + e * w->nb[1];
        const float * r = (const float *) src;
        if (w->type != GGML_TYPE_F32) {
            traits->to_float(src, row.data(), n_embd);
            r = row.data();
        }
        double d = 0;
        for (int64_t i = 0; i < n_embd; i++) d += (double) r[i] * h[i];
        float sc = (float) d;
        if (sigmoid) sc = 1.0f / (1.0f + std::exp(-sc));
        if (b) sc += b[e];
        score[(size_t) e] = {sc, (int) e};
    }
    const int kk = (int) std::min<int64_t>(k, n_exp);
    std::partial_sort(score.begin(), score.begin() + kk, score.end(),
                      [](const auto & x, const auto & y) { return x.first > y.first; });
    for (int i = 0; i < kk; i++) out.insert(score[(size_t) i].second);
    return out;
}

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
// --- read-ahead: guess the next MoE layer's experts from this layer's router input ------------------
struct router_t {
    const ggml_tensor * w = nullptr;      // blk.N.ffn_gate_inp.weight  [n_embd, n_expert]
    const ggml_tensor * bias = nullptr;   // blk.N.exp_probs_b.bias     [n_expert] (selection bias)
    bool sigmoid = false;
};
std::map<int, router_t> routers;          // learned per layer (under mtx)
std::map<int, std::set<int>> guessed;     // layer -> the guess made for it
uint64_t guess_right = 0, guess_total = 0;

struct job_t {
    int layer;
    std::vector<float> h;
    router_t r;
    std::vector<ggml_tensor *> weights;
    uint64_t seq;
    int k;
};
std::mutex job_mtx;
std::condition_variable job_cv;
std::unique_ptr<job_t> job;               // the newest guess to make (an older one waiting is dropped)

// Walk back from the router's choice to the router itself: its weight, its input, sigmoid and bias.
router_t find_router(const ggml_tensor * topk, const ggml_tensor ** h) {
    router_t r;
    std::vector<const ggml_tensor *> todo{topk};
    std::set<const ggml_tensor *> seen;
    for (int steps = 0; !todo.empty() && steps < 64; steps++) {
        const ggml_tensor * n = todo.back();
        todo.pop_back();
        if (!n || !seen.insert(n).second) continue;
        if (n->op == GGML_OP_MUL_MAT && n->src[0] && std::strstr(n->src[0]->name, "ffn_gate_inp")) {
            r.w = n->src[0];
            *h = n->src[1];
            continue;                     // don't walk into the layer before
        }
        if (n->op == GGML_OP_UNARY && ggml_get_unary_op(n) == GGML_UNARY_OP_SIGMOID) r.sigmoid = true;
        if (n->op == GGML_OP_ADD) {
            for (int i = 0; i < 2; i++)
                if (n->src[i] && std::strstr(n->src[i]->name, "exp_probs_b")) r.bias = n->src[i];
        }
        for (int i = 0; i < GGML_MAX_SRC; i++)
            if (n->src[i]) todo.push_back(n->src[i]);
    }
    return r;
}

void guess_worker() {
    for (;;) {
        std::unique_ptr<job_t> j;
        {
            std::unique_lock<std::mutex> lock(job_mtx);
            job_cv.wait(lock, [] { return (bool) job; });
            j = std::move(job);
        }
        const std::set<int> g = xyro_guess_experts(j->r.w, j->h.data(), j->r.bias, j->r.sigmoid, j->k);
        {
            std::lock_guard<std::mutex> lock(mtx);
            guessed[j->layer] = g;
        }
        streamer().prefetch_layer(j->layer, j->weights, g, j->seq);
    }
}

bool ahead_on() {
    static const bool on = [] {
        // Off by default: on Ultra the guesses were 61% right, so wrong guesses doubled the reading
        // (4.97 s/word vs 2.84). XYRO_AHEAD=1 turns it on to experiment.
        const char * v = std::getenv("XYRO_AHEAD");
        return v && std::strcmp(v, "1") == 0;
    }();
    return on;
}

void guess_next_layer(const ggml_tensor * topk, int layer) {
    if (!ahead_on()) return;
    static std::once_flag started;
    std::call_once(started, [] { std::thread(guess_worker).detach(); });
    const ggml_tensor * h = nullptr;
    const router_t here = find_router(topk, &h);
    std::unique_ptr<job_t> j(new job_t());
    {
        std::lock_guard<std::mutex> lock(mtx);
        if (here.w) routers[layer] = here;
        auto g = guessed.find(layer);                 // how good was the guess for this layer?
        if (g != guessed.end()) {
            for (int e : xyro_selected_experts(topk)) {
                guess_total++;
                guess_right += g->second.count(e);
            }
            guessed.erase(g);
        }
        auto next = routers.upper_bound(layer);       // the next MoE layer (learned on an earlier word)
        if (next == routers.end() || !h || h->type != GGML_TYPE_F32 || h->ne[1] != 1 || !h->data ||
            !h->buffer || !ggml_backend_buffer_is_host(h->buffer)) {
            return;
        }
        auto ws = weights_by_layer.find(next->first);
        if (ws == weights_by_layer.end()) return;
        j->layer = next->first;
        j->r = next->second;
        for (const ggml_tensor * w : ws->second) j->weights.push_back(const_cast<ggml_tensor *>(w));
    }
    const char * extra = std::getenv("XYRO_AHEAD_EXTRA");
    j->k = (int) topk->ne[0] + (extra ? std::atoi(extra) : 0);
    j->h.assign((const float *) h->data, (const float *) h->data + h->ne[0]);
    j->seq = streamer().seq();
    {
        std::lock_guard<std::mutex> lock(job_mtx);
        job = std::move(j);
    }
    job_cv.notify_one();
}

void log_stream_stats() {
    const xyro_stream_stats st = streamer().stats();
    if (st.layers == 1 || st.layers % 2000 == 0) {
        double right;
        {
            std::lock_guard<std::mutex> lock(mtx);
            right = 100.0 * guess_right / (double) (guess_total + 1);
        }
        std::fprintf(stderr, "xyro read-ahead: guesses %.0f%% right, %.0f%% of pages read ahead were used; "
                     "%.1f s waiting for the drive of %.1f s loading\n", right,
                     100.0 * st.pages_ahead_used / (double) (st.pages_ahead + 1), st.wait_us / 1e6, st.load_us / 1e6);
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
                guess_next_layer(t, layer);  // read the next layer's likely experts while this one computes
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
