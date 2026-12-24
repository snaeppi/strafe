#pragma once
// Turns a built map into the small form that ships with the game. bmap.h describes the result.
#import <Metal/Metal.h>

#include <filesystem>
#include <string>

namespace bhop {

// `source` and `target` are folders of one map each. The textures go to a folder "textures" next to
// `target`, where maps share them, and files there that no map uses any more are deleted. `cache` keeps
// every encoded texture. Doing it again changes nothing.
bool packMap(id<MTLDevice> device, const std::filesystem::path& source, const std::filesystem::path& target,
             const std::filesystem::path& cache, std::string& error);

}  // namespace bhop
