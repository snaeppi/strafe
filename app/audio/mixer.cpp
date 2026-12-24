#include "audio/mixer.h"

namespace strafe::audio {
namespace {

constexpr int kControlInterval = 32;
constexpr float kFullWindSpeed = 2800;

float decibels(float db) { return std::pow(10.0f, db / 20); }

// Volume sliders feel even when the level grows with the square of the position.
float taper(float slider) { return slider * slider; }

float rise(float x, float from, float to) { return std::clamp((x - from) / (to - from), 0.0f, 1.0f); }

}  // namespace

Mixer::Mixer(uint32_t seed) : music_(seed), random_(seed + 7) { setVolumes({}); }

void Mixer::setVolumes(const Volumes& v) {
    master_ = taper(v.master);
    effects_ = taper(v.effects);
    wind_ = taper(v.wind);
    musicLevel_ = taper(v.music);
    menu_ = taper(v.menu);
}

void Mixer::setScene(const Scene& s) {
    speed_ = s.speed;
    surf_ = s.surf;
    surfTilt_ = s.surfTilt;
    surface_ = uint32_t(s.surface) % kSurfaces;
    audible_ = s.audible;
}

void Mixer::play(Cue cue, float strength, bhop::bmap::SurfaceKind surface) {
    const std::lock_guard lock(writing_);
    const size_t at = written_.load(std::memory_order_relaxed);
    if (at - read_.load(std::memory_order_acquire) == kQueue) return;  // the audio thread is not running
    queue_[at % kQueue] = {cue, surface, strength};
    written_.store(at + 1, std::memory_order_release);
}

const Sample& Mixer::vary(const std::array<Sample, kVariations>& set) {
    lastVariation_ = (lastVariation_ + 1 + random_.below(kVariations - 1)) % kVariations;  // never the same twice
    return set[size_t(lastVariation_)];
}

void Mixer::startVoice(const Sample& sample, Bus bus, float level, float rate, float side, float send) {
    for (Voice& v : voices_) {
        if (v.sample) continue;
        v = {.sample = &sample, .position = 0, .rate = rate, .left = level * (1 - std::max(side, 0.0f)),
             .right = level * (1 + std::min(side, 0.0f)), .send = send, .bus = bus};
        return;
    }
}

void Mixer::start(const Message& m) {
    const size_t surface = size_t(m.surface) % kSurfaces;
    const float loose = random_.range(0.95f, 1.05f), level = decibels(random_.range(-1.5f, 1.5f));
    const float side = random_.range(-0.18f, 0.18f);
    switch (m.cue) {
        case Cue::Step:
            return startVoice(vary(bank_.step[surface]), Bus::World, 0.3f * level * m.strength, loose, side, 0.1f);
        case Cue::Jump:
            return startVoice(vary(bank_.jump), Bus::World, 0.26f * level, loose, side, 0.08f);
        case Cue::Land: {
            // m.strength is the impact speed. A normal hop lands at about 300.
            const float hard = rise(m.strength, 200, 1100);
            startVoice(vary(bank_.land[surface]), Bus::World, (0.24f + 0.5f * hard) * level, loose * (1 - 0.16f * hard), side, 0.12f + 0.15f * hard);
            if (hard > 0.12f) startVoice(bank_.thump, Bus::World, 0.75f * hard, 1.1f - 0.25f * hard, 0, 0.15f);
            return;
        }
        case Cue::Start: return startVoice(bank_.start, Bus::Menu, 0.5f, 1, 0, 0.25f);
        case Cue::Checkpoint: return startVoice(bank_.checkpoint, Bus::Menu, 0.7f, 1, 0, 0.35f);
        case Cue::CheckpointAhead: return startVoice(bank_.checkpointAhead, Bus::Menu, 0.7f, 1, 0, 0.35f);
        case Cue::CheckpointBehind: return startVoice(bank_.checkpointBehind, Bus::Menu, 0.7f, 1, 0, 0.35f);
        case Cue::Finish: return startVoice(bank_.finish, Bus::Menu, 0.8f, 1, 0, 0.45f);
        case Cue::PersonalBest: return startVoice(bank_.personalBest, Bus::Menu, 0.8f, 1, 0, 0.5f);
        case Cue::Reset: return startVoice(bank_.reset, Bus::Menu, 0.5f, loose, 0, 0.3f);
        case Cue::Save: return startVoice(bank_.save, Bus::Menu, 0.5f, 1, 0, 0.2f);
        case Cue::MenuMove: return startVoice(bank_.menuMove, Bus::Menu, 0.8f, loose, 0, 0.05f);
        case Cue::MenuAdjust: return startVoice(bank_.menuAdjust, Bus::Menu, 0.8f, 0.9f + 0.35f * m.strength, 0, 0.05f);
        case Cue::MenuSelect: return startVoice(bank_.menuSelect, Bus::Menu, 0.8f, 1, 0, 0.15f);
        case Cue::MenuBack: return startVoice(bank_.menuBack, Bus::Menu, 0.8f, 1, 0, 0.15f);
    }
}

Stereo Mixer::playWind(float speed) {
    const float s = std::pow(rise(speed, 230, kFullWindSpeed), 0.75f);
    const float gust = 1 + 5.5f * gust_(random_.noise());
    const float flutter = 1 + 1.8f * s * flutter_(random_.noise());
    if (control_ == 0) {
        const float move = 1 + 0.25f * (gust - 1);
        bodyLeft_.set((230 + 760 * s) * move, 0.7f), bodyRight_.set((250 + 800 * s) * move, 0.7f);
        airLeft_.set((900 + 3600 * s) * move, 0.8f), airRight_.set((960 + 3800 * s) * move, 0.8f);
        whistleLeft_.set((700 + 1500 * s) * move, 9), whistleRight_.set((760 + 1420 * s) * move, 9);
    }
    const float l = windLeft_(), r = windRight_();
    const auto side = [&](float x, Filter& body, Filter& air, Filter& whistle, LowPass& buffet) {
        return body(x).band * 1.5f * s + air(x).band * 0.95f * s * s + whistle(x).band * 0.5f * s * s * s + buffet(x) * 1.5f * s * s * flutter;
    };
    return Stereo{side(l, bodyLeft_, airLeft_, whistleLeft_, buffetLeft_), side(r, bodyRight_, airRight_, whistleRight_, buffetRight_)} *
           (gust * 0.55f);
}

Stereo Mixer::playSurf(float speed) {
    const float touching = surf_.load(std::memory_order_relaxed);
    surfAttack_ = touching > surfLevel_ ? surfAttack_ : Smooth{0.025f, surfLevel_};
    surfRelease_ = touching > surfLevel_ ? Smooth{0.11f, surfLevel_} : surfRelease_;
    surfLevel_ = touching > surfLevel_ ? surfAttack_(touching) : surfRelease_(touching);

    const uint32_t surface = surface_.load(std::memory_order_relaxed);
    float mix[kSurfaces];
    for (uint32_t i = 0; i < kSurfaces; ++i) mix[i] = surfaceMix_[i](surfLevel_ > 0.001f && i == surface ? 1.0f : 0.0f);
    const float s = std::sqrt(rise(speed, 60, 2600));
    if (surfLevel_ < 1e-4f) return {};

    const auto [stone, metal, glass, wood] = mix;
    if (control_ == 0) {
        surfLow_.set(130 + 190 * s, 0.9f);
        surfMid_.set(420 + 950 * s, 0.7f + 0.5f * metal);
        const float bright = 2300 + 2600 * s + 1500 * glass - 700 * wood;
        surfHighLeft_.set(bright, 0.8f), surfHighRight_.set(bright * 1.06f, 0.8f);
        constexpr float kMetalHz[] = {417, 743, 1187}, kGlassHz[] = {1810, 2960, 4270};
        for (size_t i = 0; i < 3; ++i) {
            metalRing_[i].set(kMetalHz[i] * (0.94f + 0.12f * s), 24);
            glassRing_[i].set(kGlassHz[i] * (0.94f + 0.12f * s), 30);
        }
    }
    const float x = hiss_.noise(), y = hiss_.noise();
    const float rough = std::clamp(0.55f + 9.0f * std::abs(grain_(hiss_.noise())), 0.0f, 1.6f);
    float ring = 0;
    for (size_t i = 0; i < 3; ++i) ring += metalRing_[i](x).band * metal * 2.4f + glassRing_[i](x).band * glass * 1.5f;
    ring += woodRing_(x).band * wood * 1.9f;
    const float body = surfLow_(x).band * 1.1f + surfMid_(x).band * 0.55f * rough + ring;
    const float level = surfLevel_ * (0.1f + 0.9f * s) * 0.6f;
    const float high = 0.26f * (stone + 0.6f * metal + 0.8f * glass + 0.4f * wood) * rough * s;
    const Stereo wide{body + surfHighLeft_(x).band * high, body + surfHighRight_(y).band * high};
    const float tilt = smoothTilt_(surfTilt_.load(std::memory_order_relaxed)) * 0.45f;
    return Stereo{wide.left * (1 - std::max(tilt, 0.0f)), wide.right * (1 + std::min(tilt, 0.0f))} * level;
}

void Mixer::render(float* left, float* right, int frames) {
    for (size_t at = read_.load(std::memory_order_relaxed); at != written_.load(std::memory_order_acquire); ++at) {
        start(queue_[at % kQueue]);
        read_.store(at + 1, std::memory_order_release);
    }
    const bool audible = audible_.load(std::memory_order_relaxed), running = running_.load(std::memory_order_relaxed);
    const float speedTarget = speed_.load(std::memory_order_relaxed);
    const float master = master_, effects = effects_, windLevel = wind_, musicLevel = musicLevel_, menu = menu_;

    for (int i = 0; i < frames; ++i) {
        const float speed = smoothSpeed_(speedTarget);
        const float world = smoothWorld_(audible ? 1.0f : 0.0f);
        const float effectsGain = smoothEffects_(effects) * world, menuGain = smoothMenu_(menu);

        Stereo dry = playWind(speed) * (smoothWind_(windLevel) * world * 0.5f);
        const Stereo surf = playSurf(speed) * effectsGain;
        dry += surf;
        Stereo send = surf * 0.12f;

        for (Voice& v : voices_) {
            if (!v.sample) continue;
            const size_t at = size_t(v.position);
            if (at + 1 >= v.sample->size()) {
                v.sample = nullptr;
                continue;
            }
            const float t = float(v.position - double(at)), gain = v.bus == Bus::World ? effectsGain : menuGain;
            const Stereo a = (*v.sample)[at], b = (*v.sample)[at + 1];
            const Stereo x{(a.left + (b.left - a.left) * t) * v.left * gain, (a.right + (b.right - a.right) * t) * v.right * gain};
            dry += x;
            send += x * v.send;
            v.position += double(v.rate);
        }
        const Stereo music = music_(energy_(audible ? rise(speed, 250, 2000) : 0.35f)) * (smoothMusic_(musicLevel) * 0.8f);
        const Stereo sum = (dry + room_(send) + music) * (smoothMaster_(master) * smoothRunning_(running ? 1.0f : 0.0f));
        const Stereo out = limiter_(sum);
        left[i] = out.left;
        right[i] = out.right;
        control_ = (control_ + 1) % kControlInterval;
    }
    silent_ = !running && smoothRunning_.value() < 1e-4f;
}

}  // namespace strafe::audio
