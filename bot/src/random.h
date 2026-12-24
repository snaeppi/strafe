#pragma once
#include <cmath>
#include <cstdint>
#include <numbers>

namespace bhop::bot {

// SplitMix64. The same numbers on every platform, and cheap to seed for every small task.
class Random {
public:
    explicit Random(uint64_t seed) : state_(seed) {}

    uint64_t bits() {
        uint64_t z = state_ += 0x9E3779B97F4A7C15ull;
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
        return z ^ (z >> 31);
    }
    float unit() { return float(bits() >> 40) * 0x1p-24f; }  // [0, 1)
    float in(float lo, float hi) { return lo + (hi - lo) * unit(); }
    float inLog(float lo, float hi) { return lo * std::pow(hi / lo, unit()); }
    bool chance(float p) { return unit() < p; }
    float normal() {
        return std::sqrt(-2 * std::log(1 - unit())) * std::cos(2 * std::numbers::pi_v<float> * unit());
    }

private:
    uint64_t state_;
};

inline uint64_t mixSeeds(uint64_t a, uint64_t b) {
    return Random(a ^ Random(b).bits()).bits();
}

}  // namespace bhop::bot
