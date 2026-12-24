#include "game/pacing.h"

#include <cmath>
#include <deque>
#include <functional>
#include <random>
#include <vector>

#include "tests/check.h"

using namespace strafe;

namespace {

constexpr double kRefresh = 1 / 120.0;
constexpr double kCpu = 0.0007;        // from reading the input until the GPU has the work
constexpr double kHandover = 0.0006;   // until the GPU begins

struct Outcome {
    int missed = 0;       // refreshes that repeated a picture
    int late = 0;         // frames shown a refresh or more after their own
    int longestLate = 0;  // in a row
    int leftOut = 0;
    int uneven = 0;       // pictures that stayed longer or shorter than the ones before
    double inputAge = 0;  // seconds, mean
    double perSecond = 0;
};

// Behaves like the display of an M4 Pro as recorded from the real app. A frame is requested 16.3 ms
// before its refresh and must be finished 2 ms ahead of it. One picture is shown per refresh, in
// order. There are three, the GPU cannot start on one before the display gave it back, which is
// 4.2 ms after another took its place, and no frame is requested while all three are waiting. The
// real one often skips a request earlier than that, so this is the bad case.
struct Display {
    std::function<bool(long)> repeats = [](long) { return false; };       // the system shows nothing new
    std::function<bool(double)> drawnOver = [](double) { return false; };  // everything takes a refresh longer
    bool leaveOut = true;  // what the queue advises
    double refresh = kRefresh;
    bool rhythm = false;  // slower than the display if its rate is too much
    int stays = 1;        // refreshes, as chosen

    Outcome play(const std::vector<double>& gpu) const {
        struct Shown { double due; long at; };
        struct Report { double at; double due; double gpu; };  // gpu is 0 in a report about the display
        DisplayQueue queue(refresh);
        Rhythm pace;
        int every = stays;
        FrameCost cost;
        std::vector<Shown> frames;
        std::vector<Report> reports;
        Outcome o;
        double gpuSeen = 0, gpuFree = 0;
        int inRow = 0;
        const auto at = [&](size_t back) { return frames.size() >= back ? frames[frames.size() - back].at : 0; };
        long drawnFor = -100;
        for (long k = 0; k < long(gpu.size()); ++k) {
            long target = k + 2;
            const double woke = double(k) * refresh + 0.0004;
            if (every > 1) target = std::lround(reachableDue(woke, double(target) * refresh, refresh, cost.expected()) / refresh);
            if (target < drawnFor + every) continue;
            const double due = double(target) * refresh;
            if (at(3) > k) continue;
            const double sampled = cost.expected() > 0 ? std::max(woke, latestSample(woke, due, refresh, refresh * every, cost.expected())) : woke;
            std::ranges::sort(reports, {}, &Report::at);
            size_t heard = 0;
            for (; heard < reports.size() && reports[heard].at + 0.0005 < sampled; ++heard) {
                const Report& r = reports[heard];
                if (r.gpu > 0) queue.finished(r.due, r.at, r.gpu), gpuSeen = r.gpu;
                else queue.shown(r.due, r.at);
            }
            reports.erase(reports.begin(), reports.begin() + long(heard));
            if (rhythm) every = stays * pace.refreshesPerFrame(sampled, gpuSeen, refresh * stays);
            if (leaveOut && !queue.hasRoom(due)) { ++o.leftOut; continue; }

            drawnFor = target;
            queue.add(due, sampled);
            const double replaced = frames.size() >= 3 ? double(at(2)) * refresh : 0;
            const double begin = std::max(sampled + kCpu + kHandover, gpuFree);
            const bool over = drawnOver(begin);
            const double finished = gpuFree = over ? std::max(begin + gpu[size_t(k)], replaced + 0.0091) : std::max(begin, replaced + refresh / 2) + gpu[size_t(k)];
            long shown = over ? std::max(long(std::ceil((finished - 0.0012) / refresh)) + 1, target + 1) : long(std::ceil((finished + 0.002) / refresh));
            shown = std::max(shown, frames.empty() ? target : at(1) + 1);  // early if it is ready
            while (repeats(shown)) ++shown;
            if (!frames.empty()) o.missed += int(shown - at(1) - 1);
            if (frames.size() > 1) o.uneven += shown - at(1) != at(1) - at(2);
            inRow = shown > target ? inRow + 1 : 0;
            o.late += inRow > 0;
            o.longestLate = std::max(o.longestLate, inRow);
            o.inputAge += double(shown) * refresh - sampled;
            frames.push_back({due, shown});
            reports.push_back({finished, due, gpu[size_t(k)]});
            reports.push_back({double(shown) * refresh, due, 0});
            if (gpuSeen > 0) cost.add(kCpu + gpuSeen, refresh * every);
        }
        o.inputAge /= double(frames.size());
        o.perSecond = double(frames.size()) / (double(gpu.size()) * refresh);
        return o;
    }
};

// As recorded on the four maps: median 5.6 ms, 99th percentile 7 ms. The cost follows what is in
// view, so it moves slowly, with a little noise on top.
std::vector<double> mapCosts(double seconds, double slowEvery = 0, double slow = 0, double refresh = kRefresh, double pixels = 1) {
    std::mt19937 random(7);
    std::normal_distribution<double> noise(0, 0.0003);
    std::vector<double> costs;
    for (int i = 0; i < int(seconds / refresh); ++i) {
        const double view = std::pow(0.5 + 0.5 * std::sin(i * refresh / 1.42), 2);
        costs.push_back((0.0052 + 0.0016 * view) * pixels + noise(random));
        if (slowEvery > 0 && i % int(slowEvery * 120) == 40) costs.back() = slow;
    }
    return costs;
}

}  // namespace

