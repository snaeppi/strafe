#include "tests/check.h"

int main() {
    for (const TestCase& test : testCases()) {
        const int before = failures;
        test.run();
        printf("%s %s\n", failures == before ? "ok  " : "FAIL", test.name);
    }
    return failures ? 1 : 0;
}
