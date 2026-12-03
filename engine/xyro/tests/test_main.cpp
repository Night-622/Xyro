#include "test.h"
#include "xyro_tiers.h"

#include <cstring>

TEST(version_is_set) {
    CHECK(std::strncmp(xyro_engine_version(), "xyro-engine", 11) == 0);
}

int main() {
    for (const auto & t : xyro_tests()) {
        int before = xyro_failures();
        t.fn();
        std::printf("%s %s\n", xyro_failures() == before ? "ok  " : "FAIL", t.name);
    }
    std::printf("%zu tests, %d failures\n", xyro_tests().size(), xyro_failures());
    return xyro_failures() == 0 ? 0 : 1;
}
