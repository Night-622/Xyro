#include "xyro_stream.h"

#include "gguf.h"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <regex>

#ifdef _WIN32
#include <windows.h>
#endif

namespace {
constexpr uint64_t PAGE = 4096;
constexpr uint64_t MAX_IO_PAGES = 256;        // 1 MB per read: many reads in flight keep the NVMe busy

uint64_t now_us() {
    return (uint64_t) std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
}  // namespace

xyro_page_span xyro_expert_pages(uint64_t off, uint64_t nb2, int e) {
    const uint64_t start = off % PAGE + (uint64_t) e * nb2;     // byte position inside the window
    const uint64_t end = start + nb2;
    return {start / PAGE, (end + PAGE - 1) / PAGE - start / PAGE};
}

uint64_t xyro_window_page_file_offset(uint64_t off, uint64_t page) {
    return off / PAGE * PAGE + page * PAGE;
}

uint64_t xyro_window_data_offset(uint64_t off) {
    return off % PAGE;
}

bool xyro_stream_available() {
#ifdef _WIN32
    static int state = -1;
    if (state >= 0) {
        return state == 1;
    }
    state = 0;
    HANDLE token = nullptr;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY, &token)) {
        return false;
    }
    TOKEN_PRIVILEGES tp = {};
    tp.PrivilegeCount = 1;
    tp.Privileges[0].Attributes = SE_PRIVILEGE_ENABLED;
    if (LookupPrivilegeValueW(nullptr, L"SeLockMemoryPrivilege", &tp.Privileges[0].Luid) &&
        AdjustTokenPrivileges(token, FALSE, &tp, 0, nullptr, nullptr) && GetLastError() == ERROR_SUCCESS) {
        state = 1;
    }
    CloseHandle(token);
    return state == 1;
#else
    return false;
#endif
}

xyro_streamer::~xyro_streamer() {
    close();
}

int xyro_streamer::open_file(const std::string & path) {
#ifdef _WIN32
    HANDLE h = CreateFileA(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr,
                           OPEN_EXISTING, FILE_FLAG_NO_BUFFERING | FILE_FLAG_OVERLAPPED, nullptr);
    if (h == INVALID_HANDLE_VALUE) {
        return -1;
    }
    files_.push_back({h, path});
    return (int) files_.size() - 1;
#else
    (void) path;
    return -1;
#endif
}

void xyro_streamer::add_tensor(const std::string & name, int file, uint64_t offset) {
    tensor_t & t = tensors_[name];
    t.file = file;
    t.offset = offset;
}

int xyro_streamer::index_model(const std::string & first) {
    std::vector<std::string> paths;
    std::smatch m;
    static const std::regex split(R"((.*)-(\d{5})-of-(\d{5})\.gguf$)");
    if (std::regex_match(first, m, split)) {
        const int n = std::stoi(m[3].str());
        for (int i = 1; i <= n; i++) {
            char buf[32];
            std::snprintf(buf, sizeof buf, "-%05d-of-%05d.gguf", i, n);
            paths.push_back(m[1].str() + buf);
        }
    } else {
        paths.push_back(first);
    }
    int count = 0;
    for (const std::string & p : paths) {
        gguf_init_params gp = {true, nullptr};
        gguf_context * g = gguf_init_from_file(p.c_str(), gp);
        if (!g) {
            continue;
        }
        int file = -1;
        const size_t data = gguf_get_data_offset(g);
        for (int64_t i = 0; i < gguf_get_n_tensors(g); i++) {
            const char * name = gguf_get_tensor_name(g, i);
            if (!std::strstr(name, "_exps")) {
                continue;
            }
            if (file < 0 && (file = open_file(p)) < 0) {
                break;
            }
            add_tensor(name, file, data + gguf_get_tensor_offset(g, i));
            count++;
        }
        gguf_free(g);
    }
    return count;
}

