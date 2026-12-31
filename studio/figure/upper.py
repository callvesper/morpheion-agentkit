"""Read-only measurements in the frontal frame. X lateral, -Y front, +Z up."""
from math import atan2, degrees

import numpy as np
from figure_io import mesh
from morpheion_agentkit.profile_field import has_crossings, ring_edges
from morpheion_agentkit.projection import bounds, rays
from morpheion_agentkit.sections import section
from storage import sha
from .figure_guide.guide import number, read, require
from .figure_guide.torso import center_shift

BANDS = (("内段", .50, .75), ("肩顶", .80, 1.), ("外段", 1.10, 1.30))
FIELDS = {"center_x", "shoulder_z", "hip_z", "shoulder_half"}
ROOF_WINDOW = (-30., 20.)


def capture(folder):
    """Use the evaluated landmarks of the same body capture as its triangles."""
    note = read(folder / "capture.json")
    require(isinstance(note, dict) and isinstance(note.get("文件"), dict),
            "需要 body --capture 生成的取样记录")
    row = read(folder / "sample.json")
    require(isinstance(row, dict) and row.get("单位") == "mm" and row.get("数据") == "faces.npz",
            "需要 body --capture 生成的毫米制样本")
    joints = row.get("关节")
    require(note["文件"].get("sample.json") == sha(folder / "sample.json")
            and note["文件"].get("faces.npz") == row.get("数据摘要"), "取样记录与样本不符")
    require(isinstance(joints, dict), "取样需双侧肩、肘、髋")
    points = []
    for side in ("左", "右"):
        limb = joints.get(side)
        require(isinstance(limb, dict), "取样缺少 " + side)
        for name in ("肩", "肘", "髋"):
            point = limb.get(name)
            require(isinstance(point, list) and len(point) == 3 and all(map(number, point)),
                    "需要三维点 " + side + name)
            points.append(point)
    s, e, h = np.asarray(points, float).reshape(2, 3, 3).transpose(1, 0, 2)
    span = np.ptp(s[:, 0])
    require(span > 0 and np.max(np.ptp(s[:, 1:], axis=0)) <= .01*span
            and np.max(np.ptp(h[:, 1:], axis=0)) <= .01*span, "请先将肩髋摆正，双侧高差和前后差须在肩距 1% 内")
    specs = dict(center_x=s[:, 0].mean(), shoulder_half=span/2, shoulder_z=s[:, 2].mean(),
                 hip_z=h[:, 2].mean())
    arm = e - s
    angles = [degrees(atan2(abs(x), -z)) if x or z else None for x, _, z in arm[np.argsort(s[:, 0])]]
    return {k: float(x) for k, x in specs.items()}, row.get("数据摘要"), angles


def roof_height(v, f, d, window):
    """Use the uncut section. Dropping high hits first can turn a flank into a false roof."""
    low, high = window
    edges, links = ring_edges(f, d >= 0)
    i, j = edges.T
    z = v[i, 2] + (v[j, 2]-v[i, 2]) * d[i]/(d[i]-d[j])
    za, zb = z[links].T
    active = links[(np.minimum(za, zb) <= high) & (np.maximum(za, zb) > low)]
    if not len(active):
        return None, "测窗内没有截线"
    top = z[active].max()
    if top >= high:
        return None, "截线触及高度上限"
    hit = np.unique(active[z[active] >= top-1e-7])
    if not (np.bincount(links.ravel(), minlength=len(z))[hit] == 2).all():
        return None, "顶边在裁口或非流形边上"
    # A cap, ornament or unrelated limb can also be in the enlarged window.
    # Follow material edge IDs, not coincident points, to require a single roof.
    if top > 0:
        active = active[z[active].max(1) > 0]
        if z[active].min() > 0:
            return None, "顶部截线脱离肩点等高面"
    graph = {}
    for a, b in active.tolist():
        graph.setdefault(a, []).append(b)
        graph.setdefault(b, []).append(a)
    stack = [int(hit[0])]
    while stack:
        node = stack.pop()
        stack.extend(graph.pop(node, ()))
    if graph:
        return None, "测窗内有多条分离的上缘"
    return float(top), None


