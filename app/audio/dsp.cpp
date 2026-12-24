#include "audio/dsp.h"

namespace strafe::audio {

Reverb::Reverb(float seconds, float dampHz) : pre_(size_t(0.018f * kSampleRate)) {
    constexpr size_t kLengths[kLines] = {1433, 1747, 2099, 2437, 2843, 3203, 3631, 4133};
    for (int i = 0; i < kLines; ++i) {
        lines_[i].buffer.resize(kLengths[i]);
        lines_[i].gain = std::pow(10.0f, -3 * float(kLengths[i]) / kSampleRate / seconds);
        lines_[i].damp.set(dampHz);
    }
}

Stereo Reverb::operator()(Stereo in) {
    const float delayed = std::exchange(pre_[preAt_], (in.left + in.right) * 0.5f);
    preAt_ = (preAt_ + 1) % pre_.size();

    float v[kLines];
    for (int i = 0; i < kLines; ++i) {
        Line& line = lines_[i];
        v[i] = line.damp(line.buffer[line.at]) * line.gain;
    }
    const Stereo out{(v[0] - v[2] + v[4] - v[6]) * 0.5f, (v[1] - v[3] + v[5] - v[7]) * 0.5f};

    for (int step = 1; step < kLines; step *= 2)  // Hadamard mixing keeps the energy constant
        for (int i = 0; i < kLines; i += 2 * step)
            for (int j = i; j < i + step; ++j) {
                const float a = v[j], b = v[j + step];
                v[j] = a + b;
                v[j + step] = a - b;
            }
    for (int i = 0; i < kLines; ++i) {
        Line& line = lines_[i];
        const float side = i % 2 ? in.right : in.left;
        line.buffer[line.at] = v[i] * 0.35355339f + delayed * 0.7f + side * 0.15f + 1e-18f;
        line.at = (line.at + 1) % line.buffer.size();
    }
    return out;
}

Limiter::Limiter() = default;

Stereo Limiter::operator()(Stereo in) {
    const float peak = std::max(std::abs(in.left), std::abs(in.right));
    const float wanted = peak > kCeiling ? kCeiling / peak : 1;
    if (wanted <= target_) {
        target_ = wanted;
        hold_ = kLookAhead * 2;
    } else if (hold_ > 0) {
        --hold_;
    } else {
        target_ += (1 - target_) * 0.0001f;
        target_ = std::min(target_, wanted);
    }
    gain_ += (target_ - gain_) * 0.06f;  // settles within the look-ahead
    const Stereo out = std::exchange(buffer_[at_], in) * gain_;
    at_ = (at_ + 1) % kLookAhead;
    return {std::clamp(out.left, -1.0f, 1.0f), std::clamp(out.right, -1.0f, 1.0f)};
}

}  // namespace strafe::audio
