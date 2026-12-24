// Replays input recorded on a real CS:S server through step() and reports how far we end up from it.
//
// Usage: reference_compare <reference folder> [scenario ...]
//
// Two measurements per scenario:
//   run   our simulation starts from the server's first state and never looks at it again.
//   tick  before every tick, position and velocity are reset to the server's, so an error is charged
//         to the tick that made it.
// With scenario names given, also prints every tick whose single-tick error is above the tolerance.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>

#include "bhop/movement.h"

using namespace bhop;
namespace fs = std::filesystem;

namespace {

constexpr float kPositionTolerance = 0.01f;
constexpr float kVelocityTolerance = 0.01f;
constexpr float kEyeTolerance = 0.01f;

// Ticks where we differ on purpose, see Seams in docs/movement-spec.md. The server finds ground on a
// seam in the middle of a 56 degree ramp there. The sweep rule that would match it stops rides on
// turned seams.
const std::map<std::string, int> kRampBugs = {{"bhop-100tick-wavy-ride", 1}};

struct Tick {
    Command cmd;
    Vec3 origin, velocity;
    bool ground, ducked;
    float stamina, eye;
};

using Row = std::map<std::string, float>;

std::vector<Row> readCsv(const fs::path& path) {
    std::ifstream in(path);
    std::string line, cell;
    std::vector<std::string> names;
    std::getline(in, line);
    for (std::stringstream s(line); std::getline(s, cell, ',');) names.push_back(cell);
    std::vector<Row> rows;
    while (std::getline(in, line)) {
        Row row;
        std::stringstream s(line);
        for (const auto& name : names) {
            std::getline(s, cell, ',');
            row[name] = std::stof(cell);
        }
        rows.push_back(row);
    }
    return rows;
}

std::vector<Tick> readTicks(const fs::path& path) {
    std::vector<Tick> ticks;
    for (auto& r : readCsv(path)) {
        Tick t;
        t.cmd = {r["yaw"], r["pitch"], int8_t(r["forward"]), int8_t(r["side"]), uint8_t(r["buttons"])};
        t.origin = {r["x"], r["y"], r["z"]};
        t.velocity = {r["vx"], r["vy"], r["vz"]};
        t.ground = r["ground"] >= 0;
        t.ducked = r["ducked"] != 0;
        t.stamina = r["stamina"] / 1000;
        t.eye = r["viewz"];
        ticks.push_back(t);
    }
    return ticks;
}

World readGeometry(const fs::path& path) {
    MapData map;
    std::ifstream in(path);
    std::string line;
    while (std::getline(in, line)) {
        std::stringstream s(line.substr(0, line.find('#')));
        std::string kind;
        if (!(s >> kind)) continue;
        std::vector<Vec3> points;
        for (Vec3 p; s >> p.x >> p.y >> p.z;) points.push_back(p);
        if (kind == "box") addBox(map, points[0], points[1]);
        else addHull(map, points);
    }
    return World(std::move(map));
}

MoveConfig configFor(const std::string& scenario) {
    MoveConfig config = preset(scenario.starts_with("stock-")  ? PresetId::Stock
                               : scenario.starts_with("bhop-") ? PresetId::Bhop
                                                               : PresetId::Surf);
    config.tick = scenario.find("100tick") != std::string::npos ? 0.01f : 0.015f;
    return config;
}

struct Error {
    float position = 0, velocity = 0, eye = 0;
    bool flags = false;
    bool bad() const {
        return flags || !(position <= kPositionTolerance && velocity <= kVelocityTolerance && eye <= kEyeTolerance);
    }
};

Error difference(const PlayerState& ours, const Tick& server) {
    const bool ducked = playerHull(ours.duck).max.z < 50;
    return {length(ours.origin - server.origin), length(ours.velocity - server.velocity), std::abs(eyeHeight(ours) - server.eye),
            ours.onGround() != server.ground || ducked != server.ducked};
}

struct Result {
    float position = 0, velocity = 0, eye = 0;
    int firstBad = -1, badTicks = 0;
};

Result replay(const std::string& name, const std::vector<Tick>& ticks, const World& world, bool resync, bool print) {
    const MoveConfig config = configFor(name);
    PlayerState state;
    state.origin = ticks[0].origin;
    state.velocity = ticks[0].velocity;
    if (ticks[0].ground) state.groundBrush = 0;
    else if (state.velocity.z > 0) state.surfaceFriction = 0.25f;
    Result result;
    for (size_t i = 1; i < ticks.size(); i++) {
        if (resync) {
            state.origin = ticks[i - 1].origin;
            state.velocity = ticks[i - 1].velocity;
            if (!ticks[i - 1].ground) state.groundBrush = kNoBrush;
            else if (!state.onGround()) state.groundBrush = 0;
        }
        step(state, ticks[i].cmd, config, world);
        const Error error = difference(state, ticks[i]);
        result.position = std::max(result.position, error.position);
        result.velocity = std::max(result.velocity, error.velocity);
        result.eye = std::max(result.eye, error.eye);
        if (!error.bad()) continue;
        if (result.firstBad < 0) result.firstBad = int(i);
        result.badTicks++;
        if (print) {
            const Tick& t = ticks[i];
            std::printf("  tick %4zu f%+d s%+d b%d yaw %8.3f  server %.5f %.5f %.5f | %.4f %.4f %.4f g%d d%d st %.3f eye %.2f\n"
                        "%54s ours %.5f %.5f %.5f | %.4f %.4f %.4f g%d d%d st %.3f eye %.2f\n",
                        i, t.cmd.forward, t.cmd.side, t.cmd.buttons, t.cmd.yaw, t.origin.x, t.origin.y, t.origin.z,
                        t.velocity.x, t.velocity.y, t.velocity.z, t.ground, t.ducked, t.stamina, t.eye, "", state.origin.x,
                        state.origin.y, state.origin.z, state.velocity.x, state.velocity.y, state.velocity.z,
                        state.onGround(), playerHull(state.duck).max.z < 50, state.stamina, eyeHeight(state));
        }
    }
    return result;
}

// Sweeps on their own. One that starts inside a solid is only checked for noticing that: the server
// then reports no hit further along, we do. Columns are a, b, hull height, fraction, end, normal, startsolid, allsolid.
int compareTraces(const fs::path& path, const World& world, bool print) {
    std::ifstream in(path);
    std::string line;
    int count = 0, bad = 0;
    float worst = 0;
    while (std::getline(in, line)) {
        std::replace(line.begin(), line.end(), ',', ' ');
        std::stringstream s(line);
        Vec3 a, b, end, normal;
        float height, fraction;
        bool startSolid, allSolid;
        s >> a.x >> a.y >> a.z >> b.x >> b.y >> b.z >> height >> fraction >> end.x >> end.y >> end.z >> normal.x >>
            normal.y >> normal.z >> startSolid >> allSolid;
        const Trace t = world.sweep({{-16, -16, 0}, {16, 16, height}}, a, b);
        count++;
        const float distance = startSolid ? 0 : length(t.end - end);
        // Two planes hit at the same distance can be reported in either order, so the normal is not judged.
        const bool same = t.startSolid == startSolid && t.allSolid == allSolid && distance <= kPositionTolerance;
        worst = std::max(worst, distance);
        if (same) continue;
        bad++;
        if (print)
            std::printf("  %s\n    ours fraction %.6f end %.4f %.4f %.4f normal %.4f %.4f %.4f start %d all %d\n",
                        line.c_str(), t.fraction, t.end.x, t.end.y, t.end.z, t.normal.x, t.normal.y, t.normal.z,
                        t.startSolid, t.allSolid);
    }
    std::printf("%-34s %d sweeps, %d differ, worst end point error %.5f\n", "traces", count, bad, worst);
    return bad;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc < 2) {
        std::fprintf(stderr, "usage: reference_compare <reference folder> [scenario ...]\n");
        return 2;
    }
    const fs::path root = argv[1];
    const std::set<std::string> wanted(argv + 2, argv + argc);
    const World world = readGeometry(root / "geometry.txt");