TEST(steady_frames_are_all_in_time_and_fresh) {
    const Outcome o = Display{}.play(mapCosts(120));
    CHECK(o.missed == 0 && o.late == 0 && o.leftOut == 0);
    CHECK(o.inputAge < 0.0120);  // reading the input at once would give 16.3 ms
}

TEST(a_frame_a_little_too_long_is_hidden) {
    std::vector<double> costs(1200, 0.0056);
    costs[600] = 0.0078;
    const Outcome o = Display{}.play(costs);
    CHECK(o.missed == 0 && o.late == 0);
}

TEST(a_slow_frame_costs_one_refresh_and_the_delay_is_soon_back) {
    for (const double every : {5.0, 1.0, 0.5})
        for (const double slow : {0.009, 0.012, 0.015}) {
            const int count = int(60 / every);
            const Outcome o = Display{}.play(mapCosts(60, every, slow));
            CHECK(o.missed <= count);
            CHECK(o.longestLate <= 3);
            CHECK(o.late <= 3 * count);
            CHECK(o.inputAge < 0.0125);
        }
}

TEST(a_hiccup_of_the_display_does_not_leave_it_behind) {
    const Outcome one = Display{.repeats = [](long at) { return at % 600 == 50; }}.play(mapCosts(60));
    CHECK(one.missed <= 12 && one.longestLate <= 3);
    const Outcome eleven = Display{.repeats = [](long at) { return at >= 740 && at < 751; }}.play(mapCosts(60));  // as recorded
    CHECK(eleven.missed <= 11 && eleven.longestLate <= 3);
    // The second one hits the very picture that was to end the delay.
    const Outcome two = Display{.repeats = [](long at) { return at % 600 == 50 || at % 600 == 54; }}.play(mapCosts(60));
    CHECK(two.missed <= 24 && two.longestLate <= 6);
}

TEST(steady_overload_is_not_made_worse) {
    // With frames that do not fit, the display gives three pictures back for every four refreshes.
    const Outcome o = Display{}.play(std::vector<double>(3600, 0.0095));
    CHECK(o.missed <= 3600 / 4);
    CHECK(o.inputAge < 0.0240);
}

// The built-in display has 5.94 million pixels.
constexpr double kFullHd = 0.35, kQuadHd = 0.62, k4K = 1.40;

TEST(every_rate_is_filled_when_the_frames_fit) {
    for (const double hz : {60.0, 75.0, 100.0, 120.0, 144.0, 165.0, 240.0}) {
        const double refresh = 1 / hz, pixels = hz > 165 ? kFullHd : kQuadHd;
        const Outcome o = Display{.refresh = refresh, .rhythm = true}.play(mapCosts(60, 0, 0, refresh, pixels));
        CHECK(std::abs(o.perSecond - hz) < 0.01 * hz);
        CHECK(o.uneven <= 0.01 * 60 * hz);
        CHECK(o.inputAge < 2 * refresh + 0.0005);  // reading the input at once
    }
}

TEST(a_chip_that_slows_down_between_pictures_still_has_them_ready) {
    // As recorded on a quiet Mac at 60 pictures a second: for the same view the times climb from 6.5 to
    // 12 ms within 12 frames, then the chip speeds up again.
    for (const auto& [hz, stays] : {std::pair{60.0, 1}, {120.0, 2}, {75.0, 1}}) {
        std::vector<double> costs;
        for (int i = 0; i < int(60 * hz); ++i) costs.push_back(0.0065 + 0.0055 * std::pow((i / stays % 40) / 12.0, 2) * (i / stays % 40 <= 12));
        const Outcome o = Display{.refresh = 1 / hz, .stays = stays}.play(costs);
        CHECK(o.late <= 3);
        CHECK(o.uneven <= 6);
        CHECK(o.inputAge < 0.0205);
    }
}

