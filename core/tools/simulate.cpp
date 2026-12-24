// Runs a replay and reports what happened, one "key value" per line.
//
//   simulate <map.bmap> <replay>                    result on stdout
//   simulate --trace <map.bmap> <replay> <out.csv>  also writes position and velocity of every tick
#include <cstdio>
#include <cstring>

#include "bhop/run.h"

using namespace bhop;

namespace {

int usage() {
    std::fputs("usage: simulate <map.bmap> <replay>\n"
               "       simulate --trace <map.bmap> <replay> <out.csv>\n", stderr);
    return 2;
}

void writeRow(std::FILE* csv, size_t tick, const PlayerState& p) {
    std::fprintf(csv, "%zu,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%d\n", tick, double(p.origin.x),
                 double(p.origin.y), double(p.origin.z), double(p.velocity.x), double(p.velocity.y),
                 double(p.velocity.z), int(p.onGround()));
}

}  // namespace

int main(int argc, char** argv) {
    const bool tracing = argc == 5 && std::strcmp(argv[1], "--trace") == 0;
    if (!tracing && argc != 3) return usage();
    const char* const mapPath = argv[tracing ? 2 : 1];
    const char* const replayPath = argv[tracing ? 3 : 2];

    std::string error;
    auto map = loadMap(mapPath, error);
    if (!map) {
        std::fprintf(stderr, "%s: %s\n", mapPath, error.c_str());
        return 1;
    }
    const auto replay = loadReplay(replayPath);
    if (!replay) {
        std::fprintf(stderr, "%s: not a valid replay\n", replayPath);
        return 1;
    }
    if (replay->map != map->meta.name)
        std::fprintf(stderr, "warning: the replay was recorded on '%s', this is '%s'\n",
                     replay->map.c_str(), map->meta.name);

    std::FILE* csv = nullptr;
    if (tracing) {
        csv = std::fopen(argv[4], "w");
        if (!csv) {
            std::perror(argv[4]);
            return 1;
        }
        std::fputs("tick,x,y,z,vx,vy,vz,ground\n", csv);
    }

    const World world(std::move(*map));
    Run run(world, preset(replay->preset));
    uint32_t finishTicks = 0, stage = 0;
    float maxSpeed = 0;
    if (csv) writeRow(csv, 0, run.player());
    for (size_t i = 0; i < replay->commands.size(); ++i) {
        const RunEvents events = run.tick(replay->commands[i]);
        if (events.finished && finishTicks == 0) finishTicks = run.ticks();
        stage = std::max(stage, run.stage());
        maxSpeed = std::max(maxSpeed, length2D(run.player().velocity));
        if (csv) writeRow(csv, i + 1, run.player());
    }
    if (csv && std::fclose(csv) != 0) {
        std::perror(argv[4]);
        return 1;
    }

    std::printf("finished %d\n", int(finishTicks != 0));
    std::printf("time %.3f\n", double(finishTicks) * double(run.config().tick));
    std::printf("ticks %u\n", finishTicks);
    std::printf("stage %u\n", stage);
    std::printf("max_speed %.2f\n", double(maxSpeed));
    if (replay->ticks != finishTicks) {
        std::fprintf(stderr, "error: the replay claims to finish in %u ticks\n", replay->ticks);
        return 1;
    }
    return 0;
}
