#include <chrono>
#include <cstring>

#include "check.h"

// core_tests [part of a test name]
int main(int argc, char** argv) {
    int run = 0;
    for (const test::Case& c : test::cases()) {
        if (argc > 1 && !std::strstr(c.name, argv[1])) continue;
        const int before = test::failures;
        const auto start = std::chrono::steady_clock::now();
        c.body();
        const std::chrono::duration<double, std::milli> took = std::chrono::steady_clock::now() - start;
        std::printf("%-4s %s (%.0f ms)\n", test::failures == before ? "ok" : "FAIL", c.name, took.count());
        std::fflush(stdout);
        ++run;
    }
    std::printf("%d tests, %d failed checks\n", run, test::failures);
    return test::failures == 0 && run > 0 ? 0 : 1;
}
