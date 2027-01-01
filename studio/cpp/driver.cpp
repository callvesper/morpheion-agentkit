// Solo native worker. The only successful stdout is a bounded geometry stream, never Blender code.
#include "form.hpp"
#include <iostream>
#include <utility>
#include "shape.cpp"

namespace {
using namespace form;
void require(bool good, const std::string& reason) {
    if (!good) throw std::runtime_error(reason);
}

void put(unsigned x) {
    static_assert(sizeof(unsigned) == 4);
    std::cout.write(reinterpret_cast<const char*>(&x), 4);
}
void put(double x) {
    static_assert(sizeof(double) == 8);
    std::cout.write(reinterpret_cast<const char*>(&x), 8);
}
void put(const std::string& x) {
    require(!x.empty() && x.size() <= 128, "名称为空或过长");
    put(unsigned(x.size()));
    std::cout.write(x.data(), x.size());
}
void put(Peak p) {
    put(p.value);
    put(p.u);
    put(p.v);
}

// Third-order one-sided tangent and second-order acceleration on each side of a periodic seam.
struct Jet {
    Vec3 tangent, curvature;
};
template <class F> Jet jet(const F& at, double x, double h) {
    const Vec3 p = at(x), a = at(x + h) - p, b = at(x + 2 * h) - p, c = at(x + 3 * h) - p;
    const Vec3 d = (18 * a - 9 * b + 2 * c) / (6 * h);
    const Vec3 dd = (-5 * a + 4 * b - c) / (h * h);
    const Vec3 t = unit(d);
    return {t, (dd - t * dot(dd, t)) / dot(d, d)};
}

std::string uv(double u, double v) {
    return " UV [" + std::to_string(u) + "," + std::to_string(v) + "]";
}
} // namespace

