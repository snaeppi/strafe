#include "search.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdio>

#include "leg.h"
#include "obstacle.h"
#include "plans.h"
#include "workers.h"

namespace bhop::bot {
namespace {

constexpr float kBinLength = 64;          // units of route whose situations compete with each other
constexpr double kTicksPerSecond = 12e6;  // of search, for six threads on an M4 Pro
constexpr size_t kPicks = 64;             // situations continued per bin and sweep
constexpr size_t kPlans = 24;             // plans tried from each
constexpr int kTriesPerPlan = 6;          // for a skill with mistakes
constexpr float kNeededShare = 0.6f;      // of those tries that must work
constexpr size_t kNodesBeforeCleanup = 400'000;

// ---- Which situations count as similar ----

// A situation in units of what makes a difference: one unit apart is clearly another situation.
struct Traits {
    float speed, aside, height, off, climb, support, progress;

    std::array<float, 7> all() const { return {speed, aside, height, off, climb, support, progress}; }
    uint64_t cell() const {
        uint64_t key = 0;
        for (const float v : all()) key = key << 8 | uint8_t(int8_t(std::clamp(std::floor(v), -127.0f, 127.0f)));
        return key;
    }
    float distance(const Traits& other) const {
        const auto a = all(), b = other.all();
        float sum = 0;
        for (size_t i = 0; i < a.size(); ++i) sum += (a[i] - b[i]) * (a[i] - b[i]);
        return std::sqrt(sum);
    }
};

Traits traitsOf(const Course& course, const Node& node) {
    const PlayerState& p = node.attempt.player;
    const Vec3 forward = course.route().direction(node.along);
    const Vec3 away = p.origin - course.route().at(node.along);
    const float speed = std::max(length2D(p.velocity), 50.0f);
    return {.speed = std::log(speed / 50) / 0.08f,
            .aside = (away.y * forward.x - away.x * forward.y) / 40,
            .height = away.z / 48,
            .off = angleBetween(headingOf(forward), headingOf(p.velocity)) / 15,
            .climb = p.onGround() ? 0 : p.velocity.z / 120,
            .support = p.onGround() ? 0.0f : node.driver.onRamp() ? 4.0f : 8.0f,
            .progress = 4 * float(node.attempt.stage + (node.attempt.phase == RunPhase::Running ? 1 : 0))};
}

// ---- Search ----

class Search {
public:
    Search(const Course& course, const Options& options)
        : course_(course), options_(options), workers_(options.threads),
          bins_(size_t(course.route().length() / kBinLength) + 2) {
        const Attempt spawn = course.spawn();
        Node root{.attempt = spawn, .driver = Driver(options_.skill, course.world().data().spawns[0].yaw)};
        root.along = course.route().follow(0, spawn.player.origin);
        root.value = remainingCost(course, root);
        add(cellFor(root), root);
    }

    Solution run() {
        const auto start = std::chrono::steady_clock::now();
        const uint64_t budget = uint64_t(double(options_.seconds) * kTicksPerSecond);
        uint64_t lastAdvance = 0;
        size_t frontier = 0;
        for (sweep_ = 0; ticks_ < budget; ++sweep_) {
            // Until there is a run, spend most of the time where the search is stuck.
            constexpr size_t kStuckBins = 40;
            const bool everywhere = best_ >= 0 || sweep_ % 4 == 0;
            sweep(everywhere || frontier < kStuckBins ? 0 : frontier - kStuckBins);
            if (best_ >= 0 && !options_.skill.makesMistakes()) polish();
            learn();
            if (nodes_.size() > kNodesBeforeCleanup) dropForgottenNodes();
            if (furthestSupported() > frontier || best_ >= 0) {
                frontier = furthestSupported();
                lastAdvance = ticks_;
            }
            report();
            // A search that has not moved for a third of its budget is not going to.
            if (best_ < 0 && ticks_ - lastAdvance > budget / 3) break;
        }

        Solution solution;
        if (best_ >= 0) replayBest(solution);
        else solution.obstacle = examineObstacle(course_, options_, reachable());
        solution.simulatedTicks = ticks_;
        const std::chrono::duration<double> took = std::chrono::steady_clock::now() - start;
        solution.wallSeconds = took.count();
        return solution;
    }

private:
    struct Cell;
    // Where a plan led.
    struct Lead {
        Plan plan;
        const Cell* to = nullptr;  // null for the finish
        float costs = 0;           // value there minus value here
        float outlook() const { return costs + (to ? to->surcharge : 0); }
    };
    // The best known situation of its kind, and what became of the plans that started from it.
    struct Cell {
        int32_t node = -1;
        // How much worse than Node::value the rest turned out to be. Tells situations that are fast
        // but doomed from those that lead somewhere. For a cell that was never continued from, a guess
        // by the experience with similar ones.
        float surcharge = 0;
        Traits traits{};
        bool explored = false;
        std::vector<Lead> leads;  // the best few
    };
    using Bin = std::unordered_map<uint64_t, Cell>;

