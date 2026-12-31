"""Barefoot comparison. Explicit single leg, world mm, -Y forward, +Z up.

Legacy windows scale with tibia length. The 465 mm comparison ruler sets sampling
distances, never a target shape. Optional comparison curves use a separate 200 mm ruler.
"""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from figure_io import keys, number
from morpheion_agentkit.bend import selected
from morpheion_agentkit.core import check, components
from morpheion_agentkit.hinge import adjacency, angles, points, vectors
from morpheion_agentkit.profile_field import cut_edges, ring_edges, ring_paths
from storage import sha

FIELDS = (
    "side tibia_mm ground_mm ankle_z_mm ids support_ids heel_start_u pitch_deg tolerance_deg curves patch_ids"
)
RULER = 465.0


def markers(rest, scale, ankle_z=None):
    """Find material patches once. Never re-pick them on the elevated mesh."""
    y, z = rest[:, 1:].T
    low = z < (z.min() + 79 * scale if ankle_z is None else ankle_z)
    check(low.any() and np.ptp(y[low]) > 0, "踝下没有可用足长")
    u = (y - y[low].min()) / np.ptp(y[low])

    def patch(a, b):
        region = low & (u >= a) & (u <= b)
        check(region.any(), "前掌或足跟缺少标点，请检查踝高与朝向")
        return region & (z <= z[region].min() + scale)

    return u, patch(0.19, 0.36), patch(0.74, 0.985)


def pitch(v, patches):
    b, h = [v[i].mean(0) for i in patches]
    dy, dz = (h - b)[1:]
    check(dy > 0, "前掌与后跟投影次序异常，请对齐朝向")
    return float(np.degrees(np.arctan2(dz, dy)))


def cut(v, f, axis, level):
    d = v[:, axis] - level
    i, j = cut_edges(f, d >= 0)
    return v[i] + (v[j] - v[i]) * (d[i] / (d[i] - d[j]))[:, None]


def profile(vertices, faces, patches, scale, side):
    """Undo pitch for plantar sections only. Reach remains in the gravity frame."""
    v = vertices.copy()
    v[:, 2] -= v[:, 2].min()
    shin = cut(v, faces, 2, 158 * scale)
    reach = v[v[:, 2] < 115 * scale, 1].max() - shin[:, 1].max() if len(shin) else None
    deg = pitch(v, patches)
    rad = np.deg2rad(deg)
    c, s = np.cos(rad), np.sin(rad)
    v[:, 1:] = (v[:, 1:] - v[patches[1], 1:].mean(0)) @ np.array([[c, -s], [s, c]])
    if side == "right":
        v[:, 0] *= -1
    low = v[v[:, 2] < 35 * scale, 1]
    check(len(low) > 1, "足底投影缺测")
    length = np.ptp(low)
    check(length > 0, "足底投影退化")
    result = {"pitch_deg": deg, "length_mm": length, "reach_mm": reach}
    # Preselect faces once to avoid scanning the entire leg for every slice.
    tri = faces[(v[faces, 2] < 56 * scale).any(1)]
    limits = v[tri, 1]
    left, right = limits.min(1), limits.max(1)
    rows = []
    for station in range(20, 97, 2):
        level = low.min() + length * station / 100
        q = cut(v, tri[(left < level) & (right >= level)], 1, level)
        q = q[q[:, 2] < 56 * scale]
        check(len(q) >= 3, f"足底 {station}% 站缺测")
        pad = q[q[:, 2] < q[:, 2].min() + 22 * scale, 0]
        check(np.ptp(pad) > 1e-6, f"足底 {station}% 站宽度退化")
        x = (q[:, 0] - pad.min()) / np.ptp(pad)
        levels = []
        for strip in (0.19, 0.50, 0.81):
            d = abs(x - strip)
            check(d.min() <= 0.25, f"足底 {station}% 站横向采样不足")
            levels.append(q[d < d.min() + 0.10, 2].min())
        rows.append((station, np.ptp(pad), *levels))
    u, width, *levels = np.array(rows).T
    ball, waist, heel = u < 38, (u >= 40) & (u <= 70), u > 72
    result.update(
        forefoot_width_mm=width[ball].max(),
        waist_ratio=width[waist].min() / width[ball].max(),
        heel_ratio=width[heel].max() / width[ball].max(),
    )
    for name, z in zip(("inner", "middle", "outer"), levels):
        a, b = [np.where(area)[0][np.argmin(z[area])] for area in (ball, heel)]
        h = z - np.interp(u, u[[a, b]], z[[a, b]])
        j = np.where(waist)[0][np.argmax(h[waist])]
        result[name + "_height_mm"] = h[j]
        result[name + "_height_ratio"] = h[j] / length
        result[name + "_peak_u"] = u[j] / 100
    return {k: round(float(val), 6) if val is not None else None for k, val in result.items()}


