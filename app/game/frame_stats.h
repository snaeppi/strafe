#pragma once
// Frame timing measurements for the benchmark and the soak run.
#include <cstdint>
#include <string>
#include <vector>

namespace strafe {

struct Percentiles {
    double p50 = 0, p90 = 0, p99 = 0, p999 = 0, max = 0, mean = 0;
};
Percentiles percentiles(std::vector<double> samples);

struct FrameRecord {
    double cpuMs = 0;  // from waking up to handing the frame to the GPU, without idle waiting
    double gpuMs = 0;
    // Moments on the system clock, in seconds.
    double target = 0;     // when the display was going to show it
    double woke = 0;       // the display asked for it
    double sampled = 0;    // the input was read
    double committed = 0;  // handed to the GPU
    double finished = 0;   // the GPU was done
    double presented = 0;  // light on the display, 0 if it was never shown
};

struct FrameReport {
    size_t frames = 0;
    Percentiles cpu, gpu, interval, inputAge;
    size_t missed = 0;         // display refreshes that repeated the previous frame
    size_t neverShown = 0;
    size_t late = 0;           // frames shown after their target refresh. Smooth, but with more delay
    double missedShare = 0;    // of all refreshes
    double overBudgetShare = 0;  // frames whose CPU or GPU work took longer than one refresh
};
FrameReport summarise(const std::vector<FrameRecord>& frames, double refresh);
// Every frame as a line of comma-separated values, times in milliseconds since the first target.
std::string timeline(const std::vector<FrameRecord>& frames);

}  // namespace strafe
