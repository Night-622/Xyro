#include "xyro_cache.h"

#include <algorithm>
#include <cmath>
#include <sstream>

namespace xyro {

// Each evaluation (one graph run, about one generated token) fades old use a little.
static constexpr double DECAY = 0.995;
static const char * STATS_HEADER = "xyro-stats 1";

CachePolicy::CachePolicy(size_t budget_bytes) : budget_(budget_bytes) {}

double CachePolicy::decayed(const Entry & e) const {
    return e.freq * std::pow(DECAY, (double) (eval_ - e.last_eval));
}

void CachePolicy::begin_eval() {
    eval_++;
}

void CachePolicy::touched(slice_id id) {
    Entry & e = entries_[id];
    e.freq = decayed(e) + 1.0;
    e.last_eval = eval_;
}

void CachePolicy::loaded(slice_id id, size_t bytes) {
    Entry & e = entries_[id];
    resident_ -= e.bytes;
    e.bytes = bytes;
    resident_ += bytes;
}

void CachePolicy::evicted(slice_id id) {
    auto it = entries_.find(id);
    if (it == entries_.end()) {
        return;
    }
    resident_ -= it->second.bytes;
    it->second.bytes = 0;
}

std::vector<slice_id> CachePolicy::to_evict(size_t needed) const {
    if (resident_ + needed <= budget_) {
        return {};
    }
    const size_t must_free = resident_ + needed - budget_;

    struct Candidate { slice_id id; double score; uint64_t last; size_t bytes; };
    std::vector<Candidate> cands;
    for (const auto & [id, e] : entries_) {
        if (e.bytes > 0 && !(e.last_eval == eval_ && e.freq > 0)) {   // in use this evaluation: keep
            cands.push_back({id, decayed(e), e.last_eval, e.bytes});
        }
    }
    std::sort(cands.begin(), cands.end(), [](const Candidate & a, const Candidate & b) {
        if (a.score != b.score) return a.score < b.score;
        return a.last < b.last;
    });

    std::vector<slice_id> out;
    size_t freed = 0;
    for (const auto & c : cands) {
        if (freed >= must_free) break;
        out.push_back(c.id);
        freed += c.bytes;
    }
    return out;
}

double CachePolicy::score(slice_id id) const {
    auto it = entries_.find(id);
    return it == entries_.end() ? 0.0 : decayed(it->second);
}

std::vector<slice_id> CachePolicy::hottest(size_t n) const {
    std::vector<std::pair<double, slice_id>> all;
    for (const auto & [id, e] : entries_) {
        double s = decayed(e);
        if (s > 0) all.push_back({s, id});
    }
    std::sort(all.begin(), all.end(), [](auto & a, auto & b) { return a.first > b.first; });
    std::vector<slice_id> out;
    for (size_t i = 0; i < all.size() && i < n; i++) out.push_back(all[i].second);
    return out;
}

std::string CachePolicy::save_stats() const {
    std::ostringstream os;
    os << STATS_HEADER << "\n";
    for (const auto & [id, e] : entries_) {
        double s = decayed(e);
        if (s > 0.01) os << id << " " << s << "\n";
    }
    return os.str();
}

bool CachePolicy::load_stats(const std::string & text) {
    std::istringstream is(text);
    std::string header;
    if (!std::getline(is, header) || header != STATS_HEADER) {
        return false;
    }
    slice_id id;
    double freq;
    while (is >> id >> freq) {
        Entry & e = entries_[id];
        e.freq = freq;
        e.last_eval = eval_;
    }
    return true;
}

}  // namespace xyro
