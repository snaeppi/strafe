#include "game/clock.h"

#include "game/frame_stats.h"
#include "tests/check.h"

using namespace strafe;

TEST(ticks_keep_up_with_time) {
    TickClock clock(0.01);
    clock.resume(5);
    int ticks = 0;
    for (int frame = 1; frame <= 1200; ++frame) ticks += clock.advance(5 + frame / 120.0 + 1e-9);
    CHECK(ticks == 1000);
}

TEST(tick_times_are_evenly_spaced_and_in_the_past) {
    TickClock clock(0.015);
    clock.resume(0);
    double last = 0;
    for (int frame = 1; frame < 500; ++frame) {
        const double now = frame / 120.0;
        const int due = clock.advance(now);
        for (int i = 0; i < due; ++i) {
            CHECK_NEAR(clock.tickTime(i) - last, 0.015, 1e-9);
            CHECK(clock.tickTime(i) <= now + 1e-9);
            last = clock.tickTime(i);
        }
        CHECK_NEAR(clock.alpha(), (now - last) / 0.015, 1e-4);
    }
}

TEST(motion_is_even_when_ticks_and_frames_disagree) {
    // A body moving one unit per tick must move the same distance in every frame.
    TickClock clock(0.015);
    clock.resume(0);
    double position = 0, last = 0;
    for (int frame = 1; frame < 1000; ++frame) {
        position += clock.advance(frame / 120.0);
        const double shown = position - 1 + clock.alpha();
        if (frame > 2) CHECK_NEAR(shown - last, 1 / 120.0 / 0.015, 1e-5);
        last = shown;
    }
}

TEST(stall_does_not_spiral) {
    TickClock clock(0.01);
    clock.resume(0);
    clock.advance(0.05);
    const int burst = clock.advance(3);
    CHECK(burst <= int(TickClock::kMaxCatchUp / 0.01) + 1);
    CHECK(burst >= int(TickClock::kMaxCatchUp / 0.01) - 1);
    // The next frame is back to normal: nothing is owed.
    CHECK(clock.advance(3 + 1 / 120.0) <= 1);
}

TEST(resume_after_pause_owes_nothing) {
    TickClock clock(0.015);
    clock.resume(0);
    clock.advance(1);
    clock.resume(100);
    CHECK(clock.advance(100.001) == 0);
    CHECK_NEAR(clock.alpha(), 0.001 / 0.015, 1e-4);
}

TEST(missed_refreshes_are_counted) {
    std::vector<FrameRecord> frames;
    double t = 10;
    for (int i = 0; i < 101; ++i) {
        frames.push_back({.cpuMs = 1, .gpuMs = i == 50 ? 9.0 : 5.0, .sampled = t - 0.012, .presented = t});
        t += (i == 50 ? 3 : 1) / 120.0;  // one frame stays up for three refreshes
    }
    const FrameReport r = summarise(frames, 1 / 120.0);
    CHECK(r.missed == 2);
    CHECK_NEAR(r.missedShare, 2.0 / 102, 1e-9);
    CHECK_NEAR(r.overBudgetShare, 1.0 / 101, 1e-9);
    CHECK_NEAR(r.interval.p50, 8.333, 0.001);
    CHECK_NEAR(r.interval.max, 25, 0.001);
    CHECK_NEAR(r.gpu.p99, 5, 1e-9);
    CHECK_NEAR(r.inputAge.p99, 12, 1e-6);
}
