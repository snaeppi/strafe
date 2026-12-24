// Renders a map without a window.
//
//   shot map.bmap --eye x y z --yaw a --pitch b [options] -o out.png
//   shot map.bmap --views cameras.csv [options] -o folder
//   shot map.bmap --bench cameras.csv [options] [-o times.csv]
//
// Options: --fov f, --size w h, --time seconds, --headroom h, --exposure stops, --no-bloom,
//          --ghost x y z yaw, --adapt (exposure adjusts to dark places, as in the game)
// Cameras: one "x,y,z,yaw,pitch[,fov[,name]]" per line. --views writes name.png for each.
// Bench: -o writes the GPU milliseconds of each camera, one line per run. --in-flight n frames overlap on the GPU (default 1),
//        --hz f paces submission like a display does, --repeat n runs the path n times and keeps the
//        fastest time of each camera, for machines that are busy with other work.
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <mutex>
#include <numeric>
#include <optional>
#include <sstream>
#include <thread>

#include "diagnostics.h"
#include "offscreen.h"

using namespace bhop;
using Clock = std::chrono::steady_clock;

namespace {

struct Options {
    std::string map, output, bench, views;
    uint32_t width = 1512, height = 982;
    Shot shot;
    int inFlight = 1, repeat = 1;
    double hz = 0;
};

[[noreturn]] void usage(const std::string& problem) {
    std::fprintf(stderr, "%s\n"
        "usage: shot map.bmap --eye x y z --yaw a --pitch b [--fov f] [--size w h] [--time s] [--headroom h]\n"
        "            [--exposure stops] [--no-bloom] [--ghost x y z yaw] [--adapt] -o out.png\n"
        "       shot map.bmap --views cameras.csv [options] -o folder\n"
        "       shot map.bmap --bench cameras.csv [--size w h] [--in-flight n] [--hz f] [--repeat n] [-o times.csv]\n", problem.c_str());
    std::exit(2);
}

Options parse(int argc, char** argv) {
    Options options;
    int i = 1;
    const auto text = [&]() -> std::string {
        if (i >= argc) usage("missing value after " + std::string(argv[argc - 1]));
        return argv[i++];
    };
    const auto number = [&] {
        const std::string value = text();
        char* end = nullptr;
        const double result = std::strtod(value.c_str(), &end);
        if (value.empty() || *end) usage("not a number: " + value);
        return result;
    };
    const auto vector = [&] {
        const float x = float(number()), y = float(number()), z = float(number());
        return Vec3{x, y, z};
    };
    while (i < argc) {
        const std::string argument = argv[i++];
        if (argument == "--eye") options.shot.view.eye = vector();
        else if (argument == "--yaw") options.shot.view.yaw = float(number());
        else if (argument == "--pitch") options.shot.view.pitch = float(number());
        else if (argument == "--roll") options.shot.view.roll = float(number());
        else if (argument == "--fov") options.shot.view.fovY = float(number());
        else if (argument == "--size") { options.width = uint32_t(number()); options.height = uint32_t(number()); }
        else if (argument == "--time") options.shot.view.time = number();
        else if (argument == "--headroom") options.shot.settings.edrHeadroom = float(number());
        else if (argument == "--exposure") options.shot.settings.exposureStops = float(number());
        else if (argument == "--adapt") options.shot.adapt = true;
        else if (argument == "--no-bloom") options.shot.settings.bloom = false;
        else if (argument == "--ghost") { options.shot.ghost.origin = vector(); options.shot.ghost.yaw = float(number()); options.shot.ghost.opacity = 1; }
        else if (argument == "--bench") options.bench = text();
        else if (argument == "--views") options.views = text();
        else if (argument == "--in-flight") options.inFlight = std::clamp(int(number()), 1, 3);
        else if (argument == "--repeat") options.repeat = std::max(int(number()), 1);
        else if (argument == "--hz") options.hz = number();
        else if (argument == "-o") options.output = text();
        else if (argument[0] == '-') usage("unknown option " + argument);
        else if (options.map.empty()) options.map = argument;
        else usage("more than one map");
    }
    if (options.map.empty()) usage("no map given");
    if (options.output.empty() && options.bench.empty()) usage("give -o or --bench");
    if (!options.views.empty() && !options.bench.empty()) usage("give either --views or --bench");
    if (options.width == 0 || options.height == 0 || options.width > 16384 || options.height > 16384) usage("bad size");
    return options;
}

struct Camera {
    View view;
    std::string name;
};

std::vector<Camera> readCameras(const std::string& path, const View& base) {
    std::ifstream file(path);
    if (!file) usage("cannot open " + path);
    std::vector<Camera> cameras;
    for (std::string line; std::getline(file, line);) {
        std::replace(line.begin(), line.end(), ',', ' ');
        std::istringstream fields(line);
        View view = base;
        if (!(fields >> view.eye.x >> view.eye.y >> view.eye.z >> view.yaw >> view.pitch)) continue;
        std::string name;
        if (float fov; fields >> fov) {
            view.fovY = fov;
            fields >> name;
        }
        view.time = double(cameras.size()) / 120;
        cameras.push_back({view, name.empty() ? std::to_string(cameras.size()) : name});
    }
    if (cameras.empty()) usage(path + " has no cameras");
    return cameras;
}

struct Series {
    std::vector<double> values;  // one per camera
    explicit Series(size_t cameras) : values(cameras, 1e9) {}
    // Interference from other programs only ever adds time, so the fastest run is the cleanest.
    void record(size_t camera, double ms) { values[camera] = std::min(values[camera], ms); }
    std::vector<size_t> slowest(size_t count) const {
        std::vector<size_t> order(values.size());
        std::iota(order.begin(), order.end(), size_t(0));
        std::sort(order.begin(), order.end(), [&](size_t a, size_t b) { return values[a] > values[b]; });
        order.resize(std::min(count, order.size()));
        return order;
    }
    void print(const char* name) const {
        std::vector<double> sorted;
        std::copy_if(values.begin(), values.end(), std::back_inserter(sorted), [](double v) { return v < 1e9; });
        std::sort(sorted.begin(), sorted.end());
        const auto at = [&](double quantile) { return sorted[std::min(size_t(quantile * double(sorted.size())), sorted.size() - 1)]; };
        std::printf("%-14s median %6.2f  p95 %6.2f  p99 %6.2f  max %6.2f ms\n", name, at(0.5), at(0.95), at(0.99), at(1));
    }
};

class Bench {
public:
    Bench(Renderer& renderer, id<MTLDevice> device, const Options& options)
        : renderer_(renderer), options_(options), views_(readCameras(options.bench, options.shot.view)), runs_(size_t(options.repeat), std::vector<double>(views_.size())), room_(dispatch_semaphore_create(options.inFlight)) {
        for (id<MTLTexture> __strong& target : targets_) target = newOffscreenTarget(device, options.width, options.height, MTLStorageModePrivate);
    }

