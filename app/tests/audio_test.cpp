#include <cstdlib>
#include <cstring>
#include <functional>
#include <string>

#include "audio/mixer.h"
#include "tests/check.h"

using namespace strafe::audio;

namespace {

struct Recording {
    std::vector<float> left, right;
    void add(Mixer& mixer, float seconds) {
        const size_t begin = left.size(), n = size_t(seconds * kSampleRate) / 256 * 256;
        left.resize(begin + n), right.resize(begin + n);
        for (size_t i = 0; i < n; i += 256) mixer.render(&left[begin + i], &right[begin + i], 256);
    }
    float peak(float from = 0) const {
        float p = 0;
        for (size_t i = size_t(from * kSampleRate); i < left.size(); ++i) p = std::max({p, std::abs(left[i]), std::abs(right[i])});
        return p;
    }
    float loudness(float from = 0) const {  // in decibels
        double sum = 0;
        const size_t begin = size_t(from * kSampleRate);
        for (size_t i = begin; i < left.size(); ++i) sum += double(left[i]) * double(left[i]) + double(right[i]) * double(right[i]);
        return float(10 * std::log10(sum / double(2 * (left.size() - begin)) + 1e-12));
    }
    // A click is a jump that the surrounding sound does not explain.
    float sharpest(float from, float to) const {
        float p = 0;
        for (size_t i = size_t(from * kSampleRate) + 2; i < std::min(left.size(), size_t(to * kSampleRate)); ++i)
            p = std::max(p, std::abs(left[i] - 2 * left[i - 1] + left[i - 2]));
        return p;
    }
};

constexpr Volumes kOnly(float Volumes::*level) {
    Volumes v{.master = 1, .effects = 0, .wind = 0, .music = 0, .menu = 0};
    v.*level = 1;
    return v;
}

}  // namespace

TEST(every_sound_starts_and_ends_at_silence) {
    const SoundBank bank = makeSounds();
    const auto check = [](const Sample& s) {
        CHECK(s.size() > 500);
        CHECK(std::abs(s.front().left) < 1e-6f && std::abs(s.back().left) < 1e-6f);
        for (const Stereo& x : s) CHECK(std::isfinite(x.left) && std::abs(x.left) <= 1 && std::abs(x.right) <= 1);
    };
    for (const auto& set : bank.land) for (const Sample& s : set) check(s);
    for (const Sample& s : bank.jump) check(s);
    for (const Sample* s : {&bank.thump, &bank.start, &bank.checkpoint, &bank.checkpointAhead, &bank.checkpointBehind, &bank.finish,
                            &bank.personalBest, &bank.reset, &bank.save, &bank.menuMove, &bank.menuSelect, &bank.menuBack, &bank.menuAdjust})
        check(*s);
}

TEST(output_never_reaches_full_scale) {
    Mixer mixer;
    mixer.setVolumes({1, 1, 1, 1, 1});
    Recording r;
    for (int i = 0; i < 40; ++i) {
        mixer.setScene({.speed = 3500, .surf = float(i % 3 > 0), .surfTilt = 1, .surface = bhop::bmap::SurfaceKind(i % 4), .audible = true});
        for (const Cue c : {Cue::Land, Cue::Jump, Cue::PersonalBest, Cue::Finish}) mixer.play(c, 1500);
        r.add(mixer, 0.1f);
    }
    CHECK(r.peak() < 0.99f);
    CHECK(r.peak() > 0.5f);
}

TEST(wind_and_surf_change_without_clicks) {
    for (const auto level : {&Volumes::wind, &Volumes::effects}) {
        Mixer mixer;
        mixer.setVolumes(kOnly(level));
        const auto scene = [&](float on, bool audible) {
            mixer.setScene({.speed = 2400 * on, .surf = on, .surfTilt = -1, .surface = bhop::bmap::SurfaceKind::Metal, .audible = audible});
        };
        Recording r;
        scene(1, true);
        r.add(mixer, 3);
        const float steady = r.sharpest(1, 3);
        for (int i = 0; i < 8; ++i) scene(float(i % 2), true), r.add(mixer, 0.25f);
        scene(1, false);
        r.add(mixer, 1.5f);
        CHECK(r.sharpest(3, 6.5f) <= steady * 1.25f);
        CHECK(r.peak(5.9f) < 2e-3f);  // a paused world is silent
    }
}