def aligned(v, bh, scale=1.0, side="left"):
    """Gravity and de-pitched coordinates, both scaled to 200 mm projected sole length."""
    deg = pitch(v, bh)
    c, s = np.cos(np.deg2rad(deg)), np.sin(np.deg2rad(deg))
    h = v[bh[1]].mean(0)
    r = np.array([[c, -s], [s, c]])
    q = v - h
    if side == "right":
        q[:, 0] *= -1
    q[:, 1:] = q[:, 1:] @ r
    low = q[q[:, 2] < 35 * scale, 1]
    check(len(low) > 1 and np.ptp(low) > 1.0e-8, "足底投影退化")
    lo, L = low.min(), np.ptp(low)
    q[:, 1:] *= 200 / L
    q[:, 0] *= 200 / L
    q[:, 1] -= lo * 200 / L
    w = (v - h) * 200 / L
    return w, q, deg, L, h


def strip(v, f, levels, diagnostics=None):
    # At each section interpolate across actual triangle segments, not vertex quantiles.
    tri = v[f]
    lo = tri[:, :, 1].min(1)
    hi = tri[:, :, 1].max(1)
    result = []
    for y in levels:
        edges, links = ring_edges(f[(lo < y) & (hi >= y)], v[:, 1] >= y)
        check(len(edges), "足部曲线切面缺测")
        p, b = v[edges].transpose(1, 0, 2)
        e = b - p
        q = (p + ((y - p[:, 1]) / e[:, 1])[:, None] * e)[:, [0, 2]]
        valid = q[q[:, 1] < q[:, 1].min() + 22]
        left, right = valid[:, 0].min(), valid[:, 0].max()
        s, t = q[links].transpose(1, 0, 2)
        # The de-pitched shin can cross the entire length of the foot in a
        # second loop, giving a continuous but unrelated dorsal envelope.
        # Keep all toe loops entering the sole band. A cut through its open
        # boundary cannot supply a reliable upper endpoint.
        low = q[:, 1] < q[:, 1].min() + 22
        selected = np.zeros(len(q), bool)
        skipped = 0
        for path in ring_paths(len(edges), links):
            if path and low[path].any():
                selected[path] = True
            else:
                skipped += 1
        complete = bool(selected[low].all())
        top = q[selected, 1].max() if complete else np.nan
        if diagnostics is not None and (skipped or not complete):
            diagnostics.append(dict(station=float(y), excluded_components=skipped, sole_closed=complete))

        def bottom(x, s=s, t=t):
            ids = (s[:, 0] >= x) != (t[:, 0] >= x)
            start = s[ids]
            diff = t[ids] - start
            if not len(diff):
                return np.nan
            return np.min(start[:, 1] + (x - start[:, 0]) * diff[:, 1] / diff[:, 0])

        result.append(
            [
                q[:, 1].min(),
                top,
                left,
                right,
                *[bottom(left + x * (right - left)) for x in (0.12, 0.25, 0.5, 0.75, 0.88)],
            ]
        )
    return np.array(result)