TEST(a_climb_after_an_easy_view_is_ready_in_time) {
    // As recorded on Eazy at 120 pictures a second. The chip rests in an easy view, and when more comes
    // into view the times climb for some frames until it is awake.
    std::vector<double> costs;
    for (int climb = 0; climb < 60; ++climb) {
        for (int i = 0; i < 50; ++i) costs.push_back(0.0036);
        for (const double ms : {3.7, 4.4, 5.2, 6.0, 6.6, 6.5, 7.0, 7.8, 3.9}) costs.push_back(ms / 1000);
        for (int i = 0; i < 50; ++i) costs.push_back(0.0036);
        for (const double ms : {4.0, 4.1, 4.2, 4.9, 5.8, 6.6, 8.2, 5.9, 6.4, 6.9, 5.7}) costs.push_back(ms / 1000);
    }
    const Outcome o = Display{}.play(costs);
    CHECK(o.missed <= 12);  // of 120 climbs. With the mean alone it is two in each
    CHECK(o.late <= 36);
    CHECK(o.inputAge < 0.0125);
}

TEST(a_faster_display_shortens_the_delay) {
    double before = 1;
    for (const double hz : {60.0, 75.0, 100.0, 120.0, 144.0, 165.0, 240.0}) {
        const double age = Display{.refresh = 1 / hz}.play(mapCosts(60, 0, 0, 1 / hz, kFullHd)).inputAge;
        CHECK(age < before);
        before = age;
    }
    CHECK(before < 0.0075);
}

TEST(frames_too_long_for_the_display_come_evenly_at_a_lower_rate) {
    for (const auto& [hz, lower] : {std::pair{144.0, 72.0}, {165.0, 82.5}, {240.0, 120.0}}) {
        const std::vector<double> costs = mapCosts(120, 0, 0, 1 / hz, hz > 200 ? 1 : k4K);
        const Outcome even = Display{.refresh = 1 / hz, .rhythm = true}.play(costs), plain = Display{.refresh = 1 / hz}.play(costs);
        CHECK(plain.uneven > 0.25 * plain.perSecond * 120);
        CHECK(even.uneven < 0.06 * even.perSecond * 120);  // while it finds out, and tries the full rate again
        const Outcome settled = Display{.refresh = 1 / hz, .stays = 2}.play(costs);
        CHECK(settled.uneven < 0.01 * settled.perSecond * 120);
        CHECK(even.perSecond > 0.98 * lower && even.perSecond < 1.1 * lower);
        CHECK(even.inputAge < plain.inputAge);
    }
}

TEST(the_full_rate_comes_back_when_the_frames_fit_again) {
    Rhythm rhythm;
    double now = 100;
    const auto play = [&](double seconds, double gpu) {
        int every = 1;
        for (const double end = now + seconds; now < end; now += every / 144.0) every = rhythm.refreshesPerFrame(now, gpu, 1 / 144.0);
        return every;
    };
    CHECK(play(5, 0.0050) == 1);
    CHECK(play(1, 0.0085) == 1);  // too slow, but perhaps not for long
    CHECK(play(2, 0.0085) == 2);
    CHECK(play(1, 0.0050) == 2);  // not at the first sign
    CHECK(play(10, 0.0050) == 1);
}

TEST(loading_a_map_does_not_slow_the_pictures_down) {
    Rhythm rhythm;
    double now = 100;
    for (int i = 0; i < 1000; ++i, now += kRefresh) CHECK(rhythm.refreshesPerFrame(now, i < 20 ? 0.120 : 0.0065, kRefresh) == 1);
}

TEST(the_built_in_display_never_leaves_its_rate) {
    // Recorded: a median of 5.9 ms and never more than 7.2 ms for long.
    const Outcome o = Display{.rhythm = true}.play(mapCosts(120, 0.5, 0.012));
    const Outcome plain = Display{}.play(mapCosts(120, 0.5, 0.012));
    CHECK(o.perSecond == plain.perSecond && o.inputAge == plain.inputAge && o.missed == plain.missed);
}

TEST(a_display_that_takes_longer_is_accepted_for_a_while) {
    // Now and then a frame is left out to see whether it is over. Nothing else may be lost.
    const auto over = [](double) { return true; };
    const Outcome fits = Display{.drawnOver = over}.play(std::vector<double>(7200, 0.0052));
    CHECK(fits.missed <= 20);
    const Outcome map = Display{.drawnOver = over}.play(mapCosts(60));
    const Outcome neverLeftOut = Display{.drawnOver = over, .leaveOut = false}.play(mapCosts(60));
    CHECK(map.missed <= neverLeftOut.missed + 20);
    const Outcome five = Display{.drawnOver = [](double t) { return t > 10 && t < 15; }}.play(mapCosts(60));
    CHECK(five.late <= (5 + 4) * 120);
    CHECK(five.leftOut <= 10);
}