bool xyro_streamer::start(size_t pool_bytes) {
#ifdef _WIN32
    std::lock_guard<std::mutex> lock(mtx_);
    if (started_ || !xyro_stream_available()) {
        return started_;
    }
    ULONG_PTR n = pool_bytes / PAGE;
    std::vector<ULONG_PTR> pfns(n);
    if (n == 0 || !AllocateUserPhysicalPages(GetCurrentProcess(), &n, pfns.data()) || n == 0) {
        return false;
    }
    pfns_.assign(pfns.begin(), pfns.begin() + n);
    free_.clear();
    for (int64_t i = (int64_t) n - 1; i >= 0; i--) free_.push_back(i);
    mapped_.assign(n, 0);
    started_ = true;
    return true;
#else
    (void) pool_bytes;
    return false;
#endif
}

void xyro_streamer::unmap_pages(window_t & win, const std::vector<uint64_t> & pages_in) {
    if (pages_in.empty()) {
        return;
    }
    std::vector<uint64_t> pages(pages_in);
    std::sort(pages.begin(), pages.end());
#ifdef _WIN32
    size_t i = 0;
    while (i < pages.size()) {
        size_t j = i + 1;
        while (j < pages.size() && pages[j] == pages[j - 1] + 1) j++;
        MapUserPhysicalPages(win.base + pages[i] * PAGE, (ULONG_PTR) (j - i), nullptr);
        i = j;
    }
#endif
    for (uint64_t p : pages) {
        if (win.mapped[p] >= 0) {
            mapped_[win.mapped[p]] = 0;
            win.mapped[p] = -1;
        }
    }
    std::vector<uint64_t> keep;
    keep.reserve(win.mapped_list.size());
    for (uint64_t p : win.mapped_list) {
        if (win.mapped[p] >= 0) keep.push_back(p);
    }
    win.mapped_list.swap(keep);
}

void xyro_streamer::unmap_all(window_t & win) {
    const std::vector<uint64_t> all(win.mapped_list);
    unmap_pages(win, all);
    win.owner = nullptr;
}

xyro_streamer::window_t * xyro_streamer::window_for(int slot, int parity, uint64_t pages_needed) {
#ifdef _WIN32
    const size_t idx = (size_t) slot * 2 + parity;
    if (windows_.size() <= idx) {
        windows_.resize(idx + 1);
    }
    window_t & win = windows_[idx];
    if (win.pages < pages_needed) {
        if (win.base) {
            unmap_all(win);
            VirtualFree(win.base, 0, MEM_RELEASE);
        }
        win.base = (char *) VirtualAlloc(nullptr, pages_needed * PAGE, MEM_RESERVE | MEM_PHYSICAL, PAGE_READWRITE);
        win.pages = win.base ? pages_needed : 0;
        win.mapped.assign(win.pages, -1);
        win.mapped_list.clear();
        win.owner = nullptr;
    }
    return win.base ? &win : nullptr;
#else
    (void) slot;
    (void) parity;
    (void) pages_needed;
    return nullptr;
#endif
}

int64_t xyro_streamer::take_page(const std::set<int64_t> & /*pinned*/) {
    if (!free_.empty()) {
        const int64_t pg = free_.back();
        free_.pop_back();
        return pg;
    }
    for (auto it = lru_.rbegin(); it != lru_.rend(); ++it) {     // least recently used first
        auto c = cache_.find(*it);
        const int64_t pg = c->second.first;
        if (mapped_[pg]) {                                       // in use in some window
            continue;
        }
        lru_.erase(std::next(it).base());
        cache_.erase(c);
        return pg;
    }
    return -1;
}

void xyro_streamer::restore(const std::vector<ggml_tensor *> & weights) {
    for (ggml_tensor * w : weights) {
        auto it = tensors_.find(w->name);
        if (it != tensors_.end() && it->second.original) {
            w->data = it->second.original;
        }
    }
}

