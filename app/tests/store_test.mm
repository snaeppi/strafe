#include "shell/store.h"

#include <unistd.h>

#include <cmath>
#include <filesystem>
#include <fstream>

#include "tests/check.h"

using namespace strafe;
namespace fs = std::filesystem;

namespace {

std::string freshFolder() {
    static int count = 0;
    const fs::path folder = fs::temp_directory_path() / ("strafe-test-" + std::to_string(getpid()) + "-" + std::to_string(count++));
    fs::remove_all(folder);
    return folder;
}

bhop::Replay finishedRun(uint32_t ticks, const char* map = "surf_a") {
    bhop::Replay r{.map = map, .preset = bhop::PresetId::Surf, .ticks = ticks, .commands = {}};
    r.commands.resize(ticks + 5);
    return r;
}

void write(const std::string& path, const std::string& text) { std::ofstream(path) << text; }

}  // namespace

TEST(settings_survive_a_round_trip) {
    Store store(freshFolder());
    CHECK(store.loadSettings() == Settings{});
    Settings s;
    s.set(Setting::Sensitivity, 1.37f);
    s.set(Setting::FieldOfView, 500);
    CHECK_NEAR(s[Setting::FieldOfView], 120, 1e-6);
    s.bindings.bind(Action::Walk, 0x38);
    s.bindings.clear(Action::Restart);
    CHECK(store.saveSettings(s));
    CHECK(store.loadSettings() == s);
}

TEST(picture_settings_survive_and_old_files_have_none) {
    const std::string folder = freshFolder();
    Store store(folder);
    Settings s;
    s.setPicture({.display = "37D8832A-2D66-02CA-B9F7-8F30A301B230", .aspect = Aspect::Ratio4x3, .height = 960, .stretched = true, .rate = 59.94f});
    CHECK(store.saveSettings(s));
    CHECK(store.loadSettings() == s && store.loadSettings().picture() == s.picture());
    // From version 1.0, before these settings.
    write(folder + "/settings.json", R"({"format": 1, "values": {"fullscreen": 1, "field_of_view": 100}})");
    CHECK(store.loadSettings().picture() == PictureChoice{});
    write(folder + "/settings.json", R"({"display": 5, "values": {"aspect_ratio": 99, "resolution": -3, "refresh_rate": "fast"}})");
    CHECK((store.loadSettings().picture() == PictureChoice{.aspect = Aspect::Ratio4x3}));
}

TEST(one_bad_setting_does_not_lose_the_others) {
    const std::string folder = freshFolder();
    Store store(folder);
    fs::create_directories(folder);
    write(folder + "/settings.json",
          R"({"values": {"sensitivity": 1.5, "field_of_view": "wide", "brightness": 1e300, "future": 3},
              "bindings": {"jump": [9, "x", -4, 999999], "nonsense": 5, "duck": 7}})");
    const Settings s = store.loadSettings();
    CHECK_NEAR(s[Setting::Sensitivity], 1.5, 1e-6);
    CHECK_NEAR(s[Setting::FieldOfView], 90, 1e-6);
    CHECK(s[Setting::Brightness] >= -2 && s[Setting::Brightness] <= 2);
    CHECK(s.bindings.keys(Action::Jump).size() == 1);
    CHECK(s.bindings.keys(Action::Duck).size() == 2);
    CHECK(store.takeRecovered().empty());
}

TEST(damaged_files_are_kept_aside) {
    const std::string folder = freshFolder();
    Store store(folder);
    fs::create_directories(folder);
    write(folder + "/settings.json", "{\"values\": {\"sensi");
    write(folder + "/progress.json", "[1, 2]");
    CHECK(store.loadSettings() == Settings{});
    CHECK(store.loadProgress().lastMap.empty());
    CHECK(store.takeRecovered().size() == 2);
    size_t aside = 0;
    for (const auto& e : fs::directory_iterator(folder)) aside += e.path().string().find(".damaged-") != std::string::npos;
    CHECK(aside == 2);
}

TEST(only_faster_runs_replace_the_best) {
    Store store(freshFolder());
    CHECK(!store.record("surf_a", bhop::PresetId::Surf));
    CHECK(store.addFinish(finishedRun(1000)));
    CHECK(!store.addFinish(finishedRun(1100)));
    CHECK(!store.addFinish(finishedRun(1000)));
    CHECK(store.addFinish(finishedRun(900)));
    const auto r = store.record("surf_a", bhop::PresetId::Surf);
    CHECK(r && r->ticks == 900 && r->finishes == 4);
    CHECK_NEAR(r->seconds(), 13.5, 1e-4);
    CHECK(store.bestReplay("surf_a", bhop::PresetId::Surf)->commands.size() == 905);
    CHECK(!store.record("surf_a", bhop::PresetId::Bhop));  // presets are separate
    CHECK(!store.record("surf_b", bhop::PresetId::Surf));
}