    std::vector<fs::path> files;
    for (const auto& entry : fs::directory_iterator(root / "data"))
        if (entry.path().extension() == ".csv") files.push_back(entry.path());
    std::sort(files.begin(), files.end());
    if (files.empty()) {
        std::fprintf(stderr, "no recordings in %s\n", (root / "data").c_str());
        return 2;
    }

    int failed = 0, onPurpose = 0;
    std::printf("%-34s %5s | %10s %10s %5s | %10s %10s %8s %5s %5s\n", "scenario", "ticks", "run pos", "run vel",
                "first", "tick pos", "tick vel", "tick eye", "first", "count");
    for (const auto& path : files) {
        const std::string name = path.stem();
        const bool print = wanted.contains(name);
        if (!wanted.empty() && !print) continue;
        if (name == "traces") {
            failed += compareTraces(path, world, print) > 0;
            continue;
        }
        const std::vector<Tick> ticks = readTicks(path);
        const Result run = replay(name, ticks, world, false, false);
        const Result tick = replay(name, ticks, world, true, false);
        std::printf("%-34s %5zu | %10.4f %10.4f %5d | %10.4f %10.4f %8.4f %5d %5d\n", name.c_str(), ticks.size(), run.position,
                    run.velocity, run.firstBad, tick.position, tick.velocity, tick.eye, tick.firstBad, tick.badTicks);
        if (print) replay(name, ticks, world, true, true);
        const auto allowed = kRampBugs.find(name);
        const int limit = allowed == kRampBugs.end() ? 0 : allowed->second;
        failed += tick.badTicks > limit;
        onPurpose += std::min(tick.badTicks, limit);
    }
    std::printf("%d of %zu recordings differ from the server\n", failed, wanted.empty() ? files.size() : wanted.size());
    if (onPurpose > 0) std::printf("%d ticks differ on purpose, see kRampBugs\n", onPurpose);
    return failed > 0;
}
