// The user's translation unit defines void build(Model&). Coordinates are millimetres.
// Sampling happens before each call returns, so a lambda may safely capture local variables.
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <deque>
#include <functional>
#include <limits>
#include <map>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

inline constexpr double pi = 3.14159265358979323846;
inline constexpr double tau = 2 * pi;
using std::sin, std::cos, std::sqrt, std::hypot, std::pow, std::exp;

struct Vec3 {
    double x = 0, y = 0, z = 0;
    Vec3 operator+(Vec3 p) const { return {x + p.x, y + p.y, z + p.z}; }
    Vec3 operator-(Vec3 p) const { return {x - p.x, y - p.y, z - p.z}; }
    Vec3 operator*(double s) const { return {x * s, y * s, z * s}; }
    Vec3 operator/(double s) const { return {x / s, y / s, z / s}; }
};

inline Vec3 operator*(double a, Vec3 p) {
    return p * a;
}
inline double dot(Vec3 a, Vec3 b) {
    return a.x * b.x + a.y * b.y + a.z * b.z;
}
inline Vec3 cross(Vec3 a, Vec3 b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
inline double length(Vec3 p) {
    return sqrt(dot(p, p));
}
inline Vec3 unit(Vec3 p) {
    if (!(length(p) > 1e-12)) throw std::runtime_error("零向量不能归一化");
    return p / length(p);
}
inline double smooth(double t) {
    t = std::clamp(t, 0., 1.);
    return t * t * t * (10 + t * (-15 + 6 * t));
}
inline Vec3 mix(Vec3 a, Vec3 b, double t) {
    return (1 - t) * a + t * b;
}

namespace form {
using Surface = std::function<Vec3(double, double)>;
using Face = std::vector<unsigned>;
enum Kind : unsigned { Patch, Tube, Torus, Indexed, Polar };
struct Peak {
    double value = 0, u = 0, v = 0;
    void add(double x, double a, double b) {
        if (!std::isfinite(x)) throw std::runtime_error("函数采样产生非有限值");
        if (x > value) *this = {x, a, b};
    }
};
struct Parameter {
    double value, fallback, lo, hi;
};
} // namespace form

// Rigid right-handed placement frame, defined by the U tangent and the UV plane.
class Frame {
    Vec3 origin, x, z, y;

  public:
    Frame(Vec3 p, Vec3 u, Vec3 v) : origin(p), x(unit(u)), z(unit(cross(u, v))), y(cross(z, x)) {}
    Vec3 point(Vec3 local = {}) const { return origin + local.x * x + local.y * y + local.z * z; }
};

class Part {
  public:
    Part& material(std::string label) {
        mat = std::move(label);
        return *this;
    }
    Part& thickness(double mm) {
        wall = mm;
        return *this;
    }
    Part& cap() {
        capped = true;
        return *this;
    }
    Frame frame(double u, double v) const;
    Part& place(const Frame& destination, double normal_offset = 0) {
        for (auto& p : points)
            p = destination.point(p + Vec3{0, 0, normal_offset});
        return *this;
    }
    Part& move(Vec3 d) {
        for (auto& p : points)
            p = p + d;
        return *this;
    }
    Part& rotate(Vec3 axis, double degrees, Vec3 pivot = {}) {
        auto n = unit(axis);
        double c = cos(degrees * pi / 180), s = sin(degrees * pi / 180);
        for (auto& p : points) {
            Vec3 a = p - pivot;
            p = pivot + c * a + s * cross(n, a) + ((1 - c) * dot(n, a)) * n;
        }
        return *this;
    }

  private:
    friend class Model;
    form::Kind kind{};
    std::string name, mat = "灰模";
    double wall = 0;
    bool capped = false;
    int nu = 0, nv = 0, first_u = 0, first_v = 0;
    std::vector<Vec3> points;
    std::vector<form::Face> faces;
    form::Peak gap, angle, curvature, sampling, turn, bend;
    void evaluate(const form::Surface& fn, double tolerance);
};

class Model {
  public:
    double param(const std::string& name, double fallback, double lo = -1e6, double hi = 1e6);
    // An inactive parameter is never serialized into a reusable recipe.
    double inactive(const std::string& name, const std::string& reason) {
        inactive_params[name] = reason;
        return 0;
    }
    // u is the column coordinate, v the row coordinate. Outward normal is dP/du cross dP/dv.
    Part& patch(std::string name, int u, int v, const form::Surface& f) {
        return sample(std::move(name), form::Patch, u, v, f);
    }
    Part& tube(std::string name, int u, int v, const form::Surface& f) {
        return sample(std::move(name), form::Tube, u, v, f);
    }
    Part& torus(std::string name, int u, int v, const form::Surface& f) {
        return sample(std::move(name), form::Torus, u, v, f);
    }
    // U is longitude. Each end of V collapses to one welded pole.
    Part& polar(std::string name, int u, int v, const form::Surface& f) {
        return sample(std::move(name), form::Polar, u, v, f);
    }
    Part& mesh(std::string name, std::vector<Vec3> vertices, std::vector<form::Face> faces);
    Part& copy(const Part& original, std::string name);
    Model(double tolerance, int density, const std::map<std::string, double>& values)
        : tolerance(tolerance), density(density), values(values) {}
    void finish() const;

  private:
    double tolerance;
    int density;
    std::map<std::string, double> values;
    std::map<std::string, form::Parameter> parameters;
    std::map<std::string, std::string> inactive_params;
    std::deque<Part> parts;
    Part& sample(std::string name, form::Kind kind, int u, int v, const form::Surface& f);
    Part& add(std::string name, form::Kind kind);
};

void build(Model&);
