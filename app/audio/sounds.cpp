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

float hump(float x) { return x <= 0 || x >= 1 ? 0 : 0.5f - 0.5f * std::cos(kTau * x); }

// The dull part of a contact: a push of `width` seconds against something heavy and well damped.
void addWeight(Sample& out, float at, float width, float hz, float q, float level) {
    constexpr float kLength = 0.34f;
    reserve(out, at + kLength + 0.01f);
    Filter body(hz, q);
    LowPass soft(hz * 4);
    for (size_t i = 0, begin = samples(at); i < samples(kLength); ++i) {
        const float x = soft(body(hump(float(i) / samples(width))).band) * level;
        out[begin + i] += {x, x};
    }
}

// The audible part: noise that lasts as long as the sole presses, coloured by a few broad resonances
// at random places between `from` and `to`. No two contacts are alike.
struct Colour {
    float from, to, tilt;
    int count;
    float q;
};
void addPress(Sample& out, Random& random, float at, float rise, float fall, Colour c, float level) {
    const float length = rise + fall * 6;
    reserve(out, at + length);
    struct Resonance {
        Filter left, right;
        float gain;
    };
    std::vector<Resonance> resonances;
    for (int i = 0; i < c.count; ++i) {
        const float hz = c.from * std::pow(c.to / c.from, (float(i) + random.unit()) / float(c.count));
        const float q = c.q * random.range(0.7f, 1.4f), right = hz * random.range(0.96f, 1.04f);
        resonances.push_back({Filter(hz, q), Filter(right, q), std::pow(hz / c.from, -c.tilt) * random.range(0.45f, 1.3f)});
    }
    Wander uneven(60);
    for (size_t i = 0, begin = samples(at); i < samples(length); ++i) {
        const float t = float(i) / kSampleRate;
        const float shape = t < rise ? hump(t / rise * 0.5f) : std::exp(-(t - rise) / fall);
        const float envelope = level * shape * std::exp(0.5f * uneven(random));
        const float shared = random.noise(), left = shared + 0.35f * random.noise(), right = shared + 0.35f * random.noise();
        Stereo x;
        for (Resonance& r : resonances) x += Stereo{r.left(left).band, r.right(right).band} * r.gain;
        out[begin + i] += x * envelope;
    }
}

// The first echoes of the place. Without them a contact sounds as if it happened inside the head.
void addEchoes(Sample& out, Random& random, float level) {
    const Sample dry = out;
    reserve(out, float(dry.size()) / kSampleRate + 0.06f);
    for (const float at : {0.0073f, 0.0127f, 0.0211f, 0.0334f, 0.047f}) {
        LowPass left(2400 - at * 30000), right(2400 - at * 30000);
        const size_t toLeft = samples(at * random.range(0.9f, 1.1f)), toRight = samples(at * random.range(0.95f, 1.2f));
        const float gain = level * std::exp(-at / 0.03f);
        for (size_t i = 0; i < dry.size(); ++i) {
            if (i + toLeft < out.size()) out[i + toLeft].left += left(dry[i].left) * gain;
            if (i + toRight < out.size()) out[i + toRight].right += right(dry[i].right) * gain;
        }
    }
}

void soften(Sample& out, float hz) {
    LowPass left(hz), right(hz);
    for (Stereo& s : out) s = {left(s.left), right(s.right)};
}

constexpr Mode kMetal[] = {{212, 0.11f, 0.5f}, {487, 0.16f, 0.42f}, {811, 0.13f, 0.32f}, {1379, 0.1f, 0.22f},
                           {2143, 0.07f, 0.16f}, {3271, 0.05f, 0.1f}, {4890, 0.03f, 0.06f}};
constexpr Mode kGlass[] = {{640, 0.03f, 0.3f}, {1730, 0.05f, 0.3f}, {2890, 0.045f, 0.26f}, {4310, 0.035f, 0.18f}, {6120, 0.025f, 0.1f}};
constexpr Mode kWood[] = {{138, 0.045f, 0.8f}, {251, 0.04f, 0.65f}, {437, 0.03f, 0.4f}, {792, 0.02f, 0.22f}, {1310, 0.012f, 0.12f}};

// A soft rubber sole. Stone only takes the contact, the other surfaces also answer a little.
Sample makeLanding(Random& random, bhop::bmap::SurfaceKind kind, float size, float gap) {
    Sample out;
    addWeight(out, 0, 0.012f, 95 * size, 1.1f, 1.1f);
    addPress(out, random, 0, 0.003f, 0.016f, {190 * size, 1500, 0.75f, 6, 2.2f}, 0.9f);
    addPress(out, random, gap, 0.005f, 0.02f, {160 * size, 1100, 0.8f, 5, 2}, 0.5f);  // the other foot
    using enum bhop::bmap::SurfaceKind;
    switch (kind) {
        case Stone: break;
        case Metal: addModes(out, random, 0, kMetal, size, 0.12f); break;
        case Glass: addModes(out, random, 0, kGlass, size, 0.12f); break;
        case Wood: addModes(out, random, 0, kWood, size, 0.2f); break;
    }
    addEchoes(out, random, 0.3f);
    soften(out, 2600);
    normalise(out, 0.8f);
    fadeEdges(out, 0.0008f, 0.03f);
    return out;
}

// The sole leaving the ground again.
Sample makeJump(Random& random, float size) {
    Sample out;
    addPress(out, random, 0, 0.012f, 0.022f, {200 * size, 1300, 0.8f, 5, 2}, 0.8f);
    addEchoes(out, random, 0.3f);
    soften(out, 2200);
    normalise(out, 0.8f);
    fadeEdges(out, 0.0008f, 0.03f);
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
    for (size_t s = 0; s < kSurfaces; ++s) {
        Random foot(20261226 + uint32_t(s));
        for (size_t v = 0; v < kVariations; ++v) {
            const float size = foot.range(0.93f, 1.07f), gap = foot.range(0.016f, 0.03f);
            bank.land[s][v] = makeLanding(foot, bhop::bmap::SurfaceKind(s), size, gap);
            if (s == 0) bank.jump[v] = makeJump(foot, size);
        }
    }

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
