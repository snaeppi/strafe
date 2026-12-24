#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#include <cstring>
#include <map>
#include <span>

#include "bhop/world.h"
#include "convex.h"

namespace bhop {
namespace {

using namespace bmap;

struct MapError {
    std::string text;
};
void require(bool ok, const std::string& text) {
    if (!ok) throw MapError{text};
}

// A file as memory. Only the parts that are looked at are read from the disk: most of a map is
// geometry and light, which nobody here needs.
class MappedFile {
public:
    explicit MappedFile(const std::string& path) {
        const int file = open(path.c_str(), O_RDONLY);
        require(file >= 0, "cannot open " + path);
        struct stat info {};
        const bool known = fstat(file, &info) == 0 && S_ISREG(info.st_mode);
        if (known && info.st_size > 0) {
            size_ = size_t(info.st_size);
            memory_ = mmap(nullptr, size_, PROT_READ, MAP_PRIVATE, file, 0);
        }
        close(file);
        require(known && memory_ != MAP_FAILED, "cannot read " + path);
    }
    ~MappedFile() {
        if (size_ > 0) munmap(memory_, size_);
    }
    MappedFile(const MappedFile&) = delete;
    MappedFile& operator=(const MappedFile&) = delete;

    std::span<const char> bytes() const { return {static_cast<const char*>(memory_), size_}; }

private:
    void* memory_ = nullptr;
    size_t size_ = 0;
};

std::string tagName(uint32_t tag) {
    std::string name(4, '?');
    for (size_t i = 0; i < 4; ++i)
        if (const char c = char(tag >> (8 * i)); c >= ' ' && c <= '~') name[i] = c;
    return name;
}

size_t structSize(uint32_t chunkTag) {
    switch (chunkTag) {
        case tag("META"): return sizeof(Meta);
        case tag("PLAN"): return sizeof(Plane);
        case tag("BRSH"): return sizeof(Brush);
        case tag("VOLU"): return sizeof(Volume);
        case tag("SPWN"): return sizeof(Spawn);
        case tag("TELE"): return sizeof(Teleport);
        case tag("RULE"): return sizeof(Rules);
        case tag("VERT"): return sizeof(Vertex);
        case tag("INDX"): return sizeof(uint32_t);
        case tag("DRAW"): return sizeof(Draw);
        case tag("MATL"): return sizeof(Material);
        case tag("TEXR"): return sizeof(Texture);
        case tag("ENVI"): return sizeof(Environment);
        case tag("PROB"): return sizeof(Probe);
        default: return 0;
    }
}

class Chunks {
public:
    explicit Chunks(std::span<const char> bytes) : bytes_(bytes) {
        require(bytes.size() >= sizeof(FileHeader), "file is too short");
        FileHeader header;
        std::memcpy(&header, bytes.data(), sizeof header);
        require(header.magic == kMagic, "not a bmap file");
        require(header.version == kVersion, "unsupported version " + std::to_string(header.version));
        require(header.chunkCount <= (bytes.size() - sizeof header) / sizeof(ChunkEntry),
                "chunk table is cut off");
        for (uint32_t i = 0; i < header.chunkCount; ++i) {
            ChunkEntry entry;
            std::memcpy(&entry, bytes.data() + sizeof header + i * sizeof entry, sizeof entry);
            const std::string name = tagName(entry.tag);
            require(entry.offset <= bytes.size() && entry.size <= bytes.size() - entry.offset,
                    name + " chunk is outside the file");
            require(entry.offset % 16 == 0, name + " chunk is not aligned");
            const size_t size = structSize(entry.tag);
            require(size == 0 || entry.size == uint64_t(entry.count) * size,
                    name + " chunk has the wrong size");
            require(entries_.emplace(entry.tag, entry).second, name + " chunk appears twice");
        }
    }

