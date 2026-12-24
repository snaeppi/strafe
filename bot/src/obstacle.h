#pragma once
#include "search.h"

namespace bhop::bot {

// Finds out where and by how much the search failed. `reached` holds every kind of situation it got
// to, in the order of the route.
Obstacle examineObstacle(const Course& course, const Options& options, const std::vector<Node>& reached);

// What a player reads: the place, the best speed there and how far the nearest try fell short.
std::string describe(const Obstacle& obstacle, const Course& course);

}  // namespace bhop::bot