    size_t binOf(const Node& node) const {
        return std::min(size_t(std::max(node.along, 0.0f) / kBinLength), bins_.size() - 1);
    }

    Cell& cellFor(const Node& node) { return bins_[binOf(node)][traitsOf(course_, node).cell()]; }

    // Returns whether the node is the best of its kind so far.
    bool add(Cell& cell, const Node& node) {
        if (cell.node >= 0 && nodes_[size_t(cell.node)].value <= node.value) return false;
        cell.node = int32_t(nodes_.size());
        cell.traits = traitsOf(course_, node);
        nodes_.push_back(node);
        return true;
    }

    // The cells of a bin from the most to the least promising.
    std::vector<Cell*> ranked(Bin& bin) const {
        std::vector<Cell*> cells;
        for (auto& [key, cell] : bin) cells.push_back(&cell);
        const auto outlook = [&](const Cell* c) { return nodes_[size_t(c->node)].value + c->surcharge; };
        std::ranges::sort(cells, [&](const Cell* a, const Cell* b) {
            const float outlookA = outlook(a), outlookB = outlook(b);
            return outlookA != outlookB ? outlookA < outlookB : a->node < b->node;
        });
        return cells;
    }

    // The most promising situations, and a selection of the others that favours the better ones.
    std::vector<Cell*> choose(Bin& bin) {
        const std::vector<Cell*> cells = ranked(bin);
        constexpr size_t kBest = kPicks / 2;
        constexpr float kFavour = 1.5f;  // above 1 favours the better ones
        if (cells.size() <= kPicks) return cells;
        std::vector<Cell*> picks(cells.begin(), cells.begin() + std::ptrdiff_t(kBest));
        Random random(mixSeeds(options_.seed, ++draws_));
        while (picks.size() < kPicks)
            picks.push_back(cells[size_t(std::pow(random.unit(), kFavour) * float(cells.size()))]);
        return withoutRepeats(picks);
    }

    static std::vector<Cell*> withoutRepeats(std::vector<Cell*> cells) {
        std::ranges::sort(cells, {}, &Cell::node);
        cells.erase(std::ranges::unique(cells).begin(), cells.end());
        return cells;
    }

    // Passes on what the last sweep learned, from the finish back to the start.
    void learn() {
        for (size_t bin = bins_.size(); bin-- > 0;) {
            std::vector<Cell*> cells;
            for (auto& [key, cell] : bins_[bin]) cells.push_back(&cell);
            std::ranges::sort(cells, [&](const Cell* a, const Cell* b) {
                const float alongA = nodes_[size_t(a->node)].along, alongB = nodes_[size_t(b->node)].along;
                return alongA != alongB ? alongA > alongB : a->node < b->node;
            });
            const auto unexplored = std::ranges::stable_partition(cells, &Cell::explored);
            const std::span<Cell* const> explored(cells.begin(), unexplored.begin());
            constexpr float kHopeless = 30;  // seconds
            for (Cell* cell : explored) {
                cell->surcharge = kHopeless;
                for (const Lead& lead : cell->leads) cell->surcharge = std::min(cell->surcharge, lead.outlook());
            }
            if (explored.empty()) continue;
            workers_.run(unexplored.size(), [&](size_t i) { unexplored[i]->surcharge = guess(*unexplored[i], explored); });
        }
    }