    template <class T>
    std::vector<T> read(uint32_t chunkTag) const {
        const auto found = entries_.find(chunkTag);
        if (found == entries_.end()) return {};
        std::vector<T> out(found->second.count);
        if (!out.empty()) std::memcpy(out.data(), bytes_.data() + found->second.offset, found->second.size);
        return out;
    }

private:
    std::span<const char> bytes_;
    std::map<uint32_t, ChunkEntry> entries_;
};

bool finite(Vec3 v) { return std::isfinite(v.x) && std::isfinite(v.y) && std::isfinite(v.z); }
bool terminated(const char (&text)[64]) { return std::memchr(text, 0, sizeof text) != nullptr; }

void requireSolid(const MapData& map, uint32_t first, uint32_t count, const std::string& what) {
    require(uint64_t(first) + count <= map.planes.size(), what + " uses planes that do not exist");
    require(convexShape(std::span(map.planes).subspan(first, count)).has_value(),
            what + " is not a closed convex solid");
}

MapData parse(std::span<const char> bytes) {
    const Chunks chunks(bytes);
    MapData map;
    const auto meta = chunks.read<Meta>(tag("META"));
    require(meta.size() == 1, "META chunk must hold exactly one entry");
    map.meta = meta[0];
    map.planes = chunks.read<Plane>(tag("PLAN"));
    map.brushes = chunks.read<Brush>(tag("BRSH"));
    map.volumes = chunks.read<Volume>(tag("VOLU"));
    map.spawns = chunks.read<Spawn>(tag("SPWN"));
    map.teleports = chunks.read<Teleport>(tag("TELE"));

    require(terminated(map.meta.name) && terminated(map.meta.title), "map name is not terminated");
    require(map.meta.preset <= 2, "unknown movement preset");
    require(map.meta.stageCount >= 1 && map.spawns.size() == map.meta.stageCount,
            "there must be one spawn per stage");
    for (const Plane& plane : map.planes)
        require(finite(plane.n) && std::isfinite(plane.d) && std::abs(length(plane.n) - 1) < 1e-3f,
                "a plane is not normalised");
    for (const Spawn& spawn : map.spawns)
        require(finite(spawn.origin) && std::isfinite(spawn.yaw), "a spawn is not finite");
    for (const Teleport& t : map.teleports)
        require(finite(t.origin) && finite(t.from) && std::isfinite(t.yaw) && t.velocity <= uint32_t(VelocityRule::Redirect),
                "a teleport is not valid");
    if (const auto rules = chunks.read<Rules>(tag("RULE")); !rules.empty()) {
        require(rules.size() == 1 && rules[0].maxVelocity >= 100 && std::isfinite(rules[0].maxVelocity),
                "the map's rules are not valid");
        map.rules = rules[0];
    }
    for (size_t i = 0; i < map.brushes.size(); ++i) {
        const Brush& brush = map.brushes[i];
        const std::string what = "brush " + std::to_string(i);
        require(brush.surface <= uint32_t(SurfaceKind::Wood), what + " has an unknown surface");
        requireSolid(map, brush.firstPlane, brush.planeCount, what);
    }
    for (size_t i = 0; i < map.volumes.size(); ++i) {
        const Volume& volume = map.volumes[i];
        const std::string what = "volume " + std::to_string(i);
        require(volume.kind <= uint32_t(VolumeKind::SpeedLimit), what + " has an unknown kind");
        require(volume.stage < map.meta.stageCount, what + " names a stage that does not exist");
        require(finite(volume.param), what + " has a parameter that is not finite");
        require(volume.target <= map.teleports.size() &&
                    (volume.target > 0 || VolumeKind(volume.kind) != VolumeKind::Warp),
                what + " leads to a teleport that does not exist");
        requireSolid(map, volume.firstPlane, volume.planeCount, what);
    }
    return map;
}

}  // namespace

std::optional<MapData> loadMap(const std::string& path, std::string& error) {
    try {
        return parse(MappedFile(path).bytes());
    } catch (const MapError& e) {
        error = e.text;
        return std::nullopt;
    }
}

}  // namespace bhop
