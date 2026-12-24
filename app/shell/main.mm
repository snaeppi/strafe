#import <AppKit/AppKit.h>

#include "shell/app_controller.h"
#include "shell/app_name.h"
#include "shell/automation.h"
#include "shell/import.h"

int main(int argc, char** argv) {
    @autoreleasepool {
        std::string error;
        const std::vector<std::string> arguments(argv + 1, argv + argc);
        if (!arguments.empty() && arguments[0] == "--import") return strafe::importMaps({arguments.begin() + 1, arguments.end()});
        if (!arguments.empty() && arguments[0] == "--pack") return strafe::packMap({arguments.begin() + 1, arguments.end()});
        const auto options = strafe::parseOptions(arguments, error);
        if (!options || options->help) {
            FILE* to = options ? stdout : stderr;
            if (!error.empty()) fprintf(to, "%s\n\n", error.c_str());
            fprintf(to, "%s [options]\n%s", strafe::kAppName, strafe::usage());
            return options ? 0 : 2;
        }
        if (!options->thumbnail.empty() || (!options->screenshot.empty() && options->menu.empty() && options->press.empty())) {
            const std::string maps = options->maps.empty() ? std::string(NSBundle.mainBundle.resourcePath.UTF8String) + "/maps" : options->maps;
            return strafe::renderPicture(*options, maps);
        }
        NSApplication* app = NSApplication.sharedApplication;
        app.activationPolicy = NSApplicationActivationPolicyRegular;
        SFAppController* controller = [[SFAppController alloc] initWithOptions:*options];
        app.delegate = controller;
        [app run];
    }
    return 0;
}