    // What similar cells went through, with more hope the less similar they are.
    static float guess(const Cell& cell, std::span<Cell* const> explored) {
        constexpr float kHopePerDistance = 1;  // seconds
        float sum = 0, weights = 0, nearest = 1e9f;
        for (const Cell* other : explored) {
            const float distance = cell.traits.distance(other->traits);
            const float weight = 1 / (0.1f + distance * distance * distance * distance);
            sum += weight * other->surcharge;
            weights += weight;
            nearest = std::min(nearest, distance);
        }
        return sum / weights - kHopePerDistance * nearest;
    }

    // `found` includes what became of the leads known before, because they are tried first.
    void remember(Cell& cell, std::vector<Lead> found) {
        constexpr size_t kKept = 4;
        cell.explored = true;
        std::ranges::stable_sort(found, {}, &Lead::outlook);
        if (found.size() > kKept) found.resize(kKept);
        cell.leads = std::move(found);
    }

    void sweep(size_t firstBin) {
        for (size_t bin = firstBin; bin < bins_.size(); ++bin) {
            std::vector<Cell*> picks = choose(bins_[bin]);
            constexpr int kRounds = 3;  // short legs may end in the bin they started in
            for (int round = 0; round < kRounds && !picks.empty(); ++round) {
                picks = extend(picks);
                std::erase_if(picks, [&](const Cell* c) { return binOf(nodes_[size_t(c->node)]) != bin; });
                if (picks.size() > kPicks) picks.resize(kPicks);
            }
        }
    }

    // The k-th plan to try from a cell. What worked from there before comes first: plans steer
    // towards the route, so they mostly also work from a slightly better place.
    Plan nextPlan(const Cell& cell, size_t k, Random& random) const {
        constexpr size_t kVariations = 8;
        const Node& from = nodes_[size_t(cell.node)];
        const std::vector<Lead>& leads = cell.leads;
        if (k < leads.size()) return leads[k].plan;
        if (!leads.empty() && k < leads.size() + kVariations)
            return varyPlan(leads[k % leads.size()].plan, random.inLog(0.05f, 1.0f), options_.skill, random);
        if (from.parent >= 0 && random.chance(0.4f)) return varyPlan(from.plan, 1, options_.skill, random);
        return drawPlan(course_, from.attempt.player, from.along, options_.skill, random);
    }

    // Plays plans from every pick and returns the cells that got a better situation from it.
    std::vector<Cell*> extend(const std::vector<Cell*>& picks) {
        struct Found {
            std::vector<Node> alive, finished;
            uint64_t ticks = 0;
        };
        std::vector<Found> found(picks.size());
        std::vector<Node> origins;
        for (const Cell* cell : picks) origins.push_back(nodes_[size_t(cell->node)]);
        const uint64_t firstDraw = draws_;
        draws_ += picks.size();
        workers_.run(picks.size(), [&](size_t i) {
            Random random(mixSeeds(options_.seed, firstDraw + i + 1));
            for (size_t k = 0; k < kPlans; ++k) {
                Node node = origins[i];
                const LegEnd end = tryPlan(node, nextPlan(*picks[i], k, random), random, found[i].ticks);
                if (end == LegEnd::Failed) continue;
                node.parent = picks[i]->node;
                node.value = node.cost + (end == LegEnd::Finished ? 0 : remainingCost(course_, node));
                (end == LegEnd::Finished ? found[i].finished : found[i].alive).push_back(node);
            }
        });

        std::vector<Cell*> improved;
        for (size_t i = 0; i < picks.size(); ++i) {
            std::vector<Lead> leads;
            ticks_ += found[i].ticks;
            for (const Node& node : found[i].alive) {
                Cell& cell = cellFor(node);
                if (add(cell, node)) improved.push_back(&cell);
                leads.push_back({node.plan, &cell, node.value - origins[i].value});
            }
            for (const Node& node : found[i].finished) {
                leads.push_back({node.plan, nullptr, node.value - origins[i].value});
                if (best_ >= 0 && nodes_[size_t(best_)].cost <= node.cost) continue;
                best_ = int32_t(nodes_.size());
                nodes_.push_back(node);
            }
            remember(*picks[i], std::move(leads));
        }
        return withoutRepeats(improved);
    }