def roof(v, f, side, half, window=ROOF_WINDOW):
    """Check interior stations as well as endpoints. Don't bridge missing measurements."""
    x = side * v[:, 0]
    out = {}
    for label, start, end in BANDS:
        heights, missing = [], []
        for index, t in enumerate(np.linspace(start, end, 11), start=1):
            height, reason = roof_height(v, f, x - t*half, window)
            heights.append(height)
            if reason:
                missing.append(dict(站序=index, 半肩距倍数=float(t), 原因=reason))
        angle = None if None in heights else degrees(atan2(heights[0]-heights[-1], half*(end-start)))
        out[label] = dict(半肩距范围=[start, end], 各站高出肩点百分比=heights, 下倾度=angle, 缺测=missing)
    return out


def chest(v, f, side, half, scale, origin):
    """Each side has its own depth origin. The complete five-layer set defines the estimator."""
    x = side * v[:, 0]
    ids = np.unique(f)
    pick = ids[(x[ids] > 0) & (x[ids] < .86*half) & (v[ids, 2] < -8) & (v[ids, 2] > -34)]
    out = dict(中心百分比=None, 下缘百分比=None, 最前点百分比=None, 分层=[])
    if not len(pick):
        return dict(out, 缺测="前胸窗内没有皮面")
    peak = pick[v[pick, 1].argmin()]
    px, py, pz = v[peak]
    neighbors = f[np.any(f == peak, axis=1)]
    if v[neighbors, 1].min() < py - 1e-7:
        return dict(out, 缺测="最前点落在测窗边界，请复核取样")
    if not (np.unique(neighbors[neighbors != peak], return_counts=True)[1] == 2).all():
        return dict(out, 缺测="最前点在裁口或非流形边上")
    out.update(最前点百分比=float(-pz), 最前点mm=(origin + scale*v[peak]).tolist())
    for offset in (4., 4.5, 5., 5.5, 6.):
        row = dict(后移百分比=offset)
        out["分层"].append(row)
        try:
            ring = section(v, f, [px, py+offset, pz], [0, -1, 0], [1, 0, 0])
            path = np.asarray(ring["轮廓mm"])[:, [0, 2]]
            require((side*path[:, 0] > 0).all(), "轮廓跨中线")
            lines = np.stack([path, np.roll(path, -1, axis=0)], axis=1)
            require(not has_crossings(lines), "轮廓自交")
            a, b = lines[(lines[:, 0, 1] > pz) != (lines[:, 1, 1] > pz)].transpose(1, 0, 2)
            cut = a[:, 0] + (pz-a[:, 1])*(b[:, 0]-a[:, 0])/(b[:, 1]-a[:, 1])
            require(np.count_nonzero(cut > px) % 2 == 1, "闭环未包围最前点投影")
        except ValueError as exc:
            row["缺测"] = str(exc)
            continue
        center = np.array(ring["质心mm"])
        row.update(面积mm2=ring["面积mm2"]*scale**2, 中心百分比=-center[2],
                   中心mm=(origin + scale*center).tolist())
    layers = out["分层"]
    if any("缺测" in r for r in layers):
        return dict(out, 缺测="五层未全部闭合或定位失败")
    weights = [r["面积mm2"] for r in layers]
    out["中心百分比"] = float(np.average([r["中心百分比"] for r in layers], weights=weights))
    out["中心mm"] = np.average([r["中心mm"] for r in layers], weights=weights, axis=0).tolist()
    uv = np.column_stack((np.full(61, px), py+np.linspace(8, 11, 61)))
    low = rays(v, f, "-Z", uv)
    high = rays(v, f, "Z", uv)
    if np.all((low > -pz) & (low < 50) & (high > pz)):
        out["下缘百分比"] = float(np.median(low))
    else:
        out["下缘缺测"] = "下缘采样不全或超窗"
    return out


