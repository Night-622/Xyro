#include "xyro_stream.h"

#include "gguf.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <regex>

#ifdef _WIN32
#include <windows.h>
#endif

namespace {
constexpr uint64_t PAGE = 4096;
constexpr uint64_t MAX_IO_PAGES = 256;        // 1 MB per read: many reads in flight keep the NVMe busy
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
    owner_of_.assign(n, {nullptr, 0});
    started_ = true;
    return true;
#else
    (void) pool_bytes;
    return false;
#endif
}

void xyro_streamer::unmap_window(window_t & win) {
#ifdef _WIN32
    std::sort(win.mapped_list.begin(), win.mapped_list.end());
    size_t i = 0;
    while (i < win.mapped_list.size()) {
        size_t j = i + 1;
        while (j < win.mapped_list.size() && win.mapped_list[j] == win.mapped_list[j - 1] + 1) j++;
        MapUserPhysicalPages(win.base + win.mapped_list[i] * PAGE, (ULONG_PTR) (j - i), nullptr);
        i = j;
    }
#endif
    for (uint64_t p : win.mapped_list) win.mapped[p] = -1;
    win.mapped_list.clear();
    win.owner = nullptr;
}

int xyro_streamer::window_for(ggml_tensor * /*w*/, uint64_t pages_needed, int slot) {
#ifdef _WIN32
    if ((int) windows_.size() <= slot) {
        windows_.resize(slot + 1);
    }
    window_t & win = windows_[slot];
    if (win.pages < pages_needed) {
        if (win.base) {
            unmap_window(win);
            VirtualFree(win.base, 0, MEM_RELEASE);
        }
        win.base = (char *) VirtualAlloc(nullptr, pages_needed * PAGE, MEM_RESERVE | MEM_PHYSICAL, PAGE_READWRITE);
        win.pages = win.base ? pages_needed : 0;
        win.mapped.assign(win.pages, -1);
        win.mapped_list.clear();
    }
    return win.base ? slot : -1;
#else
    (void) pages_needed;
    (void) slot;
    return -1;
#endif
}

