#include "game/frame_stats.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <numeric>

namespace strafe {

Percentiles percentiles(std::vector<double> samples) {
    if (samples.empty()) return {};
    std::ranges::sort(samples);
    const auto at = [&](double p) { return samples[size_t(std::ceil(p * double(samples.size()))) - 1]; };
    return {at(0.5), at(0.9), at(0.99), at(0.999), samples.back(),
            std::accumulate(samples.begin(), samples.end(), 0.0) / double(samples.size())};
}

FrameReport summarise(const std::vector<FrameRecord>& frames, double refresh) {
    FrameReport r;
    r.frames = frames.size();
    std::vector<double> cpu, gpu, interval, age;
    size_t over = 0, refreshes = 0;
    double last = 0;
    for (const FrameRecord& f : frames) {
        cpu.push_back(f.cpuMs);
        gpu.push_back(f.gpuMs);
        over += std::max(f.cpuMs, f.gpuMs) > refresh * 1000;
        if (f.presented <= 0) {
            ++r.neverShown;
            continue;
        }
        age.push_back((f.presented - f.sampled) * 1000);
        r.late += f.presented - f.target > refresh / 2;
        if (last > 0) {
            interval.push_back((f.presented - last) * 1000);
            const auto passed = size_t(std::max(1.0, std::round((f.presented - last) / refresh)));
            refreshes += passed;
            r.missed += passed - 1;
        }
        last = f.presented;
    }
    r.cpu = percentiles(std::move(cpu));
    r.gpu = percentiles(std::move(gpu));
    r.interval = percentiles(std::move(interval));
    r.inputAge = percentiles(std::move(age));
    r.missedShare = refreshes ? double(r.missed) / double(refreshes) : 0;
    r.overBudgetShare = r.frames ? double(over) / double(r.frames) : 0;
    return r;
}

std::string timeline(const std::vector<FrameRecord>& frames) {
    std::string text = "target,woke,sampled,committed,finished,presented,gpu,cpu\n";
    for (const FrameRecord& f : frames) {
        char line[200];
        const auto ms = [&](double time) { return time > 0 ? (time - frames.front().target) * 1000 : NAN; };
        std::snprintf(line, sizeof line, "%.3f,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f\n", ms(f.target), ms(f.woke), ms(f.sampled), ms(f.committed),
                      ms(f.finished), ms(f.presented), f.gpuMs, f.cpuMs);
        text += line;
    }
    return text;
}

}  // namespace strafe
