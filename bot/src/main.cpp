// Plays a map from start to finish through the real movement code and saves the run as a replay.
#include <charconv>
#include <cstdio>
#include <cstring>

#include "obstacle.h"
#include "pitch.h"
#include "report.h"
#include "search.h"

using namespace bhop;
using namespace bhop::bot;

namespace {

struct Arguments {
    std::string folder, output;
    float seconds = 60;
    uint64_t seed = 1;
    int threads = 6;
    bool casual = false, report = false;
};

int usage() {
    std::fputs("usage: bot <map folder> [-o out.replay] [options]\n"
               "\n"
               "Reads map.bmap and route.txt from the folder. Exit code 0: found and verified a run,\n"
               "1: no run found, the reason is on stdout, 2: wrong usage or unreadable input.\n"
               "\n"
               "  -o FILE       save the run here\n"
               "  --seconds N   how long to search, default 60. Counted in simulated ticks at the pace of six\n"
               "                threads on an M4 Pro, so that the result is the same on every machine\n"
               "  --seed N      default 1. The same seed gives the same run with any number of threads\n"
               "  --threads N   default 6\n"
               "  --casual      play like a mid-level player, to judge difficulty\n"
               "  --report      print stage times, speed along the route and the margin of every landing\n",
               stderr);
    return 2;
}

template <class T>
bool parse(const char* text, T& value, T lowest) {
    const char* const end = text + std::strlen(text);
    const auto [stop, error] = std::from_chars(text, end, value);
    return error == std::errc{} && stop == end && value >= lowest;
}

std::optional<Arguments> readArguments(int argc, char** argv) {
    Arguments a;
    for (int i = 1; i < argc; ++i) {
        const std::string option = argv[i];
        const char* const value = i + 1 < argc ? argv[i + 1] : "";
        bool good = true, tookValue = true;
        if (option == "-o") good = !(a.output = value).empty();
        else if (option == "--seconds") good = parse(value, a.seconds, 0.1f);
        else if (option == "--seed") good = parse(value, a.seed, uint64_t(0));
        else if (option == "--threads") good = parse(value, a.threads, 1) && a.threads <= 256;
        else {
            tookValue = false;
            if (option == "--casual") a.casual = true;
            else if (option == "--report") a.report = true;
            else if (!option.starts_with("-") && a.folder.empty()) a.folder = option;
            else good = false;
        }
        if (!good) return std::nullopt;
        i += tookValue;
    }
    if (a.folder.empty()) return std::nullopt;
    return a;
}

// Loads the saved file and plays it on a fresh Run.
bool verify(const std::string& path, const Course& course, const Replay& saved) {
    const std::optional<Replay> replay = loadReplay(path);
    if (!replay || replay->commands != saved.commands || replay->map != course.name() ||
        replay->preset != course.preset())
        return false;
    Run run(course.world(), preset(replay->preset));
    for (const Command& c : replay->commands) run.tick(c);
    return run.phase() == RunPhase::Finished && run.ticks() == replay->ticks;
}

}  // namespace

int main(int argc, char** argv) {
    const std::optional<Arguments> arguments = readArguments(argc, argv);
    if (!arguments) return usage();
    std::string error;
    std::optional<MapData> map = loadMap(arguments->folder + "/map.bmap", error);
    std::optional<Route> route;
    if (map) route = loadRoute(arguments->folder + "/route.txt", error);
    if (!route) {
        std::fprintf(stderr, "%s\n", error.c_str());
        return 2;
    }

    const Course course(std::move(*map), std::move(*route));
    Options options;
    options.skill = arguments->casual ? casualSkill() : cleanSkill();
    options.seconds = arguments->seconds;
    options.seed = arguments->seed;
    options.threads = arguments->threads;
    options.log = [](const std::string& line) { std::fprintf(stderr, "%s\n", line.c_str()); };
    Solution solution = solve(course, options);
    std::fprintf(stderr, "searched %.1f s, %.0f million ticks\n", solution.wallSeconds,
                 double(solution.simulatedTicks) / 1e6);
    if (solution.obstacle) {
        std::printf("%s: %s", course.name().c_str(), describe(*solution.obstacle, course).c_str());
        return 1;
    }

    setPitch(course, solution.commands);
    const RunReport report = examineRun(course, solution.commands);
    const Replay replay{course.name(), course.preset(), report.ticks, solution.commands};
    if (!report.finished) {
        std::fprintf(stderr, "internal error: the run found does not finish on bhop::Run\n");
        return 1;
    }
    if (!arguments->output.empty() &&
        (!saveReplay(replay, arguments->output) || !verify(arguments->output, course, replay))) {
        std::fprintf(stderr, "%s could not be saved, or does not replay to the finish\n", arguments->output.c_str());
        return 1;
    }
    std::printf("%s: %s run, finished in %.2f s (%u ticks), reached stage %u of %u%s\n", course.name().c_str(),
                arguments->casual ? "casual" : "clean", double(report.seconds), report.ticks, report.lastStage,
                course.world().data().meta.stageCount - 1,
                arguments->output.empty() ? "" : (", verified and saved to " + arguments->output).c_str());
    if (arguments->report) std::printf("\n%s", describe(report, course, solution.steps).c_str());
    return 0;
}
