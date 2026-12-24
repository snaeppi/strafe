#include "shell/maps.h"

#import <Foundation/Foundation.h>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <tuple>

#include "bhop/run.h"
#include "bhop/world.h"

namespace strafe {
namespace fs = std::filesystem;
namespace {

float positive(NSDictionary* d, NSString* key) {
    NSNumber* n = d[key];
    return [n isKindOfClass:NSNumber.class] && n.doubleValue > 0 ? n.floatValue : 0;
}

std::vector<std::string> strings(NSDictionary* d, NSString* key) {
    std::vector<std::string> all;
    NSArray* list = d[key];
    if (![list isKindOfClass:NSArray.class]) return all;
    for (NSString* s in list)
        if ([s isKindOfClass:NSString.class] && s.length) all.push_back(s.UTF8String);
    return all;
}

std::string inOneParagraph(NSString* text) {
    NSArray* words = [text componentsSeparatedByCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    return [[words filteredArrayUsingPredicate:[NSPredicate predicateWithFormat:@"length > 0"]] componentsJoinedByString:@" "].UTF8String;
}

// "Ann", "Ann and Bob", "Ann, Bob and Cid".
std::string joined(const std::vector<std::string>& names) {
    std::string all;
    for (size_t i = 0; i < names.size(); ++i) all += (i == 0 ? "" : i + 1 == names.size() ? " and " : ", ") + names[i];
    return all;
}

std::string creditsFrom(NSDictionary* info) {
    const std::string authors = joined(strings(info, @"authors")), helpers = joined(strings(info, @"contributors"));
    if (authors.empty()) return "";
    std::string line = "Made by " + authors + (helpers.empty() ? "" : " with " + helpers);
    if (NSString* date = info[@"created"]; [date isKindOfClass:NSString.class] && date.length >= 4) line += ", " + std::string([date substringToIndex:4].UTF8String);
    return line + ".";
}

// x, y, z, yaw and pitch.
std::optional<CameraPose> viewFrom(NSDictionary* info) {
    NSArray* list = info[@"view"];
    if (![list isKindOfClass:NSArray.class] || list.count != 5) return std::nullopt;
    float v[5];
    for (NSUInteger i = 0; i < 5; ++i) {
        if (![list[i] isKindOfClass:NSNumber.class]) return std::nullopt;
        v[i] = [list[i] floatValue];
    }
    return CameraPose{.eye = {v[0], v[1], v[2]}, .yaw = v[3], .pitch = v[4]};
}

StageNames stagesFrom(NSDictionary* info) {
    StageNames stages;
    NSArray* list = info[@"stages"];
    if (![list isKindOfClass:NSArray.class] || !list.count) return stages;
    stages.onePiece = true;
    for (NSDictionary* s in list) {
        if (![s isKindOfClass:NSDictionary.class]) return {};
        NSString* name = s[@"name"];
        stages.names.push_back([name isKindOfClass:NSString.class] ? name.UTF8String : "");
        if ([s[@"kind"] isEqual:@"stage"]) stages.onePiece = false;
    }
    return stages;
}

}  // namespace

std::optional<MapEntry> readMap(const std::string& path) {
    std::string error;
    const std::optional<bhop::MapData> data = bhop::loadMap(path, error);
    if (!data || data->spawns.empty()) {
        NSLog(@"Skipping map: %s", error.empty() ? "no spawn point" : error.c_str());
        return std::nullopt;
    }
    const auto text = [](const char (&s)[64]) { return std::string(s, strnlen(s, sizeof s)); };
    MapEntry e;
    e.name = text(data->meta.name);
    e.title = text(data->meta.title);
    e.path = path;
    e.folder = fs::path(path).parent_path();
    e.preset = data->meta.preset <= uint32_t(bhop::PresetId::Surf) ? bhop::PresetId(data->meta.preset) : bhop::PresetId::Stock;
    e.stageCount = data->meta.stageCount;
    e.training = e.name.starts_with("train");
    const auto beside = [&](const char* file) {
        const std::string p = e.folder + "/" + file;
        return fs::exists(p) ? p : std::string();
    };
    e.thumbnail = beside("thumbnail.png");
    if (const std::string route = beside("route.replay"); !route.empty())
        if (bhop::loadReplay(route)) e.route = route;  // refused if recorded by an older version

    if (NSData* json = [NSData dataWithContentsOfFile:@((e.folder + "/info.json").c_str())]) {
        NSDictionary* info = [NSJSONSerialization JSONObjectWithData:json options:0 error:nil];
        if ([info isKindOfClass:NSDictionary.class]) {
            if (NSString* d = info[@"description"]; [d isKindOfClass:NSString.class]) e.description = inOneParagraph(d);
            e.community = [info[@"community"] isEqual:@YES];
            e.credits = creditsFrom(info);
            e.stages = stagesFrom(info);
            e.view = viewFrom(info);
            e.tier = int(positive(info, @"tier"));
        }
    }
    return e;
}

std::vector<MapEntry> findMaps(const std::vector<std::string>& folders) {
    std::vector<MapEntry> maps;
    std::error_code error;
    for (const std::string& folder : folders)
        for (const auto& entry : fs::directory_iterator(folder, error))
            if (const fs::path map = entry.path() / "map.bmap"; fs::exists(map, error))
                if (auto e = readMap(map); e && std::ranges::find(maps, e->name, &MapEntry::name) == maps.end()) maps.push_back(std::move(*e));
    std::ranges::sort(maps, {}, [](const MapEntry& m) { return std::make_tuple(m.community, !m.training, m.preset, m.tier, m.title); });
    return maps;
}

}  // namespace strafe