def foot_curves(w, q, f, length):
    """Compare the heel arc in gravity and the rolling underside in the foot frame."""
    r = {}
    levels = np.arange(1.0, 91.0, 0.5)
    lo, hi = w[f, 2].min(1), w[f, 2].max(1)
    back = []
    for z in levels:
        section = cut(w, f[(lo < z) & (hi >= z)], 2, z)
        check(len(section), "跟部曲线缺测，请保留小腿")
        back.append(section[:, 1].max())
    back = np.array(back)
    rear = back.max()
    peak = np.flatnonzero(back >= rear - 0.25)
    # A constant-height wall, clipped cap or two distinct peaks cannot define a heel.
    if peak[0] > 0 and peak[-1] < len(back) - 1 and np.all(np.diff(peak) == 1):
        r["peak_height"] = levels[peak].mean()
        r["rear_setback60"] = rear - back[levels == 60][0]
        bottom = cut(w, f, 1, rear - 20)
        height = r["peak_height"] - bottom[:, 2].min() if len(bottom) else None
        r["heel_rise20"] = height if height is not None and height > 0 else None
    else:
        r.update(peak_height=None, rear_setback60=None, heel_rise20=None)
    r["heel_rise_native"] = r["heel_rise20"] * length / 200 if r["heel_rise20"] is not None else None
    r["rear_curve"] = list(zip(levels, rear - back))
    heel_slice = cut(w, f, 2, 25)
    pad = heel_slice[heel_slice[:, 1] >= rear - 25, 0]
    r["heel_width"] = np.ptp(pad) if len(pad) > 1 else None
    r["ankle_depth"] = np.ptp(cut(w, f, 2, 80)[:, 1])
    stations = np.arange(40.0, 161, 2)
    r["section_exclusions"] = []
    data = strip(q, f, stations, r["section_exclusions"])
    roll = data[:, 5] - data[:, 0]
    thick = data[:36, 1] - data[:36, 0]
    width = data[:, 3] - data[:, 2]
    waist = (stations >= 80) & (stations <= 140)
    # A jump or a shin cuff entering the dorsal section invalidates the subsequent stations.
    jumps = np.flatnonzero(np.abs(np.diff(thick)) >= 12)
    if len(jumps):
        thick[jumps[0] + 1 :] = np.nan

    def valid(value):
        return float(value) if np.isfinite(value) else None

    r["medial25"] = valid(roll[waist].max())
    r["midfoot45"] = valid(thick[stations[:36] == 90][0])
    r["ball_width"] = width[stations <= 76].max()
    r["waist_width"] = width[waist].min()
    for name, values in (("roll", roll), ("thickness", thick), ("width", width)):
        r[name + "_curve"] = [(pos, valid(val)) for pos, val in zip(stations, values)]
    return r


