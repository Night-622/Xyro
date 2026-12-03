#pragma once
// A reserved address range whose contents are read from model files on first touch.
// Segments map a run of the range linearly onto a file range (one per tensor); each segment is split
// into slices (one per expert). Touching any byte of a slice loads the whole slice. Every committed
// page always holds correct file bytes, so neighbours that share a page are never stale.
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

namespace xyro {

class StreamRegion {
public:
    explicit StreamRegion(size_t bytes);
    ~StreamRegion();
    StreamRegion(const StreamRegion &) = delete;
    StreamRegion & operator=(const StreamRegion &) = delete;

    void * base() const { return base_; }
    size_t size() const { return size_; }

    int add_file(const std::string & path);   // -1 if it can't be opened
    void add_segment(size_t region_off, int file, uint64_t file_off, size_t bytes, size_t slice_bytes);

    bool ensure(size_t region_off);            // load the slice at this offset if needed
    void evict(uint32_t slice);                // decommit the pages only this slice uses
    uint32_t slice_at(size_t region_off) const;  // UINT32_MAX if none

    size_t resident_bytes() const { return resident_.load(); }
    size_t loads() const { return loads_.load(); }
    std::string last_error() const;

    // used by the process-wide fault handler
    static StreamRegion * owning(const void * addr);
    bool contains(const void * addr) const;

private:
    struct Segment { size_t region_off, bytes; int file; uint64_t file_off; };
    struct Slice   { size_t region_off, bytes; uint32_t segment; std::atomic<uint8_t> state{0}; };
    bool load(Slice & s);
    void fail(const std::string & msg);

    char * base_ = nullptr;
    size_t size_ = 0;
    std::vector<void *> files_;
    std::vector<Segment> segments_;
    std::vector<std::unique_ptr<Slice>> slices_;   // sorted by region_off
    std::atomic<size_t> resident_{0};
    std::atomic<size_t> loads_{0};
    mutable std::mutex err_mutex_;
    std::string last_error_;
};

}  // namespace xyro