    // Improves the best run by small changes: varies the plans of a few legs in a row and keeps the
    // rest. Plans steer towards the route, so the rest often still works after a change.
    void polish() {
        constexpr size_t kBatches = 40, kBatch = 60;
        std::vector<Node> run;
        for (const int32_t node : pathTo(best_)) run.push_back(nodes_[size_t(node)]);
        struct Change {
            size_t from = 0;         // the run is the same up to this step
            std::vector<Node> rest;  // empty if the change was no improvement
            uint64_t ticks = 0;
        };
        for (size_t batch = 0; batch < kBatches; ++batch) {
            std::vector<Change> changes(kBatch);
            const uint64_t firstDraw = draws_;
            draws_ += kBatch;
            workers_.run(kBatch, [&](size_t i) {
                Random random(mixSeeds(options_.seed, firstDraw + i + 1));
                Change& change = changes[i];
                change.from = size_t(random.unit() * float(run.size() - 1));
                const size_t varied = 1 + size_t(random.unit() * 3);
                const float amount = random.inLog(0.03f, 1.0f);
                change.rest = changedRest(run, change.from, varied, amount, random, change.ticks);
            });
            const Change* best = nullptr;
            for (const Change& c : changes) {
                ticks_ += c.ticks;
                if (!c.rest.empty() && (!best || c.rest.back().cost < best->rest.back().cost)) best = &c;
            }
            if (!best) continue;
            run.erase(run.begin() + std::ptrdiff_t(best->from) + 1, run.end());
            run.insert(run.end(), best->rest.begin(), best->rest.end());
        }
        keepRun(run);
    }

    std::vector<Node> changedRest(const std::vector<Node>& run, size_t from, size_t varied, float amount,
                                  Random& random, uint64_t& ticks) const {
        constexpr float kMuchWorse = 0.25f;  // seconds, too much to make up for later
        std::vector<Node> rest;
        Node node = run[from];
        for (size_t step = from + 1; step < run.size(); ++step) {
            const Plan plan = step <= from + varied ? varyPlan(run[step].plan, amount, options_.skill, random)
                                                    : run[step].plan;
            const LegEnd end = playLeg(course_, node, plan, {}, [&](const auto&...) { ++ticks; });
            node.value = node.cost + (end == LegEnd::Finished ? 0 : remainingCost(course_, node));
            rest.push_back(node);
            if (end == LegEnd::Finished && node.cost < run.back().cost) return rest;
            if (end != LegEnd::Alive || (step > from + varied && node.value > run[step].value + kMuchWorse)) break;
        }
        return {};
    }

    // Makes `run` the best run and its situations known to the search.
    void keepRun(const std::vector<Node>& run) {
        if (run.back().cost >= nodes_[size_t(best_)].cost) return;
        int32_t parent = -1;
        Cell* before = nullptr;
        for (size_t i = 0; i < run.size(); ++i) {
            Node node = run[i];
            node.parent = parent;
            parent = int32_t(nodes_.size());
            nodes_.push_back(node);
            const bool last = i + 1 == run.size();
            Cell* const cell = last ? nullptr : &cellFor(node);
            if (before) {
                before->explored = true;
                before->leads.insert(before->leads.begin(), {node.plan, cell, node.value - run[i - 1].value});
            }
            if (cell) {
                cell->node = parent;
                cell->traits = traitsOf(course_, node);
            }
            before = cell;
        }
        best_ = parent;
    }

