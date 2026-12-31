"""Scorer only. Truth, the clean surface and design tolerances do not enter discovery or fitting."""

import numpy as np

from morpheion_agentkit import function_mesh as fm
from morpheion_agentkit.core import check, risk, sections, unit
from morpheion_agentkit.region import guards, lattice, silhouette, volume_change
from morpheion_agentkit.surface import hinges


def regression(levels):
    """Keep known limits visible while failing on any new error, including a wrong repair.

    These historical observations are only for the scorer. A first-pass success
    can replace an earlier failure. No detector or solver reads these labels.
    """
    known = {
        ("校准", "局部尖折"): ("保护", "保护"),
        ("保留", "邻面台阶"): ("择窗通过", "通过"),
        ("保留", "长浅沟"): ("通过", "扩圈通过"),
        ("保留", "极浅宽沟"): ("漏报", "漏报"),
        ("练习", "下颊邻唇"): ("择窗通过", "对侧通过"),
        ("练习", "耳后"): ("对侧通过", "择窗通过"),
        ("练习", "颏旁"): ("对侧通过", "对侧通过"),
    }

    def state(case):
        if case["检测"]["误报"]:
            return "有误报"
        if not case["检测"]["命中"]:
            return "漏报"
        if case.get("复测", {}).get("通过"):
            return "通过"
        for test in ("扩圈", "择窗", "对侧"):
            if case.get(test + "复查", {}).get("复测", {}).get("通过"):
                return test + "通过"
        reason = case.get("保留原件", "")
        if "保护区" in reason:
            return "保护"
        if "缺扇区" in reason:
            return "缺扇区"
        return reason or "、".join(case["复测"]["未过"])

    faults, pending, count = [], [], 0
    for density, data in levels.items():
        for group in ("校准", "保留", "练习"):
            for label, case in data.get(group, {}).items():
                count += 1
                status = state(case)
                title = f"{density}倍{group}{label}"
                expected = known.get((group, label), ("通过", "通过"))[int(density) - 1]
                if status not in ("通过", expected):
                    faults.append([title, expected, status])
                if status not in ("通过", "择窗通过", "扩圈通过","对侧通过"):
                    pending.append([title, status])
    return dict(例数=count, 基线退化=faults, 未完成=pending)


def jaw_profile(p, edges):
    """Measure the lower front contour by plane intersections, independent of ring numbering."""
    a, b = p[edges].transpose(1, 0, 2)
    z = []
    for x in range(-25, 26, 5):
        hit = (a[:, 0] < x) != (b[:, 0] < x)
        delta = b[hit] - a[hit]
        cross = a[hit] + ((x - a[hit, 0]) / delta[:, 0])[:, None] * delta
        z.append(float(cross[cross[:, 1] < -55, 2].min()))
    rise = (z[3] + z[7]) * 0.5 - z[5]
    return dict(
        横坐标mm=list(range(-25, 26, 5)),
        下缘高度mm=np.round(z, 5).tolist(),
        左右10mm平均升高mm=round(rise, 5),
    )


def baseline(mesh, points, tri, labels):
    check(not labels["开口数"] and not labels["提示"], "头坯有开口或公式异常")
    p = points
    a, b, c = p[tri].transpose(1, 0, 2)
    n = np.cross(b - a, c - a)
    volume = np.einsum("ij,ij->", a, n) / 6
    check(volume > 0 and np.linalg.norm(n, axis=1).min() > 1e-9, "头坯法线或面积异常")
    levels = [15, 45, 80, 95, 120, 145, 165, 185, 205, 225, 245, 260]
    sec = sections(p, mesh["e"], levels)
    width_depth = sec[:, 2:] - sec[:, :2]
    jaw = jaw_profile(p, mesh["e"])
    check(0.8 <= jaw["左右10mm平均升高mm"] <= 2.3, "下颏出现平底或尖点，请检查正中到两侧的过渡")
    check(abs(sec[4, 0] + sec[4, 2]) > 0.1, "面颊设计偏侧消失")
    grid = p[lattice(mesh["函数网格"])]
    du = np.roll(grid, -1, 1) - grid
    before = np.roll(du, 1, 1)
    curve = np.linalg.norm(du - before, axis=2) / np.maximum(np.linalg.norm(du, axis=2) ** 2, 1e-10)
    jaw_side = (
        (abs(grid[..., 0]) > 30) & (grid[..., 1] < -8) & (grid[..., 2] > 70) & (grid[..., 2] < 119)
    )
    turn = np.rad2deg(np.arccos(np.clip((unit(du[jaw_side]) * unit(before[jaw_side])).sum(1), -1, 1)))
    return dict(
        **labels,
        有向体积mm3=round(float(volume), 5),
        最小三角面积mm2=round(float(np.linalg.norm(n, axis=1).min() / 2), 7),
        全件截面高宽深中心XYmm=np.column_stack([levels, width_depth, sec[:, :2] + 0.5 * width_depth])
        .round(5)
        .tolist(),
        复测尺寸mm=np.ptp(p, axis=0).round(5).tolist(),
        下颌轮廓=jaw,
        颌侧环向转角P95峰度=np.percentile(turn, [95, 100]).round(5).tolist(),
        颌侧环向二差比峰每mm=round(float(curve[jaw_side].max()), 6),
        材料格距P50P95mm=np.percentile(
            np.linalg.norm(np.diff(p[mesh["e"]], axis=1)[:, 0, :], axis=1), [50, 95]
        )
        .round(5)
        .tolist(),
    )