bool xyro_streamer::prepare(const std::vector<ggml_tensor *> & weights, const std::set<int> & experts,
                            std::vector<tensor_t *> & ts, uint64_t & pages_wanted) {
    ts.clear();
    pages_wanted = 0;
    for (ggml_tensor * w : weights) {
        auto it = tensors_.find(w->name);
        if (it == tensors_.end() || it->second.file < 0 || it->second.checked < 0) {
            return false;
        }
        tensor_t & t = it->second;
        if (!t.original && w->data) {
            t.original = w->data;            // first time: the memory-mapped pointer
        }
        for (int e : experts) {
            if (e < 0 || e >= w->ne[2]) continue;
            pages_wanted += xyro_expert_pages(t.offset, w->nb[2], e).count;
        }
        ts.push_back(&t);
    }
    return !ts.empty() && pages_wanted <= pfns_.size() / 2;   // half the pool: room for two layers
}

bool xyro_streamer::map_experts(int parity, const std::vector<ggml_tensor *> & weights,
                                const std::vector<tensor_t *> & ts, const std::set<int> & experts,
                                std::vector<read_t> & reads, bool ahead) {
#ifdef _WIN32
    for (size_t k = 0; k < weights.size(); k++) {
        ggml_tensor * w = weights[k];
        tensor_t & t = *ts[k];
        const uint64_t nb2 = w->nb[2];
        const uint64_t need = (t.offset % PAGE + (uint64_t) w->ne[2] * nb2 + PAGE - 1) / PAGE;
        window_t * win = window_for((int) k, parity, need);
        if (!win) {
            return false;
        }
        if (win->owner != &t) {
            unmap_all(*win);
            win->owner = &t;
        }
        std::set<uint64_t> wanted;
        for (int e : experts) {
            if (e < 0 || e >= w->ne[2]) continue;
            const xyro_page_span sp = xyro_expert_pages(t.offset, nb2, e);
            for (uint64_t p = sp.first; p < sp.first + sp.count; p++) wanted.insert(p);
        }
        std::vector<uint64_t> stale;
        for (uint64_t p : win->mapped_list) {
            if (!wanted.count(p)) stale.push_back(p);
        }
        unmap_pages(*win, stale);

        std::vector<ULONG_PTR> run;
        uint64_t run_start = 0, read_start = UINT64_MAX, prev = UINT64_MAX;
        auto flush_map = [&]() {
            if (!run.empty()) {
                MapUserPhysicalPages(win->base + run_start * PAGE, (ULONG_PTR) run.size(), run.data());
                run.clear();
            }
        };
        auto flush_read = [&](uint64_t upto) {
            if (read_start != UINT64_MAX) {
                for (uint64_t p = read_start; p < upto; p += MAX_IO_PAGES) {
                    const uint64_t n = std::min(MAX_IO_PAGES, upto - p);
                    reads.push_back({t.file, xyro_window_page_file_offset(t.offset, p), win->base + p * PAGE, n * PAGE});
                }
                read_start = UINT64_MAX;
            }
        };
        for (uint64_t p : wanted) {          // ascending
            if (prev != UINT64_MAX && p != prev + 1) {
                flush_map();
                flush_read(prev + 1);
            }
            prev = p;
            if (win->mapped[p] >= 0) {       // already here (this layer, or read ahead for it)
                flush_map();
                flush_read(p);
                if (!ahead) {
                    stats_.pages_hit++;
                    if (ahead_pages_[parity].count((uint64_t) win->mapped[p])) stats_.pages_ahead_used++;
                }
                continue;
            }
            const key_t key = {(const void *) &t, p};
            auto c = cache_.find(key);
            int64_t pg;
            bool fresh = false;
            if (c != cache_.end()) {
                pg = c->second.first;
                lru_.erase(c->second.second);
                lru_.push_front(key);
                c->second.second = lru_.begin();
                if (!ahead) stats_.pages_hit++;
            } else {
                pg = take_page({});
                if (pg < 0) {
                    flush_map();
                    return false;
                }
                lru_.push_front(key);
                cache_[key] = {pg, lru_.begin()};
                fresh = true;
                if (ahead) {
                    stats_.pages_ahead++;
                    ahead_pages_[parity].insert((uint64_t) pg);
                } else {
                    stats_.pages_read++;
                }
            }
            mapped_[pg] = 1;
            if (run.empty()) run_start = p;
            run.push_back((ULONG_PTR) pfns_[pg]);
            win->mapped[p] = pg;
            win->mapped_list.push_back(p);
            if (fresh) {
                if (read_start == UINT64_MAX) read_start = p;
            } else {
                flush_read(p);
            }
        }
        flush_map();
        if (prev != UINT64_MAX) flush_read(prev + 1);
    }
    return true;
#else
    (void) parity;
    (void) weights;
    (void) ts;
    (void) experts;
    (void) reads;
    (void) ahead;
    return false;
#endif
}

