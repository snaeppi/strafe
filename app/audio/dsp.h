#pragma once
// Small building blocks for sound synthesis. Everything runs at kSampleRate.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <numbers>
#include <vector>

namespace strafe::audio {

inline constexpr float kSampleRate = 48000;
inline constexpr float kTau = 2 * std::numbers::pi_v<float>;

struct Stereo {
    float left = 0, right = 0;
    Stereo operator+(Stereo b) const { return {left + b.left, right + b.right}; }
    Stereo operator*(float g) const { return {left * g, right * g}; }
    Stereo& operator+=(Stereo b) { return *this = *this + b; }
};

// Equal-power panning, -1 left, 1 right.
inline Stereo pan(float x, float position) {
    const float a = (std::clamp(position, -1.0f, 1.0f) + 1) * std::numbers::pi_v<float> / 4;
    return {x * std::cos(a), x * std::sin(a)};
}

class Random {
public:
    explicit Random(uint32_t seed = 1) : state_(seed * 2654435761u | 1) {}
    uint32_t next() {
        state_ ^= state_ << 13;
        state_ ^= state_ >> 17;
        state_ ^= state_ << 5;
        return state_;
    }
    float unit() { return float(next() >> 8) / float(1 << 24); }           // [0, 1)
    float range(float lo, float hi) { return lo + (hi - lo) * unit(); }
    float noise() { return unit() * 2 - 1; }
    int below(int n) { return int(next() % uint32_t(n)); }

private:
    uint32_t state_;
};

// Follows a target without steps. `seconds` is the time to cover 63% of the way.
class Smooth {
public:
    explicit Smooth(float seconds, float value = 0) : k_(1 - std::exp(-1 / (seconds * kSampleRate))), value_(value) {}
    float operator()(float target) { return value_ += (target - value_) * k_; }
    float value() const { return value_; }

private:
    float k_, value_;
};

class LowPass {  // 6 dB per octave
public:
    explicit LowPass(float hz = 1000) { set(hz); }
    void set(float hz) { k_ = 1 - std::exp(-kTau * hz / kSampleRate); }
    float operator()(float x) { return y_ += (x - y_) * k_; }

private:
    float k_ = 0, y_ = 0;
};

// Topology-preserving state variable filter, stable while its frequency moves.
class Filter {
public:
    explicit Filter(float hz = 1000, float q = 0.707f) { set(hz, q); }
    void set(float hz, float q) {
        const float g = std::tan(std::numbers::pi_v<float> * std::min(hz, 0.45f * kSampleRate) / kSampleRate);
        k_ = 1 / q;
        a1_ = 1 / (1 + g * (g + k_));
        a2_ = g * a1_;
        a3_ = g * a2_;
    }
    struct Out {
        float low, band, high;  // band has unit gain at the centre
    };
    Out operator()(float x) {
        const float v3 = x - s2_;
        const float v1 = a1_ * s1_ + a2_ * v3;
        const float v2 = s2_ + a2_ * s1_ + a3_ * v3;
        s1_ = 2 * v1 - s1_;
        s2_ = 2 * v2 - s2_;
        return {v2, v1 * k_, x - k_ * v1 - v2};
    }

private:
    float k_ = 1, a1_ = 0, a2_ = 0, a3_ = 0, s1_ = 0, s2_ = 0;
};

// Slow random motion around zero, mostly within -1 to 1.
class Wander {
public:
    explicit Wander(float hz) : first_(hz), second_(hz), gain_(std::sqrt(12 / (1 - std::exp(-kTau * hz / kSampleRate)))) {}
    float operator()(Random& random) { return std::clamp(second_(first_(random.noise() * gain_)), -2.2f, 2.2f); }

private:
    LowPass first_, second_;
    float gain_;
};

class PinkNoise {
public:
    explicit PinkNoise(uint32_t seed) : random_(seed) {}
    float operator()() {
        const float w = random_.noise();
        a_ = 0.99765f * a_ + w * 0.0990460f;
        b_ = 0.96300f * b_ + w * 0.2965164f;
        c_ = 0.57000f * c_ + w * 1.0526913f;
        return (a_ + b_ + c_ + w * 0.1848f) * 0.25f;
    }

private:
    Random random_;
    float a_ = 0, b_ = 0, c_ = 0;
};

// Eight cross-coupled delay lines: a smooth, slightly dark hall.
class Reverb {
public:
    Reverb(float seconds, float dampHz);
    Stereo operator()(Stereo in);

private:
    static constexpr int kLines = 8;
    struct Line {
        std::vector<float> buffer;
        size_t at = 0;
        float gain = 0;
        LowPass damp;
    };
    Line lines_[kLines];
    std::vector<float> pre_;
    size_t preAt_ = 0;
};

// Keeps the sum below full scale. Looks ahead a little so that peaks are turned down, not cut.
class Limiter {
public:
    Limiter();
    Stereo operator()(Stereo in);

private:
    static constexpr size_t kLookAhead = 96;
    static constexpr float kCeiling = 0.89f;
    Stereo buffer_[kLookAhead]{};
    size_t at_ = 0;
    float gain_ = 1;
    size_t hold_ = 0;
    float target_ = 1;
};

}  // namespace strafe::audio
