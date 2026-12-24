#include <cmath>
#include <cstring>
#include <filesystem>
#include <fstream>

#include "bhop/run.h"

namespace bhop {
namespace {

// ReplayHeader | map name | StoredCommand[commandCount]. Little-endian.
constexpr uint32_t kMagic = 0x4C505242;  // "BRPL"
// Goes up with every change to the file or to the movement rules: the same commands then lead
// somewhere else.
constexpr uint32_t kVersion = 2;
constexpr uint32_t kMaxNameLength = 255;
constexpr uint8_t kAllButtons = kJump | kDuck | kWalk | kRespawn;

struct ReplayHeader {
    uint32_t magic, version, preset, ticks, nameLength, commandCount;
};
struct StoredCommand {
    float yaw, pitch;
    int8_t forward, side;
    uint8_t buttons, reserved;
};
static_assert(sizeof(ReplayHeader) == 24);
static_assert(sizeof(StoredCommand) == 12);

bool valid(const StoredCommand& c) {
    return std::isfinite(c.yaw) && std::isfinite(c.pitch) && std::abs(c.forward) <= 1 &&
           std::abs(c.side) <= 1 && (c.buttons & ~kAllButtons) == 0 && c.reserved == 0;
}

bool writeAll(const Replay& replay, const std::string& path) {
    std::ofstream file(path, std::ios::binary | std::ios::trunc);
    const ReplayHeader header{kMagic, kVersion, uint32_t(replay.preset), replay.ticks,
                              uint32_t(replay.map.size()), uint32_t(replay.commands.size())};
    file.write(reinterpret_cast<const char*>(&header), sizeof header);
    file.write(replay.map.data(), std::streamsize(replay.map.size()));
    for (const Command& c : replay.commands) {
        const StoredCommand stored{c.yaw, c.pitch, c.forward, c.side, c.buttons, 0};
        file.write(reinterpret_cast<const char*>(&stored), sizeof stored);
    }
    file.close();
    return bool(file);
}

}  // namespace

// Writes a new file and renames it, so a crash cannot damage an existing replay.
bool saveReplay(const Replay& replay, const std::string& path) {
    if (replay.map.size() > kMaxNameLength || replay.commands.size() > UINT32_MAX) return false;
    const std::string unfinished = path + ".tmp";
    std::error_code error;
    if (writeAll(replay, unfinished)) std::filesystem::rename(unfinished, path, error);
    else error = std::make_error_code(std::errc::io_error);
    if (!error) return true;
    std::error_code ignored;
    std::filesystem::remove(unfinished, ignored);
    return false;
}

std::optional<Replay> loadReplay(const std::string& path) {
    std::error_code error;
    const uint64_t size = std::filesystem::file_size(path, error);
    std::ifstream file(path, std::ios::binary);
    ReplayHeader header;
    if (error || !file.read(reinterpret_cast<char*>(&header), sizeof header)) return std::nullopt;
    const uint64_t expected = sizeof header + uint64_t(header.nameLength) +
                              uint64_t(header.commandCount) * sizeof(StoredCommand);
    if (header.magic != kMagic || header.version != kVersion || size != expected ||
        header.preset > uint32_t(PresetId::Surf) || header.nameLength > kMaxNameLength ||
        header.ticks > header.commandCount)
        return std::nullopt;

    Replay replay;
    replay.preset = PresetId(header.preset);
    replay.ticks = header.ticks;
    replay.map.resize(header.nameLength);
    std::vector<StoredCommand> stored(header.commandCount);
    file.read(replay.map.data(), std::streamsize(replay.map.size()));
    file.read(reinterpret_cast<char*>(stored.data()), std::streamsize(stored.size() * sizeof(StoredCommand)));
    if (!file) return std::nullopt;
    replay.commands.reserve(stored.size());
    for (const StoredCommand& c : stored) {
        if (!valid(c)) return std::nullopt;
        replay.commands.push_back({c.yaw, c.pitch, c.forward, c.side, c.buttons});
    }
    return replay;
}

}  // namespace bhop