    // Moves `node` to where the plan leads.
    LegEnd tryPlan(Node& node, const Plan& plan, Random& random, uint64_t& ticks) const {
        const auto count = [&](const Command&, const TickEvents&, const Node&) { ++ticks; };
        if (!options_.skill.makesMistakes()) return playLeg(course_, node, plan, {}, count);
        // Believe a plan only if it survives the player's own mistakes, and go on from a typical try.
        std::vector<std::pair<float, Node>> worked;
        LegEnd end = LegEnd::Failed;
        for (int i = 0; i < kTriesPerPlan; ++i) {
            Node tried = node;
            const LegEnd e = playLeg(course_, tried, plan, drawSlip(options_.skill, random), count);
            if (e == LegEnd::Failed) {
                if (float(i + 1 - int(worked.size())) > (1 - kNeededShare) * kTriesPerPlan) return LegEnd::Failed;
                continue;
            }
            if (end != LegEnd::Failed && e != end) continue;  // finished in some tries only
            end = e;
            worked.emplace_back(tried.cost + (e == LegEnd::Finished ? 0 : remainingCost(course_, tried)), tried);
        }
        std::ranges::stable_sort(worked, {}, [](const auto& w) { return w.first; });
        node = worked[worked.size() / 2].second;
        node.share = float(worked.size()) / kTriesPerPlan;
        return end;
    }

    size_t furthestSupported() const {
        for (size_t bin = bins_.size(); bin-- > 0;)
            for (const auto& [key, cell] : bins_[bin])
                if (nodes_[size_t(cell.node)].supported()) return bin;
        return 0;
    }

    std::vector<Node> reachable() {
        std::vector<Node> all;
        for (Bin& bin : bins_)
            for (const Cell* cell : ranked(bin)) all.push_back(nodes_[size_t(cell->node)]);
        return all;
    }

    std::vector<int32_t> pathTo(int32_t node) const {
        std::vector<int32_t> path;
        for (; node >= 0; node = nodes_[size_t(node)].parent) path.push_back(node);
        std::ranges::reverse(path);
        return path;
    }

    // Keeps only the nodes in bins and what led to them.
    void dropForgottenNodes() {
        std::vector<int32_t> renamed(nodes_.size(), -1);
        const auto keep = [&](int32_t node) {
            for (; node >= 0 && renamed[size_t(node)] < 0; node = nodes_[size_t(node)].parent) renamed[size_t(node)] = 0;
        };
        for (const Bin& bin : bins_)
            for (const auto& [key, cell] : bin) keep(cell.node);
        keep(best_);
        std::vector<Node> kept;
        for (size_t i = 0; i < nodes_.size(); ++i) {  // parents come before children
            if (renamed[i] < 0) continue;
            renamed[i] = int32_t(kept.size());
            kept.push_back(nodes_[i]);
            if (kept.back().parent >= 0) kept.back().parent = renamed[size_t(kept.back().parent)];
        }
        nodes_ = std::move(kept);
        for (Bin& bin : bins_)
            for (auto& [key, cell] : bin) cell.node = renamed[size_t(cell.node)];
        if (best_ >= 0) best_ = renamed[size_t(best_)];
    }

    void report() {
        if (!options_.log) return;
        char line[160];
        if (best_ >= 0)
            std::snprintf(line, sizeof line, "sweep %d: finish after %.2f s (cost %.2f), %zu situations, %.0fM ticks", sweep_,
                          double(float(nodes_[size_t(best_)].ticks) * course_.config().tick),
                          double(nodes_[size_t(best_)].cost), nodes_.size(), double(ticks_) / 1e6);
        else
            std::snprintf(line, sizeof line, "sweep %d: reached %.0f of %.0f units, %zu situations, %.0fM ticks", sweep_,
                          double(furthestSupported()) * double(kBinLength), double(course_.route().length()),
                          nodes_.size(), double(ticks_) / 1e6);
        options_.log(line);
    }

    void replayBest(Solution& solution) const {
        const std::vector<int32_t> path = pathTo(best_);
        Node node = nodes_[size_t(path[0])];
        for (const int32_t index : path) {
            const Node& step = nodes_[size_t(index)];
            solution.steps.push_back(step);
            if (step.parent < 0) continue;
            playLeg(course_, node, step.plan, step.slip, [&](const Command& cmd, const TickEvents&, const Node&) {
                solution.commands.push_back(cmd);
            });
        }
    }

    const Course& course_;
    Options options_;
    Workers workers_;
    std::vector<Bin> bins_;
    std::vector<Node> nodes_;
    int32_t best_ = -1;
    uint64_t draws_ = 0, ticks_ = 0;
    int sweep_ = 0;
};

}  // namespace

Solution solve(const Course& course, const Options& options) { return Search(course, options).run(); }

}  // namespace bhop::bot