TEST(a_slow_display_is_noticed_although_the_gpu_had_to_wait_for_it) {
    // Recorded while the game went full screen. All three pictures were in use, so even one that had
    // a refresh to itself finished late. It was taken for a slow frame, and one frame in four was
    // left out for two seconds.
    struct Frame { int due; double sampled, finished, gpu; int shown; };  // milliseconds from the due refresh
    constexpr Frame kFrames[] = {{219, -12.5, 1.1, 7.5, 220}, {220, -12.5, 0.3, 6.3, 222}, {221, -11.8, -1.5, 6.4, 223},
                                 {223, -12.5, 0.3, 6.3, 224}, {224, -11.9, 1.2, 6.2, 226}, {225, -11.8, -0.5, 6.7, 227}};
    const auto roomFor = [&](int next) {
        DisplayQueue queue(kRefresh);
        const double now = next * kRefresh - 0.012;
        std::vector<std::pair<double, std::function<void()>>> reports;
        for (const Frame& f : kFrames) {
            const double due = f.due * kRefresh, began = due + f.sampled * 0.001, finished = due + f.finished * 0.001, shown = f.shown * kRefresh;
            reports.push_back({began, [&queue, due, began] { queue.add(due, began); }});
            reports.push_back({finished, [&queue, due, finished, f] { queue.finished(due, finished, f.gpu * 0.001); }});
            reports.push_back({shown + 0.0004, [&queue, due, shown] { queue.shown(due, shown); }});
        }
        std::ranges::sort(reports, {}, [](const auto& r) { return r.first; });
        for (const auto& [time, report] : reports)
            if (time < now) report();
        return queue.hasRoom(next * kRefresh);
    };
    CHECK(!roomFor(222));  // after one sign
    CHECK(roomFor(226));   // after two
}

TEST(a_slow_display_is_noticed_from_a_window_too) {
    // Recorded in a window: a frame is requested three refreshes ahead and shown one refresh late, so
    // four pictures are on their way at once. One frame in five was left out for as long as it lasted.
    DisplayQueue queue(kRefresh);
    std::deque<double> onTheirWay;
    int leftOut = 0;
    for (int i = 0; i < 12 * 120; ++i) {
        const double due = i * kRefresh, now = due - 0.0182;
        for (; !onTheirWay.empty() && onTheirWay.front() + kRefresh < now; onTheirWay.pop_front())
            queue.shown(onTheirWay.front(), onTheirWay.front() + kRefresh);
        if (!queue.hasRoom(due)) { ++leftOut; continue; }
        queue.add(due, now);
        queue.finished(due, due - 0.0105, 0.0065);
        onTheirWay.push_back(due);
    }
    CHECK(leftOut <= 12);
}

TEST(a_refresh_named_twice_counts_as_the_next_one) {
    constexpr double r = 1 / 120.0;
    const auto dues = [](std::vector<int> stated) {
        std::vector<int> due;
        for (size_t i = 1; i < stated.size(); ++i) due.push_back(int(std::lround(honestDue(stated[i] * r, stated[i - 1] * r, r) / r)));
        return due;
    };
    CHECK((dues({600, 601, 601, 603, 604}) == std::vector<int>{601, 602, 603, 604}));  // then one left out
    CHECK((dues({600, 601, 601, 602, 603}) == std::vector<int>{601, 602, 602, 603}));  // then on at the shorter pace: no drift
    CHECK((dues({600, 603, 604}) == std::vector<int>{603, 604}));
}

TEST(lost_reports_do_not_stop_the_pictures) {
    DisplayQueue queue(kRefresh);
    for (int i = 0; i < 1000; ++i) {
        CHECK(queue.hasRoom((i + 2) * kRefresh));
        queue.add((i + 2) * kRefresh, i * kRefresh);
    }
}

TEST(the_window_never_stays_still_for_two_minutes) {
    // Checked every 5 s like in the app. Falls every `falls` seconds, 0 for never.
    const auto changes = [](int falls) {
        StillWindow window;
        std::vector<int> at;
        window.wantsChange(1000, false);
        for (int s = 1; s <= 1200; ++s) {
            const bool putBack = falls > 0 && s % falls == 0;
            if ((putBack || s % 5 == 0) && window.wantsChange(1000 + s, putBack)) at.push_back(s);
        }
        return at;
    };
    for (const int falls : {0, 7, 45, 90, 130}) {
        const std::vector<int> at = changes(falls);
        for (size_t i = 0; i < at.size(); ++i) {
            const int still = at[i] - (i > 0 ? at[i - 1] : 0);
            CHECK(still >= 30 && still <= 105);
            if (falls > 0 && falls < 100) CHECK(at[i] % falls == 0);  // never in the middle of a run
        }
        CHECK(at.size() >= 11);
    }
}