def sample(spec, frames):
    """Consume time, vertices, triangles in ascending order. Use fixed rest IDs throughout."""
    side, tibia = spec.get("side"), spec.get("tibia_mm")
    check(side in ("left", "right") and number(tibia) and 0 < tibia <= 1e6, "需 side 和正值 tibia_mm")
    scale = tibia / RULER
    ground = spec.get("ground_mm", 0)
    target = spec.get("pitch_deg")
    tol = spec.get("tolerance_deg", 0.25)
    heel_start = spec.get("heel_start_u", 0.72)
    check(number(heel_start) and 0.55 <= heel_start <= 0.95, "heel_start_u 应为 0.55 至 0.95")
    check(
        number(ground)
        and all(number(spec[k]) for k in ("pitch_deg", "ankle_z_mm") if k in spec)
        and number(tol)
        and 0 <= tol <= 5
        and (target is not None or "tolerance_deg" not in spec),
        "地面、踝高、目标角或容差无效",
    )
    for key in ("ids", "support_ids"):
        if key in spec:
            check(type(spec[key]) is list and all(type(x) is int for x in spec[key]), "点号须为整数列表")
    curves = spec.get("curves", False)
    check(type(curves) is bool, "curves 应为布尔值")
    rows, previous = [], None
    for t, mesh, tri in frames:
        check(number(t) and (previous is None or t > previous), "时刻必须严格递增")
        v = points(mesh)
        if previous is None:
            count = len(v)
            check(
                tri.ndim == 2
                and tri.shape[1] == 3
                and tri.dtype.kind in "iu"
                and tri.size
                and tri.min() >= 0
                and tri.max() < count,
                "三角面无效",
            )
            original = tri.copy()
            ids = selected(spec["ids"], count) if "ids" in spec else np.arange(count)
            keep = np.zeros(count, bool)
            keep[ids] = True
            ids, f = np.unique(tri[keep[tri].all(1)], return_inverse=True)
            f = f.reshape(-1, 3)
            check(len(f) > 0, "选区没有完整三角面")
            rest = v[ids].copy()
            label = components(len(rest), f.ravel(), f[:, [1, 2, 0]].ravel())
            check(np.all(label == label[0]), "需单侧连通皮面，请分开对侧、鞋底和甲片")
            u, front, back = markers(rest, scale, spec.get("ankle_z_mm"))
            if "patch_ids" in spec:
                pair = spec["patch_ids"]
                check(
                    type(pair) is dict and set(pair) == {"front", "heel"},
                    "patch_ids 需要 front 和 heel 两组点号",
                )

                def mask(name):
                    row = pair[name]
                    check(type(row) is list and all(type(k) is int for k in row), "足底标点应是整数列表")
                    found = np.isin(ids, selected(row, count))
                    check(found.sum() == len(row), "足底标点不在所选皮面")
                    return found

                front, back = mask("front"), mask("heel")
                check(
                    u[front].max() < 0.5
                    and u[back].min() > 0.55
                    and np.all(rest[front | back, 2] < spec.get("ankle_z_mm", rest[:, 2].min() + 79 * scale)),
                    "需同号的前掌与后跟标点，请核对朝向、踝高和选区",
                )
            patches = front, back
            z = rest[:, 2] - rest[:, 2].min()
            # A connected full body can contain two independent feet below the knee.
            lower = f[(z[f] < 158 * scale).all(1)]
            leg = components(len(rest), lower.ravel(), lower[:, [1, 2, 0]].ravel())
            check(
                len(lower) > 0 and len(np.unique(leg[lower])) == 1 and np.max(z) > 158 * scale,
                "需单侧脚和小腿，胫骨长、朝向或选区异常",
            )
            support = (u <= 0.28) & (abs(rest[:, 2] - ground) <= 0.01 * scale)
            if "support_ids" in spec:
                anchors = selected(spec["support_ids"], count)
                support = np.isin(ids, anchors)
                check(
                    support.sum() == len(anchors)
                    and np.all(u[support] < 0.4)
                    and np.all(abs(rest[support, 2] - ground) <= 0.1 * scale),
                    "支撑点必须位于首帧贴地前掌",
                )
            calf = (z >= 142 * scale) & (z <= 0.85 * tibia)
            i, j, edge = adjacency(len(rest), f, np.ones(len(rest)))
            center = rest[edge].mean(1)
            band = (center[:, 2] - rest[:, 2].min()) / scale
            zone = (band >= 36) & (band < 157) & (u[edge].mean(1) > 0.54)
            i, j, edge = i[zone], j[zone], edge[zone]
            check(len(edge) > 0, "踝部没有可测内边")
            # Open shin cuffs are common. An open sole must never pass for a complete foot.
            all_edges = np.sort(f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1)
            borders, n = np.unique(all_edges, return_counts=True, axis=0)
            rim = np.unique(borders[n == 1])
            base_angle = np.degrees(angles(vectors(rest, f)[2], i, j))
        else:
            check(len(v) == count and np.array_equal(tri, original), "跨帧拓扑或点数变化")
        previous = t
        v = v[ids]
        check(np.all(v[rim, 2] - v[:, 2].min() > 158 * scale), "测量区有开口，请保留完整脚面至小腿测站")
        delta = v - rest
        normal = vectors(v, f)[2]
        deg = np.degrees(angles(normal, i, j))
        worst = deg.argmax()
        gain = deg - base_angle
        change = gain.argmax()
        row = {
            "frame": float(t),
            "pitch_deg": pitch(v, patches),
            "floor_gap_mm": float(v[:, 2].min() - ground),
            "heel_clearance_mm": float(v[u >= heel_start, 2].min() - ground),
            "heel_rise_mm": float(delta[back, 2].mean()),
            "support_drift_mm": float(np.linalg.norm(delta[support], axis=1).max())
            if support.any()
            else None,
            "shin_translation_residual_mm": float(
                np.linalg.norm(delta[calf] - np.median(delta[calf], 0), axis=1).max()
            )
            if calf.any()
            else None,
            "ankle_fold_deg": float(deg[worst]),
            "peak_edge": ids[edge[worst]].tolist(),
            "fold_gain_deg": float(max(0, gain[change])),
            "gain_edge": ids[edge[change]].tolist() if gain[change] > 0 else None,
        }
        if target is None or abs(row["pitch_deg"] - target) <= tol:
            row.update(profile(v, f, patches, scale, side))
            if curves:
                w, q, _, length, _ = aligned(v, patches, scale, side)
                details = foot_curves(w, q, f, length)
                if details["section_exclusions"]:
                    row["section_exclusions_200mm"] = details["section_exclusions"]
                native = {
                    "heel_arc_mm": "heel_rise20",
                    "rear_setback_mm": "rear_setback60",
                    "midfoot_depth_mm": "midfoot45",
                    "medial_drop_mm": "medial25",
                }
                for key, name in native.items():
                    value = details[name]
                    row[key] = None if value is None else round(float(value * length / 200), 6)
                row["curves_200mm"] = {
                    key: details[key]
                    for key in ("rear_curve", "thickness_curve", "roll_curve", "width_curve")
                }
        row["pitch_deg"] = round(row["pitch_deg"], 6)
        rows.append(row)
    check(rows, "未提供足部样本")
    return {
        **(
            {"curves": True, "patch_ids": {"front": ids[front].tolist(), "heel": ids[back].tolist()}}
            if curves
            else {}
        ),
        "side": side,
        "heel_start_u": heel_start,
        "ground_mm": ground,
        "tibia_mm": tibia,
        "support_count": int(support.sum()),
        "frames": rows,
        "measured_frames": [r["frame"] for r in rows if "inner_height_mm" in r],
    }


