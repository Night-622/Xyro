#pragma once
// Tiny test harness: TEST(name) { CHECK(cond); } and a registry run by test_main.cpp.
#include <cstdio>
#include <functional>
#include <string>
#include <vector>

struct xyro_test {
    const char * name;
    std::function<void()> fn;
};

inline std::vector<xyro_test> & xyro_tests() {
    static std::vector<xyro_test> tests;
    return tests;
}

inline int & xyro_failures() {
    static int n = 0;
    return n;
}

struct xyro_test_register {
    xyro_test_register(const char * name, std::function<void()> fn) { xyro_tests().push_back({name, std::move(fn)}); }
};

#define TEST(name) \
    static void name(); \
    static xyro_test_register reg_##name(#name, name); \
    static void name()

#define CHECK(cond) \
    do { \
        if (!(cond)) { \
            std::printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
            xyro_failures()++; \
        } \
    } while (0)
