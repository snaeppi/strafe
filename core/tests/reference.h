#pragma once
// A slow, independent answer to "does this box touch that solid", from corner points alone.
#include <array>
#include <span>
#include <vector>

#include "bhop/math.h"

namespace test {

using bhop::Aabb;
using bhop::Vec3;

// Separating axis test in double precision. Tries every axis that could matter and many that do
// not: the normals of all planes through three corners, and all corner differences crossed with the
// coordinate axes.
class ReferenceSolid {
public:
    explicit ReferenceSolid(std::span<const Vec3> points) {
        for (const Vec3 p : points) corners_.push_back({double(p.x), double(p.y), double(p.z)});
        for (int i = 0; i < 3; ++i) addAxis({double(i == 0), double(i == 1), double(i == 2)});
        for (size_t i = 0; i < corners_.size(); ++i)
            for (size_t j = i + 1; j < corners_.size(); ++j) {
                const Point e = minus(corners_[j], corners_[i]);
                addAxis({0, e[2], -e[1]});
                addAxis({-e[2], 0, e[0]});
                addAxis({e[1], -e[0], 0});
                for (size_t k = j + 1; k < corners_.size(); ++k) {
                    const Point f = minus(corners_[k], corners_[i]);
                    addAxis({e[1] * f[2] - e[2] * f[1], e[2] * f[0] - e[0] * f[2], e[0] * f[1] - e[1] * f[0]});
                }
            }
    }
    // How deep the box is inside. Negative: the size of a gap along some axis, and the widest one if
    // all are below 1.
    double depth(const Aabb& hull, double x, double y, double z) const {
        double least = 1e30;
        for (const Axis& a : axes_) {
            const double centre = a.n[0] * (x + mid(hull.min.x, hull.max.x)) +
                                  a.n[1] * (y + mid(hull.min.y, hull.max.y)) +
                                  a.n[2] * (z + mid(hull.min.z, hull.max.z));
            const double extent = std::abs(a.n[0]) * mid(-hull.min.x, hull.max.x) +
                                  std::abs(a.n[1]) * mid(-hull.min.y, hull.max.y) +
                                  std::abs(a.n[2]) * mid(-hull.min.z, hull.max.z);
            least = std::min({least, a.hi - (centre - extent), centre + extent - a.lo});
            if (least < -1) return least;
        }
        return least;
    }
    double depth(const Aabb& hull, Vec3 origin) const {
        return depth(hull, double(origin.x), double(origin.y), double(origin.z));
    }

private:
    using Point = std::array<double, 3>;
    struct Axis {
        Point n;
        double lo, hi;
    };
    static double mid(float a, float b) { return (double(a) + double(b)) / 2; }
    static Point minus(Point a, Point b) { return {a[0] - b[0], a[1] - b[1], a[2] - b[2]}; }
    void addAxis(Point n) {
        const double len = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
        if (len < 1e-6) return;
        Axis axis{{n[0] / len, n[1] / len, n[2] / len}, 1e30, -1e30};
        for (const Point& p : corners_) {
            const double d = axis.n[0] * p[0] + axis.n[1] * p[1] + axis.n[2] * p[2];
            axis.lo = std::min(axis.lo, d);
            axis.hi = std::max(axis.hi, d);
        }
        axes_.push_back(axis);
    }
    std::vector<Point> corners_;
    std::vector<Axis> axes_;
};

}  // namespace test
