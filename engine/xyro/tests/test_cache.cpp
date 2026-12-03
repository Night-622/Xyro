#include "test.h"
#include "xyro_cache.h"

#include <algorithm>

using xyro::CachePolicy;

static bool contains(const std::vector<xyro::slice_id> & v, xyro::slice_id id) {
    return std::find(v.begin(), v.end(), id) != v.end();
}

TEST(budget_is_respected) {
    CachePolicy p(100);
    p.loaded(1, 40);
    p.loaded(2, 40);
    CHECK(p.resident_bytes() == 80);
    CHECK(p.to_evict(10).empty());               // 80 + 10 fits in 100
    auto out = p.to_evict(40);                    // 80 + 40 > 100: free at least 20
    CHECK(out.size() == 1);
    if (!out.empty()) p.evicted(out[0]);
    CHECK(p.resident_bytes() == 40);
}

TEST(hot_slices_outlive_cold_ones) {
    CachePolicy p(100);
    p.loaded(1, 50);
    p.loaded(2, 50);
    for (int i = 0; i < 10; i++) {
        p.begin_eval();
        p.touched(1);
    }
    p.begin_eval();
    p.touched(2);                                 // 2 is more recent, but 1 is used far more
    p.begin_eval();
    auto out = p.to_evict(50);
    CHECK(out.size() == 1 && out[0] == 2);
}

TEST(least_recent_goes_first_when_equally_used) {
    CachePolicy p(100);
    p.loaded(1, 50);
    p.loaded(2, 50);
    p.begin_eval(); p.touched(1);
    p.begin_eval(); p.touched(2);
    p.begin_eval();
    auto out = p.to_evict(50);
    CHECK(out.size() == 1 && out[0] == 1);
}

TEST(slices_used_this_evaluation_are_never_evicted) {
    CachePolicy p(100);
    p.loaded(1, 50);
    p.loaded(2, 50);
    p.begin_eval();
    p.touched(1);
    p.touched(2);
    CHECK(p.to_evict(50).empty());                // both in use: nothing may go, even if over budget
    p.begin_eval();
    CHECK(p.to_evict(50).size() == 1);            // a new evaluation releases them
}

TEST(evicting_returns_enough_bytes) {
    CachePolicy p(100);
    for (xyro::slice_id i = 1; i <= 10; i++) p.loaded(i, 10);
    p.begin_eval();
    auto out = p.to_evict(35);                    // full; 35 more needed: at least 4 slices of 10
    CHECK(out.size() == 4);
    CHECK(!contains(out, 0));
}

TEST(stats_survive_a_restart) {
    CachePolicy a(100);
    a.loaded(1, 10);
    a.loaded(2, 10);
    for (int i = 0; i < 5; i++) { a.begin_eval(); a.touched(1); }
    std::string saved = a.save_stats();

    CachePolicy b(100);
    CHECK(b.load_stats(saved));
    CHECK(b.score(1) > b.score(2));
    auto warm = b.hottest(1);
    CHECK(warm.size() == 1 && warm[0] == 1);
    CHECK(!b.load_stats("not stats"));
}
