#pragma once
#include <cstdio>
#include <vector>

struct TestCase {
    const char* name;
    void (*run)();
};
inline std::vector<TestCase>& testCases() {
    static std::vector<TestCase> cases;
    return cases;
}
inline int failures = 0;

#define TEST(name)                                                                 \
    static void name();                                                            \
    static const bool name##_added = (testCases().push_back({#name, name}), true); \
    static void name()

#define CHECK(condition)                                                              \
    do {                                                                              \
        if (!(condition)) ++failures, printf("%s:%d: %s\n", __FILE__, __LINE__, #condition); \
    } while (0)

#define CHECK_NEAR(a, b, tolerance)                                                              \
    do {                                                                                         \
        const double a_ = double(a), b_ = double(b);                                             \
        if (!(std::abs(a_ - b_) <= (tolerance)))                                                 \
            ++failures, printf("%s:%d: %s = %g, expected %g\n", __FILE__, __LINE__, #a, a_, b_); \
    } while (0)