def summary(report):
    """Preserve times and values. Missing measurements must never become a zero peak."""
    report = report.copy()
    rows = report.pop("frames")
    report.pop("patch_ids", None)
    peaks = {}
    for key in (
        "support_drift_mm",
        "shin_translation_residual_mm",
        "ankle_fold_deg",
        "fold_gain_deg",
        "heel_clearance_mm",
        "floor_gap_mm",
        "pitch_deg",
        "reach_mm",
        *(
            ("heel_arc_mm", "rear_setback_mm", "midfoot_depth_mm", "medial_drop_mm")
            if report.get("curves")
            else ()
        ),
    ):
        valid = [r for r in rows if r.get(key) is not None]
        if valid:
            row = max(valid, key=lambda r: abs(r[key]))
            peaks[key] = [row["frame"], row[key]]
        else:
            peaks[key] = None
    if report.get("curves"):
        # A high swing can hide a small penetration in the absolute peak.
        low = min(rows, key=lambda row: row["floor_gap_mm"])
        peaks["min_floor_gap_mm"] = [low["frame"], low["floor_gap_mm"]]
    measured = len(report.pop("measured_frames"))
    return {**report, "samples": len(rows), "measured": measured, "peaks": peaks}


def capture(cfg, c, obj, scale, info, frame):
    from morpheion_agentkit.lock_guard import evaluated

    times = cfg.get("帧")
    check(type(times) is list and 1 <= len(times) <= 1000, "给出 1 至 1000 个升序时刻")
    info["读数"] = sample(cfg, ((t, *evaluated(obj, frame(c, t), scale)) for t in times))


def run(spec, path, source):
    if source:
        import os

        from figure_capture import launch
        from figure_io import read as recipe

        cfg = recipe(source)
        keys(cfg, FIELDS + " 装配 装配摘要 场景 网格 帧")
        check(all(isinstance(cfg.get(k), str) and cfg[k] for k in ("装配", "网格")), "需显式装配与网格")

        check(os.environ.get("BLENDER"), "请用 studio/cli 或指定 BLENDER")
        with TemporaryDirectory() as tmp:
            result = launch(source, Path(tmp) / "foot", "足部")
        return {**result["读数"], **{k: result[k] for k in ("装配摘要", "配方摘要", "场景", "网格")}}
    from .figure_guide.guide import read

    check(path is not None, "--section 需搭配 --mesh")
    cfg = read(spec)
    keys(cfg, FIELDS)
    mark = sha(path)
    import zipfile

    check(zipfile.is_zipfile(path), "需要 NPZ 轨迹")
    with zipfile.ZipFile(path) as archive:
        check(sum(x.file_size for x in archive.infolist()) <= 512 * 1024**2, "轨迹大于 512 MiB，请拆分取样")
    with np.load(path, allow_pickle=False) as data:
        check({"v", "f"} <= set(data.files), "需要 v 和 f")
        v, f = data["v"], data["f"]
        if v.ndim == 2:
            v = v[None]
        t = data["t"] if "t" in data else np.arange(len(v))
        check(v.ndim == 3 and t.shape == (len(v),) and 1 <= len(v) <= 1000, "足部轨迹维度异常")
    check(mark == sha(path), "取样时输入变化")
    return dict(sample(cfg, ((time, p, f) for time, p in zip(t, v))), 数据摘要=mark)