void Part::evaluate(const Surface& fn, double tolerance) {
    auto at = [&](double u, double v) {
        auto p = fn(u, v);
        if (!(std::abs(p.x) <= 1e5 && std::abs(p.y) <= 1e5 && std::abs(p.z) <= 1e5))
            throw std::runtime_error("坐标非有限或超出 ±100000 mm" + uv(u, v));
        return p;
    };
    const bool wrap_u = kind != Patch;
    const bool wrap_v = kind == Torus;
    require(nu >= (wrap_u ? 3 : 1) && nv >= (wrap_v ? 3 : 1), "开向至少一格，闭合方向至少三格");
    require(kind != Polar || nv >= 3, "球面至少三段纬向间隔");
    first_u = nu;
    first_v = nv;
    for (;;) {
        int cols = nu + !wrap_u, rows = nv + !wrap_v;
        if (nu > 4096 || nv > 4096 || cols * rows > 65536) {
            if (nu == first_u && nv == first_v)
                throw std::runtime_error("每向最多 4096 格，每件最多 65536 个格点");
            throw std::runtime_error("达到采样上限，上一档最大偏差 " + std::to_string(sampling.value) +
                                     " mm" + uv(sampling.u, sampling.v) + "，请拆件或调整公式");
        }
        sampling = {};
        gap = {};
        angle = {};
        curvature = {};
        auto seam = [&](bool along_u) {
            int n = along_u ? nu : nv, span = 2 * (along_u ? nv : nu);
            double h = std::min(0.00025, 0.04 / n);
            for (int i = 0; i <= span; ++i) {
                double w = double(i) / span, x = along_u ? 0 : w, y = along_u ? w : 0;
                auto point = [&](double t) { return along_u ? at(t, w) : at(w, t); };
                gap.add(length(point(0) - point(1)), x, y);
                if (gap.value > 1e-6)
                    throw std::runtime_error(std::string(along_u ? "U" : "V") + " 接缝开裂 " +
                                             std::to_string(gap.value) + " mm" + uv(x, y));
                if (kind == Polar && (i == 0 || i == span)) continue;
                auto a = jet(point, 0, h), b = jet(point, 1, -h);
                angle.add(std::atan2(length(cross(a.tangent, b.tangent)), dot(a.tangent, b.tangent)) *
                              180 / pi,
                          x, y);
                curvature.add(length(a.curvature - b.curvature), x, y);
            }
        };
        if (wrap_u) seam(true);
        if (wrap_v) seam(false);
        points.resize(cols * rows);
        for (int j = 0; j < rows; ++j)
            for (int i = 0; i < cols; ++i)
                points[j * cols + i] = at(double(i) / nu, double(j) / nv);

        if (kind == Polar) {
            for (int end : {0, nv}) {
                auto pole = points[end * cols];
                for (int i = 0; i <= 2 * nu; ++i) {
                    double u = double(i) / (2 * nu), v = double(end) / nv;
                    gap.add(length(at(u, v) - pole), u, v);
                    if (gap.value > 1e-6) throw std::runtime_error("球面极点未收拢" + uv(u, v));
                }
                std::fill_n(points.begin() + end * cols, cols, pole);
            }
        }
        auto grid = [&](int i, int j) { return points[(j % rows) * cols + i % cols]; };
        double across = 0, along = 0, inner = 0;
        for (int j = 0; j < nv; ++j)
            for (int i = 0; i < nu; ++i) {
                Vec3 a = grid(i, j), b = grid(i + 1, j), c = grid(i + 1, j + 1), d = grid(i, j + 1);
                // Compare with both possible diagonals. Off-centre probes expose aliases missed at 1/2.
                auto probe = [&](double x, double y) {
                    double u = (i + x) / nu, v = (j + y) / nv;
                    Vec3 p = at(u, v);
                    Vec3 ac =
                        x >= y ? (1 - x) * a + (x - y) * b + y * c : (1 - y) * a + x * c + (y - x) * d;
                    Vec3 bd = x + y <= 1 ? (1 - x - y) * a + x * b + y * d
                                         : (1 - y) * b + (x + y - 1) * c + (1 - x) * d;
                    double err = std::max(length(p - ac), length(p - bd));
                    sampling.add(err, u, v);
                    return err;
                };
                // Separate probes on each axis avoid refining a flat direction for a hidden ripple.
                across = std::max({across, probe(.5, 0), probe(.38196601125, 0)});
                along = std::max({along, probe(0, .5), probe(0, .38196601125)});
                if (j + 1 == nv && !wrap_v)
                    across = std::max({across, probe(.5, 1), probe(.38196601125, 1)});
                if (i + 1 == nu && !wrap_u)
                    along = std::max({along, probe(1, .5), probe(1, .38196601125)});
                inner = std::max({inner, probe(.5, .5), probe(.38196601125, .27639320225),
                                  probe(.72360679775, .61803398875)});
            }
        if (tolerance <= 0 || sampling.value <= tolerance) break;
        bool more_u = across > tolerance, more_v = along > tolerance;
        if (!more_u && !more_v) {
            if (across > 2 * along && inner < 2 * (across + along))
                more_u = true;
            else if (along > 2 * across && inner < 2 * (across + along))
                more_v = true;
            else
                more_u = more_v = true;
        }
        if (more_u) nu *= 2;
        if (more_v) nv *= 2;
    }
    // A well sampled crease may have zero linear interpolation error. Compare
    // one-sided jets of the formula itself along every interior grid line.
    auto continuity = [&](bool along_u) {
        int n = along_u ? nu : nv, span = along_u ? nv : nu;
        double h = std::min(0.00025, 0.04 / n);
        for (int j = 0; j <= span; ++j)
            for (int i = 1; i < n; ++i) {
                if (kind == Polar && along_u && (j == 0 || j == span)) continue;
                double w = double(j) / span, t = double(i) / n;
                double u = along_u ? t : w, v = along_u ? w : t;
                auto line = [&](double f) { return along_u ? at(f, w) : at(w, f); };
                try {
                    auto a = jet(line, t, h), b = jet(line, t, -h);
                    turn.add(std::atan2(length(cross(a.tangent, b.tangent)), dot(a.tangent, b.tangent)) *
                                 180 / pi,
                             u, v);
                    bend.add(length(a.curvature - b.curvature), u, v);
                } catch (const std::exception& e) {
                    throw std::runtime_error(std::string(e.what()) + uv(u, v));
                }
            }
    };
    continuity(true);
    continuity(false);
    if (kind == Polar) {
        // At a smooth pole every meridian tangent lies in the same tangent plane.
        for (int end : {0, 1}) {
            double h = (end ? -1 : 1) * std::min(.00025, .04 / nv);
            std::vector<Vec3> meridians;
            for (int i = 0; i < nu; ++i) {
                auto line = [&](double v) { return at(double(i) / nu, v); };
                meridians.push_back(jet(line, end, h).tangent);
            }
            Vec3 axis{};
            for (int i = 0; i < nu; ++i)
                axis = axis + cross(meridians[i], meridians[(i + 1) % nu]);
            axis = unit(axis);
            for (int i = 0; i < nu; ++i) {
                double tilt = std::abs(dot(meridians[i], axis));
                turn.add(std::asin(std::min(tilt, 1.)) * 180 / pi, double(i) / nu, end);
            }
        }
    }
}

Frame Part::frame(double u, double v) const {
    require(kind != Indexed && nu && nv && !points.empty(), "直建无参数标架");
    require(0 <= u && u <= 1 && 0 <= v && v <= 1, "标架需给 [0,1] 范围内的 UV");
    require(kind != Polar || (v > 0 && v < 1), "极点无唯一经向标架，请给非极点 UV");
    const bool pu = kind != Patch, pv = kind == Torus;
    int cols = nu + !pu, rows = nv + !pv;
    auto at = [&](double x, double y) {
        auto coord = [](double t, int n, bool periodic) {
            return periodic ? t - n * std::floor(t / n) : std::clamp(t, 0., double(n));
        };
        x = coord(x, nu, pu);
        y = coord(y, nv, pv);
        int a = int(x), b = int(y);
        auto line = [&](int j) {
            int base = (j % rows) * cols;
            return mix(points[base + a % cols], points[base + (a + 1) % cols], x - a);
        };
        return mix(line(b), line(b + 1), y - b);
    };
    double x = u * nu, y = v * nv;
    return Frame(at(x, y), at(x + 1, y) - at(x - 1, y), at(x, y + 1) - at(x, y - 1));
}

