#pragma once
// TEST(name) { CHECK(x); CHECK_NEAR(a, b, tolerance); }
#include <cmath>
#include <cstdio>
#include <functional>
#include <string>
#include <vector>

namespace test {

struct Case {
    const char* name;
    void (*body)();
};
inline std::vector<Case>& cases() {
    static std::vector<Case> all;
    return all;
}
inline int failures = 0;

inline void report(const char* file, int line, const std::string& text) {
    constexpr int kMostShown = 40;
    if (++failures <= kMostShown) std::printf("%s:%d: %s\n", file, line, text.c_str());
}
struct Registration {
    Registration(const char* name, void (*body)()) { cases().push_back({name, body}); }
};

}  // namespace test

#define TEST(name)                                                    \
    static void test_##name();                                        \
    static const test::Registration register_##name(#name, test_##name); \
    static void test_##name()

#define CHECK(condition) \
    ((condition) ? void() : test::report(__FILE__, __LINE__, "failed: " #condition))

#define CHECK_NEAR(actual, expected, tolerance)                                                    \
    do {                                                                                           \
        const double actual_ = double(actual), expected_ = double(expected);                       \
        if (!(std::abs(actual_ - expected_) <= double(tolerance)))                                 \
            test::report(__FILE__, __LINE__, #actual " is " + std::to_string(actual_) +            \
                                                 ", expected " + std::to_string(expected_));       \
    } while (false)
