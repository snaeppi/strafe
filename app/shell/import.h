#pragma once
// Work on maps that the game's program can do without being played.
#include <string>
#include <vector>

namespace strafe {

// Hands over to the importer of community maps, a script in the app that Blender runs. Returns only if that fails.
int importMaps(const std::vector<std::string>& arguments);

// Turns the folder of a built map into the small form that the game ships. Returns the exit code.
int packMap(const std::vector<std::string>& arguments);

}  // namespace strafe