    int run() {
        // The GPU raises its clock over the first frames.
        for (size_t i = 0; i < 60; ++i) render(i % views_.size(), nullptr);
        drain();
        for (std::vector<double>& run : runs_) pass(run);
        if (!options_.output.empty() && !writeRuns()) return std::fprintf(stderr, "cannot write %s\n", options_.output.c_str()), 1;
        std::printf("%zu cameras at %u x %u, %d in flight%s\n", views_.size(), options_.width, options_.height, options_.inFlight,
                    options_.hz > 0 ? ", paced" : "");
        if (options_.repeat > 1) std::printf("times are the fastest of %d runs per camera\n", options_.repeat);
        gpu_.print("GPU frame");
        cpu_.print("CPU encode");
        for (const size_t camera : gpu_.slowest(5)) {
            const View& view = views_[camera].view;
            std::printf("slowest        %6.2f ms  camera %.0f,%.0f,%.0f,%.0f,%.0f\n", gpu_.values[camera], view.eye.x, view.eye.y, view.eye.z, view.yaw, view.pitch);
        }
        const uint64_t frames = views_.size() * uint64_t(options_.repeat);
        std::printf("draws          %llu per frame\ntriangles      %llu per frame\nfailed         %llu command buffers\n",
                    draws_ / frames, triangles_ / frames, failed_);
        timePasses();
        return failed_ == 0 ? 0 : 1;
    }

private:
    // `run` receives the frame's time. Without it the frame does not count.
    void render(size_t camera, std::vector<double>* run) {
        dispatch_semaphore_wait(room_, DISPATCH_TIME_FOREVER);
        Shot shot = options_.shot;
        shot.view = views_[camera].view;
        const auto start = Clock::now();
        renderer_.draw(targets_[frame_++ % 3], nil, shot.view, shot.ghost, shot.overlay, shot.settings, [this, camera, run](const FrameStats& stats) {
            {
                std::lock_guard lock(mutex_);
                if (run) {
                    (*run)[camera] = stats.gpuMs;
                    gpu_.record(camera, stats.gpuMs);
                    draws_ += stats.draws;
                    triangles_ += stats.triangles;
                }
                failed_ += stats.failed;
            }
            dispatch_semaphore_signal(room_);
        });
        if (run) cpu_.record(camera, std::chrono::duration<double, std::milli>(Clock::now() - start).count());
    }

