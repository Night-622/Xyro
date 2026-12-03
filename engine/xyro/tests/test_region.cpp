#include "test.h"
#include "xyro_region.h"

#include <windows.h>

#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <thread>
#include <vector>

using xyro::StreamRegion;

static unsigned char pattern(uint64_t i) { return (unsigned char) ((i * 7 + 3) % 251); }

static std::string temp_file(size_t bytes) {
    char dir[MAX_PATH], path[MAX_PATH];
    GetTempPathA(MAX_PATH, dir);
    GetTempFileNameA(dir, "xyr", 0, path);
    FILE * f = std::fopen(path, "wb");
    std::vector<unsigned char> buf(bytes);
    for (size_t i = 0; i < bytes; i++) buf[i] = pattern(i);
    std::fwrite(buf.data(), 1, bytes, f);
    std::fclose(f);
    return path;
}

static const size_t MB = 1 << 20;

// SEH needs a function without C++ objects to unwind.
static bool access_faults(const volatile unsigned char * p, unsigned char * out) {
    __try {
        *out = *p;
        return false;
    } __except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH) {
        return true;
    }
}

TEST(touching_a_byte_loads_its_whole_slice_from_the_file) {
    std::string path = temp_file(4 * MB);
    {
        StreamRegion r(4 * MB);
        int file = r.add_file(path);
        CHECK(file >= 0);
        r.add_segment(0, file, 100, 3 * MB, 1 * MB);          // file offset not page aligned
        CHECK(r.resident_bytes() == 0);
        const unsigned char * b = (const unsigned char *) r.base();
        CHECK(b[MB + MB / 2] == pattern(100 + MB + MB / 2));
        CHECK(r.resident_bytes() == MB);
        CHECK(b[MB] == pattern(100 + MB) && b[2 * MB - 1] == pattern(100 + 2 * MB - 1));
        CHECK(r.loads() == 1);
    }
    std::remove(path.c_str());
}

TEST(neighbour_bytes_in_a_shared_page_are_never_stale) {
    std::string path = temp_file(2 * MB);
    {
        StreamRegion r(2 * MB);
        int file = r.add_file(path);
        r.add_segment(0, file, 0, 1000000, 1000);             // slices of 1000 bytes share pages
        const unsigned char * b = (const unsigned char *) r.base();
        CHECK(b[5500] == pattern(5500));                       // loads slice 5 (5000..5999)
        CHECK(b[4999] == pattern(4999));                       // slice 4 shares a page: right bytes
        CHECK(b[6000] == pattern(6000));
    }
    std::remove(path.c_str());
}

TEST(eight_threads_touching_one_slice_load_it_once) {
    std::string path = temp_file(4 * MB);
    {
        StreamRegion r(4 * MB);
        int file = r.add_file(path);
        r.add_segment(0, file, 0, 4 * MB, 2 * MB);
        const unsigned char * b = (const unsigned char *) r.base();
        std::atomic<int> wrong{0};
        std::vector<std::thread> ts;
        for (int t = 0; t < 8; t++) {
            ts.emplace_back([&, t] {
                for (size_t i = (size_t) t * 4096; i < 2 * MB; i += 8 * 4096) {
                    if (b[i] != pattern(i)) wrong++;
                }
            });
        }
        for (auto & th : ts) th.join();
        CHECK(wrong == 0);
        CHECK(r.loads() == 1);
    }
    std::remove(path.c_str());
}

TEST(an_evicted_slice_reloads_on_the_next_touch) {
    std::string path = temp_file(4 * MB);
    {
        StreamRegion r(4 * MB);
        int file = r.add_file(path);
        r.add_segment(0, file, 0, 4 * MB, 1 * MB);
        const unsigned char * b = (const unsigned char *) r.base();
        CHECK(b[10] == pattern(10));
        r.evict(0);
        CHECK(r.resident_bytes() == 0);
        CHECK(b[MB - 1] == pattern(MB - 1));
        CHECK(r.loads() == 2);
    }
    std::remove(path.c_str());
}

TEST(addresses_outside_every_slice_still_crash) {
    std::string path = temp_file(1 * MB);
    {
        StreamRegion r(4 * MB);
        int file = r.add_file(path);
        r.add_segment(0, file, 0, 1 * MB, 1 * MB);
        unsigned char v = 0;
        CHECK(access_faults((const unsigned char *) r.base() + 3 * MB, &v));
    }
    std::remove(path.c_str());
}

TEST(a_file_too_short_is_an_error_not_zeros) {
    std::string path = temp_file(1 * MB);
    {
        StreamRegion r(4 * MB);
        int file = r.add_file(path);
        r.add_segment(0, file, 0, 2 * MB, 2 * MB);             // claims more than the file has
        unsigned char v = 0;
        CHECK(access_faults((const unsigned char *) r.base() + 10, &v));
        CHECK(r.last_error().find("short read") != std::string::npos);
    }
    std::remove(path.c_str());
}
