#include "audio/sounds.h"

#include <span>

namespace strafe::audio {
namespace {

size_t samples(float seconds) { return size_t(seconds * kSampleRate); }

void reserve(Sample& out, float seconds) {
    if (out.size() < samples(seconds)) out.resize(samples(seconds));
}

// Starts and ends at exactly zero, so that a sound can begin and stop anywhere without a click.
void fadeEdges(Sample& out, float in, float outSeconds) {
    const size_t a = std::max<size_t>(samples(in), 1), b = std::min(samples(outSeconds), out.size());
    for (size_t i = 0; i < std::min(a, out.size()); ++i) out[i] = out[i] * (float(i) / float(a));
    for (size_t i = 0; i < b; ++i) out[out.size() - 1 - i] = out[out.size() - 1 - i] * (float(i) / float(b));
}

void normalise(Sample& out, float peak) {
    float top = 1e-9f;
    for (const Stereo& s : out) top = std::max({top, std::abs(s.left), std::abs(s.right)});
    for (Stereo& s : out) s = s * (peak / top);
}

// A burst of filtered noise with an exponential tail, different on each side for width.
void addNoise(Sample& out, Random& random, float at, float hz, float q, float decay, float level, float attack = 0.0008f) {
    reserve(out, at + decay * 7);
    Filter left(hz, q), right(hz * 1.04f, q);
    const size_t begin = samples(at), n = samples(decay * 7);
    for (size_t i = 0; i < n; ++i) {
        const float t = float(i) / kSampleRate;
        const float envelope = level * std::min(t / attack, 1.0f) * std::exp(-t / decay);
        const float shared = random.noise();
        out[begin + i] += Stereo{left(shared + random.noise() * 0.5f).band, right(shared + random.noise() * 0.5f).band} * envelope;
    }
}

// A dull knock whose pitch drops, like a foot on something solid.
void addThud(Sample& out, float at, float fromHz, float toHz, float decay, float level) {
    reserve(out, at + decay * 7);
    float phase = 0;
    const size_t begin = samples(at), n = samples(decay * 7);
    for (size_t i = 0; i < n; ++i) {
        const float t = float(i) / kSampleRate;
        phase += (toHz + (fromHz - toHz) * std::exp(-t / (decay * 0.35f))) / kSampleRate;
        const float x = std::sin(kTau * phase) * std::min(t / 0.0015f, 1.0f) * std::exp(-t / decay) * level;
        out[begin + i] += {x, x};
    }
}

struct Mode {
    float hz, decay, level;
};
// The ringing of a struck object.
void addModes(Sample& out, Random& random, float at, std::span<const Mode> modes, float pitch, float level) {
    for (const Mode& m : modes) {
        const float hz = m.hz * pitch * random.range(0.985f, 1.015f), gain = m.level * level * random.range(0.6f, 1.2f);
        const float side = random.range(-0.5f, 0.5f), phase = random.unit();
        reserve(out, at + m.decay * 7);
        const size_t begin = samples(at), n = samples(m.decay * 7);
        for (size_t i = 0; i < n; ++i) {
            const float t = float(i) / kSampleRate;
            out[begin + i] += pan(std::sin(kTau * (hz * t + phase)) * std::min(t / 0.0006f, 1.0f) * std::exp(-t / m.decay) * gain, side);
        }
    }
}

// Loose grit moving under a shoe: many tiny clicks that thin out.
void addGrit(Sample& out, Random& random, float at, float length, float hz, float level) {
    reserve(out, at + length + 0.05f);
    Filter filter(hz, 1.1f);
    const size_t begin = samples(at), n = samples(length + 0.05f);
    float grain = 0, side = 0;
    for (size_t i = 0; i < n; ++i) {
        const float t = float(i) / kSampleRate / length;
        if (t < 1 && random.unit() < 0.022f * (1 - t)) grain = random.range(0.3f, 1), side = random.range(-0.6f, 0.6f);
        grain *= 0.985f;
        out[begin + i] += pan(filter(random.noise() * grain).band * level, side);
    }
}

constexpr Mode kMetal[] = {{212, 0.11f, 0.5f}, {487, 0.16f, 0.42f}, {811, 0.13f, 0.32f}, {1379, 0.1f, 0.22f},
                           {2143, 0.07f, 0.16f}, {3271, 0.05f, 0.1f}, {4890, 0.03f, 0.06f}};
constexpr Mode kGlass[] = {{640, 0.03f, 0.3f}, {1730, 0.05f, 0.3f}, {2890, 0.045f, 0.26f}, {4310, 0.035f, 0.18f}, {6120, 0.025f, 0.1f}};
constexpr Mode kWood[] = {{138, 0.045f, 0.8f}, {251, 0.04f, 0.65f}, {437, 0.03f, 0.4f}, {792, 0.02f, 0.22f}, {1310, 0.012f, 0.12f}};

// One contact of a shoe. `weight` 1 is a normal step.
void addFoot(Sample& out, Random& random, bhop::bmap::SurfaceKind kind, float at, float weight) {
    const float pitch = random.range(0.92f, 1.08f) / std::pow(weight, 0.25f);
    using enum bhop::bmap::SurfaceKind;
    switch (kind) {
        case Stone:
            addThud(out, at, 150 * pitch, 72 * pitch, 0.028f, 0.55f * weight);
            addNoise(out, random, at, 340 * pitch, 0.9f, 0.022f, 0.9f * weight);
            addNoise(out, random, at, 2600 * pitch, 0.8f, 0.007f, 0.35f * weight);
            addGrit(out, random, at + 0.012f, 0.07f, 3400 * pitch, 0.5f * weight);
            break;
        case Metal:
            addThud(out, at, 170 * pitch, 95 * pitch, 0.03f, 0.35f * weight);
            addNoise(out, random, at, 520 * pitch, 0.8f, 0.018f, 0.5f * weight);
            addModes(out, random, at, kMetal, pitch, 0.3f * weight);
            addNoise(out, random, at, 3900 * pitch, 0.8f, 0.006f, 0.25f * weight);
            break;
        case Glass:
            addThud(out, at, 190 * pitch, 120 * pitch, 0.022f, 0.35f * weight);
            addNoise(out, random, at, 900 * pitch, 0.9f, 0.012f, 0.5f * weight);
            addModes(out, random, at, kGlass, pitch, 0.22f * weight);
            addNoise(out, random, at, 5200 * pitch, 0.9f, 0.004f, 0.2f * weight);
            break;
        case Wood:
            addNoise(out, random, at, 280 * pitch, 1.0f, 0.02f, 0.45f * weight);
            addModes(out, random, at, kWood, pitch, 0.6f * weight);
            addNoise(out, random, at, 1900 * pitch, 0.8f, 0.006f, 0.25f * weight);
            break;
    }
}

Sample makeStep(Random& random, bhop::bmap::SurfaceKind kind) {
    Sample out;
    addFoot(out, random, kind, 0, 1);
    addFoot(out, random, kind, random.range(0.055f, 0.085f), random.range(0.35f, 0.5f));  // heel, then toe
    normalise(out, 0.8f);
    fadeEdges(out, 0.0004f, 0.02f);
    return out;
}

Sample makeLanding(Random& random, bhop::bmap::SurfaceKind kind) {
    Sample out;
    addFoot(out, random, kind, 0, 1.5f);
    addFoot(out, random, kind, random.range(0.012f, 0.024f), 1.2f);  // the other foot
    addNoise(out, random, 0.01f, 700, 0.6f, 0.05f, 0.18f, 0.012f);    // clothes
    addGrit(out, random, 0.03f, 0.12f, 2600, 0.25f);
    normalise(out, 0.85f);
    fadeEdges(out, 0.0004f, 0.03f);
    return out;
}

Sample makeJump(Random& random) {
    Sample out;
    addNoise(out, random, 0, 260 * random.range(0.9f, 1.1f), 0.9f, 0.026f, 0.6f, 0.003f);  // pushing off
    addGrit(out, random, 0, 0.05f, 2300 * random.range(0.9f, 1.1f), 0.35f);
    // A short rush of cloth and air that rises as the body goes up.
    const float length = 0.2f;
    reserve(out, length);
    Filter left, right;
    for (size_t i = 0; i < samples(length); ++i) {
        const float t = float(i) / float(samples(length));
        const float hz = 500 + 900 * t;
        left.set(hz, 0.8f), right.set(hz * 1.1f, 0.8f);
        const float envelope = 0.3f * std::sin(std::numbers::pi_v<float> * std::pow(t, 0.55f));
        out[i] += Stereo{left(random.noise()).band, right(random.noise()).band} * envelope;
    }
    normalise(out, 0.6f);
    fadeEdges(out, 0.001f, 0.02f);
    return out;
}

struct Note {
    float at, midi, level;
};
Sample bells(std::initializer_list<Note> notes, float decay, float peak) {
    Sample out;
    float side = -0.25f;
    for (const auto [at, midi, level] : notes) {
        addBell(out, at, midi, level, decay, side);
        side = -side;
    }
    normalise(out, peak);
    fadeEdges(out, 0.001f, 0.05f);
    return out;
}

Sample makeReset(Random& random) {
    Sample out;
    const float length = 0.34f;
    reserve(out, length);
    Filter left, right;
    for (size_t i = 0; i < out.size(); ++i) {
        const float t = float(i) / float(out.size());
        const float hz = 300 * std::pow(8.0f, t);
        left.set(hz, 1.6f), right.set(hz * 1.07f, 1.6f);
        const float envelope = std::pow(t, 1.6f) * std::min((1 - t) * 14, 1.0f);
        out[i] = Stereo{left(random.noise()).band, right(random.noise()).band} * envelope;
    }
    normalise(out, 0.4f);
    fadeEdges(out, 0.002f, 0.01f);
    return out;
}

Sample makeTick(Random& random, float hz, float decay, float peak) {
    Sample out;
    const Mode modes[] = {{hz, decay, 1}, {hz * 2.41f, decay * 0.5f, 0.35f}};
    addModes(out, random, 0, modes, 1, 0.5f);
    addNoise(out, random, 0, hz * 3, 0.8f, 0.003f, 0.35f);
    normalise(out, peak);
    fadeEdges(out, 0.0005f, 0.01f);
    return out;
}

}  // namespace

float noteHz(float midi) { return 440 * std::exp2((midi - 69) / 12); }

void addBell(Sample& out, float at, float midi, float level, float decay, float position) {
    const float hz = noteHz(midi);
    reserve(out, at + decay * 6);
    const size_t begin = samples(at), n = samples(decay * 6);
    for (size_t i = 0; i < n; ++i) {
        const float t = float(i) / kSampleRate;
        const float attack = std::min(t / 0.004f, 1.0f);
        // Two pairs of modulated sines: a warm body and a brighter strike that fades first.
        const float body = std::sin(kTau * hz * t + 0.9f * std::exp(-t / (decay * 0.5f)) * std::sin(kTau * hz * 2 * t));
        const float strike = std::sin(kTau * hz * 2.003f * t + 1.4f * std::exp(-t / 0.09f) * std::sin(kTau * hz * 5.02f * t));
        const float x = body * std::exp(-t / decay) + 0.28f * strike * std::exp(-t / (decay * 0.35f));
        const float drift = 0.15f * std::sin(kTau * 0.7f * t + midi);
        out[begin + i] += pan(x * attack * level, position + drift);
    }
}

SoundBank makeSounds() {
    SoundBank bank;
    Random random(20261223);
    for (int s = 0; s < kSurfaces; ++s)
        for (int v = 0; v < kVariations; ++v) {
            bank.step[size_t(s)][size_t(v)] = makeStep(random, bhop::bmap::SurfaceKind(s));
            bank.land[size_t(s)][size_t(v)] = makeLanding(random, bhop::bmap::SurfaceKind(s));
        }
    for (Sample& j : bank.jump) j = makeJump(random);

    addThud(bank.thump, 0, 110, 42, 0.09f, 1);
    addNoise(bank.thump, random, 0, 120, 0.8f, 0.05f, 0.5f, 0.004f);
    normalise(bank.thump, 0.9f);
    fadeEdges(bank.thump, 0.0005f, 0.05f);

    // Everything tuned sits in D major pentatonic, like the music, so they never clash.
    bank.start = bells({{0, 74, 0.7f}}, 0.25f, 0.35f);
    bank.checkpoint = bells({{0, 74, 0.8f}, {0.09f, 81, 0.8f}}, 0.55f, 0.5f);
    bank.checkpointAhead = bells({{0, 74, 0.8f}, {0.08f, 78, 0.7f}, {0.16f, 81, 0.8f}}, 0.6f, 0.5f);
    bank.checkpointBehind = bells({{0, 74, 0.8f}, {0.1f, 71, 0.7f}}, 0.5f, 0.42f);
    bank.finish = bells({{0, 62, 0.7f}, {0.07f, 69, 0.7f}, {0.14f, 74, 0.7f}, {0.21f, 78, 0.6f}, {0.28f, 81, 0.7f}}, 1.1f, 0.62f);
    bank.personalBest = bells({{0, 62, 0.7f}, {0.07f, 69, 0.6f}, {0.14f, 74, 0.6f}, {0.21f, 78, 0.6f}, {0.28f, 81, 0.7f},
                                {0.46f, 86, 0.6f}, {0.53f, 88, 0.45f}, {0.6f, 90, 0.5f}, {0.74f, 93, 0.45f}}, 1.4f, 0.68f);
    bank.save = bells({{0, 81, 0.6f}, {0.06f, 86, 0.5f}}, 0.18f, 0.3f);
    bank.reset = makeReset(random);
    bank.menuMove = makeTick(random, 1180, 0.012f, 0.16f);
    bank.menuAdjust = makeTick(random, 1560, 0.009f, 0.14f);
    bank.menuSelect = bells({{0, 69, 0.8f}, {0.045f, 76, 0.7f}}, 0.14f, 0.36f);
    bank.menuBack = bells({{0, 71, 0.8f}, {0.05f, 66, 0.7f}}, 0.12f, 0.3f);
    return bank;
}

}  // namespace strafe::audio