    void drain() {
        for (int i = 0; i < options_.inFlight; ++i) dispatch_semaphore_wait(room_, DISPATCH_TIME_FOREVER);
        for (int i = 0; i < options_.inFlight; ++i) dispatch_semaphore_signal(room_);
    }

    bool writeRuns() const {
        std::ofstream file(options_.output);
        for (const std::vector<double>& run : runs_) {
            for (size_t i = 0; i < run.size(); ++i) file << (i ? "," : "") << run[i];
            file << "\n";
        }
        return bool(file);
    }

    void pass(std::vector<double>& run) {
        const auto start = Clock::now();
        for (size_t i = 0; i < views_.size(); ++i) {
            if (options_.hz > 0) std::this_thread::sleep_until(start + std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(double(i) / options_.hz)));
            render(i, &run);
        }
        drain();
    }

    // In runs of their own, because timestamps between passes change the total.
    void timePasses() {
        auto& diagnostics = dynamic_cast<Diagnostics&>(renderer_);
        diagnostics.setPassTiming(true);
        const size_t count = views_.size();
        Series waves(count), mirror(count), scene(count), bloom(count), post(count);
        for (int run = 0; run < options_.repeat; ++run) {
            for (size_t i = 0; i < count; i += std::max<size_t>(count / 200, 1)) {
                render(i, nullptr);
                drain();
                const PassTimes times = diagnostics.passTimes();
                waves.record(i, times.wavesMs);
                mirror.record(i, times.mirrorMs);
                scene.record(i, times.mainMs);
                bloom.record(i, times.bloomMs);
                post.record(i, times.postMs);
            }
        }
        Series sum(count);
        for (size_t i = 0; i < count; ++i) sum.record(i, waves.values[i] + mirror.values[i] + scene.values[i] + bloom.values[i] + post.values[i]);
        sum.print("sum of passes");
        waves.print("  waves");
        mirror.print("  mirror");
        scene.print("  scene");
        bloom.print("  bloom");
        post.print("  post");
    }

    Renderer& renderer_;
    const Options& options_;
    std::vector<Camera> views_;
    std::vector<std::vector<double>> runs_;  // GPU milliseconds, per run and camera
    id<MTLTexture> targets_[3];
    dispatch_semaphore_t room_;
    std::mutex mutex_;  // guards everything the completion handler writes
    Series gpu_{views_.size()}, cpu_{views_.size()};
    uint64_t draws_ = 0, triangles_ = 0, failed_ = 0;
    size_t frame_ = 0;
};

}  // namespace

int main(int argc, char** argv) {
    @autoreleasepool {
        const Options options = parse(argc, argv);
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        std::string error;
        std::unique_ptr<Renderer> renderer = Renderer::create(device, kOffscreenFormat, error);
        if (!renderer) return std::fprintf(stderr, "%s\n", error.c_str()), 1;
        const auto start = Clock::now();
        if (!renderer->loadMap(options.map, error)) return std::fprintf(stderr, "%s\n", error.c_str()), 1;
        std::fprintf(stderr, "loaded in %.2f s, %.0f MB of GPU memory\n", std::chrono::duration<double>(Clock::now() - start).count(),
                     double(device.currentAllocatedSize) / (1 << 20));
        if (!options.bench.empty()) return Bench(*renderer, device, options).run();

        if (!options.views.empty()) {
            for (const Camera& camera : readCameras(options.views, options.shot.view)) {
                Shot shot = options.shot;
                shot.view = camera.view;
                const Image image = renderImage(*renderer, device, options.width, options.height, shot, error);
                if (image.pixels.empty()) return std::fprintf(stderr, "%s\n", error.c_str()), 1;
                const std::string path = options.output + "/" + camera.name + ".png";
                if (!writePng(image, path)) return std::fprintf(stderr, "cannot write %s\n", path.c_str()), 1;
            }
            return 0;
        }
        const Image image = renderImage(*renderer, device, options.width, options.height, options.shot, error);
        if (image.pixels.empty()) return std::fprintf(stderr, "%s\n", error.c_str()), 1;
        if (!writePng(image, options.output)) return std::fprintf(stderr, "cannot write %s\n", options.output.c_str()), 1;
        std::printf("wrote %s\n", options.output.c_str());
        return 0;
    }
}
