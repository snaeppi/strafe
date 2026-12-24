#include "shell/maps.h"

#import <Foundation/Foundation.h>

#include <algorithm>
#include <filesystem>
#include <fstream>

#include "bhop/bmap.h"
#include "tests/check.h"

using namespace strafe;
namespace fs = std::filesystem;

namespace {

struct Folder {
    fs::path path = fs::path(NSTemporaryDirectory().UTF8String) / ("maps-test-" + std::to_string(getpid()));
    Folder() { fs::remove_all(path); }
    ~Folder() { fs::remove_all(path); }

    // The test map under another name.
    void add(const std::string& folder, const std::string& name, const std::string& info) const {
        const fs::path to = path / folder / name;
        fs::create_directories(to);
        std::ifstream in(TEST_MAP, std::ios::binary);
        std::string bytes{std::istreambuf_iterator<char>(in), {}};
        const std::string known = "testroom";
        const size_t at = bytes.find(known + std::string(1, '\0'));
        CHECK(at != std::string::npos);
        std::string field = name;
        field.resize(64);
        bytes.replace(at, 64, field);
        std::ofstream(to / "map.bmap", std::ios::binary) << bytes;
        std::ofstream(to / "info.json") << info;
    }
};

}  // namespace

TEST(maps_come_from_both_folders_and_name_their_authors) {
    const Folder f;
    f.add("own", "ours", R"({"description": "Ours, \n\n and only ours. "})");
    f.add("more", "bhop_two", R"({"community": true, "authors": ["Ann"], "contributors": ["Bob", "Cid"], "created": "2014-03-18", "tier": 3,
        "stages": [{"name": "Red", "kind": "stage"}, {"name": "", "kind": "stage"}]})");
    f.add("more", "bhop_one", R"({"community": true, "tier": 1, "stages": [{"name": "", "kind": "start"}, {"name": "", "kind": "checkpoint"}]})");
    f.add("more", "ours", R"({"community": true, "description": "Another one with the name of ours."})");
    f.add("more", "broken_info", R"({"community": "yes", "authors": 4, "tier": "x", "created": 7, "stages": ["a"]})");
    std::ofstream(f.path / "more" / "a file");

    const std::vector<MapEntry> maps = findMaps({f.path / "own", f.path / "more", f.path / "missing"});
    std::vector<std::string> names;
    for (const MapEntry& m : maps) names.push_back(m.name);
    CHECK((names == std::vector<std::string>{"broken_info", "ours", "bhop_one", "bhop_two"} ||
           names == std::vector<std::string>{"ours", "broken_info", "bhop_one", "bhop_two"}));  // ours first, then from easy to hard
    if (names.size() != 4) return;
    const auto find = [&](const char* name) { return *std::ranges::find(maps, name, &MapEntry::name); };
    CHECK(find("ours").description == "Ours, and only ours." && !find("ours").community && find("ours").credits.empty());
    CHECK(find("broken_info").credits.empty() && find("broken_info").tier == 0 && !find("broken_info").stages.onePiece);
    const MapEntry two = find("bhop_two");
    CHECK(two.community && two.tier == 3 && two.credits == "Made by Ann with Bob and Cid, 2014.");
    CHECK(two.stages.reached(0) == "Red" && !two.stages.onePiece && find("bhop_one").stages.onePiece);
}