def measure(spec, path, target=None, folder=None, *, roof_window=ROOF_WINDOW):
    angles = None
    if folder is not None:
        require(path is None, "--capture 不与 --mesh 混用")
        spec, mark, angles = capture(folder)
        path = folder / "faces.npz"
        require(mark == sha(path), "取样网格摘要不符")
    else:
        require(path is not None, "--section 需搭配 --mesh")
        spec, mark = read(spec), sha(path)
    require(isinstance(spec, dict) and set(spec) == FIELDS and all(number(v) for v in spec.values()),
            "需要毫米制 center_x、shoulder_half、shoulder_z、hip_z")
    scale = (spec["shoulder_z"] - spec["hip_z"])/100
    require(1e-6 < scale <= 1e7 and spec["shoulder_half"] > 1e-6, "肩髋高和半肩距须为有效正毫米数")
    require(target is None or (number(target) and 0 < target < 100), "目标中心百分比须在 0 和 100 之间")
    require(isinstance(roof_window, (list, tuple)) and len(roof_window) == 2
            and all(map(number, roof_window)) and roof_window[0] < 0 < roof_window[1],
            "肩线高度窗需两个有限数，下限小于 0、上限大于 0")
    try:
        v, f = mesh({"数据": path.name}, path.parent, {"数据摘要": mark})
    except (KeyError, TypeError) as exc:
        raise ValueError("需要含 v 和 f 的 NPZ") from exc
    half = spec["shoulder_half"]/scale
    origin = np.array([spec["center_x"], 0., spec["shoulder_z"]])
    v = (v-origin)/scale
    lo, hi = bounds(v, f)
    # Only the shoulder roof follows the supplied window. Keep the original
    # face set for chest, neck and back probes, even if the roof is clipped.
    band = (hi[2] > roof_window[0]) & (lo[2] <= roof_window[1])
    arm_faces = [f[band & (edge > .45*half)] for edge in (-lo[0], hi[0])]
    f = f[(hi[2] > -50) & (lo[2] < 20) & (lo[0] < 1.4*half) & (hi[0] > -1.4*half)]
    require(len(f), "肩胸范围没有三角面")
    result = dict(网格摘要=mark, 锚点mm=spec, 肩髋高mm=scale*100, 肩线高度窗百分比=list(roof_window), 中心百分比=None,
                  口径="从肩向下占肩髋垂高的百分比。两侧分测，缺测不补。上臂外展取正面投影。")
    neck = -rays(v, f, "-Y", np.array([[0., h] for h in (4, 6, 8)]))
    result["颈根前突弦高mm"] = float((neck[::2].mean()-neck[1])*scale) if np.isfinite(neck).all() else None
    centers = []
    lo, hi = bounds(v, f)
    for i, (key, sign) in enumerate((("负X", -1), ("正X", 1))):
        inner, outer = (lo[0], hi[0]) if sign > 0 else (-hi[0], -lo[0])
        angles_by_band = roof(v, arm_faces[i], sign, half, roof_window)
        uv = np.array([[sign*t*half, 0.] for t in (.625, .75, .875, 1.)])
        back = rays(v, f, "Y", uv)
        front = -rays(v, f, "-Y", uv)
        both = np.isfinite(front) & np.isfinite(back) & (back>front)
        profile = [[float(a*scale), float(b*scale)] if ok else None for a,b,ok in zip(front,back,both)]
        face = f[(outer > 0) & (inner < 1.05*half) & (lo[2] < 10)]
        part = chest(v, face, sign, half, scale, origin)
        centers.append(part["中心百分比"])
        result[key] = dict(肩线=angles_by_band, 外展度=angles[i] if angles else None,
                           肩前后缘Ymm=profile, 背缘落差mm=float((back[0]-back[-1])*scale)
                           if both.all() else None, 胸部=part)
    if None not in centers:
        result["中心百分比"] = sum(centers)/2
    if target is not None:
        result["目标百分比"] = target
        result["中心上移mm"] = None if None in centers else center_shift(
            result["肩髋高mm"], result["中心百分比"], target)
    return result