bool xyro_streamer::issue(const std::vector<read_t> & reads, std::vector<pending_t> & into) {
    bool ok = true;
#ifdef _WIN32
    for (const read_t & r : reads) {
        pending_t pd;
        pd.file = r.file;
        pd.event = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        pd.ov.reset(new unsigned char[sizeof(OVERLAPPED)]());
        OVERLAPPED * ov = (OVERLAPPED *) pd.ov.get();
        ov->Offset = (DWORD) (r.file_off & 0xFFFFFFFFull);
        ov->OffsetHigh = (DWORD) (r.file_off >> 32);
        ov->hEvent = (HANDLE) pd.event;
        if (!ReadFile((HANDLE) files_[r.file].handle, r.dst, (DWORD) r.bytes, nullptr, ov)) {
            const DWORD err = GetLastError();
            if (err != ERROR_IO_PENDING) {   // finished (or failed) at once: nothing will signal the event
                SetEvent((HANDLE) pd.event);
                if (err != ERROR_HANDLE_EOF) ok = false;
            }
        }
        into.push_back(std::move(pd));
    }
#else
    (void) reads;
    (void) into;
#endif
    return ok;
}

bool xyro_streamer::wait(std::vector<pending_t> & pending) {
    bool ok = true;
#ifdef _WIN32
    for (pending_t & pd : pending) {
        DWORD got = 0;
        if (!GetOverlappedResult((HANDLE) files_[pd.file].handle, (OVERLAPPED *) pd.ov.get(), &got, TRUE) &&
            GetLastError() != ERROR_HANDLE_EOF) {
            ok = false;
        }
        stats_.bytes_read += got;
        CloseHandle((HANDLE) pd.event);
    }
#endif
    pending.clear();
    return ok;
}

void xyro_streamer::reset_cache() {
    wait(pending_[0]);                       // never free pages a read is still writing into
    wait(pending_[1]);
    for (window_t & win : windows_) {
        if (win.base) unmap_all(win);
    }
    cache_.clear();
    lru_.clear();
    free_.clear();
    for (int64_t i = (int64_t) pfns_.size() - 1; i >= 0; i--) free_.push_back(i);
    std::fill(mapped_.begin(), mapped_.end(), (uint8_t) 0);
    ahead_pages_[0].clear();
    ahead_pages_[1].clear();
}