def hits(info, base, index, spec, limit):
    truth = np.asarray(
        fm.snap(dict(v=base, 函数网格=info), dict(UV=[spec["中心U"], spec["中心V"]]))["定位位置mm"]
    )
    distances = [float(np.linalg.norm(np.array(c["中心mm"]) - truth)) for c in index["候选"]]
    j = int(np.argmin(distances)) if distances else None
    match = j is not None and distances[j] <= limit
    return dict(
        命中=int(match),
        漏报=int(not match),
        误报=len(distances) - int(match),
        最近定位差mm=round(min(distances), 5) if distances else None,
        编号=index["候选"][j]["编号"] if match else None,
        真值中心mm=truth.tolist(),
    )


def deviations(base, trial, info):
    """Frame-independent tangent and signed normal curvature errors on identical U/V triples."""
    ids = lattice(info)

    def field(p):
        g = p[ids]
        u = np.roll(g, -1, 1) - np.roll(g, 1, 1)
        v = np.roll(g, -1, 0) - np.roll(g, 1, 0)
        normal = unit(np.cross(u, v).reshape(-1, 3)).reshape(g.shape)
        directions = []
        for axis in (0, 1):
            a, b = g - np.roll(g, 1, axis), np.roll(g, -1, axis) - g
            ha, hb = np.linalg.norm(a, axis=2), np.linalg.norm(b, axis=2)
            da, db = a / ha[:, :, None], b / hb[:, :, None]
            k = 2 * ((da - db) * normal).sum(2) / (ha + hb)
            directions.append((da, db, k))
        return directions

    angle = np.zeros(len(base))
    curvature = np.zeros(len(base))
    for (a, b, k), (c, d, l) in zip(field(base), field(trial)):
        cos = np.minimum((a * c).sum(2), (b * d).sum(2))
        angle[ids] = np.maximum(angle[ids], np.rad2deg(np.arccos(np.clip(cos, -1, 1))))
        curvature[ids] = np.maximum(curvature[ids], abs(k - l))
    return angle, curvature


def compare(info, base, before, after, tri, pen, stats, limits, density):
    """Same physical ellipse and material points for every before/after measurement."""
    k = fm.address(info, pen["定位"])
    frame = np.asarray(stats["横纵法轴"])
    xyz = (before - before[k]) @ frame.T
    r = np.linalg.norm(xyz[:, :2] / pen["半轴"], axis=1)
    r[abs(xyz[:, 2]) > max(pen["半轴"]) * 1.4] = np.inf
    mask = r < 1
    ring = (r >= 0.73) & (r < 1)
    outer = (r >= 1) & (r < 1.4)
    old = np.linalg.norm(before - base, axis=1)
    err = np.linalg.norm(after - base, axis=1)
    moved = np.linalg.norm(after - before, axis=1)
    peak = int(old.argmax())
    check(old[peak] > 0, "未生成可测的缺陷")
    angle, bend = deviations(base, after, info)
    stats_by_zone = {}
    for label, use in [("故障支撑", old > 1e-6), ("内区", r < 0.73), ("过渡环", ring), ("外环", outer)]:
        check(use.any(), "复测环带缺样")
        stats_by_zone[label] = dict(
            点数=int(use.sum()),
            原偏差峰P95mm=np.percentile(old[use], [100, 95]).round(7).tolist(),
            偏差峰P95mm=np.percentile(err[use], [100, 95]).round(7).tolist(),
            切向差峰P95度=np.percentile(angle[use], [100, 95]).round(7).tolist(),
            曲率差峰P95每mm=np.percentile(bend[use], [100, 95]).round(7).tolist(),
        )
    support = old > 1e-6
    dv, _ = volume_change(base, after, tri)
    a, b, c = base[tri[mask[tri].any(1)]].transpose(1, 0, 2)
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1).sum() / 2
    contour = silhouette(base, after)
    hinge = hinges(base, after, tri, r, 0.73, 1.0)
    increase = max(0.0, hinge["邻区"]["最大增角度"])
    flips = risk(before, after, tri)["翻面或垂直"]
    protection = guards(info, pen.get("保护区", []))
    protected = max([float(moved[: len(s)][s].max(initial=0)) for s in protection.values()] + [0.0])
    checks = dict(
        偏差峰mm=err.max(),
        偏差P95mm=np.percentile(err[support], 95),
        原峰残留比=err[peak] / old[peak],
        切向差度=angle.max(),
        曲率差每mm=bend.max(),
        过渡与外环偏差峰mm=err[ring | outer].max(),
        轮廓差mm=contour,
        体量等效厚度mm=abs(dv / area),
        邻区新增折角度=increase,
        保护位移mm=protected,
    )
    failures = []
    for key, value in checks.items():
        tol = limits[key]
        if value > (tol[density - 1] if isinstance(tol, list) else tol):
            failures.append(key)
    if flips or moved[~mask].max() > limits["保护位移mm"]:
        failures.append("翻面或越界")
    return dict(
        通过=not failures,
        未过=failures,
        指标={k: round(float(v), 7) for k, v in checks.items()},
        原峰位置UV=fm.selector(info, peak)["UV"],
        原峰前后mm=[round(float(x[peak]), 7) for x in (old, err)],
        修后最大偏差UV=fm.selector(info, int(err.argmax()))["UV"],
        分区=stats_by_zone,
        同边复核=hinge,
        翻面=flips,
        体量差mm3=round(dv, 6),
        边界外位移峰mm=round(float(moved[~mask].max()), 7),
    )
