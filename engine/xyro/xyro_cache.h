#pragma once
// Which expert slices to keep in RAM: frequency-weighted LRU under a byte budget.
// Pure bookkeeping, no I/O. Not thread-safe: the caller holds a lock.
#include <cstddef>
#include <cstdint>
#include <string>
#include <unordered_map>
#include <vector>

namespace xyro {

using slice_id = uint32_t;

class CachePolicy {
public:
    explicit CachePolicy(size_t budget_bytes);

    void begin_eval();                       // a new graph evaluation starts
    void touched(slice_id id);               // used in the current evaluation
    void loaded(slice_id id, size_t bytes);  // now resident
    void evicted(slice_id id);               // no longer resident

    // Resident slices to drop so that `needed` more bytes fit in the budget. Never returns slices
    // touched in the current evaluation; may return fewer than needed if everything else is in use.
    std::vector<slice_id> to_evict(size_t needed) const;

    size_t resident_bytes() const { return resident_; }
    size_t budget() const { return budget_; }
    double score(slice_id id) const;
    std::vector<slice_id> hottest(size_t n) const;   // most-used slices, for warming after a restart

    std::string save_stats() const;
    bool load_stats(const std::string & text);

private:
    struct Entry {
        double   freq      = 0;    // decayed use count
        uint64_t last_eval = 0;    // evaluation of the last touch
        size_t   bytes     = 0;    // 0 when not resident
    };
    double decayed(const Entry & e) const;

    size_t budget_;
    size_t resident_ = 0;
    uint64_t eval_ = 0;
    std::unordered_map<slice_id, Entry> entries_;
};

}  // namespace xyro