int64_t xyro_streamer::take_page(const std::set<int64_t> & pinned) {
    if (!free_.empty()) {
        const int64_t pg = free_.back();
        free_.pop_back();
        return pg;
    }
    for (auto it = lru_.rbegin(); it != lru_.rend(); ++it) {     // least recently used first
        auto c = cache_.find(*it);
        const int64_t pg = c->second.first;
        if (pinned.count(pg)) {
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

bool xyro_streamer::load_layer(int /*layer*/, const std::vector<ggml_tensor *> & weights, const std::set<int> & experts) {
#ifdef _WIN32
    if (!started_ || weights.empty()) {
        return false;
    }
    std::vector<tensor_t *> ts;
    uint64_t pages_wanted = 0;
    for (ggml_tensor * w : weights) {
        auto it = tensors_.find(w->name);
        if (it == tensors_.end() || it->second.file < 0 || it->second.window == -2) {
            stats_.refused++;
            restore(weights);
            return false;
        }
        tensor_t & t = it->second;
        if (!t.original) {
            t.original = w->data;            // first time: the memory-mapped pointer
        }
        for (int e : experts) {
            if (e < 0 || e >= w->ne[2]) continue;
            pages_wanted += xyro_expert_pages(t.offset, w->nb[2], e).count;
        }
        ts.push_back(&t);
    }
    if (pages_wanted > pfns_.size() / 2) {   // keep half the pool as cache; long prompts use the map
        stats_.refused++;
        restore(weights);
        return false;
    }
    for (window_t & win : windows_) {        // the previous layer is done: free every window
        unmap_window(win);
    }

    struct read_t {
        int file;
        uint64_t file_off;
        char * dst;
        uint64_t bytes;
    };
    std::vector<read_t> reads;
    std::set<int64_t> pinned;
    bool ok = true;

    for (size_t k = 0; k < weights.size() && ok; k++) {
        ggml_tensor * w = weights[k];
        tensor_t & t = *ts[k];
        const uint64_t nb2 = w->nb[2];
        const uint64_t need = (t.offset % PAGE + (uint64_t) w->ne[2] * nb2 + PAGE - 1) / PAGE;
        const int slot = window_for(w, need, (int) k);
        if (slot < 0) {
            ok = false;
            break;
        }
        window_t & win = windows_[slot];
        win.owner = &t;
        for (int e : experts) {
            if (e < 0 || e >= w->ne[2]) continue;
            const xyro_page_span sp = xyro_expert_pages(t.offset, nb2, e);
            std::vector<ULONG_PTR> run;
            uint64_t run_start = sp.first;
            uint64_t read_start = UINT64_MAX;
            auto flush_map = [&](uint64_t upto) {
                if (!run.empty()) {
                    MapUserPhysicalPages(win.base + run_start * PAGE, (ULONG_PTR) run.size(), run.data());
                    run.clear();
                }
                run_start = upto;
            };
            auto flush_read = [&](uint64_t upto) {
                if (read_start != UINT64_MAX) {
                    for (uint64_t p = read_start; p < upto; p += MAX_IO_PAGES) {
                        const uint64_t n = std::min(MAX_IO_PAGES, upto - p);
                        reads.push_back({t.file, xyro_window_page_file_offset(t.offset, p), win.base + p * PAGE, n * PAGE});
                    }
                    read_start = UINT64_MAX;
                }
            };
            for (uint64_t p = sp.first; p < sp.first + sp.count; p++) {
                if (win.mapped[p] >= 0) {           // shared with a neighbour already mapped this layer
                    flush_map(p + 1);
                    flush_read(p);
                    continue;
                }
                const auto key = std::make_pair((const void *) &t, p);
                auto c = cache_.find(key);
                int64_t pg;
                bool fresh = false;
                if (c != cache_.end()) {
                    pg = c->second.first;
                    lru_.erase(c->second.second);
                    lru_.push_front(key);
                    c->second.second = lru_.begin();
                    stats_.pages_hit++;
                } else {
                    pg = take_page(pinned);
                    if (pg < 0) {
                        ok = false;
                        break;
                    }
                    lru_.push_front(key);
                    cache_[key] = {pg, lru_.begin()};
                    stats_.pages_read++;
                    fresh = true;
                }
                pinned.insert(pg);
                if (run.empty()) run_start = p;
                run.push_back((ULONG_PTR) pfns_[pg]);
                win.mapped[p] = pg;
                win.mapped_list.push_back(p);
                if (fresh) {
                    if (read_start == UINT64_MAX) read_start = p;
                } else {
                    flush_read(p);
                }
            }
            flush_map(0);
            flush_read(sp.first + sp.count);
            if (!ok) break;
        }
    }

    // read the missing pages: everything in flight at once, then wait
    if (ok && !reads.empty()) {
        std::vector<OVERLAPPED> ovs(reads.size());
        std::vector<HANDLE> events(reads.size(), nullptr);
        for (size_t i = 0; i < reads.size(); i++) {
            events[i] = CreateEventW(nullptr, TRUE, FALSE, nullptr);
            OVERLAPPED & ov = ovs[i];
            std::memset(&ov, 0, sizeof ov);
            ov.Offset = (DWORD) (reads[i].file_off & 0xFFFFFFFFull);
            ov.OffsetHigh = (DWORD) (reads[i].file_off >> 32);
            ov.hEvent = events[i];
            if (!ReadFile((HANDLE) files_[reads[i].file].handle, reads[i].dst, (DWORD) reads[i].bytes, nullptr, &ov) &&
                GetLastError() != ERROR_IO_PENDING && GetLastError() != ERROR_HANDLE_EOF) {
                ok = false;
            }
        }
        for (size_t i = 0; i < reads.size(); i++) {
            DWORD got = 0;
            if (!GetOverlappedResult((HANDLE) files_[reads[i].file].handle, &ovs[i], &got, TRUE) &&
                GetLastError() != ERROR_HANDLE_EOF) {
                ok = false;
            }
            stats_.bytes_read += got;
            CloseHandle(events[i]);
        }
    }

    if (!ok) {                               // never leave half-read pages in the cache
        for (window_t & win : windows_) unmap_window(win);
        cache_.clear();
        lru_.clear();
        free_.clear();
        for (int64_t i = (int64_t) pfns_.size() - 1; i >= 0; i--) free_.push_back(i);
        stats_.refused++;
        restore(weights);
        return false;
    }

    for (size_t k = 0; k < weights.size(); k++) {
        ggml_tensor * w = weights[k];
        tensor_t & t = *ts[k];
        char * data = windows_[k].base + xyro_window_data_offset(t.offset);
        if (t.window != 1) {                 // first use: the window must show the same bytes as the map
            const int e = *experts.begin();
            const size_t n = std::min<size_t>(w->nb[2], 1 << 16);
            if (std::memcmp(data + (size_t) e * w->nb[2], (const char *) t.original + (size_t) e * w->nb[2], n) != 0) {
                std::fprintf(stderr, "xyro stream: %s doesn't match the model file's layout; it stays memory-mapped\n", w->name);
                t.window = -2;
                restore(weights);
                stats_.refused++;
                return false;
            }
            t.window = 1;
        }
        w->data = data;
    }
    stats_.layers++;
    return true;
#else
    (void) weights;
    (void) experts;
    return false;
#endif
}

void xyro_streamer::close() {
#ifdef _WIN32
    for (window_t & win : windows_) {
        if (win.base) {
            unmap_window(win);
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
    cache_.clear();
    lru_.clear();
    owner_of_.clear();
    files_.clear();
    started_ = false;
}
