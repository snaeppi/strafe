#pragma once
// The player's files. Every record has its own file, so damage to one never touches another. Files
// are replaced atomically, and one that cannot be used is renamed instead of overwritten: damaged
// ones to "….damaged-<time>", runs from before a change of the movement rules to "….old-<time>".
#include <optional>
#include <string>
#include <vector>

#include "bhop/run.h"
#include "game/settings.h"

namespace strafe {

// The version of the movement rules and the replay file, as bhop::saveReplay writes it. Times from
// older rules cannot be compared, so they count as no record.
inline constexpr uint32_t kReplayVersion = 2;

struct Record {
    uint32_t ticks = 0;
    float tick = 0;
    double date = 0;        // seconds since 1970
    uint32_t finishes = 0;  // completed runs with this map and preset
    float seconds() const { return float(ticks) * tick; }
};

struct Progress {
    std::string lastMap;
    bool hintsDone = false;
};

class Store {
public:
    explicit Store(std::string folder);

    Settings loadSettings();
    bool saveSettings(const Settings& settings);
    Progress loadProgress();
    bool saveProgress(const Progress& progress);

    std::optional<Record> record(const std::string& map, bhop::PresetId preset);
    std::optional<bhop::Replay> bestReplay(const std::string& map, bhop::PresetId preset);
    // Counts the finish, and keeps the run if it is the best so far. Returns true for a new best.
    bool addFinish(const bhop::Replay& run);

    // Keeps every attempt in attempts/<map>/, named after the time it ended. The oldest go once a map
    // has more than kKeptAttempts.
    static constexpr size_t kKeptAttempts = 500;
    bool addAttempt(const bhop::Replay& attempt);

    std::string replayPath(const std::string& map, bhop::PresetId preset) const;

    // Damaged files that were moved aside since the last call, for telling the player.
    std::vector<std::string> takeRecovered();

private:
    std::string recordPath(const std::string& map, bhop::PresetId preset) const;
    void moveAside(const std::string& path);
    void retireOldRun(const std::string& map, bhop::PresetId preset);

    std::string folder_;
    std::vector<std::string> recovered_;
};

}  // namespace strafe
