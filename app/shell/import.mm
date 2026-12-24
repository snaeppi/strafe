#include "shell/import.h"

#import <AppKit/AppKit.h>
#import <Metal/Metal.h>
#include <unistd.h>

#include "pack.h"

namespace strafe {

int importMaps(const std::vector<std::string>& arguments) {
    NSURL* blender = [NSWorkspace.sharedWorkspace URLForApplicationWithBundleIdentifier:@"org.blenderfoundation.blender"];
    if (!blender) {
        fprintf(stderr, "Importing maps needs Blender, which is free. Get it from https://www.blender.org/download/, move it to\n"
                        "the Applications folder and try again.\n");
        return 1;
    }
    const std::string program = [NSBundle bundleWithURL:blender].executablePath.UTF8String;
    const std::string script = std::string(NSBundle.mainBundle.resourcePath.UTF8String) + "/importer/mapimport/import_maps.py";
    std::vector<std::string> command = {program, "-b", "-q", "--factory-startup", "--python-exit-code", "2", "--python", script, "--",
                                        "--game", NSBundle.mainBundle.executablePath.UTF8String};
    command.insert(command.end(), arguments.begin(), arguments.end());
    std::vector<char*> raw;
    for (std::string& part : command) raw.push_back(part.data());
    raw.push_back(nullptr);
    execv(raw[0], raw.data());
    fprintf(stderr, "Blender does not start: %s\n", strerror(errno));
    return 1;
}

int packMap(const std::vector<std::string>& arguments) {
    if (arguments.size() != 3) return fprintf(stderr, "--pack needs a built map's folder, the folder to write and a folder for encoded textures\n"), 2;
    std::string error;
    if (bhop::packMap(MTLCreateSystemDefaultDevice(), arguments[0], arguments[1], arguments[2], error)) return 0;
    return fprintf(stderr, "%s\n", error.c_str()), 1;
}

}  // namespace strafe
