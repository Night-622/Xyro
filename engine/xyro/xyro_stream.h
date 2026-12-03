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
//
// Read-ahead: even and odd layers use separate windows, so while layer L computes, prefetch_layer() can
// map and start reading the experts layer L+1 is expected to choose; load_layer(L+1) then waits for those
// reads, keeps the pages it needs and reads only what was missed.
#include "ggml.h"

#include <cstddef>
#include <cstdint>
#include <list>
#include <memory>
#include <mutex>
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
    uint64_t layers;          // layers served from the window
    uint64_t bytes_read;      // bytes read from the drive
    uint64_t pages_hit;       // pages already in the pool (or already mapped by read-ahead)
    uint64_t pages_read;      // pages read from the drive by load_layer itself
    uint64_t refused;         // layers left on the memory map (too many experts, unknown tensor...)
    uint64_t pages_ahead;     // pages read ahead for a coming layer
    uint64_t pages_ahead_used;// of those, pages the layer then really needed
    uint64_t load_us;         // time spent in load_layer
    uint64_t wait_us;         // of which waiting for reads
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
    // Start reading the experts layer `layer` is expected to choose (doesn't wait, doesn't touch the
    // tensors). Ignored unless `seq` is still the latest load_layer's sequence number.
    void prefetch_layer(int layer, const std::vector<ggml_tensor *> & weights, const std::set<int> & experts,
                        uint64_t seq);
    uint64_t seq() const { return seq_; }
    // Point the tensors back at their original (memory-mapped) data.
    void restore(const std::vector<ggml_tensor *> & weights);

    xyro_stream_stats stats();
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
        int checked = 0;              // 1: window bytes matched the map once; -1: never stream it
    };
    struct window_t {
        char * base = nullptr;        // reserved (MEM_PHYSICAL) address range
        uint64_t pages = 0;
        std::vector<int64_t> mapped;  // window page -> pool page, -1 if unmapped
        std::vector<uint64_t> mapped_list;
        const void * owner = nullptr; // tensor shown in this window
    };
    struct read_t {
        int file;
        uint64_t file_off;
        char * dst;
        uint64_t bytes;
    };
    struct pending_t {
        int file;
        void * event;                 // HANDLE
        std::unique_ptr<unsigned char[]> ov;   // OVERLAPPED
    };
    using key_t = std::pair<const void *, uint64_t>;
    struct key_hash {
        size_t operator()(const key_t & k) const {
            return std::hash<const void *>()(k.first) ^ (std::hash<uint64_t>()(k.second) * 0x9E3779B97F4A7C15ull);
        }
    };

    bool prepare(const std::vector<ggml_tensor *> & weights, const std::set<int> & experts,
                 std::vector<tensor_t *> & ts, uint64_t & pages_wanted);
    window_t * window_for(int slot, int parity, uint64_t pages_needed);
    // Map the experts' pages into the windows of `parity` (unmapping pages no longer wanted there);
    // appends the reads still needed. False if the pool ran out.
    bool map_experts(int parity, const std::vector<ggml_tensor *> & weights, const std::vector<tensor_t *> & ts,
                     const std::set<int> & experts, std::vector<read_t> & reads, bool ahead);
    void unmap_pages(window_t & win, const std::vector<uint64_t> & pages);
    void unmap_all(window_t & win);
    int64_t take_page(const std::set<int64_t> & pinned);
    bool issue(const std::vector<read_t> & reads, std::vector<pending_t> & into);
    bool wait(std::vector<pending_t> & pending);
    void reset_cache();

    std::mutex mtx_;
    std::vector<file_t> files_;
    std::unordered_map<std::string, tensor_t> tensors_;
    std::vector<window_t> windows_;   // index slot * 2 + parity
    std::vector<pending_t> pending_[2];
    std::set<uint64_t> ahead_pages_[2];   // pool pages read ahead for the coming layer of each parity
    bool started_ = false;
    uint64_t seq_ = 0;
    int last_parity_ = -1;            // parity of the layer currently computing

    std::vector<uint64_t> pfns_;      // physical page numbers of the pool
    std::vector<int64_t> free_;       // free pool pages
    std::vector<uint8_t> mapped_;     // pool page -> currently mapped in some window
    std::unordered_map<key_t, std::pair<int64_t, std::list<key_t>::iterator>, key_hash> cache_;
    std::list<key_t> lru_;            // front = most recent
    xyro_stream_stats stats_ = {};
};
