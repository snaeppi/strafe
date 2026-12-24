#include <cstring>

#include "bhop/run.h"
#include "check.h"
#include "scene.h"
#include "scratch_file.h"

using namespace test;
using namespace bhop::bmap;

namespace {

struct Chunk {
    uint32_t tag, count;
    std::vector<char> bytes;
};
template <class T>
Chunk chunk(uint32_t chunkTag, const std::vector<T>& items) {
    Chunk c{chunkTag, uint32_t(items.size()), std::vector<char>(items.size() * sizeof(T))};
    if (!items.empty()) std::memcpy(c.bytes.data(), items.data(), c.bytes.size());
    return c;
}

// A small valid map whose parts a test can damage before it is written.
struct MapFile {
    std::vector<Meta> meta{1};
    MapData map;
    std::vector<Rules> rules;
    std::vector<char> extra;  // appended as a chunk nobody knows

    MapFile() {
        std::strcpy(meta[0].name, "tiny");
        std::strcpy(meta[0].title, "Tiny");
        meta[0].preset = uint32_t(PresetId::Bhop);
        meta[0].stageCount = 2;
        addBox(map, {-500, -500, -32}, {500, 500, 0});
        addBox(map, {0, 0, 0}, {100, 100, 100});
        map.volumes.push_back({map.brushes[0].firstPlane, 6, uint32_t(VolumeKind::Checkpoint), 1, {}, {0}});
        map.spawns = {{{-200, 0, 1}, 0}, {{200, 0, 1}, 90}};
    }
    std::vector<char> bytes() const {
        std::vector<Chunk> chunks = {chunk(tag("META"), meta), chunk(tag("PLAN"), map.planes),
                                     chunk(tag("BRSH"), map.brushes), chunk(tag("VOLU"), map.volumes),
                                     chunk(tag("SPWN"), map.spawns), chunk(tag("TELE"), map.teleports),
                                     chunk(tag("RULE"), rules)};
        if (!extra.empty()) chunks.push_back({tag("WHAT"), 1, extra});
        const FileHeader header{kMagic, kVersion, uint32_t(chunks.size()), 0};
        std::vector<char> out(sizeof header + chunks.size() * sizeof(ChunkEntry));
        std::memcpy(out.data(), &header, sizeof header);
        for (size_t i = 0; i < chunks.size(); ++i) {
            out.resize((out.size() + 15) / 16 * 16);
            const ChunkEntry entry{chunks[i].tag, chunks[i].count, out.size(), chunks[i].bytes.size()};
            std::memcpy(out.data() + sizeof header + i * sizeof entry, &entry, sizeof entry);
            out.insert(out.end(), chunks[i].bytes.begin(), chunks[i].bytes.end());
        }
        return out;
    }
};

std::optional<MapData> load(std::span<const char> bytes) {
    const ScratchFile file("map.bmap");
    file.write(bytes);
    std::string error;
    auto map = loadMap(file.path(), error);
    CHECK(map.has_value() == error.empty());
    return map;
}
bool loads(const MapFile& file) { return load(file.bytes()).has_value(); }

template <class T>
void put(std::vector<char>& bytes, size_t offset, T value) {
    std::memcpy(bytes.data() + offset, &value, sizeof value);
}

}  // namespace

TEST(maps_load) {
    MapFile file;
    const auto map = load(file.bytes());
    CHECK(map.has_value());
    if (!map) return;
    CHECK(std::string(map->meta.name) == "tiny");
    CHECK(map->planes.size() == 12 && map->brushes.size() == 2);
    CHECK(map->volumes.size() == 1 && map->spawns.size() == 2);
    file.extra.assign(10, 'x');
    CHECK(loads(file));

    std::string error;
    CHECK(!loadMap("/nonexistent/map.bmap", error));
    CHECK(!error.empty());
    CHECK(!loadMap("/tmp", error));
}