// Contact with a ramp colours the wind. It never drowns it, whatever the ramp is made of.
TEST(surfing_stays_below_the_wind) {
    Mixer mixer;
    const auto hear = [&](float Volumes::*mute, bhop::bmap::SurfaceKind surface, float speed) {
        Volumes volumes;
        volumes.music = volumes.*mute = 0;
        mixer.setVolumes(volumes);
        mixer.setScene({.speed = speed, .surf = 1, .surfTilt = 0, .surface = surface, .audible = true});
        Recording r;
        r.add(mixer, 7);
        return r.loudness(1);
    };
    for (const float speed : {1500.0f, 2500.0f}) {
        const float wind = hear(&Volumes::effects, {}, speed), stone = hear(&Volumes::wind, {}, speed);
        for (int i = 0; i < kSurfaces; ++i) {
            const float surf = hear(&Volumes::wind, bhop::bmap::SurfaceKind(i), speed);
            CHECK(surf < wind);
            CHECK(std::abs(surf - stone) < 2);
        }
    }
}

TEST(a_hop_is_one_soft_contact) {
    Mixer mixer;
    mixer.setVolumes(kOnly(&Volumes::effects));
    const auto hear = [&](bool land, bool jump, bhop::bmap::SurfaceKind surface) {
        mixer.setScene({.speed = 300, .surf = 0, .surfTilt = 0, .surface = surface, .audible = true});
        Recording silence, r;
        silence.add(mixer, 2);
        for (int i = 0; i < 24; ++i) {
            if (land) mixer.play(Cue::Land, 300, surface);
            r.add(mixer, 0.008f);
            if (jump) mixer.play(Cue::Jump);
            r.add(mixer, 0.7f);
        }
        return r.loudness();
    };
    const float landing = hear(true, false, {}), hop = hear(true, true, {}), jump = hear(false, true, {});
    CHECK(hop < landing + 0.8f);  // the push only trails the landing
    CHECK(jump > -60);            // but a jump from standing is heard
    for (int i = 0; i < kSurfaces; ++i) CHECK(std::abs(hear(true, false, bhop::bmap::SurfaceKind(i)) - landing) < 2.5f);
}

TEST(music_starts_softly_and_keeps_going) {
    Mixer mixer(3);
    mixer.setVolumes(kOnly(&Volumes::music));
    Recording r;
    r.add(mixer, 90);
    CHECK(r.peak() < 0.8f);
    CHECK(std::abs(r.left[0]) < 1e-3f);
    const float sharp = r.sharpest(0, 90);
    CHECK(sharp < 0.02f);
    for (int s = 6; s < 88; s += 4) {  // never drops out
        float loud = 0;
        for (size_t i = size_t(s) * 48000; i < size_t(s + 4) * 48000; ++i) loud = std::max(loud, std::abs(r.left[i]));
        CHECK(loud > 0.01f);
    }
}

TEST(stopping_fades_to_silence) {
    Mixer mixer;
    mixer.setScene({.speed = 3000, .surf = 1, .surfTilt = 0, .surface = {}, .audible = true});
    Recording r;
    r.add(mixer, 1);
    CHECK(!mixer.silent());
    mixer.setRunning(false);
    r.add(mixer, 0.4f);
    CHECK(mixer.silent());
    CHECK(r.peak(1.39f) < 1e-3f);
}

TEST(volume_zero_is_silent) {
    Mixer mixer;
    mixer.setVolumes({0, 1, 1, 1, 1});
    mixer.setScene({.speed = 3000, .surf = 1, .surfTilt = 0, .surface = {}, .audible = true});
    Recording r;
    r.add(mixer, 1);
    CHECK(r.peak(0.8f) < 1e-4f);
}