double Model::param(const std::string& name, double fallback, double lo, double hi) {
    require(std::isfinite(lo) && std::isfinite(hi) && lo <= fallback && fallback <= hi,
            name + " 默认值或边界无效");
    double x = values.count(name) ? values.at(name) : fallback;
    require(lo <= x && x <= hi,
            name + " 参数需在 [" + std::to_string(lo) + "," + std::to_string(hi) + "]");
    auto [it, inserted] = parameters.emplace(name, Parameter{x, fallback, lo, hi});
    const auto& q = it->second;
    require(inserted || (q.fallback == fallback && q.lo == lo && q.hi == hi),
            "同名参数定义不一致 " + name);
    return x;
}

Part& Model::add(std::string name, Kind kind) {
    require(parts.size() < 12, "一个组合最多 12 件");
    for (auto& p : parts)
        require(name != p.name, "重复部件名 " + name);
    Part& p = parts.emplace_back();
    p.kind = kind;
    p.name = std::move(name);
    return p;
}

Part& Model::sample(std::string name, Kind kind, int u, int v, const Surface& fn) {
    Part& p = add(std::move(name), kind);
    require(u > 0 && u <= 4096 && v > 0 && v <= 4096, p.name + " 格数须在 1–4096 内");
    p.nu = density * u;
    p.nv = density * v;
    try {
        p.evaluate(fn, tolerance);
    } catch (const std::exception& e) {
        throw std::runtime_error(p.name + " · " + e.what());
    }
    return p;
}

Part& Model::mesh(std::string name, std::vector<Vec3> vertices, std::vector<Face> faces) {
    require(tolerance == 0 && density == 1, "直建网格没有连续公式，不能自动加密");
    Part& p = add(std::move(name), Indexed);
    p.points = std::move(vertices);
    p.faces = std::move(faces);
    require(!p.faces.empty() && p.faces.size() <= 131072, "直建面数须为 1–131072");
    return p;
}

Part& Model::copy(const Part& original, std::string name) {
    Part& p = add(name, original.kind);
    p = original;
    p.name = std::move(name);
    return p;
}

void Model::finish() const {
    require(!parts.empty(), "没有生成部件");
    require(parameters.size() <= 64, "参数不超过 64 个");
    std::string failures;
    for (auto& [k, x] : values) {
        if (parameters.count(k)) continue;
        auto why = inactive_params.find(k);
        if (!failures.empty()) failures += "，";
        failures += "\t" + k + "\t ";
        failures += why == inactive_params.end() ? "未知参数" : why->second;
    }
    if (!failures.empty()) {
        failures += "。当前可用参数";
        for (const auto& pair : parameters) failures += " \t" + pair.first + "\t";
        throw std::runtime_error(failures);
    }
    std::cout.write("YF02", 4);
    put(unsigned(parameters.size()));
    for (const auto& [name, q] : parameters) {
        put(name);
        put(q.value);
        put(q.fallback);
        put(q.lo);
        put(q.hi);
    }
    put(unsigned(parts.size()));
    size_t total = 0;
    for (const auto& p : parts) {
        require(!p.capped || p.kind == Tube, "仅筒面支持平封两端");
        require(!p.points.empty() && p.points.size() <= 65536, "每件需要 1–65536 个格点");
        size_t count = p.kind == Polar ? p.points.size() - 2 * p.nu + 2 : p.points.size();
        total += count;
        require(total <= 250000, "组合超过 25 万点");
        put(p.name);
        put(p.mat);
        put(unsigned(p.kind));
        put(unsigned(p.capped));
        put(p.wall);
        put(unsigned(p.nu));
        put(unsigned(p.nv));
        put(unsigned(p.first_u));
        put(unsigned(p.first_v));
        put(p.sampling);
        put(p.gap);
        put(p.angle);
        put(p.curvature);
        put(p.turn);
        put(p.bend);
        put(unsigned(count));
        put(unsigned(p.faces.size()));
        auto vertex = [](Vec3 x) {
            put(x.x);
            put(x.y);
            put(x.z);
        };
        if (p.kind == Polar) {
            for (size_t i = p.nu; i < p.points.size() - p.nu; ++i)
                vertex(p.points[i]);
            vertex(p.points.front());
            vertex(p.points.back());
        } else {
            for (auto x : p.points)
                vertex(x);
        }
        for (const auto& f : p.faces) {
            require(f.size() == 3 || f.size() == 4, "直建面需三个或四个顶点");
            put(unsigned(f.size()));
            for (auto i : f)
                put(i);
            if (f.size() == 3) put(0u);
        }
    }
}

int main(int argc, char** argv) {
    try {
        require(argc >= 3 && argc % 2 == 1, "参数格式不正确");
        std::map<std::string, double> values;
        for (int i = 3; i < argc; i += 2)
            values[argv[i]] = std::stod(argv[i + 1]);
        Model m(std::stod(argv[1]), std::stoi(argv[2]), values);
        build(m);
        m.finish();
        return std::cout ? 0 : 1;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
