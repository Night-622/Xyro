#include "xyro_region.h"

#include <windows.h>

namespace xyro {

StreamRegion::StreamRegion(size_t bytes) : size_(bytes) {
    base_ = (char *) VirtualAlloc(nullptr, bytes, MEM_RESERVE, PAGE_NOACCESS);
}
StreamRegion::~StreamRegion() { if (base_) VirtualFree(base_, 0, MEM_RELEASE); }
int StreamRegion::add_file(const std::string &) { return 0; }
void StreamRegion::add_segment(size_t, int, uint64_t, size_t, size_t) {}
bool StreamRegion::ensure(size_t) { return false; }
void StreamRegion::evict(uint32_t) {}
uint32_t StreamRegion::slice_at(size_t) const { return UINT32_MAX; }
std::string StreamRegion::last_error() const { return {}; }
StreamRegion * StreamRegion::owning(const void *) { return nullptr; }
bool StreamRegion::contains(const void *) const { return false; }
bool StreamRegion::load(Slice &) { return false; }
void StreamRegion::fail(const std::string &) {}

}  // namespace xyro