TEST(maps_load_with_teleports_and_rules) {
    MapFile file;
    file.map.teleports = {{{1, 2, 3}, 90, {4, 5, 6}, uint32_t(VelocityRule::Redirect), kTeleportTurnsView, {}}};
    file.map.volumes.push_back({file.map.brushes[0].firstPlane, 6, uint32_t(VolumeKind::Warp), 0, {}, {1}});
    file.rules = {{5000, {}}};
    const auto map = load(file.bytes());
    CHECK(map.has_value());
    if (!map) return;
    CHECK(map->teleports.size() == 1 && map->teleports[0].from == (Vec3{4, 5, 6}));
    CHECK(map->volumes[1].target == 1);
    CHECK(map->rules && map->rules->maxVelocity == 5000);
}

TEST(damaged_map_headers_are_rejected) {
    const std::vector<char> good = MapFile().bytes();
    const auto damaged = [&](size_t offset, auto value) {
        std::vector<char> bytes = good;
        put(bytes, offset, value);
        return load(bytes).has_value();
    };
    constexpr size_t kFirst = sizeof(FileHeader), kSecond = kFirst + sizeof(ChunkEntry);
    CHECK(!damaged(0, uint32_t(1)));                            // magic
    CHECK(!damaged(4, kVersion + 1));                           // version
    CHECK(!damaged(8, uint32_t(0)));                            // no chunks
    CHECK(!damaged(8, uint32_t(0xFFFFFFFF)));                   // more chunks than fit
    CHECK(!damaged(kFirst + 4, uint32_t(2)));                   // count does not match the size
    CHECK(!damaged(kFirst + 8, uint64_t(good.size())));         // starts at the end
    CHECK(!damaged(kFirst + 8, uint64_t(0) - 16));              // offset + size wraps around
    CHECK(!damaged(kFirst + 16, uint64_t(1) << 60));            // size
    CHECK(!damaged(kSecond, tag("META")));                      // twice
    CHECK(!damaged(kFirst, tag("ATEM")));                       // missing
    for (size_t length = 0; length < good.size(); ++length) CHECK(!load(std::span(good).first(length)));

    // The first chunk moved to the end of the file, where only its alignment can be wrong.
    const auto loadsWithMetaAt = [&](size_t offset) {
        std::vector<char> bytes = good;
        ChunkEntry entry;
        std::memcpy(&entry, good.data() + kFirst, sizeof entry);
        const auto meta = good.begin() + ptrdiff_t(entry.offset);
        bytes.resize(offset);
        bytes.insert(bytes.end(), meta, meta + ptrdiff_t(entry.size));
        put(bytes, kFirst + 8, uint64_t(offset));
        return load(bytes).has_value();
    };
    const size_t aligned = (good.size() + 15) / 16 * 16;
    CHECK(loadsWithMetaAt(aligned));
    CHECK(!loadsWithMetaAt(aligned + 8));
}