bool xyro_streamer::load_layer(int layer, const std::vector<ggml_tensor *> & weights, const std::set<int> & experts) {
#ifdef _WIN32
    const uint64_t t0 = now_us();
    std::lock_guard<std::mutex> lock(mtx_);
    if (!started_ || weights.empty()) {
        return false;
    }
    std::vector<tensor_t *> ts;
    uint64_t pages_wanted = 0;
    if (!prepare(weights, experts, ts, pages_wanted)) {
        stats_.refused++;
        restore(weights);
        return false;
    }
    const int parity = layer & 1;
    uint64_t tw = now_us();
    bool ok = wait(pending_[parity]);        // reads started ahead for this layer
    stats_.wait_us += now_us() - tw;

    std::vector<read_t> reads;
    ok = ok && map_experts(parity, weights, ts, experts, reads, false);
    if (ok && !reads.empty()) {
        std::vector<pending_t> mine;
        ok = issue(reads, mine);
        tw = now_us();
        ok = wait(mine) && ok;
        stats_.wait_us += now_us() - tw;
    }
    ahead_pages_[parity].clear();
    if (!ok) {                               // never leave half-read pages in the cache
        reset_cache();
        stats_.refused++;
        restore(weights);
        return false;
    }
    for (size_t k = 0; k < weights.size(); k++) {
        ggml_tensor * w = weights[k];
        tensor_t & t = *ts[k];
        char * data = windows_[k * 2 + parity].base + xyro_window_data_offset(t.offset);
        if (t.checked == 0) {                // first use: the window must show the same bytes as the map
            const int e = *experts.begin();
            const size_t n = std::min<size_t>(w->nb[2], 1 << 16);
            if (std::memcmp(data + (size_t) e * w->nb[2], (const char *) t.original + (size_t) e * w->nb[2], n) != 0) {
                std::fprintf(stderr, "xyro stream: %s doesn't match the model file's layout; it stays memory-mapped\n", w->name);
                t.checked = -1;
                restore(weights);
                stats_.refused++;
                return false;
            }
            t.checked = 1;
        }
    }
    for (size_t k = 0; k < weights.size(); k++) {
        weights[k]->data = windows_[k * 2 + parity].base + xyro_window_data_offset(ts[k]->offset);
    }
    seq_++;
    last_parity_ = parity;
    stats_.layers++;
    stats_.load_us += now_us() - t0;
    return true;
#else
    (void) layer;
    (void) weights;
    (void) experts;
    return false;
#endif
}

void xyro_streamer::prefetch_layer(int layer, const std::vector<ggml_tensor *> & weights, const std::set<int> & experts,
                                   uint64_t seq) {
    std::lock_guard<std::mutex> lock(mtx_);
    const int parity = layer & 1;
    // only for the very next layer to load, and never into the windows the current layer is using
    if (!started_ || seq != seq_ || parity == last_parity_) {
        return;
    }
    std::vector<tensor_t *> ts;
    uint64_t pages_wanted = 0;
    if (!prepare(weights, experts, ts, pages_wanted)) {
        return;
    }
    for (tensor_t * t : ts) {
        if (t->checked != 1) return;         // read ahead only for tensors already checked once
    }
    wait(pending_[parity]);
    std::vector<read_t> reads;
    if (map_experts(parity, weights, ts, experts, reads, true) && !reads.empty()) {
        issue(reads, pending_[parity]);      // load_layer waits for these
    }
}

xyro_stream_stats xyro_streamer::stats() {
    std::lock_guard<std::mutex> lock(mtx_);
    return stats_;
}

void xyro_streamer::close() {
    std::lock_guard<std::mutex> lock(mtx_);
#ifdef _WIN32
    wait(pending_[0]);
    wait(pending_[1]);
    for (window_t & win : windows_) {
        if (win.base) {
            unmap_all(win);
            VirtualFree(win.base, 0, MEM_RELEASE);
        }
    }
    windows_.clear();
    if (!pfns_.empty()) {
        std::vector<ULONG_PTR> p(pfns_.begin(), pfns_.end());
        ULONG_PTR n = p.size();
        FreeUserPhysicalPages(GetCurrentProcess(), &n, p.data());
    }
    for (file_t & f : files_) {
        if (f.handle) CloseHandle((HANDLE) f.handle);
    }
#endif
    pfns_.clear();
    free_.clear();
    mapped_.clear();
    cache_.clear();
    lru_.clear();
    files_.clear();
    started_ = false;
}