TEST(a_lost_record_comes_back_from_the_replay) {
    const std::string folder = freshFolder();
    Store store(folder);
    store.addFinish(finishedRun(700));
    write(folder + "/runs/surf_a/surf.json", "garbage");
    const auto r = store.record("surf_a", bhop::PresetId::Surf);
    CHECK(r && r->ticks == 700);
}

TEST(a_damaged_replay_keeps_the_time) {
    const std::string folder = freshFolder();
    Store store(folder);
    store.addFinish(finishedRun(700));
    store.addFinish(finishedRun(400, "surf_b"));
    write(folder + "/runs/surf_a/surf.replay", "not a replay");
    CHECK(!store.bestReplay("surf_a", bhop::PresetId::Surf));
    CHECK(store.record("surf_a", bhop::PresetId::Surf)->ticks == 700);
    CHECK(store.bestReplay("surf_b", bhop::PresetId::Surf));  // the other map is untouched
    CHECK(store.takeRecovered().size() == 1);

    fs::resize_file(folder + "/runs/surf_b/surf.replay", 60);  // cut off in the middle
    CHECK(!store.bestReplay("surf_b", bhop::PresetId::Surf));
}

TEST(the_app_knows_the_replay_version) {
    const std::string folder = freshFolder();
    Store(folder).addFinish(finishedRun(700));
    uint32_t start[2] = {};
    std::ifstream(folder + "/runs/surf_a/surf.replay", std::ios::binary).read(reinterpret_cast<char*>(start), sizeof start);
    CHECK(start[1] == kReplayVersion);  // if this fails, core has moved on: raise the constant
}

TEST(runs_from_older_rules_are_no_record_but_are_kept) {
    const std::string folder = freshFolder(), run = folder + "/runs/surf_a/surf";
    Store store(folder);
    store.addFinish(finishedRun(700));
    store.addFinish(finishedRun(400, "surf_b"));
    std::fstream replay(run + ".replay", std::ios::binary | std::ios::in | std::ios::out);
    replay.seekp(4).put(1);
    replay.close();
    write(run + ".json", R"({"format": 1, "ticks": 700, "finishes": 4})");  // as version 1 wrote it

    CHECK(!store.record("surf_a", bhop::PresetId::Surf));
    CHECK(!store.bestReplay("surf_a", bhop::PresetId::Surf));
    CHECK(store.takeRecovered().empty());  // nothing to tell the player
    size_t kept = 0;
    for (const auto& e : fs::directory_iterator(folder + "/runs/surf_a")) kept += e.path().string().find(".old-") != std::string::npos;
    CHECK(kept == 2);
    CHECK(store.record("surf_b", bhop::PresetId::Surf)->ticks == 400);

    CHECK(store.addFinish(finishedRun(900)));  // slower than the old time, and still the first record
    CHECK(store.record("surf_a", bhop::PresetId::Surf)->finishes == 1);
}

TEST(an_old_replay_alone_is_retired_too) {
    const std::string folder = freshFolder(), path = folder + "/runs/surf_a/surf.replay";
    Store store(folder);
    fs::create_directories(folder + "/runs/surf_a");
    std::ofstream(path, std::ios::binary).write("BRPL\1\0\0\0", 8);
    CHECK(!store.bestReplay("surf_a", bhop::PresetId::Surf));
    CHECK(!fs::exists(path) && store.takeRecovered().empty());
}

TEST(attempts_are_all_kept_until_there_are_many) {
    const std::string folder = freshFolder(), attempts = folder + "/attempts/surf_a";
    Store store(folder);
    const auto files = [&] {
        std::vector<fs::path> found;
        for (const auto& e : fs::directory_iterator(attempts)) found.push_back(e.path());
        std::ranges::sort(found);
        return found;
    };
    bhop::Replay unfinished = finishedRun(200);
    unfinished.ticks = 0;
    CHECK(store.addAttempt(unfinished) && store.addAttempt(finishedRun(300)) && store.addAttempt(finishedRun(300)));
    CHECK(files().size() == 3);
    for (const fs::path& file : files()) CHECK(bhop::loadReplay(file));
    CHECK(!store.record("surf_a", bhop::PresetId::Surf));  // attempts are no records

    const fs::path oldest = attempts + "/20200101-000000-000-surf.replay";
    fs::copy_file(files().front(), oldest);
    while (files().size() < Store::kKeptAttempts) store.addAttempt(finishedRun(1));
    CHECK(fs::exists(oldest));
    store.addAttempt(finishedRun(1));
    CHECK(files().size() == Store::kKeptAttempts && !fs::exists(oldest));
}

TEST(map_names_cannot_escape_the_folder) {
    const std::string folder = freshFolder();
    Store store(folder);
    CHECK(store.addFinish(finishedRun(100, "../../evil/x")));
    CHECK(fs::exists(folder + "/runs/______evil_x/surf.json"));
}
