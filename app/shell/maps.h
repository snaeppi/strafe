#pragma once
// The maps the player can choose from.
#include <optional>
#include <string>
#include <vector>

#include "bhop/movement.h"
#include "game/camera.h"
#include "game/stages.h"

namespace strafe {

struct MapEntry {
    std::string name, title, path, folder;
    std::string description;  // may be empty
    std::string thumbnail;    // path, empty if there is no picture
    std::optional<CameraPose> view;  // for the thumbnail, if the map names one
    std::string route;        // replay of a complete run, empty if there is none that can be read
    bhop::PresetId preset = bhop::PresetId::Stock;
    uint32_t stageCount = 0;
    StageNames stages;
    bool training = false;
    bool community = false;  // made by players for other games
    std::string credits;     // who made it and when, empty for our own
    int tier = 0;            // difficulty as the community counts it, from 1 for easy. 0 if unknown
    bool broken = false;  // failed to load, not offered again
};

// Reads <folder>/*/map.bmap with the optional files next to it: info.json, thumbnail.png and
// route.replay. Maps that cannot be read are left out, and so are those whose name an earlier folder has.
std::vector<MapEntry> findMaps(const std::vector<std::string>& folders);
std::optional<MapEntry> readMap(const std::string& bmapPath);

}  // namespace strafe
