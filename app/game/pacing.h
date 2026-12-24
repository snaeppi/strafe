#pragma once
// When to draw relative to the display. Pure rules, fed with what the display reported.
#include <algorithm>
#include <deque>

namespace strafe {

// The refresh a frame is really for. The display link sometimes names the same one twice in a row.
// Compares with what it said before, not with an earlier answer, so that nothing adds up.
inline double honestDue(double stated, double statedBefore, double refresh) {
    return stated < statedBefore + refresh / 2 ? stated + refresh : stated;
}

// How long a frame may wait before it reads the input. Later means less delay between hand and
// picture, but there are limits on both sides. Measured on an M4 Pro, a frame misses its refresh if
// it is finished less than 2 ms ahead, and the display link tends to lose its rhythm if it is
// finished before the refresh ahead of its own. Typical frames end up between the two, 4.4 ms ahead,
// because the GPU takes 0.6 ms to begin. That leaves room for one that takes 2.4 ms longer. Above
// 144 Hz the two limits are so close that the middle between them is the best there is.
//   due:      the refresh the frame is for
//   refresh:  from one refresh to the next
//   interval: from one frame to the next, the same or longer
//   cost:     what a frame takes, CPU and GPU together
inline constexpr double kLatestFinish = 0.002, kGpuBegins = 0.0006;  // seconds
inline double latestSample(double woke, double due, double refresh, double interval, double cost) {
    constexpr double kNextFrame = 1.0 / 600;
    const double aimedAhead = std::min(0.005, (refresh + kLatestFinish) / 2 + kGpuBegins);
    return std::min(due - aimedAhead - cost, woke + interval - kNextFrame);  // the next one must find the thread free
}

// The refresh to draw for, if a picture stays for several. The display link calls two refreshes ahead,
// and a frame may take longer. Then it would be shown now one refresh late, now in time. Aiming for
// the refresh after costs no more delay, and is the same for every picture.
inline double reachableDue(double woke, double due, double refresh, double cost) {
    return woke + cost + kGpuBegins + kLatestFinish > due ? due + refresh : due;
}

// What to expect of the next frame, CPU and GPU together. A busy chip takes much the same time for
// each, and the mean is right. After an easy view it needs some frames to speed up again. Recorded at
// 120 Hz was a climb from 3.6 to 7.8 ms in eight frames, which a mean follows too late. So the last
// frame counts if it took longer. A chip that can rest between frames slows down, and its times swing
// all the time. Recorded at 60 Hz were 6.5 to 12 ms for the same view. The longest of late counts then.
class FrameCost {
public:
    void add(double took, double interval) {
        const bool rests = interval > kRests;
        last_ = std::min(took, interval);  // a hiccup says nothing about the next one
        if (cost_ <= 0) cost_ = took;
        else if (rests && took > cost_) cost_ = std::min(took, interval);
        else cost_ += (took - cost_) * (rests ? 0.01 : 0.05);
    }
    double expected() const { return std::max(cost_, last_); }  // 0 if unknown

private:
    static constexpr double kRests = 0.011;  // seconds from frame to frame, a little under 100 Hz
    double cost_ = 0, last_ = 0;
};

// How many refreshes each picture stays. When the graphics chip cannot fill every one, an even rhythm
// at half the rate looks better than one that stumbles, and the delay is shorter without the queue.
// A chip with less to do slows down, so its times at half the rate say little about the full one. The
// only way to know is to try again, less and less often if it fails.
class Rhythm {
public:
    // Ask before every frame.
    //   gpu:     what the last frame took there, 0 if unknown
    //   refresh: the shortest time from one frame to the next
    int refreshesPerFrame(double now, double gpu, double refresh) {
        if (gpu <= 0) return every_;
        const double counted = std::min(gpu, 1.5 * refresh * every_);  // the first frames of a map can take very long
        mean_ = mean_ <= 0 ? counted : mean_ + (counted - mean_) * 0.05;
        const bool fits = mean_ < kFull * refresh * every_;
        if (fits != fits_) fits_ = fits, since_ = now;
        const double held = now - since_;
        if (!fits && held > (tryAgain_ > 0 ? kPatienceInTrial : kPatience) && every_ < kLongest) {
            change(every_ + 1, now);
            tryAgain_ = now + trust_;
            trust_ = std::min(2 * trust_, kLongestTrust);
        } else if (fits && every_ > 1 && now > tryAgain_) {
            change(every_ - 1, now);
        } else if (fits && every_ == 1 && held > kLongestTrust) {
            trust_ = kFirstTrust;
            tryAgain_ = 0;
        }
        return every_;
    }

private:
    static constexpr double kFull = 0.98;  // of the time there is. Up to there the queue hides what a single frame is too long
    static constexpr double kPatience = 2, kPatienceInTrial = 0.5, kFirstTrust = 4, kLongestTrust = 64;  // seconds
    static constexpr int kLongest = 4;

