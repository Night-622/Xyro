#pragma once
// Expert streaming without page faults (needs Windows' "Lock pages in memory" right).
//
// With experts memory-mapped from disk, every 4 KB page costs Windows a page fault (Ultra: ~520k a
// second, more kernel time than math). Instead, Xyro keeps a pool of locked physical pages (AWE) and,
// for each MoE layer, maps only the chosen experts into a reserved window that mirrors the model file's
// layout, reading missing pages straight from the drive (unbuffered, many large reads in parallel). The
// expert weight tensor's data pointer is pointed at that window for the layer's matrix multiplications.
// Pages stay in the pool afterwards as a cache, so popular experts are not read again.
//
// The window mirrors the file: window page p holds file bytes [aligned(off) + p*4096, +4096), so the data
// of expert e sits at window + (off % 4096) + e * nb2, exactly where the tensor expects it, and pages
// shared by neighbouring experts hold the same file bytes whoever loaded them.
#include "ggml.h"

#include <cstddef>
#include <cstdint>
#include <list>
#include <set>
#include <string>
#include <unordered_map>
#include <vector>

struct xyro_page_span {
    uint64_t first;   // first window page
    uint64_t count;   // number of pages
};

// Window pages holding expert e of a tensor stored at file offset `off` with experts of `nb2` bytes.
xyro_page_span xyro_expert_pages(uint64_t off, uint64_t nb2, int e);
// File offset of window page `page` for a tensor at file offset `off`.
uint64_t xyro_window_page_file_offset(uint64_t off, uint64_t page);
// Where the tensor's data starts inside its window.
uint64_t xyro_window_data_offset(uint64_t off);

// Can this process use locked physical pages (the right is granted and could be enabled)?
bool xyro_stream_available();

struct xyro_stream_stats {
    uint64_t layers;       // layers served from the window
    uint64_t bytes_read;   // bytes read from the drive
    uint64_t pages_hit;    // pages already in the pool
    uint64_t pages_read;   // pages read from the drive
    uint64_t refused;      // layers left on the memory map (too many experts, unknown tensor...)
};

class xyro_streamer {
public:
    xyro_streamer() = default;
    ~xyro_streamer();
    xyro_streamer(const xyro_streamer &) = delete;
    xyro_streamer & operator=(const xyro_streamer &) = delete;

    // Index: open a model file (returns its index, -1 on failure) and record where a tensor's data is.
    int open_file(const std::string & path);
    void add_tensor(const std::string & name, int file, uint64_t offset);
    // Read every tensor of a (split) GGUF model; returns the number of expert tensors indexed.
    int index_model(const std::string & first_split_path);

    // Allocate the page pool (bytes). False if the right is missing or memory can't be had.
    bool start(size_t pool_bytes);
    bool started() const { return started_; }

    // Make `weights` (a layer's expert tensors) read from a window holding the chosen experts.
    // False (and the tensors left as they were) if it can't: unknown tensor, not started, too big.
    bool load_layer(int layer, const std::vector<ggml_tensor *> & weights, const std::set<int> & experts);
    // Point the tensors back at their original (memory-mapped) data.
    void restore(const std::vector<ggml_tensor *> & weights);

    xyro_stream_stats stats() const { return stats_; }
    void close();

private:
    struct file_t {
        void * handle = nullptr;      // HANDLE, unbuffered + overlapped
        std::string path;
    };
    struct tensor_t {
        int file = -1;
        uint64_t offset = 0;
        void * original = nullptr;    // the memory-mapped data pointer
        int window = -1;              // which reserved window it uses
    };
    struct window_t {
        char * base = nullptr;        // reserved (MEM_PHYSICAL) address range
        uint64_t pages = 0;
        std::vector<int64_t> mapped;  // window page -> pool page, -1 if unmapped
        std::vector<uint64_t> mapped_list;
        const void * owner = nullptr; // tensor currently shown in this window
    };
    struct page_key_hash {
        size_t operator()(const std::pair<const void *, uint64_t> & k) const {
            return std::hash<const void *>()(k.first) ^ (std::hash<uint64_t>()(k.second) * 0x9E3779B97F4A7C15ull);
        }
    };

    int window_for(ggml_tensor * w, uint64_t pages_needed, int slot);
    void unmap_window(window_t & win);
    int64_t take_page(const std::set<int64_t> & pinned);

    std::vector<file_t> files_;
    std::unordered_map<std::string, tensor_t> tensors_;
    std::vector<window_t> windows_;
    bool started_ = false;

    std::vector<uint64_t> pfns_;      // physical page numbers of the pool
    std::vector<int64_t> free_;       // free pool pages
    // cache: (tensor, file page) -> pool page, with LRU order
    std::unordered_map<std::pair<const void *, uint64_t>, std::pair<int64_t, std::list<std::pair<const void *, uint64_t>>::iterator>, page_key_hash> cache_;
    std::list<std::pair<const void *, uint64_t>> lru_;   // front = most recent
    std::vector<std::pair<const void *, uint64_t>> owner_of_;   // pool page -> its cache key
    xyro_stream_stats stats_ = {0, 0, 0, 0, 0};
};
