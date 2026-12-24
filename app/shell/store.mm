#include "shell/store.h"

#import <Foundation/Foundation.h>

#include <filesystem>
#include <fstream>

namespace strafe {
namespace fs = std::filesystem;
namespace {

constexpr int kFormat = 1;

NSString* ns(const std::string& s) { return [NSString stringWithUTF8String:s.c_str()] ?: @""; }

enum class ReadResult { Ok, Missing, Damaged };
struct Json {
    ReadResult result;
    NSDictionary* values;
};
Json readJson(const std::string& path) {
    NSError* error = nil;
    NSData* data = [NSData dataWithContentsOfFile:ns(path) options:0 error:&error];
    if (!data) return {error.code == NSFileReadNoSuchFileError ? ReadResult::Missing : ReadResult::Damaged, nil};
    id parsed = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
    if (![parsed isKindOfClass:NSDictionary.class]) return {ReadResult::Damaged, nil};
    return {ReadResult::Ok, parsed};
}

bool writeJson(const std::string& path, NSDictionary* values) {
    std::error_code ignored;
    fs::create_directories(fs::path(path).parent_path(), ignored);
    NSData* data = [NSJSONSerialization dataWithJSONObject:values
                                                   options:NSJSONWritingPrettyPrinted | NSJSONWritingSortedKeys
                                                     error:nil];
    return data && [data writeToFile:ns(path) options:NSDataWritingAtomic error:nil];
}

template <class T>
T* as(id value) {
    return [value isKindOfClass:[T class]] ? value : nil;
}

std::optional<double> number(NSDictionary* d, NSString* key) {
    NSNumber* n = as<NSNumber>(d[key]);
    if (!n || !std::isfinite(n.doubleValue)) return std::nullopt;
    return n.doubleValue;
}

// Map names come from map files, so they must not be able to point outside the folder.
std::string fileSafe(const std::string& name) {
    std::string safe;
    for (const char c : name) safe += std::isalnum(uint8_t(c)) || c == '_' || c == '-' ? c : '_';
    return safe.empty() ? "unnamed" : safe;
}

// True for an intact start of a replay file that an older version of the game wrote.
bool isOldReplay(const std::string& path) {
    char magic[4] = {};
    uint32_t version = 0;
    std::ifstream file(path, std::ios::binary);
    file.read(magic, sizeof magic).read(reinterpret_cast<char*>(&version), sizeof version);
    return file && std::string_view(magic, sizeof magic) == "BRPL" && version < kReplayVersion;
}

std::string timestamp() {
    NSDateFormatter* stamp = [NSDateFormatter new];
    stamp.locale = [NSLocale localeWithLocaleIdentifier:@"en_US_POSIX"];
    stamp.dateFormat = @"yyyyMMdd-HHmmss-SSS";
    return [stamp stringFromDate:NSDate.date].UTF8String;
}

void rename(const std::string& path, const char* why) {
    std::error_code ignored;
    fs::rename(path, path + "." + why + "-" + timestamp(), ignored);
}

std::optional<Bindings> parseBindings(NSDictionary* saved) {
    if (!saved) return std::nullopt;
    Bindings b = Bindings::defaults();
    // Clear first: a key the player moved from one action to another must not linger on the first.
    for (const ActionInfo& a : actions())
        if (as<NSArray>(saved[ns(a.id)])) b.clear(a.action);
    for (const ActionInfo& a : actions())
        for (id key in as<NSArray>(saved[ns(a.id)]))
            if (NSNumber* n = as<NSNumber>(key); n && n.intValue >= 0 && n.intValue <= kWheelDown) b.bind(a.action, KeyCode(n.intValue));
    return b;
}

}  // namespace

Store::Store(std::string folder) : folder_(std::move(folder)) {}

void Store::moveAside(const std::string& path) {
    rename(path, "damaged");
    recovered_.push_back(fs::path(path).filename().string());
}

void Store::retireOldRun(const std::string& map, bhop::PresetId preset) {
    rename(recordPath(map, preset), "old");
    if (isOldReplay(replayPath(map, preset))) rename(replayPath(map, preset), "old");
}

std::vector<std::string> Store::takeRecovered() { return std::exchange(recovered_, {}); }

Settings Store::loadSettings() {
    Settings settings;
    const std::string path = folder_ + "/settings.json";
    const Json json = readJson(path);
    if (json.result == ReadResult::Damaged) moveAside(path);
    // Each value stands alone: one bad entry keeps its default and the others still load.
    NSDictionary* values = as<NSDictionary>(json.values[@"values"]);
    for (const SettingInfo& i : settingInfos())
        if (const auto v = number(values, ns(i.id))) settings.set(i.setting, float(*v));
    if (NSString* display = as<NSString>(json.values[@"display"])) settings.display = display.UTF8String;
    if (const auto b = parseBindings(as<NSDictionary>(json.values[@"bindings"]))) settings.bindings = *b;
    return settings;
}

bool Store::saveSettings(const Settings& settings) {
    NSMutableDictionary* values = [NSMutableDictionary new];
    for (const SettingInfo& i : settingInfos()) values[ns(i.id)] = @(settings[i.setting]);
    NSMutableDictionary* bindings = [NSMutableDictionary new];
    for (const ActionInfo& a : actions()) {
        NSMutableArray* keys = [NSMutableArray new];
        for (const KeyCode key : settings.bindings.keys(a.action)) [keys addObject:@(key)];
        bindings[ns(a.id)] = keys;
    }
    return writeJson(folder_ + "/settings.json",
                     @{@"format" : @(kFormat), @"values" : values, @"display" : ns(settings.display), @"bindings" : bindings});
}

Progress Store::loadProgress() {
    const std::string path = folder_ + "/progress.json";
    const Json json = readJson(path);
    if (json.result == ReadResult::Damaged) moveAside(path);
    Progress p;
    if (NSString* map = as<NSString>(json.values[@"last_map"])) p.lastMap = map.UTF8String;
    p.hintsDone = number(json.values, @"hints_done").value_or(0) != 0;
    return p;
}

bool Store::saveProgress(const Progress& p) {
    return writeJson(folder_ + "/progress.json",
                     @{@"format" : @(kFormat), @"last_map" : ns(p.lastMap), @"hints_done" : @(p.hintsDone)});
}

std::string Store::recordPath(const std::string& map, bhop::PresetId preset) const {
    return folder_ + "/runs/" + fileSafe(map) + "/" + presetKey(preset) + ".json";
}
std::string Store::replayPath(const std::string& map, bhop::PresetId preset) const {
    return folder_ + "/runs/" + fileSafe(map) + "/" + presetKey(preset) + ".replay";
}

std::optional<bhop::Replay> Store::bestReplay(const std::string& map, bhop::PresetId preset) {
    const std::string path = replayPath(map, preset);
    if (!fs::exists(path)) return std::nullopt;
    if (isOldReplay(path)) {
        retireOldRun(map, preset);
        return std::nullopt;
    }
    std::optional<bhop::Replay> replay = bhop::loadReplay(path);
    if (!replay || replay->ticks == 0 || replay->commands.empty() || replay->map != map || replay->preset != preset) {
        moveAside(path);
        return std::nullopt;
    }
    return replay;
}

std::optional<Record> Store::record(const std::string& map, bhop::PresetId preset) {
    const std::string path = recordPath(map, preset);
    Json json = readJson(path);
    if (json.result == ReadResult::Damaged) moveAside(path);
    if (json.result == ReadResult::Ok && number(json.values, @"rules").value_or(1) < kReplayVersion) {
        retireOldRun(map, preset);
        json = {};
    }

    Record r;
    r.tick = bhop::preset(preset).tick;
    if (const auto ticks = number(json.values, @"ticks"); ticks && *ticks >= 1 && *ticks < 4e9) r.ticks = uint32_t(*ticks);
    r.date = number(json.values, @"date").value_or(0);
    if (const auto n = number(json.values, @"finishes"); n && *n >= 0 && *n < 4e9) r.finishes = uint32_t(*n);
    if (r.ticks) return r;

    // The time is also in the replay, which survives if only the small file was lost.
    if (const auto replay = bestReplay(map, preset)) {
        r.ticks = replay->ticks;
        r.finishes = std::max(r.finishes, 1u);
        return r;
    }
    return std::nullopt;
}

bool Store::addFinish(const bhop::Replay& run) {
    Record r = record(run.map, run.preset).value_or(Record{.tick = bhop::preset(run.preset).tick});
    const bool best = r.ticks == 0 || run.ticks < r.ticks;
    ++r.finishes;
    if (best) {
        r.ticks = run.ticks;
        r.date = NSDate.date.timeIntervalSince1970;
        const std::string path = replayPath(run.map, run.preset);
        std::error_code ignored;
        fs::create_directories(fs::path(path).parent_path(), ignored);
        bhop::saveReplay(run, path);
    }
    writeJson(recordPath(run.map, run.preset),
              @{@"format" : @(kFormat), @"rules" : @(kReplayVersion), @"ticks" : @(r.ticks), @"tick" : @(r.tick), @"seconds" : @(r.seconds()),
                @"date" : @(r.date), @"finishes" : @(r.finishes)});
    return best;
}

bool Store::addAttempt(const bhop::Replay& attempt) {
    const fs::path folder = folder_ + "/attempts/" + fileSafe(attempt.map);
    std::error_code ignored;
    fs::create_directories(folder, ignored);
    const std::string name = timestamp() + "-" + presetKey(attempt.preset);
    fs::path path = folder / (name + ".replay");
    for (int i = 2; fs::exists(path); ++i) path = folder / (name + "-" + std::to_string(i) + ".replay");
    if (!bhop::saveReplay(attempt, path)) return false;

    std::vector<fs::path> kept;
    for (const auto& entry : fs::directory_iterator(folder, ignored))
        if (entry.path().extension() == ".replay") kept.push_back(entry.path());
    if (kept.size() <= kKeptAttempts) return true;
    std::ranges::sort(kept);  // by time, because of the names
    for (size_t i = 0; i < kept.size() - kKeptAttempts; ++i) fs::remove(kept[i], ignored);
    return true;
}

}  // namespace strafe