    void change(int every, double now) {
        every_ = every;
        mean_ = 0;
        fits_ = true;
        since_ = now;
    }

    int every_ = 1;
    double mean_ = 0, since_ = 0;
    bool fits_ = true;
    double tryAgain_ = 0;  // when, 0 if the full rate has worked so far
    double trust_ = kFirstTrust;
};

// The pictures on their way to the display. It shows one per refresh, in order. After a slow frame
// every later one therefore waits behind the one before, although it was ready in time. The display
// link usually ends that by skipping a refresh. After a few slow frames close together it often does
// not: the layer has three pictures, all of them are in use then, and the GPU has to wait for the
// display to give one back. Recorded were up to 50 late frames in a row. Leaving out a single one
// empties the queue. Nobody sees it, because the picture in the queue fills the gap.
class DisplayQueue {
public:
    explicit DisplayQueue(double refresh) : refresh_(refresh) {}

    // Ask before drawing. False means: the refresh is taken by an earlier picture, leave this one out.
    bool hasRoom(double due) const {
        if (due < slowUntil_) return true;
        double next = lastShown_ + refresh_;
        for (const Picture& p : waiting_) {
            next = std::max(next, p.due);
            while (next < p.finished + kLatestFinish) next += refresh_;
            next += refresh_;
        }
        return next < due + refresh_ / 2;
    }

    //   began: when work on the picture began
    void add(double due, double began) {
        const bool afterGap = due > lastDue_ + 1.5 * refresh_;
        waiting_.push_back({.due = due, .began = began, .afterGap = afterGap});
        lastDue_ = due;
        if (waiting_.size() > kMostWaiting) waiting_.pop_front();  // its report was lost
    }

    // Reports, each with the refresh the picture was for.
    void finished(double due, double time, double gpu) {
        for (Picture& p : waiting_)
            if (p.due == due) p.finished = time, p.ready = std::max(p.began, lastFinished_) + gpu;
        lastFinished_ = time;
    }
    void shown(double due, double time) {  // 0 if it never was
        while (!waiting_.empty() && waiting_.front().due <= due) {
            const Picture p = waiting_.front();
            waiting_.pop_front();
            if (p.due == due && time > 0) learn(p, time);
        }
        if (time > 0) lastShown_ = time;
    }

private:
    static constexpr double kOverhead = 0.002;      // a picture's time outside the GPU, at most
    static constexpr size_t kMostWaiting = 8;       // recorded were up to five, in a window
    static constexpr double kFirstTrust = 0.25, kLongestTrust = 4;  // seconds

    struct Picture {
        double due, began;
        double finished = 0;
        double ready = 0;  // when it would have been finished if the GPU never had to wait for the display
        bool afterGap;
    };

    // While the system draws over the game, or puts it in a window, it takes a refresh longer for
    // every picture. Leaving frames out does not help then. The sign is a picture that had the display
    // to itself, was not slow, and still came late. It takes two, because one can be a mere hiccup.
    void learn(const Picture& p, double time) {
        if (time < p.due + refresh_ / 2) {
            slowUntil_ = 0;
            trust_ = kFirstTrust;
            signs_ = 0;
        } else if (p.afterGap && time > slowUntil_ && p.ready > 0 && p.ready + kOverhead + kLatestFinish < p.due && ++signs_ >= 2) {
            slowUntil_ = time + trust_;
            trust_ = std::min(2 * trust_, kLongestTrust);
        }
    }

    double refresh_;
    std::deque<Picture> waiting_;
    double lastShown_ = 0, lastDue_ = 0, lastFinished_ = 0;
    double slowUntil_ = 0, trust_ = kFirstTrust;
    int signs_ = 0;
};

// When to change something in the game's window that nobody can see. After two minutes without any change
// macOS shows every picture a refresh later and leaves out a third of them, for as long as minutes. All
// that moves during a run is one layer that Metal draws, which does not count. Five of five runs were hit
// after 118 to 133 s, and none with a change every 30 s. Each change costs two or three pictures, so it
// is best made while the player is put back.
class StillWindow {
public:
    bool wantsChange(double now, bool putBack) {
        if (now - changed_ < (putBack ? kAtLeast : kAtMost)) return false;
        changed_ = now;
        return true;
    }

private:
    static constexpr double kAtLeast = 30, kAtMost = 100;  // seconds
    double changed_ = 0;
};

}  // namespace strafe
