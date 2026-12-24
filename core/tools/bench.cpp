// Measures step() on a world of about 5000 brushes. Usage: core_bench [repeats [part of a case name]]
//
// Every case replays a fixed set of recorded ticks, so the work is the same from run to run. The
// digest changes if any result changes.
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <numbers>
#include <vector>

#include "bhop/movement.h"

using namespace bhop;

namespace {

// Rows of surf ramps in short flush pieces above a floor of tiles with hop blocks on them.
World makeWorld() {
    MapData map;
    for (int row = 0; row < 12; ++row) {
        const float y = float(row) * 1200 - 6600;
        for (int i = 0; i < 100; ++i) {
            const float x0 = float(i) * 128 - 6400, x1 = x0 + 128;
            const Vec3 ramp[] = {{x0, y - 300, 600}, {x0, y + 300, 600}, {x0, y, 1100},
                                 {x1, y - 300, 600}, {x1, y + 300, 600}, {x1, y, 1100}};
            addHull(map, ramp);
        }
    }
    for (int i = 0; i < 50; ++i)
        for (int k = 0; k < 50; ++k) {
            const float x = float(i) * 256 - 6400, y = float(k) * 256 - 6400;
            addBox(map, {x, y, -64}, {x + 256, y + 256, 0});
            if ((i + k) % 2) addBox(map, {x + 80, y + 80, 0}, {x + 176, y + 176, 16.0f + float((i * k) % 3) * 16});
        }
    return World(std::move(map));
}

struct Moment {
    PlayerState state;
    Command command;
};

struct Case {
    const char* name;
    MoveConfig config;
    std::vector<Moment> moments;
};

// Plays `players` runs and keeps the ticks for which `keep` holds before and after.
Case record(const World& world, const char* name, PresetId id, auto&& start, auto&& command, auto&& keep) {
    Case c{name, preset(id), {}};
    for (int player = 0; player < 40; ++player) {
        PlayerState state;
        start(state, player);
        for (int i = 0; i < 400; ++i) {
            const Command cmd = command(state, i);
            const PlayerState before = state;
            const TickEvents events = step(state, cmd, c.config, world);
            if (keep(before, events)) c.moments.push_back({before, cmd});
        }
    }
    return c;
}

float headingOf(const PlayerState& s) {
    return std::atan2(s.velocity.y, s.velocity.x) * 180 / std::numbers::pi_v<float>;
}

void measure(const World& world, const Case& c, int repeats) {
    std::vector<double> times;
    uint64_t digest = 0;
    for (int r = 0; r < repeats; ++r) {
        digest = 14695981039346656037ull;
        PlayerState last;
        const auto start = std::chrono::steady_clock::now();
        for (const Moment& m : c.moments) {
            last = m.state;
            step(last, m.command, c.config, world);
            uint32_t bits[3];
            std::memcpy(bits, &last.origin, sizeof bits);
            digest = (digest ^ bits[0] ^ uint64_t(bits[1]) << 16 ^ uint64_t(bits[2]) << 32) * 1099511628211ull;
        }
        const std::chrono::duration<double, std::nano> took = std::chrono::steady_clock::now() - start;
        times.push_back(took.count() / double(c.moments.size()));
    }
    std::ranges::sort(times);
    std::printf("%-22s %6zu ticks  median %6.1f ns  best %6.1f  worst %6.1f  digest %016llx\n", c.name,
                c.moments.size(), times[times.size() / 2], times.front(), times.back(),
                static_cast<unsigned long long>(digest));
}

}  // namespace

int main(int argc, char** argv) {
    const int repeats = argc > 1 ? std::max(1, std::atoi(argv[1])) : 201;
    const World world = makeWorld();
    std::printf("%zu brushes, %d repeats\n", world.data().brushes.size(), repeats);

    const auto spread = [](int player) { return float(player % 8) * 130 - 500; };
    const auto strafe = [](const PlayerState& s, int i) {
        const int side = i / 40 % 2 ? 1 : -1;
        return Command{headingOf(s) - float(side) * 2, 0, 0, int8_t(side), kJump};
    };
    const auto openAir = [&](PlayerState& s, int player) {
        s.origin = {spread(player), spread(player / 8), 2500};
        s.velocity = {600, float(player) * 20, 200};
    };
    const auto onFloor = [&](PlayerState& s, int player) {
        s.origin = {spread(player), spread(player / 8), 60};
        s.velocity = {300, float(player) * 10, 0};
    };
    const auto onRamp = [&](PlayerState& s, int player) {
        s.origin = {spread(player) - 4000, float(player % 12) * 1200 - 6600 + 130, 1000};
        s.velocity = {900 + float(player) * 20, 0, 0};
    };
    const auto everything = [](const PlayerState&, const TickEvents&) { return true; };
    const auto airborne = [](const PlayerState& s, const TickEvents& e) { return !s.onGround() && e.contactCount == 0; };
    const auto touching = [](const PlayerState& s, const TickEvents& e) { return !s.onGround() && e.contactCount > 0; };
    const auto grounded = [](const PlayerState& s, const TickEvents& e) { return s.onGround() && !e.jumped; };

    const Case cases[] = {
        record(world, "open air", PresetId::Bhop, openAir, strafe, airborne),
        record(world, "hopping, all ticks", PresetId::Bhop, onFloor, strafe, everything),
        record(world, "hopping, airborne", PresetId::Bhop, onFloor, strafe, airborne),
        record(world, "surfing on a ramp", PresetId::Surf, onRamp,
               [](const PlayerState&, int) { return Command{0, 0, 0, 1, 0}; }, touching),
        record(world, "running", PresetId::Bhop, onFloor,
               [](const PlayerState&, int i) { return Command{float(i), 0, 1, 0, 0}; }, grounded),
    };
    for (const Case& c : cases)
        if (argc < 3 || std::strstr(c.name, argv[2])) measure(world, c, repeats);
}