TEST(damaged_map_contents_are_rejected) {
    const auto rejects = [](auto&& damage) {
        MapFile file;
        damage(file);
        return !loads(file);
    };
    constexpr float kNan = std::numeric_limits<float>::quiet_NaN();
    CHECK(rejects([](MapFile& f) { std::memset(f.meta[0].name, 'a', 64); }));
    CHECK(rejects([](MapFile& f) { f.map.volumes[0].target = 1; }));
    CHECK(rejects([](MapFile& f) { f.map.volumes[0].kind = uint32_t(VolumeKind::Warp); }));
    CHECK(rejects([](MapFile& f) { f.map.teleports = {{{}, 0, {}, 4, 0, {}}}; }));
    CHECK(rejects([](MapFile& f) { f.map.teleports = {{{}, kNan, {}, 0, 0, {}}}; }));
    CHECK(rejects([](MapFile& f) { f.rules = {{0, {}}}; }));
    CHECK(rejects([](MapFile& f) { f.rules = {{3500, {}}, {3500, {}}}; }));
    CHECK(rejects([](MapFile& f) { f.meta[0].preset = 3; }));
    CHECK(rejects([](MapFile& f) { f.meta[0].stageCount = 3; }));
    CHECK(rejects([](MapFile& f) { f.meta[0].stageCount = 0, f.map.spawns.clear(), f.map.volumes.clear(); }));
    CHECK(rejects([](MapFile& f) { f.map.brushes[1].firstPlane = 7; }));
    CHECK(rejects([](MapFile& f) { f.map.brushes[1].firstPlane = 0xFFFFFFFF; }));
    CHECK(rejects([](MapFile& f) { f.map.brushes[1].planeCount = 0xFFFFFFFF; }));
    CHECK(rejects([](MapFile& f) { f.map.brushes[1].planeCount = 0; }));
    CHECK(rejects([](MapFile& f) { f.map.brushes[1].planeCount = 5; }));  // open on one side
    CHECK(rejects([](MapFile& f) { f.map.brushes[1].surface = 9; }));
    CHECK(rejects([](MapFile& f) { f.map.planes[3].n = {0, 0, 0}; }));
    CHECK(rejects([](MapFile& f) { f.map.planes[3].n.x = kNan; }));
    CHECK(rejects([](MapFile& f) { f.map.planes[3].d = INFINITY; }));
    CHECK(rejects([](MapFile& f) { f.map.planes[6].d = -50; }));   // turned inside out
    CHECK(rejects([](MapFile& f) { f.map.planes[6].d = 1e30f; }));  // out of the world
    CHECK(rejects([](MapFile& f) { f.map.volumes[0].kind = 6; }));
    CHECK(rejects([](MapFile& f) { f.map.volumes[0].stage = 2; }));
    CHECK(rejects([](MapFile& f) { f.map.volumes[0].firstPlane = 11; }));
    CHECK(rejects([](MapFile& f) { f.map.volumes[0].param.x = kNan; }));
    CHECK(rejects([](MapFile& f) { f.map.spawns[1].origin.z = kNan; }));
}

TEST(testroom_map_can_be_played) {
    std::string error;
    auto map = loadMap(TESTROOM_MAP, error);
    CHECK(map.has_value());
    if (!map) return;
    CHECK(map->brushes.size() == 10 && map->volumes.size() == 4);
    const World world(std::move(*map));
    Run run(world, preset(PresetId(world.data().meta.preset)));
    // Running straight ahead leaves the start area, misses the first gap and falls into the pit.
    std::vector<int> started, reset;
    for (int i = 0; i < 1500 && reset.empty(); ++i) {
        const RunEvents e = run.tick(keys(1, 0));
        if (e.started) started.push_back(i);
        if (e.reset) reset.push_back(i);
    }
    CHECK(started.size() == 1 && reset.size() == 1);
    // From -300 to 1024 + 16 at 250 u/s, give or take the run-up.
    CHECK_NEAR(started.at(0) * 0.01, 1340.0 / 250, 0.2);
    CHECK(run.player().origin == world.data().spawns[0].origin);
    run.tick({});
    CHECK(run.phase() == RunPhase::Armed);
}

// Whatever the damage, loading either fails or gives a map that is safe to play.
TEST(randomly_damaged_maps_never_crash) {
    const std::vector<char> good = readBytes(TESTROOM_MAP);
    CHECK(good.size() > 1000);
    std::string error;
    Random random(41);
    int loaded = 0;
    for (int i = 0; i < 1500; ++i) {
        std::vector<char> bytes = good;
        const int changes = random.whole(1, 4);
        for (int k = 0; k < changes; ++k) {
            // The table and the gameplay chunks come first and matter most.
            const size_t range = random.whole(0, 3) ? std::min<size_t>(bytes.size(), 2600) : bytes.size();
            bytes[size_t(random.unit() * double(range))] = char(random.whole(0, 255));
        }
        if (random.whole(0, 9) == 0) bytes.resize(size_t(random.unit() * double(bytes.size())));
        auto map = load(bytes);
        if (!map) continue;
        ++loaded;
        const World world(std::move(*map));
        Run run(world, preset(PresetId::Bhop));
        for (int t = 0; t < 50; ++t) run.tick(keys(1, 1, float(t), kJump));
    }
    CHECK(loaded > 50);
    CHECK(loaded < 1450);
}
